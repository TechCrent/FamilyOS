from __future__ import annotations

import hashlib
import json

from .models import AuditRecord


def _canonical_payload(payload: dict) -> str:
    return json.dumps(payload, sort_keys=True, default=str)


def record_audit(
    *,
    department: str,
    action: str,
    summary: str,
    actor=None,
    family_group=None,
    object_type: str = "",
    object_id: str = "",
    before=None,
    after=None,
    metadata: dict | None = None,
    request_id: str = "",
    ip_address: str | None = None,
) -> AuditRecord:
    from apps.surfaces.console import audit_metadata

    from .context import current

    req = current()
    if req is not None:
        request_id = request_id or req.request_id
        ip_address = ip_address or req.ip_address
        req.recorded = True
    extra = audit_metadata(actor) if actor else {}
    if extra:
        metadata = {**(metadata or {}), **extra}
    previous = (
        AuditRecord.objects.filter(family_group=family_group)
        .order_by("-created_at")
        .first()
    )
    previous_hash = previous.content_hash if previous else ""
    interim = {
        "department": department,
        "action": action,
        "summary": summary,
        "object_type": object_type,
        "object_id": object_id,
        "before": before,
        "after": after,
        "metadata": metadata or {},
        "previous_hash": previous_hash,
    }
    content_hash = hashlib.sha256(_canonical_payload(interim).encode("utf-8")).hexdigest()
    return AuditRecord.objects.create(
        family_group=family_group,
        actor=actor,
        actor_person=getattr(actor, "person", None) if actor else None,
        department=department,
        action=action,
        object_type=object_type,
        object_id=str(object_id) if object_id else "",
        summary=summary,
        before=before,
        after=after,
        metadata=metadata or {},
        request_id=request_id,
        ip_address=ip_address,
        content_hash=content_hash,
        previous_hash=previous_hash,
    )
