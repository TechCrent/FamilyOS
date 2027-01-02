"""Business registrations, claims, ownership changes and the move between private and family, as ordinary requests
(places/requests.py): they show in "Needs you", and the old review screens give the same answer through the same decision.

`approvers_for` says who may answer each kind; `handles` carries each answer out. The services call `ask_*` to open one."""

from __future__ import annotations

from django.db import transaction

from apps.departments.finance import place_ownership
from apps.departments.finance.services import guardians_of
from apps.departments.places import people
from apps.departments.places import requests as pr
from apps.departments.places.models import PlaceRequest
from apps.platform.approvals.models import ApprovalDecision
from apps.platform.authz.authority import is_minor
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError

from . import reviewing
from .models import Business, BusinessMember, BusinessOwnershipInterest, OwnershipChange
from .privacy import is_private, owner_authority

PERM_VERIFY = "d06.business.verify"
REVIEW_CODES = ("d06.business.administer", PERM_VERIFY)
K = PlaceRequest.Kind


def _svc():
    from . import services

    return services


def _business(request):
    return Business.objects.filter(id=request.target_id, family_group=request.family_group).first()


def _answer(request, outcome):
    """(who gave the answer, what they wrote) for this outcome, from the approvals engine."""
    word = {"approve": "approve", "reject": "reject", "send_back": "return"}.get(outcome)
    d = (ApprovalDecision.objects.filter(request_id=request.approval_id, decision=word).select_related("actor").order_by("-created_at").first()
         if word and request.approval_id else None)
    return (d.actor if d else None), (d.reason if d else "")


def _owner_account(business):
    acc = getattr(business.owner_person, "account", None) if business.owner_person_id else None
    return acc if acc is not None and acc.is_active else None


# --- who may answer ------------------------------------------------------------------------------------------------------


@pr.approvers_for("register", "business")
def register_approvers(request) -> list:
    b = _business(request)
    if b is None:
        return []
    svc = _svc()
    return reviewing.one_per_person(reviewing.reviewers(b.family_group, REVIEW_CODES, accounts=svc._parties(b))[0])


@pr.approvers_for("to_private", "business")
def to_private_approvers(request) -> list:
    return people.current_delete_approvers(request)  # asked like a deletion


@pr.approvers_for("to_family", "business")
def to_family_approvers(request) -> list:
    b = _business(request)
    if b is None:
        return []
    owner = _owner_account(b)
    return reviewing.for_private(reviewing.reviewers(b.family_group, REVIEW_CODES, accounts=[request.requester, owner])[0])


def confirmers(business, recorder, named_person) -> tuple[list, bool]:
    """Private claims and changes: the owner and the named person confirm each other, so whoever didn't record it answers.
    Returns (accounts to ask, True when nobody else is there and the owner's own word is enough)."""
    owner = _owner_account(business)
    if owner is None and not is_minor(business.owner_person):
        return [], False
    if owner_authority(recorder, business.owner_person, business.family_group) in ("owner", "guardian"):
        other = getattr(named_person, "account", None) if named_person is not None else None
        if other is not None and people.adult_ok(other, business.family_group) and not people.same(other, recorder):
            return [other], False
        return [], True
    if is_minor(business.owner_person):  # a child's: whoever looks after them answers
        return [a for a in guardians_of(business.owner_person, business.family_group) if not people.same(a, recorder)], False
    return [owner], False


def _claim_parties(i):
    return {"accounts": [i.recorded_by], "persons": [i.holder_person]}


def claim_approvers_for(interest) -> list:
    b = interest.business
    if is_private(b):
        return confirmers(b, interest.recorded_by, interest.holder_person)[0]
    return reviewing.holders_to_tell(b.family_group, (PERM_VERIFY,), **_claim_parties(interest))


@pr.approvers_for("claim", "business_interest")
def claim_approvers(request) -> list:
    i = BusinessOwnershipInterest.objects.filter(id=request.target_id).select_related("business").first()
    return claim_approvers_for(i) if i is not None else []


def change_approvers_for(change) -> list:
    b = change.business
    from_person = getattr(change.from_interest, "holder_person", None)
    if is_private(b):
        return confirmers(b, change.proposed_by, change.to_holder_person)[0]
    return reviewing.holders_to_tell(b.family_group, (PERM_VERIFY,), accounts=[change.proposed_by],
                                     persons=[change.to_holder_person, from_person])


@pr.approvers_for("share_change", "business_change")
def change_approvers(request) -> list:
    c = OwnershipChange.objects.filter(id=request.target_id).select_related("business", "from_interest").first()
    return change_approvers_for(c) if c is not None else []


# --- asking ---------------------------------------------------------------------------------------------------------------


def ask_register(business, actor, approvers=None):
    from .place import fingerprint

    svc = _svc()
    approvers = approvers if approvers is not None else register_approvers(PlaceRequest(
        family_group=business.family_group, kind=K.REGISTER, target_type="business", target_id=business.id, requester=actor))
    return pr.open_request(actor=actor, family_group=business.family_group, kind=K.REGISTER, target_type="business", record_id=business.id,
                           name=business.name, approvers=approvers, title=f"Business registration to review: {business.name}",
                           summary=f"{business.name} was registered and needs a review before the family sees it.",
                           decisions=("approve", "reject", "return"), fingerprint=fingerprint(business),
                           details={"parties": [str(a.id) for a in svc._parties(business) if a is not None]})


def ensure_register_request(business):
    """The open registration request, made now for one that was waiting before requests existed."""
    found = pr.open_for("business", business.id, K.REGISTER)
    if found is not None:
        return found
    if business.proposed_by is None:
        raise ValidationPlatformError("Nobody is left to answer this.")
    return ask_register(business, business.proposed_by)


def ask_claim(interest, account):
    """Ask whoever should confirm a claim. Returns the request, or None when nobody can be asked (the claim stays reported)."""
    approvers = claim_approvers_for(interest)
    b = interest.business
    if not approvers:
        return None
    try:
        return pr.open_request(
            actor=account, family_group=b.family_group, kind=K.CLAIM, target_type="business_interest", record_id=interest.id,
            name=b.name, approvers=approvers, private=is_private(b),
            title=f"Ownership claim to verify: {b.name}" if not is_private(b) else "Confirm a share in a private business",
            summary=f"{interest.holder_name or getattr(interest.holder_person, 'display_name', '')} says they hold a share or a role in {b.name}.",
            decisions=("approve", "reject", "return"))
    except ValidationPlatformError:
        return None  # only the person who recorded it could be asked: it stays reported


def ask_change(change, account):
    approvers = change_approvers_for(change)
    b = change.business
    if not approvers:
        return None
    try:
        return pr.open_request(
            actor=account, family_group=b.family_group, kind=K.SHARE_CHANGE, target_type="business_change", record_id=change.id, name=b.name,
            approvers=approvers, private=is_private(b),
            title=f"Ownership change to approve: {b.name}" if not is_private(b) else "Confirm a change of a share in a private business",
            summary=f"{change.percentage}% of {b.name} would move to {change.to_holder_name or getattr(change.to_holder_person, 'display_name', '')}.",
            decisions=("approve", "reject"))
    except ValidationPlatformError:
        return None


# --- carrying the answers out -------------------------------------------------------------------------------------------


def apply_review(business, account, decision, note=""):
    """Record a registration answer (approve | reject | needs_information) on the business, as the old review did."""
    svc = _svc()
    R, B = svc.R, svc.B
    note = (note or "").strip()
    if account is not None and decision == "approve":
        mode = reviewing.may_review(account, business.family_group, REVIEW_CODES, accounts=svc._parties(business))[1]
        if mode == reviewing.CONSOLE_ALONE:
            note = f"{note} {reviewing.NO_ONE_ELSE}".strip()
    before = business.status
    if decision == "approve":
        business.review_status = R.APPROVED
        if business.status == B.PROPOSED:
            business.status = B.ACTIVE
    elif decision == "reject":
        business.review_status, business.status = R.REJECTED, B.REJECTED
    else:
        business.review_status = R.NEEDS_INFORMATION
    business.reviewed_by, business.review_note = account, note
    business.save()
    svc._event(business, account, f"registration_{decision}", note, before, business.status)
    # The engine already tells whoever asked; the people who run it are told here.
    svc._notify([m for m in svc._managers(business) if not reviewing.is_party(m, accounts=[business.proposed_by])], business,
                f"{business.name} registration: {decision.replace('_', ' ')}")
    return business


@pr.handles("register", "business")
def _register(request, outcome, decided_by, note):
    b = _business(request)
    if b is None or b.review_status not in (Business.Review.PENDING, Business.Review.NEEDS_INFORMATION):
        return
    who, said = _answer(request, outcome)
    who, said = who or decided_by, said or note
    if outcome == "approve":
        apply_review(b, who, "approve", said)
    elif outcome == "reject":
        apply_review(b, who, "reject", said)
    elif outcome == "send_back":
        apply_review(b, who, "needs_information", said)
    elif outcome == "withdraw":
        apply_review(b, None, "needs_information", "Withdrawn. Send it again if you still want it.")
    elif outcome == "lapse":
        apply_review(b, None, "needs_information", note or "Nobody answered in 14 days. Send it again if you still want it.")


def apply_verification(interest, account, decision, basis):
    """Record a verification answer (verified | disputed | rejected | under_review) on a claim."""
    svc = _svc()
    b = interest.business
    if decision == "verified" and interest.kind in svc.OWNERSHIP_KINDS[:6]:
        econ, vote = svc._verified_totals(b, exclude=interest)
        if econ + (interest.share_percentage or 0) > 100 or vote + (interest.voting_percentage or 0) > 100:
            raise ValidationPlatformError("Verified ownership would exceed 100%. Dispute the competing claim first, or record a change.")
    interest.verification_status, interest.verified_by, interest.verification_basis = decision, account, (basis or "").strip()
    svc._hist(interest, account, decision, basis)
    interest.save()
    svc._event(b, account, f"interest_{decision}", basis or "")
    return interest


@pr.handles("claim", "business_interest")
def _claim(request, outcome, decided_by, note):
    i = BusinessOwnershipInterest.objects.filter(id=request.target_id).select_related("business").first()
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
    elif outcome == "lapse" and is_private(i.business):  # nobody else could ever answer it: it can be recorded again
        apply_verification(i, None, "rejected", note or "Nobody answered in 14 days.")


def apply_change(change, account, approve, note):
    svc = _svc()
    b = change.business
    with transaction.atomic():
        if approve:
            src = BusinessOwnershipInterest.objects.select_for_update().get(pk=change.from_interest_id)
            if src.ended_on or (src.share_percentage or 0) < change.percentage:
                raise ValidationPlatformError("The holder no longer has that share.")
            src.share_percentage = (src.share_percentage or 0) - change.percentage
            if change.voting_percentage:
                src.voting_percentage = (src.voting_percentage or 0) - change.voting_percentage
            svc._hist(src, account, "reduced", f"-{change.percentage}% ({change.reason})")
            if src.share_percentage == 0:
                src.ended_on = change.effective_on
            src.save()
            new = BusinessOwnershipInterest.objects.create(
                business=b, holder_person=change.to_holder_person, holder_name=change.to_holder_name, kind=src.kind,
                share_class=src.share_class, share_percentage=change.percentage, voting_percentage=change.voting_percentage,
                acquired_on=change.effective_on, acquisition_cost=change.value, currency=change.currency,
                evidence_document_id=change.evidence_document_id, recorded_by=change.proposed_by, verified_by=account,
                verification_status="verified", verification_basis=f"Ownership change approved: {note.strip()}",
            )
            svc._hist(new, account, "created_by_change", change.reason)
            new.save(update_fields=["history"])
            change.resulting_interest = new
            change.status = OwnershipChange.Status.APPROVED
        else:
            change.status = OwnershipChange.Status.REJECTED
        change.decided_by, change.decision_note = account, (note or "").strip()
        change.save()
    svc._event(b, account, f"ownership_change_{change.status}", note)
    return change


@pr.handles("share_change", "business_change")
def _change(request, outcome, decided_by, note):
    c = OwnershipChange.objects.filter(id=request.target_id).select_related("business", "from_interest").first()
    if c is None or c.status != OwnershipChange.Status.PROPOSED:
        return
    who, said = _answer(request, outcome)
    who, said = who or decided_by, said or note or "Approved."
    if outcome == "approve":
        apply_change(c, who, True, said)
    elif outcome in ("reject", "withdraw"):
        apply_change(c, who, False, said if outcome == "reject" else "Withdrawn by the person who proposed it.")
    elif outcome == "lapse" and is_private(c.business):
        apply_change(c, None, False, note or "Nobody answered in 14 days.")


def _owner_person_for(request, business):
    """Who a business becomes private to: the person named in the request, else the one who asked."""
    from apps.platform.identity.models import Person

    named = (request.details or {}).get("owner_person_id")
    person = Person.objects.filter(id=named).first() if named else getattr(request.requester, "person", None)
    acc = getattr(person, "account", None) if person is not None else None
    if person is None or acc is None or not people.adult_ok(acc, business.family_group):
        raise ValidationPlatformError("The owner must be an adult member of this family with an account. The console can't own it.")
    return person


@pr.handles("to_family", "business")
def _to_family(request, outcome, decided_by, note):
    if outcome != "approve":
        return
    b = _business(request)
    if b is None or b.ownership == "family":
        raise ValidationPlatformError("It is a family one already.")
    if place_ownership.stops_family(b):
        raise ValidationPlatformError("Its owner has something to settle about its money first.")  # not what: it may be about another private place
    b.ownership = "family"
    b.save(update_fields=["ownership", "updated_at"])
    place_ownership.make_family(b, decided_by)
    _svc()._event(b, decided_by, "made_family", "Now a family business.")


@pr.handles("to_private", "business")
def _to_private(request, outcome, decided_by, note):
    if outcome != "approve":
        return
    from .place import others_in

    b = _business(request)
    if b is None or b.ownership == "private":
        raise ValidationPlatformError("It is already private.")
    owner = _owner_person_for(request, b)
    stop = others_in(b, owner)
    if stop:
        raise ValidationPlatformError(" ".join(stop))
    from apps.departments.properties import building, upkeep_limit
    from apps.departments.properties.privacy import owned_by

    for prop in owned_by(b):  # its properties go private with it
        building.call_off(prop, "The property was made private.")
        upkeep_limit.call_off(prop, "The property was made private.")
    b.ownership, b.owner_person = "private", owner
    b.save(update_fields=["ownership", "owner_person", "updated_at"])
    place_ownership.make_private(b, owner, decided_by)
    acc = owner.account
    mine = _svc().active_members(b).filter(account=acc).first()
    if mine is None:
        BusinessMember.objects.create(business=b, account=acc, role=BusinessMember.Role.OWNER, appointed_by=decided_by)
    elif mine.role != BusinessMember.Role.OWNER:
        mine.role = BusinessMember.Role.OWNER
        mine.save(update_fields=["role", "updated_at"])
    _svc()._event(b, decided_by, "made_private", "Now a private business.")


# --- the old review screens ----------------------------------------------------------------------------------------------

LEGACY = {"approve": "approve", "reject": "reject", "needs_information": "send_back"}


def decide_registration(business, account, decision, note):
    """The old review endpoint: the same decision as answering the request."""
    if pr.open_for("business", business.id, K.REGISTER) is None and \
            reviewing.may_review(account, business.family_group, REVIEW_CODES, accounts=_svc()._parties(business))[1] == reviewing.CONSOLE_ALONE:
        # Nobody but the console is left to review it, and a request is never answered by the one who asked: it answers directly.
        return apply_review(business, account, {"needs_information": "needs_information"}.get(decision, decision), note)
    req = ensure_register_request(business)
    if req.status == PlaceRequest.Status.SENT_BACK:  # waiting for the sender: the only answer left is to turn it down
        if decision != "reject":
            raise ValidationPlatformError("It was sent back for more information. You can approve it once it is sent again.")
        pr.finish(req, PlaceRequest.Status.REJECTED, "reject", note)
        return
    pr.decide(request=req, actor=account, decision=LEGACY[decision], note=note)


def resubmit_registration(business, account, note):
    req = pr.open_for("business", business.id, K.REGISTER)
    if req is not None and req.status == PlaceRequest.Status.SENT_BACK:
        pr.resubmit(request=req, actor=req.requester, note=note)
    else:
        ask_register(business, business.proposed_by or account)
    business.review_status = Business.Review.PENDING
    business.save(update_fields=["review_status", "updated_at"])


def decide_claim(interest, account, decision, basis) -> bool:
    """Answer an open claim request. False when there is none (an old claim): the caller answers it directly."""
    req = pr.open_for("business_interest", interest.id, K.CLAIM)
    if req is None:
        return False
    if decision == "disputed":
        req.details = {**(req.details or {}), "as": "disputed"}
        req.save(update_fields=["details", "updated_at"])
    pr.decide(request=req, actor=account, decision={"verified": "approve", "rejected": "reject", "disputed": "reject",
                                                    "under_review": "send_back"}[decision], note=basis)
    return True


def decide_ownership_change(change, account, approve, note) -> bool:
    req = pr.open_for("business_change", change.id, K.SHARE_CHANGE)
    if req is None:
        return False
    pr.decide(request=req, actor=account, decision="approve" if approve else "reject", note=note)
    return True


def may_answer_claim(account, interest) -> bool:
    """Is this account one of the people asked about the claim (or, with no request, may it answer directly)?"""
    req = pr.open_for("business_interest", interest.id, K.CLAIM)
    return req is not None and bool(pr.may_answer(req, account))


def refuse_private_console(account):
    if getattr(account, "is_console_holder", False):
        raise PermissionDeniedError("The console can't register a private business. A family member registers their own.")


def sync_review(business):
    """A registration reopened through the approvals engine (an older screen sent it again) is pending again here too."""
    if business.review_status == Business.Review.NEEDS_INFORMATION:
        req = pr.open_for("business", business.id, K.REGISTER)
        if req is not None and req.status == PlaceRequest.Status.WAITING:
            business.review_status = Business.Review.PENDING
            business.save(update_fields=["review_status", "updated_at"])
    return business


def waiting_registrations():
    """Registrations that were waiting before requests existed, for the daily task to open one each."""
    rows = Business.objects.filter(review_status="pending", is_archived=False).exclude(ownership="private").select_related("proposed_by")
    return [(b, b.proposed_by) for b in rows if b.proposed_by is not None]
