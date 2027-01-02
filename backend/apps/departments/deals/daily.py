"""The daily deal reminders: 7 days before a deal ends, on the day, then every 3 days while it is still open. Safe to run again
and again: a deal is reminded at most once a day. A private deal is told to its owner (and its family partners) only."""

from __future__ import annotations

import datetime

from django.utils import timezone

from . import services
from .models import Deal

BEFORE_DAYS = 7
EVERY_DAYS = 3


def due_today(deal, today) -> str | None:
    """"before", "today" or "late" when a reminder is due today, else None."""
    if deal.ends_on is None or deal.status not in (Deal.Status.OPEN, Deal.Status.CLOSING):
        return None
    if deal.last_reminded_on == today:
        return None
    left = (deal.ends_on - today).days
    if left == BEFORE_DAYS:
        return "before"
    if left == 0:
        return "today"
    if left < 0 and (deal.last_reminded_on is None or (today - deal.last_reminded_on).days >= EVERY_DAYS or deal.last_reminded_on < deal.ends_on):
        return "late"
    return None


def remind(today=None) -> int:
    today = today or timezone.localdate()
    n = 0
    window = today - datetime.timedelta(days=3650)
    for deal in Deal.objects.filter(is_archived=False, status__in=(Deal.Status.OPEN, Deal.Status.CLOSING), ends_on__isnull=False,
                                    ends_on__gte=window).select_related("owner_person", "run_by"):
        due = due_today(deal, today)
        if due is None:
            continue
        words = {"before": f"{deal.name} ends in {BEFORE_DAYS} days", "today": f"{deal.name} ends today",
                 "late": f"{deal.name} should have ended on {deal.ends_on:%d %b %Y}"}[due]
        services.tell([*services.runners(deal)], deal, words, "Close it, or change its end date.", "A deal is ending")
        deal.last_reminded_on = today
        deal.save(update_fields=["last_reminded_on", "updated_at"])
        n += 1
    return n


def deals_daily(today=None) -> dict:
    return {"reminded": remind(today)}
