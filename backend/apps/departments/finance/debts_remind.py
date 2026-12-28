"""Pay-back reminders for debts between people: to the borrower 3 days before, on the day, and weekly after. Once a day at most."""

from __future__ import annotations

import datetime

from django.utils import timezone

from . import debts as d
from .models_debts import PersonDebt

BEFORE = 3
WEEK = 7


def due_today(debt, today) -> bool:
    gap = (debt.pay_back_by - today).days
    return gap in (BEFORE, 0) or (gap < 0 and -gap % WEEK == 0)


def send_reminders(today: datetime.date | None = None) -> int:
    """Run daily. Returns how many reminders went out."""
    today = today or timezone.localdate()
    sent = 0
    rows = PersonDebt.objects.filter(status=PersonDebt.Status.AGREED, pay_back_by__isnull=False, outside_name="").select_related(
        "borrower", "lender")
    for debt in rows:
        if not due_today(debt, today) or d.left(debt) <= 0:
            continue
        # The update only succeeds once a day, so two runs at once send one reminder.
        won = PersonDebt.objects.filter(pk=debt.pk).exclude(last_reminded_on=today).update(last_reminded_on=today)
        if not won:
            continue
        late = debt.pay_back_by < today
        d.tell(debt.borrower, debt, f"{'Overdue' if late else 'Due soon'}: a debt to {debt.lender.display_name}",
               f"{d.amount_text(debt, d.left(debt))} {'was' if late else 'is'} due on {debt.pay_back_by:%d %b %Y}.")
        sent += 1
    return sent
