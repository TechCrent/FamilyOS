"""What the assistant is doing while it works: short plain notes ("Checking the calendar")
that FamilyAI shows in place of "Working...". Kept for five minutes in the cache, readable only by the person
who asked. The notes never include what a lookup found."""

from __future__ import annotations

import re

from django.core.cache import cache

KEEP_SECONDS = 300
MAX_NOTES = 20
ID = re.compile(r"^[A-Za-z0-9-]{8,64}$")

NOTES = {
    "family_numbers": "Looking up family numbers",
    "upcoming_events": "Checking the calendar",
    "birthdays": "Checking birthdays",
    "tasks": "Checking tasks",
    "pending_approvals": "Checking approvals",
    "payments_due": "Checking payments due",
    "property_details": "Looking at property details",
    "household": "Checking the household",
    "my_messages": "Checking messages",
    "take_me_to": "Finding the right page",
    "my_texts": "Reading your texts",
    "my_past_chats": "Looking at your past chats",
    "my_calls": "Looking at your call history",
    "my_notifications": "Reading your notifications",
    "remember": "Noting that for later",
    "forget": "Forgetting that",
    "plan_task": "Planning the steps",
    "look_up_online": "Looking online",
    "show_pictures": "Finding pictures",
    "open_web_page": "Opening the page",
    "calculate": "Working out the figures",
    "offer_background": "Working out how long it will take",
    "use_app": "Planning how to use the app",
    "quick_switch": "Getting the switch ready",
    "open_app": "Getting the app ready",
    "phone_call": "Preparing the call",
    "set_alarm": "Setting up the alarm",
    "set_alarms": "Setting up the alarms",
    "set_timer": "Setting up the timer",
    "phone_calendar_event": "Preparing the calendar entry",
    "start_message": "Preparing the message",
    "show_on_map": "Getting the map ready",
    "web_search": "Getting the search ready",
    "write_email": "Writing the email",
    "save_contact": "Getting the contact ready",
}


def _key(account, progress_id: str) -> str:
    return f"assistant-progress:{account.pk}:{progress_id}"


def valid(progress_id) -> bool:
    return isinstance(progress_id, str) and bool(ID.match(progress_id))


def note_for(tool: str, args: dict | None = None) -> str:
    if tool == "search_records":
        q = str((args or {}).get("query") or "").strip()[:40]
        return f"Searching your records for \u201c{q}\u201d" if q else "Searching your records"
    if tool.startswith("prepare_"):
        return "Preparing a card for you"
    if tool in ("open_page", "open_office_page"):
        from .tools.pages import CONSOLE_PAGES, PAGES

        page = {**PAGES, **CONSOLE_PAGES}.get(str((args or {}).get("page") or ""))
        return f"Checking {page.title}" if page else "Working it out"
    return NOTES.get(tool, "Working it out")


def add(account, progress_id: str | None, text: str) -> None:
    if not progress_id:
        return
    key = _key(account, progress_id)
    notes = cache.get(key) or []
    if notes and notes[-1] == text:
        return
    cache.set(key, (notes + [text])[-MAX_NOTES:], KEEP_SECONDS)


class Stopped(Exception):
    """The person tapped Stop: no more lookups for this question."""


def stop(account, progress_id: str) -> None:
    if valid(progress_id):
        cache.set(_key(account, progress_id) + ":stop", True, KEEP_SECONDS)


def stopped(account, progress_id) -> bool:
    return valid(progress_id) and bool(cache.get(_key(account, progress_id) + ":stop"))


def read(account, progress_id: str) -> list[str]:
    return cache.get(_key(account, progress_id)) or [] if valid(progress_id) else []
