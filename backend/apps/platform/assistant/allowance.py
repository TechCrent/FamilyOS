"""Each person's own share of the family's monthly limit (stage 9; ADR 0005 C66-C68).

The family's monthly limit is split equally between the people who have the assistant on, unless the console sets a
person's own limit. Spending stops at whichever runs out first: the person's share, the family's limit, or the day's
questions. The AI is told what's left, as percentages, so it can say before starting that something won't fit. The
console can also block a person, which turns every part of the assistant off for them whatever their own switch says.

Money is shown only in the console."""

from __future__ import annotations

import datetime
from decimal import ROUND_HALF_UP, Decimal

from django.utils import timezone

from apps.platform.common.exceptions import ValidationPlatformError

from . import office
from .models import (
    AssistantMemberUsage,
    AssistantMessage,
    AssistantReminder,
    AssistantUsage,
    PersonalAssistantSetting,
)
from .rules import CAP_LIMIT, QUESTIONS_PER_DAY

WARN_AT = 80  # percent used: said once a month
TYPICAL = Decimal("0.03")  # a question's cost until there's something to go by
MAX_LATER = 10  # questions kept for after the refresh
LATER_DAYS = 30

INSTRUCTIONS = """

You're told how much of this person's monthly usage is left and about what one question takes. Don't mention it \
unless they ask or it matters. If what they ask would clearly take more than is left, don't start it: say so in one \
sentence, offer a smaller version that fits, and use remind_when_refreshed so a button can remind them once their \
usage refreshes. Speak of usage only as a share or percentage, never as money or tokens."""


def _row(account, family_group):
    return PersonalAssistantSetting.objects.filter(account=account, family_group=family_group).first()


def is_blocked(account, family_group) -> bool:
    return PersonalAssistantSetting.objects.filter(account=account, family_group=family_group, blocked=True).exists()


def _shared(family_group) -> Decimal:
    """What each person without their own limit gets: an equal part of what the family's limit has left for them."""
    from .services import family_setting

    on = list(PersonalAssistantSetting.objects.filter(family_group=family_group, enabled=True, blocked=False,
                                                      account__is_console_holder=False)
              .values_list("monthly_limit_usd", flat=True))
    cap = family_setting(family_group).monthly_cap_usd
    rest = max(Decimal("0"), cap - sum((x for x in on if x is not None), Decimal("0")))
    return rest / max(1, sum(1 for x in on if x is None))


def limit_of(account, family_group) -> Decimal:
    from .services import family_setting

    if office.is_console(account):
        return family_setting(family_group).monthly_cap_usd  # no share of its own: the family's limit
    row = _row(account, family_group)
    return row.monthly_limit_usd if row and row.monthly_limit_usd is not None else _shared(family_group)


def _used(account, family_group) -> AssistantMemberUsage | None:
    from .services import _month

    return AssistantMemberUsage.objects.filter(account=account, family_group=family_group, month=_month()).first()


def left_for(account, family_group) -> Decimal:
    """What this person may still spend this month, never more than the family has left."""
    from .services import family_setting, spent_this_month

    if office.is_console(account):
        return max(Decimal("0"), family_setting(family_group).monthly_cap_usd - spent_this_month(family_group))
    used = _used(account, family_group)
    mine = limit_of(account, family_group) - (used.cost_usd if used else Decimal("0"))
    return max(Decimal("0"), min(mine, family_setting(family_group).monthly_cap_usd - spent_this_month(family_group)))


def _percent(part: Decimal, whole: Decimal) -> int:
    return int(min(Decimal("100"), max(Decimal("0"), part / whole * 100)).quantize(Decimal("1"), ROUND_HALF_UP)) if whole > 0 else 0


def _today(account) -> tuple[int, datetime.datetime | None]:
    """Questions asked in the last 24 hours (in chats with @ai too), and when the oldest of them stops counting."""
    from apps.departments.messaging.models import ChatAIRun

    since = timezone.now() - datetime.timedelta(days=1)
    asked = AssistantMessage.objects.filter(conversation__account=account, role=AssistantMessage.Role.QUESTION,
                                            created_at__gte=since).order_by("created_at")
    in_chats = ChatAIRun.objects.filter(account=account, created_at__gte=since).order_by("created_at")
    firsts = [t for qs in (asked, in_chats) if (t := qs.values_list("created_at", flat=True).first())]
    return asked.count() + in_chats.count(), min(firsts) + datetime.timedelta(days=1) if firsts else None


def refresh_day() -> datetime.date:
    from .services import _next_month

    return _next_month()


def day_text(day: datetime.date) -> str:
    return f"{day.day} {day:%B}"


def mine(*, account, family_group) -> dict:
    """Settings, Usage: shares and times only."""
    limit = limit_of(account, family_group)
    asked, frees = _today(account)
    return {"month": {"used_percent": 100 - _percent(left_for(account, family_group), limit),
                      "refreshes": refresh_day().isoformat()},
            "day": {"used": asked, "limit": QUESTIONS_PER_DAY,
                    "refreshes_at": frees.isoformat() if frees and asked >= QUESTIONS_PER_DAY else None},
            "later": later(account, family_group, ready=False)}


def each_question(account, family_group) -> Decimal:
    """What one question usually costs this person, or the family until there's something to go by."""
    from .services import _month

    used = _used(account, family_group)
    if used and used.questions >= 3:
        return used.cost_usd / used.questions
    total = AssistantUsage.objects.filter(family_group=family_group, month=_month()).first()
    return total.cost_usd / total.questions if total and total.questions >= 3 else TYPICAL


def for_question(account, family_group) -> str:
    """One line that goes with the question, so the AI knows."""
    limit = limit_of(account, family_group)
    left = left_for(account, family_group)
    each = each_question(account, family_group)
    asked, _ = _today(account)
    share = each / limit * 100 if limit > 0 else Decimal("100")
    about = f"{share:.0f}%" if share >= 1 else "under 1%"
    return (f"(My usage: {_percent(left, limit)}% of this month's share is left, refreshing on {day_text(refresh_day())}; "
            f"one question takes about {about}, a long piece of work many times that. "
            f"{max(0, QUESTIONS_PER_DAY - asked)} questions left today.)")


def paused(account, family_group) -> str:
    """Why this person's own usage has run out, or ""."""
    return f"Your usage for this month is finished. It refreshes on {day_text(refresh_day())}." \
        if left_for(account, family_group) <= 0 else ""


def warn_once(account, family_group) -> str:
    """A line for the first answer past 80% this month."""
    from .services import _month

    used = 100 - _percent(left_for(account, family_group), limit_of(account, family_group))
    if used < WARN_AT:
        return ""
    first = PersonalAssistantSetting.objects.filter(account=account, family_group=family_group).exclude(
        usage_warned=_month()).update(usage_warned=_month())
    return f"You've used {used}% of this month's usage. It refreshes on {day_text(refresh_day())}." if first else ""


# --- "Remind me when it refreshes" ---------------------------------------------------------------------------------

def _refresh_at(account, family_group) -> datetime.datetime:
    from .proactive import _zone

    asked, frees = _today(account)
    if asked >= QUESTIONS_PER_DAY and frees and left_for(account, family_group) > 0:
        return frees
    return datetime.datetime.combine(refresh_day(), datetime.time(8), tzinfo=_zone(account))


def keep_for_later(*, account, family_group, question: str) -> dict:
    """The person tapped "Remind me": a notification when usage refreshes, with the question kept to ask again."""
    from .proactive import schedule_reminder

    question = " ".join(str(question or "").split())[:1000]
    if len(question) < 3:
        raise ValidationPlatformError("There's no question to keep.")
    row = office.settings_row(account, family_group)
    if row is None or row.blocked or not row.enabled:
        raise ValidationPlatformError("Turn the assistant on first.")
    waiting = _later(account, family_group)
    same = waiting.filter(question=question).first()
    if same is None and waiting.count() >= MAX_LATER:
        raise ValidationPlatformError(f"{MAX_LATER} questions are already kept. Ask or remove one first.")
    r = same or schedule_reminder(account=account, family_group=family_group, asked_for=True, question=question,
                                  about=f"Your usage has refreshed. Ask again: {question}"[:200],
                                  at=_refresh_at(account, family_group))
    return {"id": str(r.id), "question": r.question, "remind_at": r.remind_at.isoformat()}


def _later(account, family_group):
    return AssistantReminder.objects.filter(
        account=account, family_group=family_group, remind_at__gte=timezone.now() - datetime.timedelta(days=LATER_DAYS)
    ).exclude(question="").exclude(status=AssistantReminder.Status.CANCELLED).order_by("remind_at")


def later(account, family_group, *, ready: bool = True) -> list[dict]:
    """Questions kept for after the refresh; `ready`: only those whose time has come."""
    rows = _later(account, family_group)
    if ready:
        rows = rows.filter(remind_at__lte=timezone.now())
    return [{"id": str(r.id), "question": r.question, "remind_at": r.remind_at.isoformat()} for r in rows[:MAX_LATER]]


def forget_later(*, account, family_group, reminder_id) -> None:
    """Asked again, or not wanted any more."""
    from .proactive import cancel_reminder

    r = _later(account, family_group).filter(id=reminder_id).first()
    if r is None:
        return
    if r.remind_at > timezone.now():
        cancel_reminder(account=account, family_group=family_group, reminder_id=r.id)
    AssistantReminder.objects.filter(id=r.id).update(question="")


# --- the console ----------------------------------------------------------------------------------------------------

def people(family_group) -> list[dict]:
    """Every family member with an account: on or off, blocked, their limit and what they've used this month."""
    from apps.departments.families.models import FamilyMembership
    from apps.platform.identity.models import UserAccount

    from .services import _month

    accounts = (UserAccount.objects.filter(is_active=True, is_console_holder=False, person_id__in=FamilyMembership.objects.filter(
        family_group=family_group, status=FamilyMembership.MembershipStatus.ACTIVE).values("person_id"))
        .select_related("person"))
    rows = {s.account_id: s for s in PersonalAssistantSetting.objects.filter(family_group=family_group)}
    used = {u.account_id: u.cost_usd for u in AssistantMemberUsage.objects.filter(family_group=family_group, month=_month())}
    equal = _shared(family_group)
    out = []
    for a in accounts:
        s = rows.get(a.id)
        own = s.monthly_limit_usd if s else None
        out.append({"account": str(a.id), "name": a.person.display_name or a.person.legal_name or a.username,
                    "on": bool(s and s.enabled), "blocked": bool(s and s.blocked), "own_limit": own is not None,
                    "limit_usd": str((own if own is not None else equal).quantize(Decimal("0.01"))),
                    "used_usd": str(max(used.get(a.id, Decimal("0")), Decimal("0")).quantize(Decimal("0.0001")))})
    return sorted(out, key=lambda p: p["name"].lower())


def set_person(*, account, family_group, person_account, blocked=None, limit=None) -> list[dict]:
    """The console blocks or unblocks someone, or sets their monthly limit ("" goes back to an equal share)."""
    from apps.platform.audit.services import record_audit

    from .services import _require_console

    _require_console(account, family_group)
    who = next((p for p in people(family_group) if p["account"] == str(person_account)), None)
    if who is None:
        raise ValidationPlatformError("That person isn't in this family.")
    row, _ = PersonalAssistantSetting.objects.get_or_create(account_id=who["account"], family_group=family_group)
    did = []
    if blocked is not None and bool(blocked) != row.blocked:
        row.blocked = bool(blocked)
        did.append("blocked" if row.blocked else "unblocked")
    if limit is not None:
        value = None
        if str(limit).strip():
            try:
                value = Decimal(str(limit)).quantize(Decimal("0.01"))
            except Exception:
                raise ValidationPlatformError("The limit must be an amount in US dollars.") from None
            if not value.is_finite() or value < 0 or value > CAP_LIMIT:
                raise ValidationPlatformError(f"The limit must be between $0 and ${CAP_LIMIT:.0f}.")
        if value != row.monthly_limit_usd:
            row.monthly_limit_usd = value
            did.append("limit changed")
    if row.blocked:
        from . import jobs

        jobs.stop_all(account=row.account, family_group=family_group)
    if did:
        row.save(update_fields=["blocked", "monthly_limit_usd", "updated_at"])
        record_audit(department="D01", action="familyai.person_changed", actor=account, family_group=family_group,
                     summary=f"FamilyAI for {who['name']}: {', '.join(did)}", object_type="UserAccount",
                     object_id=who["account"], metadata={"changes": did})
    return people(family_group)
