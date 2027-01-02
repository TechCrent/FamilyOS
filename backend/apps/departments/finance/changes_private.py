"""Private money: in a personal book, the owner (or a child's guardian) deletes and corrects alone, at once (changes.py asks this module
for every personal book). Nobody is asked. A delete can be restored for 30 days by the owner or the guardian only, and the console
never sees it: not in its deleted list, not in a notice, not in the audit it reads.

Requests that were waiting for approval before this rule are closed by the daily task (`close_waiting`), and an approval that turns up
later is refused (changes.on_decision)."""

from __future__ import annotations

import datetime

from django.db import transaction
from django.utils import timezone

from apps.platform.audit.services import record_audit

from . import changes_checks as chk
from . import services as fin
from .models import FinancialEntity
from .models_changes import FinanceChange

S = FinanceChange.Status
RESTORE_DAYS = 30
CLOSED_WORDS = ("This is private money, so its owner changes it alone now, without asking anyone. Nobody needs to answer. "
                "Make the change again yourself if you still want it.")


def _label(target_type: str) -> str:
    return chk.LABELS.get(target_type, "record")


def who_may(actor, entity) -> bool:
    """The owner, or whoever looks after a child's money. Nobody else, whatever else they were given."""
    a = fin.access_of(actor, entity)
    return bool(a.owner or a.guardian)


def may_restore(actor, change) -> bool:
    entity = FinancialEntity.all_objects.filter(id=change.entity_ref).first() if change.entity_ref else None
    return bool(actor is not None and entity is not None and who_may(actor, entity))


@transaction.atomic
def act(*, actor, family_group, kind, target_type, obj, entity, reason, before, after, impact) -> FinanceChange:
    """Delete or correct now. The caller has checked who may ask and that nothing blocks it."""
    from . import changes as ch
    from . import changes_correct as cor

    FinancialEntity.all_objects.select_for_update().filter(pk=entity.pk).first()
    name = chk.name_of(target_type, obj)
    now = timezone.now()
    change = FinanceChange.objects.create(
        family_group=family_group, kind=kind, target_type=target_type, target_id=obj.id, target_name=name, entity_ref=entity.id,
        requester=actor, reason=reason, private_book=True, fingerprint=chk.fingerprint(target_type, obj), impact=impact,
        before=before, after=after)
    if kind == "delete":
        ch._hide(change, obj, entity, actor)
        change.restorable_until = now + datetime.timedelta(days=RESTORE_DAYS)
    else:
        change.result = cor.apply(change, actor, obj, entity, None)
    change.status, change.applied_at, change.closed_at = S.DONE, now, now
    change.save()
    fin._event(entity, actor, f"{kind}_done", f"A private {_label(target_type)} was {'deleted' if kind == 'delete' else 'corrected'}", None)
    # The audit others may read never names what a private book held.
    record_audit(department="D07", action=f"finance.change_{kind}_done", summary=f"A private {_label(target_type)} was {'deleted' if kind == 'delete' else 'corrected'}",
                 actor=actor, family_group=family_group, object_type="FinanceChange", object_id=str(change.id))
    others = [a for a in fin.owner_side(entity) if a.id != actor.id]
    if others:
        words = f"{'Deleted' if kind == 'delete' else 'Corrected'}: {name}"
        ch._tell(others, change, words, f"{ch._who(actor)} did this in your private money. {'It can be restored for 30 days.' if kind == 'delete' else ''}".strip())
    return change


def visible_deleted(viewer, rows):
    """What a person may see and restore in "Recently deleted": private ones only if they are the owner or guardian, and never the
    console's, even though the console sees every family one."""
    from apps.surfaces.console import is_console_office

    out = []
    for c in rows:
        if c.private_book:
            if not is_console_office(viewer) and may_restore(viewer, c):
                out.append(c)
        elif is_console_office(viewer) or c.requester_id == viewer.id:
            out.append(c)
    return out


def preview_words(kind: str) -> str:
    return ("You do this yourself, straight away. Nobody has to agree, and you can restore it for 30 days." if kind == "delete"
            else "You do this yourself, straight away. Nobody has to agree.")


def close_waiting(now=None) -> int:
    """Daily, safe to repeat: requests still waiting about a private book are closed and the owner is told why."""
    from . import changes as ch

    n = 0
    for c in FinanceChange.objects.filter(status=S.WAITING, private_book=True):
        with transaction.atomic():
            c = FinanceChange.objects.select_for_update().get(pk=c.pk)
            if c.status != S.WAITING:
                continue
            assignees = ch._assignees(c)
            ch._finish(c, S.LAPSED, CLOSED_WORDS)
            entity = FinancialEntity.all_objects.filter(id=c.entity_ref).first() if c.entity_ref else None
            owners = [a for a in (fin.owner_side(entity) if entity is not None else []) if c.requester_id != a.id]
            ch._tell(owners, c, f"{ch._title(c)} can't go ahead", CLOSED_WORDS)
            ch._tell(assignees, c, f"No answer needed: {ch._title(c)}"[:255], "It was about private money, which its owner now changes alone.")
            n += 1
    return n
