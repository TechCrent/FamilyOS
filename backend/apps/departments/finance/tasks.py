from celery import shared_task


@shared_task
def finance_daily_task() -> dict:
    """Create upcoming contribution dues and remind contributors of what's due
    soon or overdue (§10.4, §45.1)."""
    from . import debts_remind, family_debt, keepers, recurring
    from .investments import send_alerts
    from .services import remind_dues

    from . import changes_clean, changes_private, submissions

    return {"reminders_sent": remind_dues(), "investment_alerts": send_alerts(),
            "regular_payments": recurring.remind(), "keepers_reminded": keepers.remind(), "deleted_records": changes_clean.run(),
            "private_requests_closed": changes_private.close_waiting(), "family_debt_reminders": family_debt.remind(), "submissions_reminded": submissions.remind(), "people_debt_reminders": debts_remind.send_reminders()}
