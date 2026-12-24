"""FamilyAI in the console (ADR 0004 A13 as changed). The office does everything the apps do that
needs no phone, as the console account with the console's own permissions. Every action there is confirmed by hand:
Easy mode never applies to it. It is on whenever the family's assistant is, and has no share of its own: only the
family's monthly limit holds it. What it's asked, told and remembers is the office's, never a member's."""

from __future__ import annotations

from .models import PersonalAssistantSetting


def is_console(account) -> bool:
    from apps.surfaces.console import is_console_office

    return is_console_office(account)


def settings_row(account, family_group) -> PersonalAssistantSetting | None:
    """The switches of whoever is asking. The console's are made on first use: on, and doing things on, since each
    thing still waits for a tap; memory, the briefing and reminders start off, as for anyone."""
    rows = PersonalAssistantSetting.objects.filter(account=account, family_group=family_group)
    if not is_console(account):
        return rows.first()
    row, _ = PersonalAssistantSetting.objects.get_or_create(
        account=account, family_group=family_group, defaults={"enabled": True, "actions_enabled": True})
    if not row.enabled or row.blocked or row.easy_mode:  # an account that had its own switches before it was the console
        row.enabled, row.blocked, row.easy_mode = True, False, False
        row.save(update_fields=["enabled", "blocked", "easy_mode", "updated_at"])
    return row


# Where each kind of record lives, for the notice about the console's change (surfaces/console_alerts.py).
_AREAS = {"Task": ("tasks", "D09"), "Event": ("calendar", "D08"), "Property": ("properties", "D05"),
          "Document": ("documents", "D11"), "FinancialEntity": ("finance", "D07")}


def tell_family(*, account, family_group, action: str, result: dict) -> None:
    """A confirmed action is told to those concerned, just as if it had been done on its own page."""
    from apps.platform.audit.context import current
    from apps.surfaces.console_alerts import announce

    if (page := result.get("announce")) is not None:  # sent through a page's own address (tools/pages.py send)
        now = current()
        announce(account=account, family_group=family_group, **page, saying=now.saying if now else None,
                 told=tuple(now.told) if now else ())
        return
    segment, department = _AREAS.get(result.get("type") or "", ("", ""))
    if result.get("area") == "tasks":
        segment, department = "tasks", "D09"
    if action == "add_relationship":  # as when it is added on the Family page: about no one person's record
        segment, department, result = "families", "D02", {}
    if not segment:  # nothing the family would see: a reminder, a message not sent yet, a request for approval
        return
    now = current()
    announce(account=account, family_group=family_group, method="POST", segment=segment, route=f"familyai-{action}",
             object_type=result.get("type") or "", object_id=str(result.get("id") or ""), department=department,
             saying=now.saying if now else None, told=tuple(now.told) if now else ())
