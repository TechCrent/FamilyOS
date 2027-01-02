"""Property registrations, claims and the move between private and family, as ordinary requests (places/requests.py): they show in
"Needs you", and the old review screens give the same answer through the same decision. The same shape as businesses/places_flow.py."""

from __future__ import annotations

from django.utils import timezone

from apps.departments.businesses import reviewing
from apps.departments.businesses.privacy import owner_authority
from apps.departments.finance import place_ownership
from apps.departments.finance.services import guardians_of
from apps.departments.places import people
from apps.departments.places import requests as pr
from apps.departments.places.models import PlaceRequest
from apps.platform.approvals.models import ApprovalDecision
from apps.platform.authz.authority import is_minor
from apps.platform.common.exceptions import ValidationPlatformError

from . import privacy as pv
from .models import Property, PropertyInterest

PERM_VERIFY = "d05.property.verify"
K = PlaceRequest.Kind


def _svc():
    from . import services

    return services


def _property(request):
    return Property.objects.filter(id=request.target_id, family_group=request.family_group).first()


def _answer(request, outcome):
    word = {"approve": "approve", "reject": "reject", "send_back": "return"}.get(outcome)
    d = (ApprovalDecision.objects.filter(request_id=request.approval_id, decision=word).select_related("actor").order_by("-created_at").first()
         if word and request.approval_id else None)
    return (d.actor if d else None), (d.reason if d else "")


def _owner_account(prop):
    owner = pv.owner_of(prop)
    acc = getattr(owner, "account", None) if owner is not None else None
    return acc if acc is not None and acc.is_active else None


# --- who may answer ------------------------------------------------------------------------------------------------------


@pr.approvers_for("register", "property")
def register_approvers(request) -> list:
    p = _property(request)
    return reviewing.one_per_person(_svc()._may_review_list(p)) if p is not None else []


@pr.approvers_for("to_private", "property")
def to_private_approvers(request) -> list:
    return people.current_delete_approvers(request)  # asked like a deletion


@pr.approvers_for("to_family", "property")
def to_family_approvers(request) -> list:
    p = _property(request)
    if p is None:
        return []
    return reviewing.for_private(reviewing.reviewers(p.family_group, (_svc().PERM_ADMIN, PERM_VERIFY),
                                                     accounts=[request.requester, _owner_account(p)])[0])


def confirmers(prop, recorder, named_person) -> tuple[list, bool]:
    """Private claims: the owner and the named person confirm each other. (accounts to ask, True when the owner's word is enough)."""
    owner = _owner_account(prop)
    if owner is None and not is_minor(pv.owner_of(prop)):
        return [], False
    if owner_authority(recorder, pv.owner_of(prop), prop.family_group) in ("owner", "guardian"):
        other = getattr(named_person, "account", None) if named_person is not None else None
        if other is not None and people.adult_ok(other, prop.family_group) and not people.same(other, recorder):
            return [other], False
        return [], True
    if is_minor(pv.owner_of(prop)):  # a child's: whoever looks after them answers
        return [a for a in guardians_of(pv.owner_of(prop), prop.family_group) if not people.same(a, recorder)], False
    return [owner], False


def claim_approvers_for(interest) -> list:
    p = interest.property
    if pv.is_private(p):
        return confirmers(p, interest.recorded_by, interest.holder_person)[0]
    return reviewing.holders_to_tell(p.family_group, (PERM_VERIFY,), accounts=[interest.recorded_by], persons=[interest.holder_person])


@pr.approvers_for("claim", "property_interest")
def claim_approvers(request) -> list:
    i = PropertyInterest.objects.filter(id=request.target_id).select_related("property").first()
    return claim_approvers_for(i) if i is not None else []


# --- asking ---------------------------------------------------------------------------------------------------------------


def ask_register(prop, actor):
    from .place import fingerprint

    svc = _svc()
    return pr.open_request(actor=actor, family_group=prop.family_group, kind=K.REGISTER, target_type="property", record_id=prop.id,
                           name=prop.name, approvers=svc._may_review_list(prop), title=f"Property registration to review: {prop.name}",
                           summary=f"{prop.name} was registered and needs a review before the family sees it.",
                           decisions=("approve", "reject", "return"), fingerprint=fingerprint(prop))


def ensure_register_request(prop):
    found = pr.open_for("property", prop.id, K.REGISTER)
    if found is not None:
        return found
    if prop.proposed_by is None:
        raise ValidationPlatformError("Nobody is left to answer this.")
    return ask_register(prop, prop.proposed_by)


def ask_claim(interest, account):
    """Ask whoever should confirm a claim. Returns the request, or None when nobody can be asked (the claim stays reported)."""
    approvers = claim_approvers_for(interest)
    p = interest.property
    if not approvers:
        return None
    try:
        return pr.open_request(
            actor=account, family_group=p.family_group, kind=K.CLAIM, target_type="property_interest", record_id=interest.id, name=p.name,
            approvers=approvers, private=pv.is_private(p),
            title=f"Ownership claim to verify on {p.name}" if not pv.is_private(p) else "Confirm a share in a private property",
            summary=f"{interest.holder_name or getattr(interest.holder_person, 'display_name', '')} says they hold a share or a role in {p.name}.",
            decisions=("approve", "reject", "return"))
    except ValidationPlatformError:
        return None


# --- carrying the answers out -------------------------------------------------------------------------------------------


def apply_review(prop, account, decision, note=""):
    """Record a registration answer (approve | reject | needs_information) on the property, as the old review did."""
    svc = _svc()
    P, R = svc.P, svc.R
    note = (note or "").strip()
    if account is not None and decision == "approve":
        mode = svc._may_review(account, prop)[1]
        if mode == reviewing.CONSOLE_ALONE:
            note = f"{note} {reviewing.NO_ONE_ELSE}".strip()
    before = prop.status
    if decision == "approve":
        prop.review_status, prop.status = R.APPROVED, (P.ACTIVE if prop.status in (P.PROPOSED, P.UNDER_REVIEW) else prop.status)
    elif decision == "reject":
        prop.review_status, prop.status = R.REJECTED, P.REJECTED
    else:
        prop.review_status = R.NEEDS_INFORMATION
    prop.reviewed_by, prop.review_note = account, note
    prop.save()
    svc._event(prop, account, f"registration_{decision}", note, before, prop.status)
    said = {"approve": "was approved", "reject": "was not approved", "needs_information": "needs more information"}.get(decision, decision.replace("_", " "))
    # The engine already tells whoever asked.
    if prop.owner_person_id and getattr(prop.owner_person, "account", None) is not None and prop.owner_person_id != prop.proposed_by.person_id:
        svc._notify([prop.owner_person.account], prop, f"The registration of {prop.name} {said}.")
    return prop


@pr.handles("register", "property")
def _register(request, outcome, decided_by, note):
    p = _property(request)
    if p is None or p.review_status not in (Property.Review.PENDING, Property.Review.NEEDS_INFORMATION):
        return
    who, said = _answer(request, outcome)
    who, said = who or decided_by, said or note
    if outcome == "approve":
        apply_review(p, who, "approve", said)
    elif outcome == "reject":
        apply_review(p, who, "reject", said)
    elif outcome == "send_back":
        apply_review(p, who, "needs_information", said)
    elif outcome == "withdraw":
        apply_review(p, None, "needs_information", "Withdrawn. Send it again if you still want it.")
    elif outcome == "lapse":
        apply_review(p, None, "needs_information", note or "Nobody answered in 14 days. Send it again if you still want it.")


def apply_verification(interest, account, decision, basis):
    svc = _svc()
    prop = interest.property
    if decision == "verified" and interest.share_percentage:
        over = svc.total_verified_share(prop, exclude=interest) + interest.share_percentage
        if over > 100:
            # Don't pick a winner silently (§4.3): flag the conflict instead.
            raise ValidationPlatformError(f"Verified ownership shares would total {over}%. Dispute the competing claim first, or "
                                          "mark this one disputed.")
    interest.verification_status = decision
    interest.verified_by, interest.verified_at, interest.verification_basis = account, timezone.now(), (basis or "").strip()
    svc._hist(interest, account, decision, basis)
    interest.save()
    svc._event(prop, account, f"interest_{decision}", f"{interest.get_interest_type_display()}: {basis}")
    svc._notify([interest.recorded_by], prop, f"Interest on {prop.public_id}: {decision.replace('_', ' ')}", obj=prop)
    return interest


@pr.handles("claim", "property_interest")
def _claim(request, outcome, decided_by, note):
    i = PropertyInterest.objects.filter(id=request.target_id).select_related("property").first()
    if i is None or i.verification_status in ("verified", "rejected", "disputed"):
        return
    who, said = _answer(request, outcome)
    who, said = who or decided_by, said or note
    if outcome == "approve":
        apply_verification(i, who, "verified", said or "Confirmed.")
    elif outcome == "reject":
        apply_verification(i, who, (request.details or {}).get("as") or "rejected", said or "Turned down.")
    elif outcome == "send_back":
        apply_verification(i, who, "under_review", said or "More information needed.")
    elif outcome == "withdraw":
        apply_verification(i, None, "rejected", "Withdrawn by the person who reported it.")
    elif outcome == "lapse" and pv.is_private(i.property):  # nobody else could ever answer it: it can be recorded again
        apply_verification(i, None, "rejected", note or "Nobody answered in 14 days.")


@pr.handles("to_family", "property")
def _to_family(request, outcome, decided_by, note):
    if outcome != "approve":
        return
    p = _property(request)
    if p is None or p.ownership != Property.Ownership.INDIVIDUAL:
        raise ValidationPlatformError("It is not a private property of one person any more.")
    if place_ownership.stops_family(p):
        raise ValidationPlatformError("Its owner has something to settle about its money first.")  # not what: it may be about another private place
    p.ownership = Property.Ownership.COLLECTIVE
    p.save(update_fields=["ownership", "updated_at"])
    place_ownership.make_family(p, decided_by)
    _svc()._event(p, decided_by, "made_family", "Now a family property.")


@pr.handles("to_private", "property")
def _to_private(request, outcome, decided_by, note):
    if outcome != "approve":
        return
    from apps.platform.identity.models import Person

    from .place import others_in

    p = _property(request)
    if p is None or p.ownership != Property.Ownership.COLLECTIVE:
        raise ValidationPlatformError("It can't be made private.")
    named = (request.details or {}).get("owner_person_id")
    owner = Person.objects.filter(id=named).first() if named else getattr(request.requester, "person", None)
    acc = getattr(owner, "account", None) if owner is not None else None
    if acc is None or not people.adult_ok(acc, p.family_group):
        raise ValidationPlatformError("The owner must be an adult member of this family with an account. The console can't own it.")
    stop = others_in(p, owner)
    if stop:
        raise ValidationPlatformError(" ".join(stop))
    from . import building, upkeep_limit

    building.call_off(p, "The property was made private.")
    upkeep_limit.call_off(p, "The property was made private.")
    p.ownership, p.owner_person = Property.Ownership.INDIVIDUAL, owner
    p.save(update_fields=["ownership", "owner_person", "updated_at"])
    place_ownership.make_private(p, owner, decided_by)
    _svc()._event(p, decided_by, "made_private", "Now a private property.")


# --- the old review screens ----------------------------------------------------------------------------------------------

LEGACY = {"approve": "approve", "reject": "reject", "needs_information": "send_back"}


def decide_registration(prop, account, decision, note):
    if pr.open_for("property", prop.id, K.REGISTER) is None and _svc()._may_review(account, prop)[1] == reviewing.CONSOLE_ALONE:
        # Nobody but the console is left to review it, and a request is never answered by the one who asked: it answers directly.
        return apply_review(prop, account, decision, note)
    req = ensure_register_request(prop)
    if req.status == PlaceRequest.Status.SENT_BACK:  # waiting for the sender: the only answer left is to turn it down
        if decision != "reject":
            raise ValidationPlatformError("It was sent back for more information. You can approve it once it is sent again.")
        pr.finish(req, PlaceRequest.Status.REJECTED, "reject", note)
        return
    pr.decide(request=req, actor=account, decision=LEGACY[decision], note=note)


def resubmit_registration(prop, account, note):
    req = pr.open_for("property", prop.id, K.REGISTER)
    if req is not None and req.status == PlaceRequest.Status.SENT_BACK:
        pr.resubmit(request=req, actor=req.requester, note=note)
    else:
        ask_register(prop, prop.proposed_by or account)
    prop.review_status = Property.Review.PENDING
    prop.save(update_fields=["review_status", "updated_at"])


def decide_claim(interest, account, decision, basis) -> bool:
    req = pr.open_for("property_interest", interest.id, K.CLAIM)
    if req is None:
        return False
    if decision == "disputed":
        req.details = {**(req.details or {}), "as": "disputed"}
        req.save(update_fields=["details", "updated_at"])
    pr.decide(request=req, actor=account, decision={"verified": "approve", "rejected": "reject", "disputed": "reject",
                                                    "under_review": "send_back"}[decision], note=basis)
    return True


def may_answer_claim(account, interest) -> bool:
    req = pr.open_for("property_interest", interest.id, K.CLAIM)
    return req is not None and bool(pr.may_answer(req, account))


def sync_review(prop):
    """A registration reopened through the approvals engine (an older screen sent it again) is pending again here too."""
    if prop.review_status == Property.Review.NEEDS_INFORMATION:
        req = pr.open_for("property", prop.id, K.REGISTER)
        if req is not None and req.status == PlaceRequest.Status.WAITING:
            prop.review_status = Property.Review.PENDING
            prop.save(update_fields=["review_status", "updated_at"])
    return prop


def waiting_registrations():
    rows = Property.objects.filter(review_status="pending", is_archived=False).exclude(ownership=Property.Ownership.INDIVIDUAL).select_related("proposed_by")
    return [(p, p.proposed_by) for p in rows if p.proposed_by is not None and not pv.is_private(p)]
