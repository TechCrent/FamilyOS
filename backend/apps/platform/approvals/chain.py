"""Tamper-evident approval records.

Each family's decisions form one hash chain: a decision's hash covers what it says (who, for whom, what,
why, conditions, when) and the hash of the decision before it. Changing, removing or reordering any decision
breaks every link after it. The family's last link is also kept apart (DecisionChainHead), so removing the
newest decision is noticed too. A nightly check recomputes each chain; a break alerts the console.
"""

from __future__ import annotations

import hashlib
import json

from django.db import transaction
from django.utils import timezone

GENESIS = "0" * 64


def link_hash(*, seq, prev_hash, decision_id, request_id, actor_id, on_behalf_of_id, decision, reason, conditions,
              approved_components, created_at, content_hash) -> str:
    """Pure: the same stored values always give the same hash. Also used by the backfill migration."""
    payload = {
        "seq": int(seq),
        "prev": prev_hash,
        "id": str(decision_id),
        "request": str(request_id),
        "actor": str(actor_id),
        "for": str(on_behalf_of_id) if on_behalf_of_id else None,
        "decision": decision,
        "reason": reason or "",
        "conditions": conditions or [],
        "components": approved_components or [],
        "at": created_at.isoformat() if hasattr(created_at, "isoformat") else str(created_at),
        "content": content_hash or "",
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True, default=str).encode("utf-8")).hexdigest()


def _hash_of(d, seq, prev) -> str:
    return link_hash(seq=seq, prev_hash=prev, decision_id=d.id, request_id=d.request_id, actor_id=d.actor_id,
                     on_behalf_of_id=d.on_behalf_of_id, decision=d.decision, reason=d.reason,
                     conditions=d.conditions, approved_components=d.approved_components, created_at=d.created_at,
                     content_hash=d.content_hash)


def append(decision) -> None:
    """Link a just-saved decision onto its family's chain. Runs inside the caller's transaction, holding the
    family's head row so two decisions at once still get distinct, ordered links."""
    from .models import ApprovalDecision, DecisionChainHead

    family_id = decision.request.family_group_id
    with transaction.atomic():
        DecisionChainHead.objects.get_or_create(family_group_id=family_id)
        head = DecisionChainHead.objects.select_for_update().get(family_group_id=family_id)
        decision.refresh_from_db(fields=["created_at"])  # the stored value, exactly as the check will read it
        seq = head.seq + 1
        prev = head.hash or GENESIS
        record = _hash_of(decision, seq, prev)
        ApprovalDecision.objects.filter(pk=decision.pk).update(chain_seq=seq, prev_hash=prev, record_hash=record)
        decision.chain_seq, decision.prev_hash, decision.record_hash = seq, prev, record
        head.seq, head.hash = seq, record
        head.save(update_fields=["seq", "hash"])


def verify(family_group_id) -> int | None:
    """Recompute a family's chain. Returns None when it's whole, or the first sequence number that's wrong."""
    from .models import ApprovalDecision, DecisionChainHead

    with transaction.atomic():
        # Hold the head while checking, so a decision made meanwhile waits and can't look like tampering.
        head = DecisionChainHead.objects.select_for_update().filter(family_group_id=family_group_id).first()
        return _verify(family_group_id, head)


def _verify(family_group_id, head) -> int | None:
    from .models import ApprovalDecision

    rows = (ApprovalDecision.objects.filter(request__family_group_id=family_group_id, chain_seq__isnull=False)
            .order_by("chain_seq"))
    expected_seq, prev = 1, GENESIS
    for d in rows.iterator():
        if d.chain_seq != expected_seq or d.prev_hash != prev or _hash_of(d, d.chain_seq, prev) != d.record_hash:
            return expected_seq
        prev = d.record_hash
        expected_seq += 1
    last = expected_seq - 1
    if head is None:
        return None if last == 0 else 1
    if head.seq > last:
        return last + 1  # the newest decisions are gone
    if head.seq < last:
        return head.seq + 1  # links added outside the app
    if last and head.hash != prev:
        return last
    # Decisions made since the chain began must all be on it.
    unlinked = ApprovalDecision.objects.filter(request__family_group_id=family_group_id, chain_seq__isnull=True)
    if unlinked.exists():
        return last + 1
    return None


def check_all(now=None) -> list:
    """Nightly: check every family's chain; tell the console once per new break."""
    from apps.platform.identity.models import UserAccount
    from apps.platform.notifications.services import create_notification

    from .models import ApprovalDecision, DecisionChainHead

    now = now or timezone.now()
    broken = []
    # Every family with decisions is checked, even one whose head record has gone missing.
    for family_id in set(ApprovalDecision.objects.order_by().values_list("request__family_group_id", flat=True).distinct()):
        DecisionChainHead.objects.get_or_create(family_group_id=family_id, defaults={"seq": 0, "hash": ""})
    for head in DecisionChainHead.objects.select_related("family_group"):
        at = verify(head.family_group_id)
        changes = {"checked_at": now}
        if at is None:
            changes.update(broken_at_seq=None, alerted_at=None)
        else:
            broken.append((head.family_group_id, at))
            if head.broken_at_seq != at or head.alerted_at is None:
                for console in UserAccount.objects.filter(is_console_holder=True, is_active=True):
                    create_notification(
                        recipient=console, department="D01", family_group=head.family_group,
                        title="Approval records failed their check",
                        body=f"The record of approval decisions doesn't match from decision {at} onwards. "
                             "Something may have been changed or removed outside the app.",
                        locked_preview="Approval records check", source_object_type="DecisionChainHead",
                        source_object_id=str(head.family_group_id))
                changes.update(broken_at_seq=at, alerted_at=now)
        DecisionChainHead.objects.filter(pk=head.pk).update(**changes)
    return broken
