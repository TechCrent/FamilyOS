"""Asking to delete, make a family one, or make private: who may ask, who answers, and what will happen (the options screen)."""

from __future__ import annotations

from apps.platform.authz.record_visibility import can_view_record
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError

from . import lifecycle, people, registry
from . import requests as pr_
from .models import PlaceRequest

ASKABLE = ("delete", "to_family", "to_private")
NOT_FOUND = "Not found, or you don't have access to it."
S = PlaceRequest.Status


def _limit_note(kobj, record) -> str:
    if kobj.name != "property":
        return ""
    from apps.departments.properties import building, upkeep_limit

    return upkeep_limit.family_note(record) + building.family_note(record)


def _context(actor, family_group, kind, target_type, target_id):
    """(registry kind, record, private?) for someone who may ask, else a plain refusal that gives nothing away."""
    if kind not in ASKABLE:
        raise ValidationPlatformError("That can't be asked for here.")
    if not people.is_member(actor, family_group) and not people.is_console(actor):
        raise PermissionDeniedError("Not allowed.")
    if not people.is_console(actor) and not people.adult_ok(actor, family_group):
        raise PermissionDeniedError("Someone under 18 can't do this. A parent or guardian asks for them.")
    kobj = registry.kind_of(target_type)
    try:
        record = kobj.find(family_group, target_id) if target_id else None
    except (ValueError, TypeError):
        record = None
    if record is None:
        raise PermissionDeniedError(NOT_FOUND)
    private = bool(kobj.is_private(record))
    if private:
        if not people.is_owner(actor, kobj, record, family_group):
            raise PermissionDeniedError(NOT_FOUND)  # nobody else learns it exists, the console included
    elif not can_view_record(account=actor, family_group=family_group, object_type=kobj.source_type, object_id=record.id):
        raise PermissionDeniedError(NOT_FOUND)
    from . import handover

    stop = handover.blocks(kobj.name, record, kind)
    if stop:
        raise ValidationPlatformError(stop)
    if kind == "to_family" and not private and not _unchosen(record):
        raise ValidationPlatformError("It is a family one already.")
    if kind == "to_private" and private:
        raise ValidationPlatformError("It is private already.")
    # The console looks after family ones, so its holder may ask to delete one; making one your own is only for who runs it.
    if not private and not kobj.may_manage(actor, record) and (kind == "to_private" or not people.is_console_human(actor)):
        raise PermissionDeniedError("You don't run this one, so you can't ask for this.")
    if kind == "to_private" and people.is_console(actor):
        raise PermissionDeniedError("The console doesn't own anything, so it can't make something private.")
    return kobj, record, private


def _own_book_first(record) -> list:
    """A private place that keeps its money in its owner's personal book needs its own book before it can be a family one."""
    from apps.departments.finance.place_ownership import stops_family

    return stops_family(record)


def _unchosen(record) -> bool:
    """A business from before "private or family" existed. The family sees it already, so calling it a family one asks nobody."""
    return getattr(record, "ownership", None) == ""


def _stops(kobj, record, kind, actor) -> list:
    if kind == "to_private" and kobj.others_in is not None:
        return list(kobj.others_in(record, getattr(actor, "person", None)))
    return list(kobj.blockers(record, kind) or [])


def _conflict(target_type, target_id) -> bool:
    return PlaceRequest.objects.filter(target_type=target_type, target_id=target_id, status__in=pr_.OPEN, kind__in=ASKABLE).exists()


def _answerers_to_family(actor, family_group, kobj, record) -> list:
    probe = PlaceRequest(family_group=family_group, kind="to_family", target_type=kobj.name, target_id=record.id, requester=actor)
    fn = pr_._lookup(pr_._APPROVERS, "to_family", kobj.name)
    return pr_._one_per_person(fn(probe)) if fn is not None else []


def options(*, actor, family_group, kind, target_type, target_id) -> dict:
    kobj, record, private = _context(actor, family_group, kind, target_type, target_id)
    label = kobj.label
    out = {"allowed": True, "why_not": None, "blockers": [], "adults": [], "console": False, "alone": None, "words": ""}
    if _conflict(target_type, record.id):
        return {**out, "allowed": False, "why_not": "There is already a request about this, waiting for an answer."}
    if kind != "to_family":
        out["blockers"] = _stops(kobj, record, kind, actor)
    if out["blockers"]:
        out.update(allowed=False, why_not="It can't go yet: " + " ".join(out["blockers"]))
    if kind == "delete" and private:
        out["alone"] = "now"
        out["words"] = f"This {label} is deleted at once. You can bring it back for {lifecycle.RESTORE_DAYS} days."
        return out
    if kind == "to_family" and _unchosen(record):
        return {**out, "alone": "now", "words": f"The family already sees this {label}. It is marked as a family one straight away."}
    if kind == "to_family" and _own_book_first(record):
        return {**out, "allowed": False, "blockers": _own_book_first(record), "why_not": " ".join(_own_book_first(record))}
    if kind == "to_family":
        who = _answerers_to_family(actor, family_group, kobj, record)
        console = any(getattr(a, "is_console_holder", False) for a in who)
        out["words"] = (f"{'The console' if console else 'A family approver'} will see its name, type and your reason. It stays private and works as it does now while it waits. "
                        f"If they agree, the whole family can see this {label}, and its own book becomes family money.")
        if not who:
            out.update(allowed=False, why_not="There is no one who can answer this yet.")
        out["console"] = console
        return out
    plan = people.delete_plan(actor, family_group)
    out["adults"] = [{"id": str(a.id), "name": people.who(a)} for a in plan.adults]
    out["console"] = plan.console is not None
    out["alone"] = plan.alone
    verb = "deleted" if kind == "delete" else "made private"
    back = f" You can bring it back for {lifecycle.RESTORE_DAYS} days." if kind == "delete" else ""
    if plan.alone:
        out["words"] = (f"Nobody else needs to answer. This {label} will be {verb} in {people.ALONE_DAYS} days, unless you call it off before then." + back)
    elif plan.console is not None and plan.adults:
        out["words"] = f"The console and one other adult you choose both have to agree before this {label} is {verb}." + back
    elif plan.console is not None:
        out["words"] = f"No other adult can answer, so the console decides whether this {label} is {verb}." + back
    else:
        out["words"] = f"One other adult you choose has to agree before this {label} is {verb}." + back
    return out


def ask(*, actor, family_group, kind, target_type, target_id, reason="", approver_id=None) -> PlaceRequest:
    kobj, record, private = _context(actor, family_group, kind, target_type, target_id)
    reason = (reason or "").strip()
    at_once = kind == "to_family" and _unchosen(record)
    if len(reason) < 3 and not (kind == "delete" and private) and not at_once:
        raise ValidationPlatformError("Say why, in a few words.")
    if _conflict(target_type, record.id):
        raise ValidationPlatformError("There is already a request about this, waiting for an answer.")
    name, label, fingerprint = record_name(record), kobj.label, kobj.fingerprint(record)
    common = dict(actor=actor, family_group=family_group, target_type=target_type, record_id=record.id, name=name, reason=reason,
                  private=private, fingerprint=fingerprint)
    if kind == "delete" and private:
        return _delete_private(actor, kobj, record, common)
    if at_once:
        return pr_.do_now(kind=kind, **common)
    if kind == "to_family" and _own_book_first(record):
        raise ValidationPlatformError(" ".join(_own_book_first(record)))
    if kind == "to_family":
        who = _answerers_to_family(actor, family_group, kobj, record)
        return pr_.open_request(
            kind="to_family", approvers=who, title=f"Make {name} a family {label}"[:255],
            summary=f"{people.who(actor)} asks to make their private {label} '{name}' a family one, so the family can see it.\nReason: {reason}{_limit_note(kobj, record)}", **common)
    blocks = _stops(kobj, record, kind, actor)
    if blocks:
        raise ValidationPlatformError(lifecycle.blockers_sentence(blocks))
    plan = people.delete_plan(actor, family_group)
    common["private"] = False
    what = "delete" if kind == "delete" else "make private"
    summary = f"{people.who(actor)} asks to {what} the {label} '{name}'.\nReason: {reason}"
    title = f"{'Delete' if kind == 'delete' else 'Make private'} {name}"[:255]
    if plan.alone:
        return pr_.open_alone(kind=kind, details={}, **common)
    adult = _chosen(plan, approver_id)
    approvers = [adult, plan.console] if plan.console is not None and adult is not None else [adult or plan.console]
    approvers = [a for a in approvers if a is not None]
    return pr_.open_request(kind=kind, approvers=approvers, title=title, summary=summary, need="all" if len(approvers) > 1 else "any",
                            details={"adult_id": str(adult.id) if adult else ""}, **common)


def record_name(record) -> str:
    return str(getattr(record, "name", None) or getattr(record, "title", None) or record)


def _chosen(plan, approver_id):
    if approver_id:
        if plan.console is not None and str(approver_id) == str(plan.console.id):
            raise ValidationPlatformError("The console answers anyway. Choose an adult.")
        found = next((a for a in plan.adults if str(a.id) == str(approver_id)), None)
        if found is None:
            raise ValidationPlatformError("That person can't answer this. Choose an adult family member other than you.")
        return found
    if plan.adults:
        raise ValidationPlatformError("Choose the adult who will answer it" + (" with the console." if plan.console is not None else "."))
    return None


def _delete_private(actor, kobj, record, common) -> PlaceRequest:
    """Private: nobody else answers. Done at once, and only its owner can bring it back."""
    blocks = kobj.blockers(record, "delete")
    if blocks:
        raise ValidationPlatformError(lifecycle.blockers_sentence(blocks))
    from django.db import transaction

    with transaction.atomic():
        pr = PlaceRequest.objects.create(
            family_group=common["family_group"], kind="delete", target_type=common["target_type"], target_id=common["record_id"],
            target_name=common["name"][:255], private=True, requester=actor, reason=common["reason"], fingerprint=common["fingerprint"])
        lifecycle.hide_now(pr, actor)
        pr_._audit(pr, "done", f"Deleted a private {kobj.label}", actor)
    return pr
