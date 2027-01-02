"""Whose private records are whose, for console access requests.

For each area the console may ask about, the records that belong to one member. It's used to:
- list a member's own records so they can tick which to share ("Share some");
- keep every grant inside the member's records: a grant on "Ada's documents" never opens
  anyone else's documents.

Models are imported lazily, so the platform layer doesn't depend on departments at import time.
"""

from __future__ import annotations


def _task(subject, fg):
    from apps.departments.tasks.models import Task

    return Task.objects.filter(family_group=fg, owner_person=subject), "title", "created_at"


def _event(subject, fg):
    from apps.departments.calendars.models import Event

    return Event.objects.filter(family_group=fg, calendar__owner_person=subject), "title", "starts_at"


def _calendar(subject, fg):
    from apps.departments.calendars.models import Calendar

    return Calendar.objects.filter(family_group=fg, owner_person=subject), "name", "created_at"


def _conversation(subject, fg):
    from apps.departments.messaging.models import Conversation

    qs = Conversation.objects.filter(family_group=fg, members__account__person=subject, members__left_at__isnull=True).distinct()
    return qs, "title", "created_at"


def _document(subject, fg):
    from apps.departments.documents.models import Document

    return Document.objects.filter(family_group=fg, owner_person=subject), "title", "created_at"


def _welfare(subject, fg):
    from apps.departments.welfare.models import WelfareCase

    # A draft belongs to whoever is writing it, not yet to the member (welfare/services.py).
    qs = WelfareCase.objects.filter(family_group=fg, beneficiary_person=subject).exclude(status="draft")
    return qs, "summary", "created_at"


def _enrolment(subject, fg):
    from apps.departments.education.models import Enrolment

    return Enrolment.objects.filter(family_group=fg, person=subject), "programme_name", "starts_on"


def _finance(subject, fg):
    from apps.departments.finance.models import FinancialEntity

    return FinancialEntity.objects.filter(family_group=fg, owner_person=subject), "name", "created_at"


def _property(subject, fg):
    from apps.departments.properties.models import Property

    # Private ones only: a family property can name a claimed owner, and it is not private.
    return Property.objects.filter(family_group=fg, owner_person=subject, ownership="individual", is_archived=False), "name", "created_at"


def _business(subject, fg):
    from apps.departments.businesses.models import Business

    return Business.objects.filter(family_group=fg, owner_person=subject, ownership="private", is_archived=False), "name", "created_at"


def _deal(subject, fg):
    from apps.departments.deals.models import Deal

    return Deal.objects.filter(family_group=fg, owner_person=subject, ownership="private", is_archived=False), "name", "created_at"


def _contact(subject, fg):
    from django.db.models import Q

    from apps.departments.contacts.models import ContactRecord

    # Personal contacts are often kept outside any family and owned through the account.
    qs = ContactRecord.objects.filter(Q(family_group=fg) | Q(family_group__isnull=True)).filter(
        Q(owner_person=subject) | Q(owner_account__person=subject)).distinct()
    return qs, "identity__display_name", "created_at"


OWNED = {
    "Task": _task,
    "Event": _event,
    "Calendar": _calendar,
    "Conversation": _conversation,
    "Document": _document,
    "WelfareCase": _welfare,
    "Enrolment": _enrolment,
    "FinancialEntity": _finance,
    "Property": _property,
    "Business": _business,
    "Deal": _deal,
    "ContactRecord": _contact,
}


def owned(object_type, subject, family_group):
    """(queryset, title field, date field) of the member's records in an area, or None."""
    spec = OWNED.get(object_type)
    return spec(subject, family_group) if spec else None


def owned_ids(object_type, subject, family_group, among) -> set[str]:
    """Which of `among` (ids) belong to the member. Unknown areas own nothing (fail closed)."""
    found = owned(object_type, subject, family_group)
    ids = [str(i) for i in among]
    if found is None or not ids:
        return set()
    qs, _, _ = found
    return {str(i) for i in qs.filter(id__in=ids).values_list("id", flat=True)}


def shareable(object_type, subject, family_group, actor):
    """What the person answering may share: the member's records, except confidential welfare
    cases when someone else (a parent, or a family vote) is deciding for them."""
    found = owned(object_type, subject, family_group)
    if found is None:
        return None
    qs, title_field, date_field = found
    if object_type == "WelfareCase" and (actor is None or actor.person_id != subject.id):
        qs = qs.filter(confidential=False)
    return qs, title_field, date_field


def describe(obj, title_field, date_field) -> dict:
    """One record as the member sees it when choosing what to share."""
    title = obj
    for part in title_field.split("__"):
        title = getattr(title, part, "") if title is not None else ""
    title = title or ""
    if not title and hasattr(obj, "kind") and getattr(obj, "kind", "") == "direct":
        title = "One-to-one conversation"
    when = getattr(obj, date_field, None)
    return {"id": str(obj.id), "title": title or "Untitled", "date": when.isoformat() if hasattr(when, "isoformat") else None}
