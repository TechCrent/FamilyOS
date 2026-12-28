"""Emails to guests without an account: the calendar file that goes with an invitation, and the one that follows when the
event changes or is cancelled. The file always carries the event's own UID and a rising SEQUENCE, so a guest's
calendar updates or removes the entry the invitation added instead of adding another."""

from __future__ import annotations

import logging
from zoneinfo import ZoneInfo

from . import feed_build

logger = logging.getLogger(__name__)
ICS_NAME = "invitation.ics"


def attachment(event) -> tuple:
    """(file name, content, type) for send_email. PUBLISH, not REQUEST: a REQUEST makes Gmail and Outlook show their own
    Yes/No buttons, which would mail the answer to an address nobody reads; the email's own button is how guests reply."""
    return (ICS_NAME, feed_build.event_ics(event), "text/calendar")


def _when(event) -> str:
    return event.starts_at.astimezone(ZoneInfo(event.timezone or "UTC")).strftime("%A %d %B %Y, %H:%M")


def send_changed(event, *, cancelled: bool = False) -> int:
    """Tell each emailed guest who hasn't declined. Returns how many were sent; a failed one is logged and skipped."""
    from apps.platform.notifications.channels import ChannelError, send_email
    from apps.platform.notifications.email_design import Mail

    from .models import EventInvitation
    from .services import S

    if event.status in (S.DRAFT, S.PROPOSED, S.PENDING):  # not decided yet: guests are told once it is (change_status)
        return 0

    guests = event.invitations.filter(account__isnull=True).exclude(guest_email="").exclude(response=EventInvitation.Response.DECLINED)
    word = "Cancelled" if cancelled else "Updated"
    sent = 0
    for inv in guests:
        facts = [] if cancelled else [("When", f"{_when(event)} ({event.timezone})"), *([("Where", event.location)] if event.location else [])]
        mail = Mail(heading=f"{word}: {event.title}", preheader=f"{word}: {event.title}",
                    paragraphs=[f"Hello {inv.guest_name},", "This event was cancelled." if cancelled else "Something about this event changed."],
                    facts=facts, after=["The calendar file attached replaces the earlier one."])
        try:
            send_email(inv.guest_email, f"{word}: {event.title}", mail=mail, attachments=[attachment(event)])
            sent += 1
        except ChannelError:
            logger.warning("A guest's calendar update was not sent")
    return sent
