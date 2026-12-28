"""Operations overview: the issues list. Each rule reads the current state, so an issue disappears by itself once
it is fixed. Plain sentences for the owner; technical detail stays on the cards and in Records."""

from __future__ import annotations

import datetime

from django.utils import timezone

from .models import BackupRun, JobRun, Status, TechnicalIncident

DAY = datetime.timedelta(hours=24)
BACKUP_WINDOW = datetime.timedelta(days=7)
ORDER = {"down": 0, "attention": 1, "resolved": 2}
OPEN_INCIDENT_EXCLUDED = (TechnicalIncident.Status.RESOLVED, TechnicalIncident.Status.REVIEWED)
SERIOUS = (TechnicalIncident.Severity.HIGH, TechnicalIncident.Severity.CRITICAL)


def _plural(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def _issue(key, severity, title, body="", at=None) -> dict:
    return {"key": key, "severity": severity, "title": title, "body": body,
            "at": (at or timezone.now()).isoformat()}


def _card_title(card: dict) -> str | None:
    """A specific sentence for what is wrong with this card, if there is one."""
    key, detail = card["key"], card["detail"]
    if key == "email":
        if detail.get("sender") == "none":
            return "Email isn't set up"
        if detail.get("last_failed"):
            return "The last email didn't send"
    if key == "push":
        if not detail.get("provider"):
            return "Push notifications aren't set up"
        if detail.get("last_failed"):
            return "The last push notification didn't send"
    if key == "database" and (waiting := detail.get("pending_migrations")):
        return f"{_plural(waiting, 'database change is', 'database changes are')} waiting to be applied"
    if key == "storage" and detail.get("free_percent") is not None:
        return f"File storage is almost full ({detail['free_percent']}% free)"
    if key == "familyai" and detail.get("reason"):
        return f"FamilyAI isn't ready: {detail['reason']}"
    if key == "familyai" and detail.get("last_error"):
        return "FamilyAI couldn't answer the last question"
    if key == "server" and detail.get("development_key"):
        return "The server is using a test encryption key"
    if key == "console" and detail.get("http_status"):
        return f"The console answers with an error ({detail['http_status']})"
    if key == "server" and detail.get("configuration_warnings"):
        return "Server settings need attention"
    return None


def _cards(cards: list[dict]) -> list[dict]:
    found = []
    for card in cards:
        if card["status"] not in (Status.DOWN, Status.DEGRADED):
            continue
        down = card["status"] == Status.DOWN
        title = _card_title(card) or (f"{card['name']} is down" if down else f"{card['name']} needs attention")
        body = " ".join(card["detail"].get("configuration_warnings") or [])
        if card["key"] == "email" and card["detail"].get("address_refused"):
            body = "The email service is refusing this server's address. Add it to the addresses the service accepts."
        if card["key"] == "familyai" and not card["detail"].get("reason"):
            body = card["detail"].get("last_error") or ""
        found.append(_issue(f"card:{card['key']}", "down" if down else "attention", title, body))
    return found


def _outages(cards: list[dict], history: dict[str, list]) -> list[dict]:
    """Times in the last day a part of a card was down and came back."""
    since = timezone.now() - DAY
    names = {}
    for card in cards:
        names.update(dict.fromkeys(card["parts"], card["name"]))
    found = []
    for part, name in names.items():
        start = None
        for row in history.get(part, []):
            if row["created_at"] < since:
                continue
            if row["status"] == Status.DOWN:
                start = start or row["created_at"]
            elif start is not None:
                minutes = max(1, round((row["created_at"] - start).total_seconds() / 60))
                found.append(_issue(f"outage:{part}:{start.isoformat()}", "resolved",
                                    f"{name} was down for about {_plural(minutes, 'minute', 'minutes')}",
                                    "Working again." if row["status"] == Status.OK else "", start))
                start = None
    return found


def _jobs() -> list[dict]:
    failed = JobRun.objects.filter(status=JobRun.Status.FAILED, started_at__gte=timezone.now() - DAY)
    count = failed.count()
    if not count:
        return []
    names = sorted({name.rsplit(".", 1)[-1] for name in failed.values_list("task_name", flat=True)[:20]})
    latest = failed.order_by("-started_at").values_list("started_at", flat=True).first()
    return [_issue("jobs", "attention", f"{_plural(count, 'background job', 'background jobs')} failed in the last 24 h",
                   ", ".join(names[:3]), latest)]


def _costs(plan_rows: dict) -> list[dict]:
    if not plan_rows["unread"]:
        return []
    return [_issue("costs", "attention", "A monthly cost can't be read",
                   f"Write MONTHLY_COSTS like \"Server=6, Domain=1\". Not understood: {'; '.join(plan_rows['unread'])}.")]


def _backups() -> list[dict]:
    good = (BackupRun.Status.VERIFIED, BackupRun.Status.RESTORE_TESTED)
    if BackupRun.objects.filter(status__in=good, started_at__gte=timezone.now() - BACKUP_WINDOW).exists():
        return []
    return [_issue("backups", "attention", "No verified backup in the last 7 days",
                   "Record and verify a backup in Records, Backups.")]


def _incidents() -> list[dict]:
    open_ones = TechnicalIncident.objects.exclude(status__in=OPEN_INCIDENT_EXCLUDED)
    return [_issue(f"incident:{i.reference}", "down" if i.severity in SERIOUS else "attention",
                   f"Incident {i.reference}: {i.summary[:80]}", f"Status: {i.get_status_display()}", i.created_at)
            for i in open_ones]


def collect(cards: list[dict], history: dict[str, list], plan_rows: dict) -> list[dict]:
    found = [*_cards(cards), *_outages(cards, history), *_jobs(), *_costs(plan_rows), *_backups(),
             *_incidents()]
    found.sort(key=lambda i: i["at"], reverse=True)
    found.sort(key=lambda i: ORDER[i["severity"]])
    return found
