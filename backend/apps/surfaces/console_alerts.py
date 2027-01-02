"""Telling the family what the console did.

Every change the console makes is announced:

- A record for particular members (a personal task, a personal calendar's event, a
  conversation, someone's member record) tells those members.
- Anything family-wide, or anything whose people can't be told apart, tells every
  family member, so nothing is changed under anyone's nose.

The person who holds the console is told too, on their own account: their phone is how they see
that a change reached the family. Nobody is told twice about one change: whoever the change's own flow already told
about the same record doesn't get this notice as well.
"""

from __future__ import annotations

import datetime

from django.apps import apps as django_apps
from django.utils import timezone

from apps.platform.audit.recorder import private_to_asker
from apps.platform.authz.record_visibility import can_view_record
from apps.platform.notifications.models import Notification

# Calls whose own flow already tells the people concerned, or that change no family record. "apps" is app updates: a file
# goes up in many pieces, and publishing it sends the update notice itself.
# places: its requests tell the people they concern themselves, and some are private.
NO_ALERT_SEGMENTS = {"places", "auth", "authz", "notifications", "audit", "activity", "search", "commands", "ops", "navigation", "apps",
                     # One person's way of signing in, like "auth" (ADR 0007).
                     "family-web"}
# Calls that change no family record: opening something, marking it read, typing, muting, exporting.
NO_ALERT_ROUTES = {"recent", "conversation-read", "notification-read-all", "conversation-typing", "conversation-mute",
                   "conversation-direct", "message-bookmarks", "vault-quiet-key", "analytics-report-run",
                   "analytics-run-export", "contact-export", "social-export", "social-sensitive-export",
                   # The console arranging its own dashboard. Sharing one is still told.
                   "home-widgets", "home-widget", "home-suggestion-dismiss", "dashboard-list", "dashboard-templates",
                   "dashboard-detail", "dashboard-sections", "dashboard-widgets", "dashboard-widget-detail",
                   # A check, a preview, or a file sent ahead of what it's for: the change that follows is told.
                   "file-list", "contact-import", "family-gedcom-import", "document-integrity", "analytics-kpi-evaluate",
                   # Its own flow asks the document's owner.
                   "document-ask", "conversation-attachment-ask", "home-asks", "home-ask", "home-ask-action", "household-home-asks",
                   # The console's own view of a chat, and its own vault keys; opening a secret changes nothing.
                   "conversation-pin", "conversation-archive", "vault-step-up", "vault-events", "vault-keyset",
                   "vault-recovery-confirmed", "vault-recovery-key", "vault-passphrase", "vault-device-wrap",
                   "vault-secret-reveal", "vault-file-export"}
# Each area in the members' own words, for the notice's title.
AREA = {
    "families": "the family list", "identity": "the family list", "social": "the family tree", "contacts": "Contacts",
    "properties": "Properties", "businesses": "Businesses", "deals": "Deals", "finance": "Finance", "calendar": "the calendar",
    "tasks": "Tasks", "messages": "Messages", "documents": "Documents", "files": "Documents", "vault": "the vault",
    "governance": "Family decisions", "welfare": "Welfare", "education": "Education", "households": "Households",
    "directory": "the directory", "analytics": "Reports", "approvals": "Approvals", "workflows": "Workflows",
    "circle": "Family Circle", "dashboards": "Boards", "assistant": "FamilyAI's settings", "undo": "the family's records",
}
PERSONAL = "personal"
JUST_NOW = datetime.timedelta(seconds=10)  # longer than a call takes, shorter than someone's next change


def _model(object_type: str):
    """The model with this name, if exactly one has it. Unclear means family-wide."""
    found = [m for m in django_apps.get_models() if m.__name__ == object_type]
    return found[0] if len(found) == 1 else None


def _name(obj) -> str:
    for attr in ("title", "name", "display_name", "summary", "subject"):
        value = getattr(obj, attr, None)
        if value:
            return str(value)[:120]
    return ""


def _just_made(obj) -> bool:
    """Made by the call being announced, not changed by it."""
    made = getattr(obj, "created_at", None)
    return bool(made and timezone.now() - made < JUST_NOW)


def concerned(object_type: str, object_id: str):
    """(the record, person ids it is for). Person ids None means family-wide."""
    if not object_type or not object_id:
        return None, None
    model = _model(object_type)
    if model is None:
        return None, None
    obj = model.objects.filter(pk=object_id).first()
    if obj is None:  # removed or never there
        return None, None
    if object_type == "Task" and obj.owner_type == "household":
        from apps.departments.tasks.homes import told_of

        return obj, told_of(obj)
    if object_type == "Task":
        if obj.owner_type != PERSONAL:
            return obj, None
        from apps.departments.tasks.views import _people_of

        return obj, set().union(*_people_of(obj).values())
    if object_type == "Event":
        if obj.calendar.owner_type != PERSONAL:
            return obj, None
        from apps.departments.calendars.views import _people_of

        return obj, {p["person_id"] for p in _people_of(obj)}
    if object_type == "Conversation":
        return obj, {str(m.account.person_id) for m in obj.members.filter(left_at__isnull=True).select_related("account")
                     if m.account.person_id}
    if object_type == "Person":
        return obj, {str(obj.id)}
    if getattr(obj, "owner_type", None) == PERSONAL and getattr(obj, "owner_person_id", None):
        return obj, {str(obj.owner_person_id)}
    return obj, None


def _already_told(told, object_type: str, object_id: str) -> set[str]:
    """Accounts the change's own flow told about this same record, or gave family news when no record is known."""
    if object_id:
        same = [t for t in told if t[1] == object_type and t[2] == str(object_id)]
    else:
        same = [t for t in told if t[3] == Notification.Tag.FAMILY]
    # Those notices count as being told of a console change, which is what opens its log entry to them (sealing.py).
    for n in Notification.objects.filter(id__in=[t[4] for t in same]):
        n.metadata = {**(n.metadata or {}), "console_change": True}
        n.save(update_fields=["metadata", "updated_at"])
    return {t[0] for t in same}


def announce(*, account, family_group, method: str, segment: str, route: str, object_type: str, object_id: str,
             department: str, saying=None, told=()):
    from apps.departments.families.models import FamilyMembership
    from apps.platform.identity.models import UserAccount
    from apps.platform.notifications.services import create_notification

    from .console import actor_label, is_console_office, steward_of

    if family_group is None or not is_console_office(account) or segment in NO_ALERT_SEGMENTS or route in NO_ALERT_ROUTES:
        return []
    if private_to_asker(segment, route):  # a question to FamilyAI; what it does after Confirm is told by its own area
        return []
    obj, people = concerned(object_type, object_id)
    members = FamilyMembership.objects.filter(
        family_group=family_group, status=FamilyMembership.MembershipStatus.ACTIVE
    ).values_list("person_id", flat=True)
    targets = {str(p) for p in members}
    family_wide = people is None
    if not family_wide:
        targets &= people
    recipients = UserAccount.objects.filter(person_id__in=targets, is_active=True, is_console_holder=False)
    # In plain words: what kind of change, to which record, in which area. Never the web address.
    area = AREA.get(segment, "the family's records")
    thing = _name(obj) if obj is not None else ""
    did = "removed from" if method == "DELETE" else "added to" if method == "POST" and _just_made(obj) else "changed in"
    title = f"{f'“{thing}”' if thing else 'Something'} was {did} {area}"
    body = f"By {actor_label(account)}."  # the title says it all: never why someone is told
    tag = Notification.Tag.FAMILY if family_wide else Notification.Tag.PRIVATE
    already = _already_told(told, object_type, object_id)
    steward = steward_of(account)
    # All that is left for someone who may not see the record: the area, never what it was.
    hidden = f"Something was {did} {area}"

    meta = {"console_change": True, "route": route, "family_news": family_wide}

    def about(recipient) -> dict:
        holder = steward is not None and recipient.person_id == steward.id
        words = {"title": (saying.to(recipient, holder=holder) if saying else title)[:255], "body": body, "metadata": meta,
                 "source_object_type": object_type, "source_object_id": object_id}
        # The console's holder made this change, so its own words reach them even where their family account can't open
        # the record. Without a record to open, the notice isn't hidden from them.
        # A fund is named to them too, and the notice says why it doesn't open.
        fund = object_type == "FinancialEntity" and bool(object_id) and method != "DELETE"
        if (saying or fund) and holder and not can_view_record(
                account=recipient, family_group=family_group, object_type=object_type, object_id=object_id):
            words |= {"source_object_type": "", "source_object_id": ""}
            if fund:
                words |= {"body": f"{body} Your own account can't open it yet. Give it access from the fund's page in the console.",
                          "metadata": {**meta, "opens_nothing": True}}
        return words

    # dedupe: the same words about the same record reach a person once in ten minutes, however many calls it took.
    return [
        create_notification(
            dedupe=True, recipient=r, department=department, family_group=family_group, **about(r),
            locked_preview=hidden, tag=tag,
        )
        for r in recipients if str(r.id) not in already
    ]
