"""Access given to someone, who owns what, and what limits a property (a mortgage, a dispute)."""

from __future__ import annotations

from apps.departments.businesses import reviewing
from apps.platform.activity.services import publish_activity_event
from apps.platform.authz.record_visibility import can_view_record
from apps.platform.authz.services import has_active_membership
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from decimal import Decimal, InvalidOperation
from django.db.models import Sum
from django.utils import timezone

from . import part_access as pa
from . import privacy as pv
from .models import Encumbrance, Property, PropertyAccessGrant, PropertyInterest
from .access import ACTIONS, PERM_VERIFY, R, _date, _event, _hist, _money, _notify, _perm, actions_for, require
from .registration import _component, _not_frozen


# --- delegated access (§5.4) ----------------------------------------------------------------------


def grant_access(*, account, prop, grantee, actions: list, purpose: str, expires_on=None, component_ids=(), restrictions="") -> PropertyAccessGrant:
    require(account, prop, "owner")
    _not_frozen(prop, "share")
    if not isinstance(actions or [], list) or not isinstance(component_ids or [], list | tuple) or any(not isinstance(a, str) for a in actions or []):
        raise ValidationPlatformError("Choose what they may do, and where, from the lists.")
    actions = sorted(set(actions or []))
    if not actions or not set(actions) <= ACTIONS:
        raise ValidationPlatformError("Choose what they may do: " + ", ".join(sorted(ACTIONS)) + ".")
    if not (purpose or "").strip():
        raise ValidationPlatformError("Say what the access is for.")
    if not has_active_membership(person=grantee.person, family_group=prop.family_group):
        raise ValidationPlatformError("Access is for family members.")
    if getattr(grantee, "is_console_holder", False):
        raise ValidationPlatformError("The family console can't be given access to a property. Choose a family member.")
    if grantee.id == account.id:
        raise ValidationPlatformError("You already have this access.")
    comps = [str(_component(prop, c).id) for c in component_ids or [] if c]
    if comps and not set(actions) <= pa.PART_ACTIONS:
        raise ValidationPlatformError("Money and papers belong to the whole property, so they can't be given for one part.")
    expires = _date(expires_on, "expiry", required=False)
    if expires and expires < timezone.localdate():
        raise ValidationPlatformError("The expiry is in the past.")
    g = PropertyAccessGrant.objects.create(property=prop, grantee=grantee, granted_by=account, actions=actions, purpose=purpose.strip(),
                                           expires_on=expires, component_ids=comps, restrictions=restrictions or "",
                                           starts_on=timezone.localdate())
    _event(prop, account, "access_granted", f"{grantee.username}: {', '.join(actions)}, {purpose}")
    _notify([grantee], prop, f"You've been given access to {prop.name}: {', '.join(actions)}", obj=prop)
    return g


def revoke_access(*, account, prop, grant: PropertyAccessGrant, reason: str) -> PropertyAccessGrant:
    require(account, prop, "owner")
    if grant.revoked_at:
        raise ValidationPlatformError("Already revoked.")
    if not (reason or "").strip():
        raise ValidationPlatformError("Give a reason.")
    grant.revoked_at, grant.revoked_by, grant.revoke_reason = timezone.now(), account, reason.strip()
    grant.save()
    _event(prop, account, "access_revoked", f"{grant.grantee.username}: {reason}")
    return grant


# --- interests and encumbrances (§4) ----------------------------------------------------------


def record_interest(*, account, prop: Property, interest_type: str, holder_person=None, holder_name: str = "", share_percentage=None,
                    notes: str = "", component_id=None, effective_from=None, evidence_document_id=None, source="",
                    restrictions="") -> PropertyInterest:
    acts = actions_for(account, prop)
    if "basic" not in acts or (pv.is_private(prop) and "parts" in acts and "view" not in acts):  # one part only: no claims on the whole
        raise PermissionDeniedError("Property not found.")
    _not_frozen(prop, "claim")
    if interest_type not in PropertyInterest.InterestType.values:
        raise ValidationPlatformError("interest_type is required.")
    if holder_person is None and not (holder_name or "").strip():
        raise ValidationPlatformError("Say who holds the interest.")
    share = None
    if share_percentage not in (None, ""):
        try:
            share = Decimal(str(share_percentage))
        except InvalidOperation as exc:
            raise ValidationPlatformError("The share must be a number.") from exc
        if not (0 < share <= 100):
            raise ValidationPlatformError("The share must be between 0 and 100.")
    if evidence_document_id and not can_view_record(account=account, family_group=prop.family_group, object_type="Document",
                                                    object_id=evidence_document_id):
        raise ValidationPlatformError("Evidence document not found.")
    interest = PropertyInterest.objects.create(
        property=prop, component=_component(prop, component_id), interest_type=interest_type, holder_person=holder_person,
        holder_name=(holder_name or "").strip(), share_percentage=share, notes=notes or "", recorded_by=account,
        verification_status=PropertyInterest.VerificationStatus.REPORTED, effective_from=_date(effective_from, required=False),
        evidence_document_id=evidence_document_id or None, source=source or "", restrictions=restrictions or "",
    )
    _hist(interest, account, "reported")
    interest.save(update_fields=["history"])
    if evidence_document_id:
        from apps.departments.documents.links import link_if_allowed

        link_if_allowed(account=account, family_group=prop.family_group, record_type="Property", record_id=str(prop.id),
                        document_id=evidence_document_id, kind="ownership_evidence")
    _event(prop, account, "interest_reported", interest.get_interest_type_display())
    from . import places_flow

    alone = pv.is_private(prop) and places_flow.confirmers(prop, account, holder_person)[1]
    if alone:  # a private property with nobody else to confirm it: the owner's own word is enough
        places_flow.apply_verification(interest, account, "verified", "Recorded by the owner alone.")
    else:
        places_flow.ask_claim(interest, account)
    if prop.ownership == Property.Ownership.COLLECTIVE and prop.review_status == R.APPROVED:
        publish_activity_event(family_group=prop.family_group, department="D05", event_type="property.interest_reported",
                               title=f"Interest reported on {prop.name}",
                               summary="Reported interest requires verification before it is treated as established ownership.",
                               actor=account, source_object_type="PropertyInterest", source_object_id=str(interest.id))
    return interest


def total_verified_share(prop, interest_type=None, exclude=None) -> Decimal:
    qs = prop.interests.filter(verification_status="verified", is_archived=False, effective_to__isnull=True,
                               interest_type__in=["legal_ownership", "joint", "co_ownership", "beneficial", "family_collective",
                                                  "business_entity"])
    if exclude is not None:
        qs = qs.exclude(id=exclude.id)
    return qs.aggregate(t=Sum("share_percentage"))["t"] or Decimal(0)


def _may_verify(account, interest) -> bool:
    prop = interest.property
    if pv.is_private(prop):
        from . import places_flow

        return places_flow.may_answer_claim(account, interest)
    return bool(_perm(account, prop.family_group, PERM_VERIFY) and has_active_membership(person=account.person, family_group=prop.family_group))


def verify_interest(*, account, interest: PropertyInterest, decision: str, basis: str) -> PropertyInterest:
    """§4.4: independent verification. The system records the decision; it
    doesn't establish legal title."""
    prop = interest.property
    if not _may_verify(account, interest):
        raise PermissionDeniedError("Only designated verifiers verify interests." if not pv.is_private(prop)
                                    else "Only the owner and the person named confirm this, and not who recorded it.")
    if interest.verification_status in ("verified", "rejected") and decision != "disputed":
        raise ValidationPlatformError("Already decided; it can only be disputed now.")
    if reviewing.is_party(account, accounts=[interest.recorded_by]):
        raise PermissionDeniedError("You reported this claim, so someone else must verify it.")
    if not pv.is_private(prop) and reviewing.is_party(account, persons=[interest.holder_person]):
        raise PermissionDeniedError("You can't verify your own interest.")  # a private one is confirmed by the person named
    if decision not in ("verified", "disputed", "rejected", "under_review"):
        raise ValidationPlatformError("Verify, dispute, reject or mark under review.")
    if not (basis or "").strip():
        raise ValidationPlatformError("Record the evidence and basis for the decision.")
    if decision == "verified" and interest.share_percentage:
        over = total_verified_share(prop, exclude=interest) + interest.share_percentage
        if over > 100:
            # Don't pick a winner silently (§4.3): flag the conflict instead.
            raise ValidationPlatformError(f"Verified ownership shares would total {over}%. Dispute the competing claim first, or "
                                          "mark this one disputed.")
    from . import places_flow

    if not places_flow.decide_claim(interest, account, decision, basis.strip()):
        places_flow.apply_verification(interest, account, decision, basis)  # a claim from before requests: answered directly
    interest.refresh_from_db()
    return interest


def record_encumbrance(*, account, prop, kind, description, holder_name="", amount=None, currency="", component_id=None,
                       effective_from=None) -> Encumbrance:
    require(account, prop, "view")
    _not_frozen(prop, "edit")
    if kind not in Encumbrance.Kind.values:
        raise ValidationPlatformError("Choose the kind of encumbrance.")
    if not (description or "").strip():
        raise ValidationPlatformError("Describe it.")
    e = Encumbrance.objects.create(property=prop, component=_component(prop, component_id), kind=kind, description=description.strip(),
                                   holder_name=holder_name or "", amount=_money(amount) if amount not in (None, "") else None,
                                   currency=(currency or prop.currency).upper()[:3] if amount not in (None, "") else "",
                                   effective_from=_date(effective_from, required=False), recorded_by=account)
    _event(prop, account, "encumbrance_recorded", e.get_kind_display())
    return e


def review_encumbrance(*, account, encumbrance: Encumbrance, status: str, note: str) -> Encumbrance:
    prop = encumbrance.property
    if not _perm(account, prop.family_group, PERM_VERIFY):
        raise PermissionDeniedError("Only designated verifiers do this.")
    if pv.is_private(prop) and "view" not in actions_for(account, prop):
        raise PermissionDeniedError("Property not found.")
    if status in ("verified", "disputed", "discharged") and (encumbrance.status == "discharged" or encumbrance.status == status):
        raise ValidationPlatformError("Already decided.")
    if reviewing.is_party(account, accounts=[encumbrance.recorded_by]):
        raise PermissionDeniedError("Someone other than the person who recorded it must review it.")
    if status not in ("verified", "disputed", "discharged") or not (note or "").strip():
        raise ValidationPlatformError("Choose verified, disputed or discharged, and give the basis.")
    encumbrance.status, encumbrance.reviewed_by, encumbrance.review_note = status, account, note.strip()
    if status == "discharged":
        encumbrance.effective_to = timezone.localdate()
    encumbrance.save()
    _event(prop, account, f"encumbrance_{status}", note)
    return encumbrance
