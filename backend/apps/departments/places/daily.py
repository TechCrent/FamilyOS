"""The daily job for requests (safe to run again and again): replace approvers who left, close what nobody answered in 14
days, let a one-adult deletion go ahead after its 7 days, erase or keep what was deleted 30 days ago, and open a request for
registrations that were already waiting before requests existed."""

from __future__ import annotations

import datetime
import logging

from django.db import transaction
from django.utils import timezone

from apps.platform.common.exceptions import ValidationPlatformError

from . import handover, lifecycle, people, registry
from . import requests as pr_
from .models import PlaceRequest

log = logging.getLogger(__name__)
S = PlaceRequest.Status


def _asked_at(pr):
    since = ((pr.approval.metadata or {}).get("submitted_at") if pr.approval_id else None)
    try:
        return datetime.datetime.fromisoformat(since) if since else pr.created_at
    except ValueError:
        return pr.created_at


def reassign_all() -> int:
    n = 0
    for pr in PlaceRequest.objects.filter(status=S.WAITING, approval__isnull=False).select_related("approval"):
        try:
            n += bool(pr_.reassign(pr))
        except Exception:
            log.exception("reassigning place request %s failed", pr.id)
    return n


def lapse_stale(now=None) -> int:
    """No answer in 14 days (or sent back and never sent again): closed as lapsed, and the person who asked is told."""
    now = now or timezone.now()
    limit = now - datetime.timedelta(days=pr_.LAPSE_DAYS)
    n = 0
    for pr in PlaceRequest.objects.filter(status__in=pr_.OPEN, approval__isnull=False).select_related("approval"):
        when = _asked_at(pr) if pr.status == S.WAITING else pr.updated_at
        if when >= limit:
            continue
        with transaction.atomic():
            pr = PlaceRequest.objects.select_for_update(of=("self",)).select_related("approval", "requester__person", "family_group").get(pk=pr.pk)
            if pr.status in pr_.OPEN:
                note = "Nobody answered in 14 days." if pr.status == S.WAITING else "It was not sent again in 14 days."
                pr_.finish(pr, S.LAPSED, "lapse", note)
                n += 1
    return n


def adopt_waiting() -> int:
    """Registrations waiting from before requests existed get a request each, so approvers see them in "Needs you"."""
    opened = 0
    for kind in registry.kinds().values():
        if kind.waiting_registrations is None:
            continue
        for record, requester in kind.waiting_registrations():
            family = getattr(record, "family_group", None)
            # Once only: a registration nobody answered is closed, and its sender decides whether to send it again.
            if family is None or PlaceRequest.objects.filter(kind="register", target_type=kind.name, target_id=record.id).exists():
                continue
            probe = PlaceRequest(family_group=family, kind="register", target_type=kind.name, target_id=record.id, requester=requester)
            fn = pr_._lookup(pr_._APPROVERS, "register", kind.name)
            who = fn(probe) if fn is not None else []
            name = str(getattr(record, "name", record))
            try:
                pr_.open_request(
                    actor=requester, family_group=family, kind="register", target_type=kind.name, record_id=record.id, name=name,
                    approvers=who, title=f"Registration to review: {name}"[:255],
                    summary=f"{people.who(requester)} registered the {kind.label} '{name}'. It needs to be approved before the family can see it.",
                    decisions=("approve", "reject", "return"), fingerprint=kind.fingerprint(record))
                opened += 1
            except ValidationPlatformError as exc:
                log.info("no request opened for waiting %s %s: %s", kind.name, record.id, exc)
    return opened


def move_handovers(now=None) -> int:
    """Kept apart so a fault in one handover never stops the requests from being looked after, or the other way round."""
    try:
        return handover.advance(now)
    except Exception:
        log.exception("moving handovers on failed")
        return 0


def settle_books() -> int:
    from apps.departments.finance.place_ownership import settle_older_books

    try:
        return settle_older_books()
    except Exception:
        log.exception("giving older private books their owner failed")
        return 0


def places_daily(now=None) -> dict:
    now = now or timezone.now()
    out = {"opened": adopt_waiting(), "reassigned": reassign_all(), "handovers": move_handovers(now), "books": settle_books()}
    out["lapsed"] = lapse_stale(now)
    out["went_ahead"] = lifecycle.go_ahead(now)
    out.update(lifecycle.clean_up(now))
    return out
