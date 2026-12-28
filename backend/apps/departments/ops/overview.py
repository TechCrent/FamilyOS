"""Operations overview stage 3: everything the Overview tab shows, in one reply. Cards come from the health
snapshots the worker records every 5 minutes; when none are recent, the checks run (and are recorded) now."""

from __future__ import annotations

import datetime

from django.utils import timezone

from . import checks, costs, issues, services
from .deployment import deployment_info
from .models import HealthSnapshot, Status

RECENT = datetime.timedelta(minutes=10)
UPTIME_HOURS = 7 * 24
# (card, name, the checks it is made of; the first one gives the response time)
CARDS = [
    ("server", "Server", ["application", "runtime", "platform-keys"]),
    ("database", "Database", ["database"]),
    ("redis", "Redis", ["redis"]),
    ("worker", "Worker", ["celery-workers"]),
    ("storage", "File storage", ["file-storage"]),
    ("email", "Email", ["email"]),
    ("push", "Push", ["push"]),
    ("familyai", "FamilyAI", ["familyai"]),
    ("console", "Console", ["console"]),
]
PARTS = {key: parts for key, _, parts in CARDS}
COMPONENT_KEYS = [key for _, _, parts in CARDS for key in parts]
RANK = {Status.SKIPPED: 0, Status.OK: 1, Status.UNKNOWN: 2, Status.DEGRADED: 3, Status.DOWN: 4}


def worst(statuses) -> str | None:
    """The worst status; a skipped part only counts when every part was skipped."""
    seen = [s for s in statuses if s]
    if not seen:
        return None
    return max(seen, key=lambda s: RANK.get(s, RANK[Status.UNKNOWN]))


def _snapshots() -> dict[str, list]:
    since = timezone.now() - datetime.timedelta(hours=UPTIME_HOURS)
    rows = (HealthSnapshot.objects.filter(component_key__in=COMPONENT_KEYS, created_at__gte=since)
            .order_by("created_at").values("component_key", "status", "latency_ms", "detail", "created_at"))
    history: dict[str, list] = {key: [] for key in COMPONENT_KEYS}
    for row in rows:
        history[row["component_key"]].append(row)
    return history


def _stale(history: dict[str, list]) -> list[str]:
    cutoff = timezone.now() - RECENT
    return [key for key, rows in history.items() if not rows or rows[-1]["created_at"] < cutoff]


def _uptime(rows: list) -> dict:
    """One slot per hour, ending now, each the worst status seen in it."""
    now = timezone.now()
    start = now - datetime.timedelta(hours=UPTIME_HOURS)
    slots: list[list[str]] = [[] for _ in range(UPTIME_HOURS)]
    for row in rows:
        index = int((row["created_at"] - start).total_seconds() // 3600)
        if 0 <= index < UPTIME_HOURS:
            slots[index].append(row["status"])
    counted = [row["status"] for row in rows if row["status"] != Status.SKIPPED]
    percent = round(100 * sum(s != Status.DOWN for s in counted) / len(counted), 1) if counted else None
    return {
        "hours": [{"at": (start + datetime.timedelta(hours=i)).isoformat(), "status": worst(slot)}
                  for i, slot in enumerate(slots)],
        "percent": percent,
    }


def _card(key: str, name: str, parts: list[str], history: dict[str, list]) -> dict:
    latest = [history[part][-1] for part in parts if history[part]]
    detail: dict = {}
    for row in reversed(latest):
        detail.update(row["detail"] or {})
    primary = history[parts[0]][-1] if history[parts[0]] else None
    return {
        "key": key,
        "name": name,
        "parts": parts,
        "status": worst(row["status"] for row in latest) or Status.UNKNOWN,
        "latency_ms": primary["latency_ms"] if primary else None,
        "detail": detail,
        "checked_at": min(row["created_at"] for row in latest).isoformat() if latest else None,
        "uptime": _uptime(sorted((row for part in parts for row in history[part]), key=lambda r: r["created_at"])),
    }


def build() -> dict:
    history = _snapshots()
    if stale := _stale(history):
        services.run_and_record(stale)
        history = _snapshots()
    cards = [_card(key, name, parts, history) for key, name, parts in CARDS]
    plan_rows = costs.plans()
    overall = worst(c["status"] for c in cards if c["status"] != Status.SKIPPED) or Status.OK
    checked = [c["checked_at"] for c in cards if c["checked_at"]]
    return {
        "status": {
            "overall": overall,
            "attention": sum(c["status"] in (Status.DEGRADED, Status.DOWN) for c in cards),
            "down": sum(c["status"] == Status.DOWN for c in cards),
            "environment": checks.environment_name(),
            "deployment": deployment_info(),
            "checked_at": min(checked) if checked else None,
        },
        "cards": cards,
        "plans": plan_rows,
        "issues": issues.collect(cards, history, plan_rows),
    }
