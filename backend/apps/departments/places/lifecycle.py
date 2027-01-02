"""Deleting for every kind: hide, bring back for 30 days, and after that erase or keep hidden.

Pattern from finance/changes.py and changes_clean.py. A delete hides the record (the kind's `hide`), and a restore brings back
exactly what was hidden. After 30 days a record that was never used (`has_history` is False) is erased; one with real records
stays hidden for good and keeps them. A kind this code doesn't know is never erased."""

from __future__ import annotations

import datetime
import logging

from django.db import transaction
from django.db.models import ProtectedError
from django.utils import timezone

from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError

from . import people, registry
from . import requests as pr_
from .models import PlaceRequest

log = logging.getLogger(__name__)
S = PlaceRequest.Status
RESTORE_DAYS = 30


def blockers_sentence(blocks) -> str:
    return "It can't go yet. " + " ".join(blocks)


def hide_now(pr: PlaceRequest, actor) -> None:
    """Hide the record. Checks again that nothing changed or now blocks it."""
    kind = registry.kind_of(pr.target_type)
    record = kind.find(pr.family_group, pr.target_id)
    if record is None:
        raise ValidationPlatformError("It was changed or removed after it was asked.")
    problem = pr_.changed_since_asked(pr)
    if problem:
        raise ValidationPlatformError(problem)
    blocks = kind.blockers(record, "delete")
    if blocks:
        raise ValidationPlatformError(blockers_sentence(blocks))
    pr.cascaded = kind.hide(record, actor, pr.reason) or {}
    from apps.departments.finance.submissions import close_for_place

    close_for_place(kind.name, record.id, actor)  # money sent for it and never answered is closed, and its sender told
    now = timezone.now()
    pr.status, pr.closed_at, pr.goes_ahead_at = S.DONE, now, None
    pr.restorable_until = now + datetime.timedelta(days=RESTORE_DAYS)
    pr.save()


@pr_.handles("delete", "*")
def carry_out_delete(pr, outcome, decided_by, note) -> None:
    if outcome == "approve":
        hide_now(pr, pr.requester)


# --- bringing back ------------------------------------------------------------------------------------------------


def may_restore(actor, pr: PlaceRequest) -> bool:
    """Family ones by whoever asked, or the console. Private ones by their owner only (a child's by their guardian), never the console."""
    person = getattr(actor, "person", None)
    if actor is None or person is not None and people.is_minor(person):
        return False
    if pr.private:
        kind = registry.kinds().get(pr.target_type)
        record = kind.find(pr.family_group, pr.target_id, deleted=True) if kind is not None else None
        return bool(record is not None and people.is_owner(actor, kind, record, pr.family_group))
    return pr_._is_asker(pr, actor) or people.is_console(actor)


def _restorable(pr) -> bool:
    return pr.kind == "delete" and pr.status == S.DONE and pr.restorable_until is not None and pr.restorable_until > timezone.now()


@transaction.atomic
def restore(*, actor, family_group, request_id) -> PlaceRequest:
    pr = PlaceRequest.objects.select_for_update(of=("self",)).filter(id=request_id, family_group=family_group, kind="delete").select_related("requester").first()
    if pr is None or not may_restore(actor, pr):
        raise PermissionDeniedError("Not found, or you can't bring it back.")
    if not _restorable(pr):
        raise ValidationPlatformError("It can't be brought back any more.")
    try:
        kind = registry.kind_of(pr.target_type)
    except ValidationPlatformError as exc:
        raise ValidationPlatformError("It can't be brought back any more.") from exc
    record = kind.find(pr.family_group, pr.target_id, deleted=True)
    if record is None:
        raise ValidationPlatformError("It can't be brought back any more.")
    kind.unhide(record, actor, pr.cascaded or {})
    now = timezone.now()
    pr.status, pr.restored_at, pr.restored_by, pr.closed_at = S.RESTORED, now, actor, now
    pr.save()
    pr_._audit(pr, "restored", f"Restored {pr.target_name}", actor)
    if not pr.private:
        others = [pr.requester] if pr.requester_id != actor.id else []
        others += [people.console_account()] if not people.is_console(actor) else []
        pr_._tell(others, pr, f"Brought back: {pr.target_name}", f"{people.who(actor)} brought it back.")
    return pr


def deleted_rows(account, family_group) -> list[dict]:
    """What can still be brought back: the family's, for whoever asked and the console; private ones for their owner only."""
    now = timezone.now()
    qs = PlaceRequest.objects.filter(family_group=family_group, kind="delete", status=S.DONE, restorable_until__gt=now).select_related("requester")
    return [{"id": str(p.id), "target_type": p.target_type, "name": p.target_name, "deleted_at": p.closed_at, "restorable_until": p.restorable_until}
            for p in qs.order_by("-closed_at") if may_restore(account, p)]


# --- after 30 days ---------------------------------------------------------------------------------------------------


def clean_up(now=None) -> dict:
    """Erase what was never used; keep hidden what has real records. Safe to run again and again."""
    now = now or timezone.now()
    out = {"erased": 0, "kept": 0}
    for pr in PlaceRequest.objects.filter(kind="delete", status=S.DONE, restorable_until__lt=now):
        with transaction.atomic():
            pr = PlaceRequest.objects.select_for_update().get(pk=pr.pk)
            if pr.status != S.DONE:
                continue
            erased = _erase(pr)
            pr.status, pr.closed_at = (S.ERASED if erased else S.KEPT), now
            pr.note = "Erased for good: it was never used." if erased else "Kept hidden: it has real records, which are kept."
            pr.save(update_fields=["status", "closed_at", "note", "updated_at"])
            pr_._audit(pr, "erased" if erased else "kept", f"{'Erased' if erased else 'Kept hidden'}: {pr.target_name}")
            out["erased" if erased else "kept"] += 1
    return out


def _erase(pr) -> bool:
    """True when erased, False when it has to stay: it has records, something points at it, or it is of a kind not known here."""
    kind = registry.kinds().get(pr.target_type)
    if kind is None:
        return False  # unknown kinds are never erased
    record = kind.find(pr.family_group, pr.target_id, deleted=True)
    if record is None:
        return True  # already gone
    if kind.has_history(record):
        return False
    try:
        with transaction.atomic():
            record.delete()
    except ProtectedError:
        log.info("places clean-up kept %s %s: something still points at it", pr.target_type, pr.target_id)
        return False
    return True


# --- one adult only: it goes ahead by itself -----------------------------------------------------------------------


def go_ahead(now=None) -> int:
    """Deletions nobody needed to answer, after their 7 days. Checked again first: if another adult can answer now, it is
    closed so it can be asked properly."""
    now = now or timezone.now()
    done = 0
    for pr in PlaceRequest.objects.filter(status=S.WAITING, goes_ahead_at__lte=now, approval__isnull=True):
        with transaction.atomic():
            pr = PlaceRequest.objects.select_for_update(of=("self",)).select_related("requester__person", "family_group").get(pk=pr.pk)
            if pr.status != S.WAITING or pr.goes_ahead_at is None or pr.goes_ahead_at > now:
                continue
            asker = pr.requester
            plan = people.delete_plan(asker, pr.family_group) if asker is not None and asker.is_active else None
            if plan is None:
                pr_.finish(pr, S.LAPSED, "lapse", "The person who asked is no longer an active member.")
            elif plan.adults or plan.console is not None:
                pr_.finish(pr, S.LAPSED, "lapse", "Someone else can answer now, so it was closed. Ask again if you still want it.")
            else:
                try:
                    with transaction.atomic():
                        pr_._call(pr, "approve", None, "")
                        if pr.status in pr_.OPEN:
                            pr.status, pr.closed_at, pr.goes_ahead_at = S.DONE, now, None
                            pr.save()
                except (ValidationPlatformError, PermissionDeniedError) as exc:
                    pr_.finish(pr, S.LAPSED, "lapse", str(getattr(exc, "detail", exc)))
                else:
                    pr_._audit(pr, "done", f"{pr.target_name}: done after 7 days with no one else to answer", asker)
                    pr_._tell([asker], pr, f"Done: {pr.target_name}", pr_._after_words(pr), "Request answered")
            done += 1
    return done
