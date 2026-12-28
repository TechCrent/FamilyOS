from __future__ import annotations

from django.db.models import Q

from apps.platform.authz.record_visibility import filter_visible
from apps.platform.authz.services import has_permission, user_permission_codes
from apps.platform.audit.services import record_audit
from apps.platform.common.text import shortened

from .models import ActivityEvent


def publish_activity_event(
    *,
    family_group,
    department: str,
    event_type: str,
    title: str,
    summary: str = "",
    actor=None,
    source_object_type: str = "",
    source_object_id: str = "",
    importance: str = "normal",
    status: str = "",
    required_permissions: list | None = None,
    metadata: dict | None = None,
    create_audit: bool = False,
    audience=None,
    corrects: ActivityEvent | None = None,
    correction: str = "",
) -> ActivityEvent:
    """Publish an activity event.

    `audience`: optional accounts that alone may see this event. Use it whenever
    the event describes a record not every permitted member may open.
    """
    audit = None
    if create_audit:
        audit = record_audit(
            department=department,
            action=f"activity.{event_type}",
            summary=title,
            actor=actor,
            family_group=family_group,
            object_type=source_object_type,
            object_id=source_object_id,
            metadata=metadata or {},
        )
    event = ActivityEvent.objects.create(
        family_group=family_group,
        department=department,
        event_type=event_type,
        title=shortened(title),
        summary=summary,
        actor=actor,
        actor_person=getattr(actor, "person", None) if actor else None,
        source_object_type=source_object_type,
        source_object_id=str(source_object_id) if source_object_id else "",
        importance=importance,
        status=status,
        required_permissions=required_permissions or [],
        metadata=metadata or {},
        audit_record=audit,
        corrects=corrects,
        correction=correction if corrects is not None else "",
    )
    if audience:
        event.audience.set([a for a in audience if a is not None])
    return event


def latest_event_for(*, family_group, source_object_type: str, source_object_id, event_types) -> ActivityEvent | None:
    """The newest visible event of these types about a record: what a correction or withdrawal links to."""
    return (
        ActivityEvent.objects.filter(
            family_group=family_group,
            source_object_type=source_object_type,
            source_object_id=str(source_object_id),
            event_type__in=list(event_types),
            is_hidden=False,
        )
        .order_by("-occurred_at", "-created_at")
        .first()
    )


def hide_events_for(*, source_object_type: str, source_object_id) -> int:
    """An undone record never happened (Batch 15, G5): its events leave every feed."""
    return ActivityEvent.objects.filter(
        source_object_type=source_object_type, source_object_id=str(source_object_id)
    ).update(is_hidden=True)


def visible_events(events, *, account, family_group, codes=None) -> list[ActivityEvent]:
    """The events in this list that this person may see: their audience, permissions and the record's own rule."""
    if codes is None:
        codes = user_permission_codes(account=account, family_group=family_group)
    permitted = []
    for event in events:
        audience = list(event.audience.all()) if event.pk else []
        if audience and account not in audience:
            continue
        required = event.required_permissions or []
        if required and not all(code in codes for code in required):
            continue
        if required and not all(
            has_permission(account=account, family_group=family_group, permission_code=c) for c in required
        ):
            continue
        permitted.append(event)
    return filter_visible(
        permitted,
        account=account,
        family_group=family_group,
        type_of=lambda e: e.source_object_type,
        id_of=lambda e: e.source_object_id,
    )


def correction_links(events, *, account, family_group) -> dict:
    """For a page of events: the later correction of each one, and whether each correction's original may be
    shown, counting only events this person may see. One query for each side of the link."""
    ids = [e.id for e in events]
    codes = user_permission_codes(account=account, family_group=family_group)
    later = (
        ActivityEvent.objects.filter(family_group=family_group, corrects_id__in=ids, is_hidden=False)
        .prefetch_related("audience")
        .order_by("occurred_at", "created_at")
    )
    corrected_later = {}
    for c in visible_events(list(later), account=account, family_group=family_group, codes=codes):
        corrected_later[c.corrects_id] = {"id": str(c.id), "kind": c.correction}  # the newest wins
    originals = ActivityEvent.objects.filter(
        family_group=family_group, id__in=[e.corrects_id for e in events if e.corrects_id], is_hidden=False
    ).prefetch_related("audience")
    shown_originals = {
        o.id for o in visible_events(list(originals), account=account, family_group=family_group, codes=codes)
    }
    return {"corrected_later": corrected_later, "originals": shown_originals}


def authorised_feed(
    *,
    account,
    family_group,
    department: str | None = None,
    event_type: str | None = None,
    importance: str | None = None,
    source_object_type: str | None = None,
    source_object_id: str | None = None,
    q: str | None = None,
    limit: int = 100,
):
    """Permission-filtered activity feed. Not audit. Reactions/realtime deferred."""
    codes = user_permission_codes(account=account, family_group=family_group)
    qs = ActivityEvent.objects.filter(family_group=family_group, is_hidden=False)
    if department:
        qs = qs.filter(department=department)
    if event_type:
        qs = qs.filter(event_type=event_type)
    if importance:
        qs = qs.filter(importance=importance)
    if source_object_type:
        qs = qs.filter(source_object_type=source_object_type)
    if source_object_id:
        qs = qs.filter(source_object_id=str(source_object_id))
    words = (q or "").strip()
    if words:
        qs = qs.filter(Q(title__icontains=words) | Q(summary__icontains=words))
    # Events with a named audience are visible only to that audience.
    qs = qs.filter(Q(audience__isnull=True) | Q(audience=account)).distinct()
    qs = qs.select_related("actor").order_by("-occurred_at", "-created_at")
    limit = max(1, min(limit, 500))
    visible = []
    # Apply the limit to what the user can see, not to the raw rows, so a page
    # is never cut short by events filtered out below. Work in batches so the
    # per-record check runs once per record type per batch.
    batch_size = 200
    offset = 0
    while len(visible) < limit:
        batch = list(qs[offset : offset + batch_size])
        if not batch:
            break
        offset += batch_size
        permitted = []
        for event in batch:
            required = event.required_permissions or []
            if required and not all(code in codes for code in required):
                continue
            if required and not all(
                has_permission(account=account, family_group=family_group, permission_code=c)
                for c in required
            ):
                continue
            permitted.append(event)
        # Events about a specific record are shown only if the owning
        # department says this user may see that record (ADR 0001).
        permitted = filter_visible(
            permitted,
            account=account,
            family_group=family_group,
            type_of=lambda e: e.source_object_type,
            id_of=lambda e: e.source_object_id,
        )
        visible.extend(permitted[: limit - len(visible)])
    return visible
