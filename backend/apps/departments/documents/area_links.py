"""The documents records take in people, households, welfare, calendar, tasks and contacts. Each area's own rules decide who sees and who adds;
models are loaded only when used, so this module doesn't tie the apps' start-up order together.

- A person's documents (ID, passport, birth certificate) are that person's own: they, or someone acting
  for them in Documents, add them; a link never opens them to anyone.
- A household's documents belong to the family; its members (not limited guests) see and add them.
- A welfare case's documents are private to the case: those who may read the case in full see them,
  and the family's documents officer doesn't reach them through the collective permission.
- An event's documents: whoever sees the event in full sees them; contributors add; managers remove. A private
  event's never reach the documents officer or the console.
- A task's documents: whoever may see the task sees and adds; its managers remove.
- A contact's documents follow the contact: a personal contact's are its owner's own.
"""

from __future__ import annotations

import uuid

from apps.platform.common.exceptions import PermissionDeniedError

from .links import Attachable, Kind, register_attachable
from .models import Document
from .record_photo_rules import PLACE_PHOTOS


def _valid(ids):
    out = []
    for i in ids:
        try:
            uuid.UUID(str(i))
            out.append(str(i))
        except (ValueError, TypeError, AttributeError):
            continue
    return out


def _label(record) -> str:
    for attr in ("title", "name", "display_name", "reference"):
        value = getattr(record, attr, "")
        if value:
            return str(value)
    # A contact's name sits on its identity; never Django's "Model object (uuid)".
    identity = getattr(record, "identity", None)
    for attr in ("display_name", "name"):
        value = getattr(identity, attr, "") if identity is not None else ""
        if value:
            return str(value)
    return "this record"


def _family_owned(_record):
    return Document.OwnerType.FAMILY, None, ""


# ---- people ------------------------------------------------------------------------------------------


def _person_load(family_group, record_id):
    from apps.departments.families.models import FamilyMembership
    from apps.platform.identity.models import Person

    if not _valid([record_id]):
        return None
    if not FamilyMembership.objects.filter(family_group=family_group, person_id=record_id).exists():
        return None
    return Person.objects.filter(id=record_id).first()


def _person_adds(account, person) -> bool:
    """The person, or someone they've delegated document uploads to (acting for them)."""
    from apps.platform.authz.authority import has_delegated_authority
    from apps.departments.families.models import FamilyMembership

    if person.id == account.person_id:
        return True
    fg_ids = FamilyMembership.objects.filter(person=person).values_list("family_group_id", flat=True)
    from apps.departments.families.models import FamilyGroup

    return any(
        has_delegated_authority(representative_account=account, represented_person=person, family_group=fg,
                                department="D11", resource_type="Document", action="upload")
        for fg in FamilyGroup.objects.filter(id__in=list(fg_ids))
    )


register_attachable(Attachable(
    record_type="Person",
    area="Family",
    kinds=[
        Kind("birth_certificate", "Birth certificate", "personal-identification"),
        Kind("national_id", "National ID", "personal-identification"),
        Kind("passport", "Passport", "personal-identification"),
        Kind("marriage_certificate", "Marriage certificate", "family-genealogy"),
        Kind("death_certificate", "Death certificate", "family-genealogy"),
        Kind("photo", "Photo", "photographs-media"),
        Kind("other", "Other", "other"),
    ],
    load=_person_load,
    label=lambda p: getattr(p, "display_name", "") or str(p),
    owner=lambda p: (Document.OwnerType.PERSONAL, p, ""),
    can_add=_person_adds,
))


# ---- households -------------------------------------------------------------------------------------


def _hh_view(account, household):
    from apps.departments.households.services import Ctx, view_of

    return view_of(Ctx(account, household.family_group), household)


def _hh_load(family_group, record_id):
    from apps.departments.households.models import Household

    ids = _valid([record_id])
    return Household.objects.filter(id__in=ids, family_group=family_group).first() if ids else None


def _hh_sees(*, account, family_group, record_ids):
    from apps.departments.households.models import Household
    from apps.departments.households.services import Ctx, view_of

    ctx = Ctx(account, family_group)
    return [str(h.id) for h in Household.objects.filter(id__in=_valid(record_ids), family_group=family_group)
            if view_of(ctx, h).level in ("member", "admin")]


register_attachable(Attachable(
    record_type="Household",
    area="Households",
    kinds=[
        Kind("staff_contract", "Staff contract", "employment"),
        Kind("utility_bill", "Utility bill", "finance-accounting"),
        Kind("receipt", "Receipt", "finance-accounting"),
        Kind("warranty", "Warranty or manual", "projects-operations"),
        Kind("tenancy", "Tenancy or lease", "contracts-agreements"),
        Kind("photo", "Photo", "photographs-media"),
        Kind("other", "Other", "other"),
    ],
    load=_hh_load,
    label=_label,
    owner=_family_owned,
    can_add=lambda account, h: _hh_view(account, h).level in ("member", "admin"),
    can_remove=lambda account, h: _hh_view(account, h).level == "admin",
    can_see=_hh_sees,
    photo_limit=PLACE_PHOTOS,
))


# ---- welfare cases ----------------------------------------------------------------------------------


def _case_access(account, case):
    from apps.departments.welfare.visibility import case_access

    return case_access(account, case)


def _case_load(family_group, record_id):
    from apps.departments.welfare.models import WelfareCase

    ids = _valid([record_id])
    return WelfareCase.objects.filter(id__in=ids, family_group=family_group).first() if ids else None


def _case_sees(*, account, family_group, record_ids):
    from apps.departments.welfare.models import WelfareCase

    return [str(c.id) for c in WelfareCase.objects.filter(id__in=_valid(record_ids), family_group=family_group)
            if _case_access(account, c).at_least("full")]


def _case_writes(account, case) -> bool:
    acc = _case_access(account, case)
    return bool(acc.at_least("full") and not acc.via_emergency)


register_attachable(Attachable(
    record_type="WelfareCase",
    area="Welfare",
    kinds=[
        Kind("medical_report", "Medical report", "health-welfare"),
        Kind("official_letter", "Official letter or report", "health-welfare"),
        Kind("receipt", "Receipt or bill", "finance-accounting"),
        Kind("assessment", "Assessment", "health-welfare"),
        Kind("photo", "Photo", "photographs-media"),
        Kind("other", "Other", "other"),
    ],
    load=_case_load,
    label=_label,
    owner=_family_owned,
    can_add=_case_writes,
    can_see=_case_sees,
    private_to_record=True,
))


# ---- calendar events --------------------------------------------------------------------------------


def _event_access(account, event):
    from apps.departments.calendars.services import _Context, _event_access as access

    return access(_Context(account, event.family_group), event)


def _event_load(family_group, record_id):
    from apps.departments.calendars.models import Event

    ids = _valid([record_id])
    return Event.objects.filter(id__in=ids, family_group=family_group).first() if ids else None


def _event_sees(*, account, family_group, record_ids):
    from apps.departments.calendars.models import Event

    return [str(e.id) for e in Event.objects.filter(id__in=_valid(record_ids), family_group=family_group)
            if _event_access(account, e)[0] == "full"]


def _private_events(family_group):
    from apps.departments.calendars.models import Event

    return Event.objects.filter(family_group=family_group, details_private=True).values_list("id", flat=True)


register_attachable(Attachable(
    record_type="Event",
    area="Calendar",
    kinds=[
        Kind("programme", "Programme or agenda", "meetings-minutes"),
        Kind("invitation", "Invitation", "correspondence"),
        Kind("minutes", "Minutes", "meetings-minutes"),
        Kind("receipt", "Receipt", "finance-accounting"),
        Kind("photo", "Photo", "photographs-media"),
        Kind("other", "Other", "other"),
    ],
    load=_event_load,
    label=_label,
    owner=_family_owned,
    can_add=lambda account, e: _event_access(account, e)[1] in ("contribute", "manage"),
    can_remove=lambda account, e: _event_access(account, e)[1] == "manage",
    can_see=_event_sees,
    private_ids=_private_events,
))


# ---- tasks -------------------------------------------------------------------------------------------


def _task_load(family_group, record_id):
    from apps.departments.tasks.models import Task

    ids = _valid([record_id])
    return Task.objects.filter(id__in=ids, family_group=family_group).first() if ids else None


def _task_sees_one(account, task) -> bool:
    """Its files are for the people on it: the rest of the family sees a family task, not what is attached."""
    from apps.departments.tasks.services import concerns

    return concerns(account=account, task=task)


def _task_sees(*, account, family_group, record_ids):
    from apps.departments.tasks.models import Task

    return [str(t.id) for t in Task.objects.filter(id__in=_valid(record_ids), family_group=family_group) if _task_sees_one(account, t)]


def _task_manages(account, task) -> bool:
    from apps.departments.tasks.services import can_manage

    return can_manage(account=account, task=task)


register_attachable(Attachable(
    record_type="Task",
    area="Tasks",
    kinds=[
        Kind("supporting", "Supporting file", "projects-operations"),
        Kind("receipt", "Receipt", "finance-accounting"),
        Kind("photo", "Photo", "photographs-media"),
        Kind("other", "Other", "other"),
    ],
    load=_task_load,
    label=_label,
    owner=_family_owned,
    can_add=_task_sees_one,
    can_remove=_task_manages,
    can_see=_task_sees,
))


# ---- contacts ----------------------------------------------------------------------------------------


def _contact_load(family_group, record_id):
    from django.db.models import Q

    from apps.departments.contacts.models import ContactRecord

    ids = _valid([record_id])
    if not ids:
        return None
    return ContactRecord.objects.filter(Q(family_group=family_group) | Q(family_group__isnull=True), id__in=ids).first()


def _contact_sees(*, account, family_group, record_ids):
    from apps.departments.contacts.services import visible_contact_records

    return [str(i) for i in visible_contact_records(account=account, family_group=family_group)
            .filter(id__in=_valid(record_ids)).values_list("id", flat=True)]


def _contact_personal(c) -> bool:
    return c.ownership_type == "personal"


def _contact_adds(account, c) -> bool:
    if _contact_personal(c):
        return c.owner_account_id == account.id or (c.owner_person_id is not None and c.owner_person_id == account.person_id)
    return True  # a family or institutional contact: any member who sees it


def _contact_owner_for(c, account):
    if _contact_personal(c):
        if not _contact_adds(account, c):
            raise PermissionDeniedError("Only the contact's owner adds documents to a personal contact.")
        return Document.OwnerType.PERSONAL, account.person, ""
    return Document.OwnerType.FAMILY, None, ""


register_attachable(Attachable(
    record_type="ContactRecord",
    area="Contacts",
    kinds=[
        Kind("agreement", "Agreement or contract", "contracts-agreements"),
        Kind("correspondence", "Letter or email", "correspondence"),
        Kind("id_copy", "ID copy", "personal-identification"),
        Kind("card", "Business card", "correspondence"),
        Kind("other", "Other", "other"),
    ],
    load=_contact_load,
    label=_label,
    owner=_family_owned,
    owner_for=_contact_owner_for,
    can_add=_contact_adds,
    can_see=_contact_sees,
))



# ---- conversations ----


def _chat_load(family_group, record_id):
    from apps.departments.messaging.models import Conversation

    ids = _valid([record_id])
    return Conversation.objects.filter(id__in=ids, family_group=family_group).first() if ids else None


def _chat_member(account, conv):
    from apps.departments.messaging.services import is_observer, membership

    m = membership(account=account, conversation=conv)
    return m if m is not None and not is_observer(m) else None


def _chat_sees(*, account, family_group, record_ids):
    """Members see a chat's files; so does the console where it may read the chat (a public chat, or
    a private one under a grant)."""
    from apps.departments.messaging.models import Conversation, ConversationMember
    from apps.departments.messaging.services import _console_may_read

    ids = _valid(record_ids)
    seen = {str(c) for c in ConversationMember.objects.filter(
        conversation_id__in=ids, conversation__family_group=family_group, account=account, left_at__isnull=True,
    ).values_list("conversation_id", flat=True)}
    rest = [i for i in ids if str(i) not in seen]
    if rest:
        seen |= {str(c.id) for c in Conversation.objects.filter(id__in=rest, family_group=family_group) if _console_may_read(account, c)}
    return list(seen)


def _chat_adds(account, conv) -> bool:
    from apps.departments.messaging.features import can_post

    m = _chat_member(account, conv)
    if m is None:
        # The console reading a public chat joins it openly when it posts, so it may send files there too (Part D3).
        from apps.departments.messaging.services import is_observer, is_public, membership

        o = membership(account=account, conversation=conv)
        return bool(o is not None and is_observer(o) and is_public(conv) and conv.status == "active")
    return bool(can_post(conv, m))


register_attachable(Attachable(
    record_type="Conversation",
    area="Messages",
    kinds=[
        Kind("photo", "Photo", "photographs-media"),
        Kind("file", "File", "correspondence"),
        Kind("voice_note", "Voice note", "correspondence"),
    ],
    load=_chat_load,
    label=lambda c: c.title or "A conversation",
    owner=_family_owned,
    can_add=_chat_adds,
    # Removing from the chat's files: whoever sent it, or a group administrator.
    can_remove=lambda account, c: bool((m := _chat_member(account, c)) and m.role == "admin"),
    can_see=_chat_sees,
    documents_seen=lambda **kw: _chat_files_seen(**kw),
    # A chat's files are its members' alone: the documents officer never reaches them.
    private_to_record=True,
    # Family Circle people in the chat send photos, files and voice notes too.
    outside_members=True,
))


def _chat_files_seen(*, account, family_group, pairs):
    """A file in a chat is seen exactly when a message the reader can see carries it: not by someone
    who joined later when history is hidden, not once its message is deleted or removed, and not when
    sending it failed (the uploader keeps it through their own access)."""
    from apps.departments.messaging.models import Conversation, MessageAttachment
    from apps.departments.messaging.services import history_start, membership

    by_conv: dict[str, set] = {}
    for doc_id, conv_id in pairs:
        by_conv.setdefault(str(conv_id), set()).add(doc_id)
    convs = {str(c.id): c for c in Conversation.objects.filter(id__in=_valid(by_conv), family_group=family_group)}
    seen = set()
    for conv_id, doc_ids in by_conv.items():
        conv = convs.get(conv_id)
        # A member, or the console reading a chat it may read (from where its view starts): D-1.
        m = membership(account=account, conversation=conv) if conv is not None else None
        if m is None:
            continue
        rows = MessageAttachment.objects.filter(document_id__in=list(doc_ids), message__conversation_id=conv_id,
                                                message__retracted_at__isnull=True, message__moderated_at__isnull=True)
        start = history_start(m)
        if start is not None:
            rows = rows.filter(message__created_at__gte=start)
        seen |= set(rows.values_list("document_id", flat=True))
    return seen
