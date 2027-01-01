"""D06 Business Management.

Stage 1 is the registry and the workspace. Stage 2 adds commercial parties,
contracts and projects inside that same workspace: a contract record is not
a signed instrument, and nothing here is posted to finance.

Each business is its own workspace (§2.1, §6). Its people are BusinessMember
rows with a configurable role and module scope; nobody gets in because they
are a family member or a family administrator. The family sees only the
registry basics (name, structure, sector, status) of approved businesses.

Ownership, control, management, appointments and app permissions are kept
apart (§2.4, §5.3): recording someone as a shareholder or director gives them
no workspace access, and workspace roles give no ownership or legal authority.

Registration and ownership claims are reviewed by the family's business
registry administrators (d06.business.administer) or verifiers
(d06.business.verify), never by the person who submitted them. Ownership
changes take effect only when such a verifier approves them (§4.4).
"""

from __future__ import annotations

import datetime
from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.db.models import Q, Sum
from django.utils import timezone

from apps.platform.audit.services import record_audit
from apps.platform.authz.record_visibility import can_view_record
from apps.platform.authz.services import has_active_membership, has_permission
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError

from . import reviewing
from .models import (
    Appointment,
    Business,
    BusinessEvent,
    BusinessMember,
    BusinessOwnershipInterest,
    BusinessProject,
    BusinessUnit,
    CommercialContract,
    CommercialParty,
    EntityRelationship,
    LegalEntity,
    Licence,
    OwnershipChange,
    ProjectMilestone,
    SharedService,
)

PERM_ADMIN = "d06.business.administer"
PERM_VERIFY = "d06.business.verify"
REVIEW_CODES = (PERM_ADMIN, PERM_VERIFY)
MODULES = Business.MODULES
B = Business.Status
R = Business.Review
ROLE = BusinessMember.Role
FULL = set(MODULES)
CARETAKER_EDITS = {"finance", "documents", "contracts", "compliance", "projects"}
ROLE_MODULES = {
    ROLE.OWNER: FULL, ROLE.ADMIN: FULL, ROLE.AUDITOR: FULL,
    ROLE.FINANCE: {"registry", "finance", "documents", "contracts"},
    ROLE.HR: {"registry", "people"},
    ROLE.OPERATIONS: {"registry", "documents", "compliance", "contracts", "projects"},
    ROLE.COMPLIANCE: {"registry", "compliance", "governance", "documents"},
    ROLE.REVIEWER: {"registry"}, ROLE.STAFF: {"registry"}, ROLE.PROFESSIONAL: set(),
}
# Private commercial notes: the stricter of the role matrix. Auditors and
# reviewers are read-only, and staff's own modules are registry only, so
# notes stay with the people who run the commercial work.
NOTE_ROLES = {ROLE.OWNER, ROLE.ADMIN, ROLE.FINANCE, ROLE.OPERATIONS}
READ_ONLY_ROLES = {ROLE.AUDITOR, ROLE.REVIEWER}
TERMINAL = {B.DISSOLVED, B.SOLD, B.HISTORICAL, B.ARCHIVED}
OWNERSHIP_KINDS = ("legal", "beneficial", "shareholder", "partner", "corporate", "joint_venture", "investor", "trustee", "other")


# --- access -----------------------------------------------------------------------------------------


def _perm(account, fg, code) -> bool:
    return has_permission(account=account, family_group=fg, permission_code=code)


def _who(account, fg) -> dict:
    member = has_active_membership(person=account.person, family_group=fg)
    return {"member": member, "admin": member and _perm(account, fg, PERM_ADMIN), "verify": member and _perm(account, fg, PERM_VERIFY)}


def active_members(business):
    today = timezone.localdate()
    return business.members.filter(ended_at__isnull=True).filter(Q(expires_on__isnull=True) | Q(expires_on__gte=today))


def membership(account, business):
    return active_members(business).filter(account=account).first()


def _circle(account) -> bool:
    return getattr(account, "realm", "family") == "outside"


def active_members_of(account):
    """An account's live workspace memberships (not ended, not expired)."""
    today = timezone.localdate()
    return BusinessMember.objects.filter(account=account, ended_at__isnull=True).filter(Q(expires_on__isnull=True) | Q(expires_on__gte=today))


def _circle_actions(account, business) -> set[str]:
    """Family Circle: their own membership's modules, nothing family-wide, never manage or own."""
    if not _circle(account) or business.review_status != R.APPROVED:
        return set()
    m = membership(account, business)
    if m is None:
        return set()
    mods = set(m.modules) & FULL if m.modules else set(ROLE_MODULES.get(m.role, set()))
    active = set(business.modules or MODULES)
    acts = {"basic", *{f"read:{x}" for x in mods}}
    if m.role not in READ_ONLY_ROLES and (m.role != ROLE.PROFESSIONAL or m.can_edit):
        acts |= {f"edit:{x}" for x in mods & active}
    return acts


def _member_actions(account, business, m) -> set[str]:
    acts = {"basic"}
    active = set(business.modules or MODULES)
    mods = set(m.modules) & FULL if m.modules else set(ROLE_MODULES.get(m.role, set()))
    acts |= {f"read:{x}" for x in mods}
    if m.role not in READ_ONLY_ROLES and (m.role != ROLE.PROFESSIONAL or m.can_edit):
        acts |= {f"edit:{x}" for x in mods & active}  # a disabled module stays readable (§2.3)
    if m.role in (ROLE.OWNER, ROLE.ADMIN):
        acts.add("manage")
    if m.role == ROLE.OWNER:
        acts.add("owner")
    return acts


def _service_actions(account, business) -> set[str]:
    """Shared services: the provider's owners and administrators read the agreed modules (§6.3)."""
    acts: set[str] = set()
    today = timezone.localdate()
    for s in business.services_received.filter(terminated_at__isnull=True).filter(Q(ends_on__isnull=True) | Q(ends_on__gte=today)):
        pm = membership(account, s.provider)
        if pm and pm.role in (ROLE.OWNER, ROLE.ADMIN):
            acts |= {"basic", *{f"read:{x}" for x in set(s.modules) & FULL}}
    return acts


def _private_actions(account, business, who) -> set[str]:
    """A private business is checked first and alone: its owner has everything; the people the owner added keep exactly what
    they were given; nobody else, not the console and not any role, learns it exists. No review or claim rule applies."""
    from .privacy import owner_authority

    if not who["member"]:
        return _circle_actions(account, business)
    acts: set[str] = set()
    m = membership(account, business)
    if m is not None:
        acts |= _member_actions(account, business, m)
    standing = owner_authority(account, business.owner_person, business.family_group)
    if standing in ("owner", "guardian"):
        active = set(business.modules or MODULES)
        acts |= {"basic", "manage", "owner", *{f"read:{x}" for x in FULL}, *{f"edit:{x}" for x in active}}
    elif standing == "child":
        acts |= {"basic", "read:registry"}  # the owner under 18 sees it; their guardian runs it
    from apps.departments.places import handover

    hold = handover.hold_of("business", business, account)
    if hold == "caretaker":  # day to day only: never who owns it, its shares, its people or its rules
        acts |= {"basic", *{f"read:{x}" for x in FULL}, *{f"edit:{x}" for x in CARETAKER_EDITS & set(business.modules or MODULES)}}
    acts |= _service_actions(account, business)
    return {a for a in acts if a == "basic" or a.startswith("read:")} if hold == "hold" else acts


def actions_for(account, business: Business, who: dict | None = None) -> set[str]:
    """Tokens: basic, review, verify, manage, owner, read:<module>, edit:<module>."""
    who = who or _who(account, business.family_group)
    if business.ownership == "private":
        return _private_actions(account, business, who)
    if not who["member"]:
        return _circle_actions(account, business)
    acts: set[str] = set()
    pending = business.review_status in (R.PENDING, R.NEEDS_INFORMATION)
    if business.review_status == R.APPROVED:
        acts.add("basic")  # the family registry (§3.1)
    if pending and reviewing.may_review(account, business.family_group, REVIEW_CODES, accounts=_parties(business))[0]:
        acts |= {"basic", "review"}
    if who["verify"] and business.ownership_interests.filter(verification_status__in=["reported", "under_review"]).exists():
        acts |= {"basic", "verify"}
    if who["verify"] and business.ownership_changes.filter(status="proposed").exists():
        acts |= {"basic", "verify"}
    m = membership(account, business)
    if m is not None:
        acts |= _member_actions(account, business, m)
    return acts | _service_actions(account, business)


def require(account, business, token: str) -> set[str]:
    acts = actions_for(account, business)
    if "basic" not in acts:
        raise PermissionDeniedError("Business not found.")
    if token not in acts:
        raise PermissionDeniedError({
            "manage": "Only the business's owner or administrators can do this.",
            "owner": "Only the workspace owner can do this.",
        }.get(token, f"You don't have access to {token.split(':')[-1]} in this business."))
    return acts


def _uuid(value) -> bool:
    import uuid

    try:
        uuid.UUID(str(value))
        return True
    except (ValueError, TypeError):
        return False


def get_business(*, account, family_group, business_id) -> tuple[Business, set[str]]:
    b = Business.objects.filter(id=business_id, family_group=family_group, is_archived=False).first() if _uuid(business_id) else None
    if b is None:
        raise PermissionDeniedError("Business not found.")
    acts = actions_for(account, b)
    if "basic" not in acts and not (b.proposed_by_id == account.id and b.ownership != "private"):
        raise PermissionDeniedError("Business not found.")
    return b, acts


def read_business(*, account, family_group, business_id) -> tuple[Business, set[str]]:
    """The business to look at only: also opens for the console when the owner approved its private-access request.
    Anything that changes a business uses get_business."""
    try:
        return get_business(account=account, family_group=family_group, business_id=business_id)
    except PermissionDeniedError:
        from apps.platform.authz.private_access import opened_for

        if not _uuid(business_id) or not opened_for(account=account, family_group=family_group, object_type="Business", object_id=business_id):
            raise
        return Business.objects.get(id=business_id, family_group=family_group), {"basic", "read:registry"}


def visible_businesses(*, account, family_group):
    who = _who(account, family_group)
    if not who["member"]:
        if not _circle(account):
            return []
        # Family Circle: only the workspaces they've been added to.
        ids = active_members_of(account).filter(business__family_group=family_group).values_list("business_id", flat=True)
        out = []
        for b in Business.objects.filter(id__in=list(ids), is_archived=False):
            acts = actions_for(account, b, who)
            if "basic" in acts:
                out.append((b, acts))
        return out
    out = []
    for b in Business.objects.filter(family_group=family_group, is_archived=False):
        acts = actions_for(account, b, who)
        if "basic" in acts:
            out.append((b, acts))
    return out


def _event(b, actor, action, note="", from_status="", to_status=""):
    BusinessEvent.objects.create(business=b, actor=actor, action=action, note=note[:5000], from_status=from_status, to_status=to_status)
    record_audit(department="D06", action=f"business.{action}", summary=f"{b.public_id}: {action}"[:255], actor=actor,
                 family_group=b.family_group, object_type="Business", object_id=str(b.id))


def _notify(accounts, b, title, priority="normal"):
    from apps.platform.notifications.services import create_notification

    for a in {x.id: x for x in accounts if x is not None}.values():
        create_notification(recipient=a, department="D06", family_group=b.family_group, title=title[:255], priority=priority,
                            locked_preview="Business update", source_object_type="Business", source_object_id=str(b.id))


def _managers(b) -> list:
    return [m.account for m in active_members(b).filter(role__in=[ROLE.OWNER, ROLE.ADMIN]).select_related("account")]


def _registry_reviewers(fg, *, accounts=(), persons=()) -> list:
    """Everyone who can review now (the console included, ended roles left out), but never the same human as the
    submitter or the holders; one account per person."""
    return reviewing.holders_to_tell(fg, REVIEW_CODES, accounts=accounts, persons=persons)


def _parties(business) -> list:
    """Who may not review it: whoever sent it, and whoever runs it (the console may have sent it for them)."""
    return [business.proposed_by, *[m.account for m in active_members(business).filter(role=ROLE.OWNER).select_related("account")]]


def _run_by_account(person, family_group):
    """The family member who runs a business the console registers: an active adult with an account."""
    from apps.platform.authz.authority import is_minor

    if person is None:
        raise ValidationPlatformError("Choose the family member who will run this business. The console can't run it.")
    acc = getattr(person, "account", None)
    if (acc is None or not acc.is_active or getattr(acc, "is_console_holder", False)
            or not has_active_membership(person=person, family_group=family_group) or is_minor(person)):
        raise ValidationPlatformError("The person who runs the business must be an adult member of this family with an account.")
    return acc


def _pct(value, what="share"):
    if value in (None, ""):
        return None
    try:
        d = Decimal(str(value))
    except InvalidOperation as exc:
        raise ValidationPlatformError(f"The {what} must be a number.") from exc
    if not (0 <= d <= 100):
        raise ValidationPlatformError(f"The {what} must be between 0 and 100.")
    return d


def _date(value, what="date", required=False):
    if value in (None, ""):
        if required:
            raise ValidationPlatformError(f"Give the {what}.")
        return None
    if isinstance(value, datetime.date):
        return value
    try:
        return datetime.date.fromisoformat(str(value))
    except ValueError as exc:
        raise ValidationPlatformError(f"Give the {what} as YYYY-MM-DD.") from exc


def _hist(obj, actor, action, note=""):
    obj.history = [*obj.history, {"at": timezone.now().isoformat(), "by": getattr(actor, "username", None), "action": action, "note": note}]


def _doc(account, fg, document_id):
    if document_id and not (_uuid(document_id) and can_view_record(account=account, family_group=fg, object_type="Document",
                                                                    object_id=document_id)):
        raise ValidationPlatformError("Document not found.")
    return document_id or None


# --- registry (§3) ---------------------------------------------------------------------------------

REGISTRY_FIELDS = ("description", "industry", "country", "registered_name", "sector", "registration_number", "tax_identifier",
                   "registered_address")


def _visible_duplicates(account, family_group, name, reg):
    """Businesses with this name or registration number that this person may know about: a private one they can't see is
    never counted, so a warning never says that someone else's private business exists."""
    q = Q(name__iexact=name) | (Q(registration_number__iexact=reg) if reg else Q(pk__in=[]))
    rows = Business.objects.filter(family_group=family_group, is_archived=False).exclude(status=B.REJECTED).filter(q)
    return [b for b in rows if b.ownership != "private" or "basic" in actions_for(account, b)]


def _own_or_child(account, family_group, person):
    """The person a private business belongs to: yourself, or a child you look after (a guardian registers for them)."""
    from apps.departments.finance.services import is_guardian_of
    from apps.platform.authz.authority import is_minor

    if person is None or person.id == account.person_id:
        return account.person
    if has_active_membership(person=person, family_group=family_group) and is_minor(person) and is_guardian_of(account, person, family_group):
        return person
    raise ValidationPlatformError("You can register a private business for yourself, or for a child you look after.")


def propose_business(*, account, family_group, name: str, description: str = "", industry: str = "", country: str = "",
                     confirm_duplicate=False, ownership_choice="", owner_person=None, **fields) -> Business:
    if not has_active_membership(person=account.person, family_group=family_group):
        raise PermissionDeniedError("You are not a member of this family group.")
    name = (name or "").strip()
    if not name:
        raise ValidationPlatformError("name is required.")
    choice = (ownership_choice or "").strip()
    if choice not in ("", "private", "family"):
        raise ValidationPlatformError("Say whether it is a private business or a family business.")
    structure = fields.get("structure") or Business.Structure.OTHER
    if structure not in Business.Structure.values:
        raise ValidationPlatformError("Unknown legal structure.")
    reg = (fields.get("registration_number") or "").strip()
    if choice == "private":
        if getattr(account, "is_console_holder", False):
            raise PermissionDeniedError("The console can't register a private business. A family member registers their own.")
        owner = _own_or_child(account, family_group, owner_person)
        from apps.platform.authz.authority import is_minor

        if is_minor(account.person):
            raise PermissionDeniedError("Someone under 18 can't register a business. A parent or guardian does it for them.")
    if _visible_duplicates(account, family_group, name, reg) and not confirm_duplicate:
        err = ValidationPlatformError("A business with this name or registration number is already registered. Confirm to register it anyway.")
        err.code = "possible_duplicate"
        raise err
    runner = account
    if choice != "private" and getattr(account, "is_console_holder", False):
        # the console never owns or runs a workspace; it names the family member who does
        runner = _run_by_account(fields.get("run_by_person") or owner_person, family_group)
    private = choice == "private"
    with transaction.atomic():
        b = Business.objects.create(family_group=family_group, name=name, description=description or "", industry=industry or "",
                                    country=country or "", proposed_by=account, structure=structure,
                                    status=B.ACTIVE if private else B.PROPOSED, review_status=R.APPROVED if private else R.PENDING,
                                    ownership=choice, owner_person=owner if private else (runner.person if choice == "family" else None),
                                    modules=list(MODULES), established_on=_date(fields.get("established_on")),
                                    trading_names=[t.strip() for t in (fields.get("trading_names") or []) if str(t).strip()],
                                    **{f: (fields.get(f) or "").strip() for f in REGISTRY_FIELDS[3:] if f in fields})
        # Whoever sets it up runs the workspace until they hand it over; that is
        # not ownership of the business (§2.4).
        BusinessMember.objects.create(business=b, account=runner, role=ROLE.OWNER, appointed_by=account)
        if private:
            _event(b, account, "registered_private", "Registered as private. Nobody needs to approve it.", "", B.ACTIVE)
        else:
            _event(b, account, "proposed", "Submitted for review. This does not establish ownership.", "", B.PROPOSED)
            from . import places_flow

            who, mode = reviewing.reviewers(family_group, REVIEW_CODES, accounts=[account, runner])
            if mode != reviewing.CONSOLE_ALONE:  # only the console left: it reviews directly (see places_flow.decide_registration)
                places_flow.ask_register(b, account, reviewing.one_per_person(who))
    if runner.id != account.id:
        _notify([runner], b, f"You run {b.name}. It is waiting for review.")
    return b


def review_registration(*, account, business, decision: str, note="") -> Business:
    from . import places_flow

    places_flow.sync_review(business)
    if business.review_status in (R.APPROVED, R.REJECTED):
        raise ValidationPlatformError("Already decided.")
    ok, mode = reviewing.may_review(account, business.family_group, REVIEW_CODES, accounts=_parties(business))
    if not ok or "review" not in actions_for(account, business):
        raise PermissionDeniedError("Only business registry administrators or verifiers review registrations, and not their own.")
    if decision not in ("approve", "reject", "needs_information"):
        raise ValidationPlatformError("Approve, reject, or ask for more information.")
    if business.review_status == R.NEEDS_INFORMATION and decision != "reject":
        raise ValidationPlatformError("This is waiting for the sender to add what you asked for. You can reject it, or wait until it is sent back.")
    if decision != "approve" and not (note or "").strip():
        raise ValidationPlatformError("Say why.")
    from . import places_flow

    places_flow.decide_registration(business, account, decision, (note or "").strip())
    business.refresh_from_db()
    return business


def resubmit(*, account, business, note) -> Business:
    runs_it = membership(account, business) is not None and membership(account, business).role == ROLE.OWNER
    if (business.proposed_by_id != account.id and not runs_it) or business.review_status != R.NEEDS_INFORMATION:
        raise ValidationPlatformError("Only a registration waiting for more information can be sent back, by whoever sent it or runs it.")
    if not (note or "").strip():
        raise ValidationPlatformError("Say what you added or changed.")
    from . import places_flow

    places_flow.resubmit_registration(business, account, note)
    _event(business, account, "resubmitted", note)
    business.refresh_from_db()
    return business


def _not_frozen(business, action):
    """A business on hold while its owner's affairs are settled can only be looked at; a caretaker runs it day to day."""
    from apps.departments.places import handover

    said = handover.blocks("business", business, action)
    if said:
        raise PermissionDeniedError(said)


def update_business(*, account, business, changes: dict) -> Business:
    require(account, business, "edit:registry")
    _not_frozen(business, "edit")
    before = {f: getattr(business, f) for f in (*REGISTRY_FIELDS, "name", "structure", "trading_names", "countries_of_operation")}
    for f in (*REGISTRY_FIELDS, "name"):
        if f in changes:
            setattr(business, f, str(changes[f] or "").strip())
    if "structure" in changes:
        if changes["structure"] not in Business.Structure.values:
            raise ValidationPlatformError("Unknown legal structure.")
        business.structure = changes["structure"]
    if "trading_names" in changes:
        business.trading_names = [str(t).strip() for t in changes["trading_names"] or [] if str(t).strip()]
    if "countries_of_operation" in changes:
        business.countries_of_operation = [str(t).strip() for t in changes["countries_of_operation"] or [] if str(t).strip()]
    if not business.name:
        raise ValidationPlatformError("name is required.")
    business.save()
    # What changed, with the old and the new value, so nothing is lost (the event keeps both).
    said = [f"{f}: {before[f]!r} -> {getattr(business, f)!r}" for f in before if before[f] != getattr(business, f)]
    _event(business, account, "updated", "; ".join(said) or ", ".join(sorted(changes)))
    return business


def set_status(*, account, business, status: str, note="") -> Business:
    acts = require(account, business, "manage")
    _not_frozen(business, "edit")
    if status not in B.values or status in (B.PROPOSED, B.REJECTED):
        raise ValidationPlatformError("Choose a lifecycle status.")
    if business.review_status != R.APPROVED:
        raise ValidationPlatformError("The registration must be approved first.")
    if status in TERMINAL and "owner" not in acts:
        raise PermissionDeniedError("Dissolving, selling or archiving is for the workspace owner.")
    if status in (*TERMINAL, B.SUSPENDED, B.UNDER_LIQUIDATION) and not (note or "").strip():
        raise ValidationPlatformError("Give a reason.")
    before = business.status
    business.status = status
    business.save(update_fields=["status", "updated_at"])
    _event(business, account, "status_changed", note, before, status)
    return business


def set_modules(*, account, business, modules: list) -> Business:
    require(account, business, "manage")
    mods = [m for m in MODULES if m in set(modules or [])]
    if "registry" not in mods:
        mods.insert(0, "registry")
    off = set(business.modules or MODULES) - set(mods)
    business.modules = mods
    business.save(update_fields=["modules", "updated_at"])
    _event(business, account, "modules_changed", f"on: {', '.join(mods)}" + (f"; off (records kept): {', '.join(sorted(off))}" if off else ""))
    return business


def add_unit(*, account, business, kind, name, address="", opened_on=None) -> BusinessUnit:
    require(account, business, "edit:registry")
    if kind not in BusinessUnit.Kind.values or not (name or "").strip():
        raise ValidationPlatformError("Name the branch, division or unit.")
    u = BusinessUnit.objects.create(business=business, kind=kind, name=name.strip(), address=address or "", opened_on=_date(opened_on))
    _event(business, account, "unit_added", f"{kind} {u.name}")
    return u


def register_legal_entity(*, family_group, name: str, business: Business | None = None, legal_form: str = "",
                          registration_number: str = "", jurisdiction: str = "", account=None, relationship="operates",
                          starts_on=None) -> LegalEntity:
    name = (name or "").strip()
    if not name:
        raise ValidationPlatformError("name is required.")
    if business is not None and account is not None:
        require(account, business, "edit:registry")
        if relationship not in EntityRelationship.Kind.values:
            raise ValidationPlatformError("Say how the legal entity relates to the business.")
    with transaction.atomic():
        e = LegalEntity.objects.create(family_group=family_group, business=business, name=name, legal_form=legal_form,
                                       registration_number=registration_number, jurisdiction=jurisdiction, created_by=account)
        if business is not None and account is not None:
            EntityRelationship.objects.create(business=business, legal_entity=e, kind=relationship, starts_on=_date(starts_on),
                                              recorded_by=account)
            _event(business, account, "legal_entity_added", f"{e.name} ({relationship})")
    return e


def end_relationship(*, account, relationship: EntityRelationship, ends_on=None, note="") -> EntityRelationship:
    require(account, relationship.business, "edit:registry")
    if relationship.ends_on:
        raise ValidationPlatformError("Already ended.")
    relationship.ends_on = _date(ends_on) or timezone.localdate()
    relationship.note = note or relationship.note
    relationship.save()
    _event(relationship.business, account, "relationship_ended", f"{relationship.legal_entity.name}: {note}")
    return relationship


# --- workspace people (§6) ----------------------------------------------------------------------


def add_member(*, account, business, member, role, modules=None, expires_on=None, profession="", organisation="", purpose="",
               can_edit=False) -> BusinessMember:
    acts = require(account, business, "manage")
    _not_frozen(business, "share")
    if role == ROLE.OWNER and "owner" not in acts:
        raise PermissionDeniedError("Only the workspace owner names another owner.")
    return place_member(actor=account, business=business, member=member, role=role, modules=modules, expires_on=expires_on,
                        profession=profession, organisation=organisation, purpose=purpose, can_edit=can_edit)


def place_member(*, actor, business, member, role, modules=None, expires_on=None, profession="", organisation="", purpose="",
                 can_edit=False) -> BusinessMember:
    """Add someone to a workspace once the caller's right to do so is settled: a workspace manager
    (add_member), or the console sharing a business with a Family Circle person (circle.share_business)."""
    account = actor
    if getattr(member, "is_console_holder", False):
        raise ValidationPlatformError("The family console can't work in a business. Add a family member instead.")
    if role not in ROLE.values:
        raise ValidationPlatformError("Choose a role.")
    if not has_active_membership(person=member.person, family_group=business.family_group):
        # Outside the family: external professionals, and Family Circle people as staff.
        allowed = {ROLE.PROFESSIONAL, ROLE.STAFF} if _circle(member) else {ROLE.PROFESSIONAL}
        if role not in allowed:
            raise ValidationPlatformError("People outside the family join a workspace as an external professional"
                                          + (" or staff." if _circle(member) else "."))
    if membership(member, business):
        raise ValidationPlatformError("They're already in this workspace; end their membership to change it.")
    mods = [m for m in MODULES if m in set(modules or [])]
    expires = _date(expires_on)
    if role == ROLE.PROFESSIONAL:
        # §6.4: scoped, identified, time-limited, and never approving anything.
        if not expires:
            raise ValidationPlatformError("External professional access needs an expiry date.")
        if not mods:
            raise ValidationPlatformError("Choose the modules they may see.")
        if not (profession or "").strip() or not (purpose or "").strip():
            raise ValidationPlatformError("Record their profession and the purpose of the access.")
    if expires and expires < timezone.localdate():
        raise ValidationPlatformError("The expiry is in the past.")
    m = BusinessMember.objects.create(
        business=business, account=member, role=role, modules=mods, expires_on=expires, profession=profession or "",
        organisation=organisation or "", purpose=purpose or "", can_edit=bool(can_edit) and role == ROLE.PROFESSIONAL,
        appointed_by=account, review_due=(timezone.localdate() + datetime.timedelta(days=90)) if role == ROLE.PROFESSIONAL else None,
    )
    _event(business, account, "member_added", f"{member.username}: {m.get_role_display()}" + (f" ({', '.join(mods)})" if mods else ""))
    _notify([member], business, f"You've been added to {business.name} as {m.get_role_display().lower()}")
    return m


def end_member(*, account, business, member_row: BusinessMember, reason: str) -> BusinessMember:
    acts = require(account, business, "manage")
    if member_row.role == ROLE.OWNER and not member_row.ended_at:
        if "owner" not in acts:
            raise PermissionDeniedError("Only an owner removes an owner.")
        if active_members(business).filter(role=ROLE.OWNER).count() <= 1:
            raise ValidationPlatformError("Name another workspace owner first.")
    return close_member(actor=account, business=business, member_row=member_row, reason=reason)


def close_member(*, actor, business, member_row: BusinessMember, reason: str) -> BusinessMember:
    """End a workspace membership once the caller's right to do so is settled (see place_member)."""
    account = actor
    if member_row.ended_at:
        raise ValidationPlatformError("Already ended.")
    if not (reason or "").strip():
        raise ValidationPlatformError("Give a reason.")
    member_row.ended_at, member_row.ended_by, member_row.end_reason = timezone.now(), account, reason.strip()
    member_row.save()
    _event(business, account, "member_ended", f"{member_row.account.username}: {reason}")
    if _circle(member_row.account):
        _notify([member_row.account], business, f"You no longer have access to {business.name}")
    return member_row


# --- ownership (§4) ------------------------------------------------------------------------------


def add_reported_interest(*, account, business: Business, holder_person=None, holder_name: str = "", share_percentage=None,
                          notes: str = "", kind="shareholder", voting_percentage=None, shares=None, share_class="",
                          acquired_on=None, acquisition_cost=None, currency="", evidence_document_id=None,
                          restrictions="") -> BusinessOwnershipInterest:
    """Anyone who can see the business may report a claim; it stays a claim
    until verified."""
    acts = actions_for(account, business)
    if "basic" not in acts and not (business.proposed_by_id == account.id and business.ownership != "private"):
        raise PermissionDeniedError("Business not found.")
    _not_frozen(business, "claim")
    if holder_person is None and not (holder_name or "").strip():
        raise ValidationPlatformError("holder_person or holder_name is required.")
    if kind not in BusinessOwnershipInterest.Kind.values:
        raise ValidationPlatformError("Unknown kind of interest.")
    try:
        n_shares = Decimal(str(shares)) if shares not in (None, "") else None
        cost = Decimal(str(acquisition_cost)).quantize(Decimal("0.01")) if acquisition_cost not in (None, "") else None
    except InvalidOperation as exc:
        raise ValidationPlatformError("Shares and cost must be numbers.") from exc
    share, vote = _pct(share_percentage), _pct(voting_percentage, "voting share")
    if kind in OWNERSHIP_KINDS[:6]:
        # Refuse a claim that can't fit beside what's already verified. Claims that are
        # only reported may conflict; those are settled when one is verified.
        econ, votes = _verified_totals(business)
        if econ + (share or 0) > 100 or votes + (vote or 0) > 100:
            raise ValidationPlatformError(f"With what's already verified ({econ}% owned, {votes}% of the votes), "
                                          "this would take the business past 100%. Check the figure, or dispute a verified claim.")
    i = BusinessOwnershipInterest.objects.create(
        business=business, holder_person=holder_person, holder_name=(holder_name or "").strip(), share_percentage=share,
        voting_percentage=vote, shares=n_shares, share_class=share_class or "", kind=kind,
        acquired_on=_date(acquired_on), acquisition_cost=cost, currency=(currency or "").upper()[:3], notes=notes or "",
        restrictions=restrictions or "", evidence_document_id=_doc(account, business.family_group, evidence_document_id),
        recorded_by=account, verification_status=BusinessOwnershipInterest.VerificationStatus.REPORTED,
    )
    _hist(i, account, "reported")
    i.save(update_fields=["history"])
    _event(business, account, "interest_reported", i.get_kind_display())
    from . import places_flow

    alone = business.ownership == "private" and places_flow.confirmers(business, account, holder_person)[1]
    if alone:  # a private business with nobody else to confirm it: the owner's own word is enough
        places_flow.apply_verification(i, account, "verified", "Recorded by the owner alone.")
    else:
        places_flow.ask_claim(i, account)
    return i


def _verified_totals(business, exclude=None) -> tuple[Decimal, Decimal]:
    qs = business.ownership_interests.filter(verification_status="verified", is_archived=False, ended_on__isnull=True,
                                             kind__in=OWNERSHIP_KINDS[:6])
    if exclude is not None:
        qs = qs.exclude(id=exclude.id)
    agg = qs.aggregate(e=Sum("share_percentage"), v=Sum("voting_percentage"))
    return agg["e"] or Decimal(0), agg["v"] or Decimal(0)


def _may_verify(account, interest) -> bool:
    b = interest.business
    if b.ownership == "private":
        from . import places_flow

        return places_flow.may_answer_claim(account, interest)
    return bool(_who(account, b.family_group)["verify"])


def verify_interest(*, account, interest: BusinessOwnershipInterest, decision: str, basis: str) -> BusinessOwnershipInterest:
    b = interest.business
    if not _may_verify(account, interest):
        raise PermissionDeniedError("Only designated business verifiers verify ownership." if b.ownership != "private"
                                    else "Only the owner and the person named confirm this, and not who recorded it.")
    if interest.verification_status in ("verified", "rejected") and decision != "disputed":
        raise ValidationPlatformError("Already decided; it can only be disputed now.")
    # A private business is confirmed by the owner and the person named, each the other's check; only whoever recorded it is out.
    if reviewing.is_party(account, accounts=[interest.recorded_by], persons=[] if b.ownership == "private" else [interest.holder_person]):
        raise PermissionDeniedError("Someone other than the person who reported it, or its holder, must verify it.")
    if decision not in ("verified", "disputed", "rejected", "under_review"):
        raise ValidationPlatformError("Verify, dispute, reject, or mark under review.")
    if not (basis or "").strip():
        raise ValidationPlatformError("Record the evidence and basis.")
    if decision == "verified" and interest.kind in OWNERSHIP_KINDS[:6]:
        econ, vote = _verified_totals(b, exclude=interest)
        if econ + (interest.share_percentage or 0) > 100 or vote + (interest.voting_percentage or 0) > 100:
            raise ValidationPlatformError("Verified ownership would exceed 100%. Dispute the competing claim first, or record a change.")
    from . import places_flow

    if not places_flow.decide_claim(interest, account, decision, basis.strip()):
        places_flow.apply_verification(interest, account, decision, basis)  # a claim from before requests: answered directly
    interest.refresh_from_db()
    return interest


def propose_change(*, account, business, from_interest, percentage, effective_on, reason, to_holder_person=None, to_holder_name="",
                   voting_percentage=None, value=None, currency="", evidence_document_id=None) -> OwnershipChange:
    require(account, business, "edit:ownership")
    _not_frozen(business, "share_change")
    if from_interest.business_id != business.id or from_interest.verification_status != "verified" or from_interest.ended_on:
        raise ValidationPlatformError("Changes start from a current, verified interest.")
    pct = _pct(percentage)
    if not pct or pct > (from_interest.share_percentage or 0):
        raise ValidationPlatformError("The share moved must be more than 0 and no more than the holder has.")
    vpct = _pct(voting_percentage, "voting share")
    if vpct and vpct > (from_interest.voting_percentage or 0):
        raise ValidationPlatformError("More voting rights than the holder has can't move.")
    if to_holder_person is None and not (to_holder_name or "").strip():
        raise ValidationPlatformError("Who receives it?")
    if not (reason or "").strip():
        raise ValidationPlatformError("Record the transaction (sale, gift, inheritance…).")
    c = OwnershipChange.objects.create(
        business=business, from_interest=from_interest, to_holder_person=to_holder_person, to_holder_name=(to_holder_name or "").strip(),
        percentage=pct, voting_percentage=vpct, value=Decimal(str(value)) if value not in (None, "") else None,
        currency=(currency or "").upper()[:3], effective_on=_date(effective_on, "effective date", required=True), reason=reason.strip(),
        evidence_document_id=_doc(account, business.family_group, evidence_document_id), proposed_by=account,
    )
    _event(business, account, "ownership_change_proposed", f"{pct}% from {from_interest.holder_name or from_interest.holder_person}")
    from . import places_flow

    if business.ownership == "private" and places_flow.confirmers(business, account, to_holder_person)[1]:
        places_flow.apply_change(c, account, True, "Recorded by the owner alone.")  # nobody else is there to confirm it
    else:
        places_flow.ask_change(c, account)
    return c


def decide_change(*, account, change: OwnershipChange, approve: bool, note: str) -> OwnershipChange:
    from . import places_flow

    b = change.business
    if b.ownership == "private":
        req = places_flow.pr.open_for("business_change", change.id, "share_change")
        allowed = places_flow.pr.may_answer(req, account) if req else []
        if not allowed:
            raise PermissionDeniedError("Only the owner and the person named confirm this, and not who proposed it.")
    elif not _who(account, b.family_group)["verify"]:
        raise PermissionDeniedError("Only designated business verifiers approve ownership changes.")
    if change.status != OwnershipChange.Status.PROPOSED:
        raise ValidationPlatformError("Already decided.")
    if reviewing.is_party(account, accounts=[change.proposed_by], persons=[] if b.ownership == "private" else [
            change.to_holder_person, getattr(change.from_interest, "holder_person", None)]):
        raise PermissionDeniedError("Someone other than the proposer or the parties must decide it.")
    if not (note or "").strip():
        raise ValidationPlatformError("Record the basis for the decision.")
    if approve:
        src = change.from_interest
        if src is None or src.ended_on or (src.share_percentage or 0) < change.percentage:
            raise ValidationPlatformError("The holder no longer has that share.")
    if not places_flow.decide_ownership_change(change, account, approve, note.strip()):
        places_flow.apply_change(change, account, approve, note)  # a change from before requests: answered directly
    change.refresh_from_db()
    return change


# --- governance (§5) -------------------------------------------------------------------------------


def appoint(*, account, business, role, starts_on, basis, person=None, name="", authority="", evidence_document_id=None,
            legal_entity_id=None) -> Appointment:
    """A legal appointment. It gives no workspace permissions (§5.3)."""
    require(account, business, "edit:governance")
    if role not in Appointment.Role.values:
        raise ValidationPlatformError("Choose the appointment.")
    if person is None and not (name or "").strip():
        raise ValidationPlatformError("Who is appointed?")
    if not (basis or "").strip():
        raise ValidationPlatformError("Record the basis (resolution, filing, deed).")
    entity = None
    if legal_entity_id:
        entity = LegalEntity.objects.filter(id=legal_entity_id, business=business).first() if _uuid(legal_entity_id) else None
        if entity is None:
            raise ValidationPlatformError("Legal entity not found for this business.")
    a = Appointment.objects.create(business=business, legal_entity=entity, role=role, person=person, name=(name or "").strip(),
                                   starts_on=_date(starts_on, "start date", required=True), basis=basis.strip(), authority=authority or "",
                                   evidence_document_id=_doc(account, business.family_group, evidence_document_id), recorded_by=account)
    _event(business, account, "appointed", f"{a.get_role_display()}: {person or a.name}")
    return a


def end_appointment(*, account, appointment: Appointment, reason: str, ends_on=None) -> Appointment:
    require(account, appointment.business, "edit:governance")
    if appointment.ends_on:
        raise ValidationPlatformError("Already ended.")
    if not (reason or "").strip():
        raise ValidationPlatformError("Record why it ended.")
    appointment.ends_on, appointment.removal_reason = _date(ends_on) or timezone.localdate(), reason.strip()
    appointment.save()
    _event(appointment.business, account, "appointment_ended", reason)
    return appointment


# --- compliance (§5.4) ---------------------------------------------------------------------------


def _link_document(account, business, document_id, kind):
    """Show it in the business's Documents too (Part B), only if this person uploaded the document or
    may change it, and never a personal document (a link would open it to the business's readers)."""
    if not document_id:
        return
    from apps.departments.documents.links import link_if_allowed
    from apps.departments.documents.models import Document

    if Document.objects.filter(id=document_id, owner_type=Document.OwnerType.PERSONAL).exists():
        return
    link_if_allowed(account=account, family_group=business.family_group, record_type="Business", record_id=str(business.id),
                    document_id=document_id, kind=kind)


def add_licence(*, account, business, kind, name, authority="", reference="", issued_on=None, expires_on=None, responsible=None,
                document_id=None, renews=None) -> Licence:
    require(account, business, "edit:compliance")
    if kind not in Licence.Kind.values or not (name or "").strip():
        raise ValidationPlatformError("Name it and choose the kind.")
    if responsible is not None and not membership(responsible, business):
        raise ValidationPlatformError("The responsible person must be in the workspace.")
    lic = Licence.objects.create(business=business, kind=kind, name=name.strip(), authority=authority or "", reference=reference or "",
                                 issued_on=_date(issued_on), expires_on=_date(expires_on), responsible=responsible or account,
                                 document_id=_doc(account, business.family_group, document_id))
    if renews is not None:
        renews.renewed_by = lic
        renews.save(update_fields=["renewed_by", "updated_at"])
    _link_document(account, business, lic.document_id, "licence")
    _event(business, account, "licence_added", lic.name)
    return lic


def sees_commercial_notes(account, business) -> bool:
    """Owner, administrator, finance and operations. Not auditors, reviewers
    or staff, even when staff has been given the contracts module."""
    m = membership(account, business)
    if m is None or m.role not in NOTE_ROLES or m.role in READ_ONLY_ROLES:
        return False
    return "read:contracts" in actions_for(account, business)


def _workspace_user(business, account, what="person"):
    if account is None or not membership(account, business):
        raise ValidationPlatformError(f"The {what} must already be in this workspace.")
    return account


def _unique_members(business, members):
    out, seen = [], set()
    for member in members or []:
        user = _workspace_user(business, member, "project member")
        if user.id not in seen:
            seen.add(user.id)
            out.append(user)
    return out


def _contact_ref(account, family_group, contact_id) -> str:
    if contact_id in (None, ""):
        return ""
    if not (_uuid(contact_id) and can_view_record(account=account, family_group=family_group, object_type="ContactRecord",
                                                   object_id=contact_id)):
        raise ValidationPlatformError("Contact not found.")
    return str(contact_id)


def _task_ref(account, family_group, task_id) -> str:
    """Store a task id only when this person can already see that task.
    Never creates a task."""
    if task_id in (None, ""):
        return ""
    if not _uuid(task_id):
        raise ValidationPlatformError("Task not found.")
    from apps.departments.tasks.services import get_task

    try:
        task = get_task(account=account, task_id=task_id, family_group=family_group)
    except PermissionDeniedError as exc:
        raise ValidationPlatformError("Task not found.") from exc
    return str(task.id)


def _append(obj, actor, action, note=""):
    obj.history = [*list(obj.history or []), {
        "at": timezone.now().isoformat(), "by": getattr(actor, "username", None), "action": action, "note": (note or "")[:2000],
    }]


# --- commercial parties, contracts, projects (stage 2) -------------------------------------------


def add_party(*, account, business, name, kind, contact_id="", status="active", private_notes="") -> CommercialParty:
    require(account, business, "edit:contracts")
    name = (name or "").strip()
    if not name:
        raise ValidationPlatformError("Name the customer or supplier.")
    if kind not in CommercialParty.Kind.values:
        raise ValidationPlatformError("Choose customer, supplier or both.")
    if status not in CommercialParty.Status.values:
        raise ValidationPlatformError("A party is active or inactive.")
    notes = (private_notes or "").strip() if sees_commercial_notes(account, business) else ""
    party = CommercialParty.objects.create(
        business=business, name=name, kind=kind, status=status, private_notes=notes, recorded_by=account,
        contact_id=_contact_ref(account, business.family_group, contact_id),
    )
    _event(business, account, "party_recorded", f"{party.get_kind_display()}: {party.name}")
    return party


def update_party(*, account, party: CommercialParty, changes: dict) -> CommercialParty:
    require(account, party.business, "edit:contracts")
    if "name" in changes:
        party.name = (changes.get("name") or "").strip()
        if not party.name:
            raise ValidationPlatformError("Name the customer or supplier.")
    if "kind" in changes:
        if changes["kind"] not in CommercialParty.Kind.values:
            raise ValidationPlatformError("Choose customer, supplier or both.")
        party.kind = changes["kind"]
    if "status" in changes:
        if changes["status"] not in CommercialParty.Status.values:
            raise ValidationPlatformError("A party is active or inactive.")
        party.status = changes["status"]
    if "contact_id" in changes:
        party.contact_id = _contact_ref(account, party.business.family_group, changes.get("contact_id"))
    if "private_notes" in changes and sees_commercial_notes(account, party.business):
        party.private_notes = (changes.get("private_notes") or "").strip()
    party.save()
    _event(party.business, account, "party_updated", party.name)
    return party


def add_contract(*, account, business, title, kind="customer", party=None, status="draft", starts_on=None, ends_on=None,
                 value_reference="", document_id=None, owner=None) -> CommercialContract:
    """A record only. Does not post a value, create an invoice, or sign anything."""
    require(account, business, "edit:contracts")
    title = (title or "").strip()
    if not title:
        raise ValidationPlatformError("A contract needs a title.")
    if kind not in CommercialContract.Kind.values:
        raise ValidationPlatformError("Choose customer, supplier or other.")
    if status not in CommercialContract.Status.values:
        raise ValidationPlatformError("Unknown contract status.")
    if party is not None and party.business_id != business.id:
        raise ValidationPlatformError("That party is not in this business.")
    owner = _workspace_user(business, owner or account, "contract owner")
    start, end = _date(starts_on), _date(ends_on)
    if start and end and end < start:
        raise ValidationPlatformError("The end date is before the start date.")
    doc = _doc(account, business.family_group, document_id)
    contract = CommercialContract(
        business=business, title=title, party=party, kind=kind, status=status, starts_on=start, ends_on=end,
        value_reference=str(value_reference or "").strip()[:128], document_id=str(doc) if doc else "",
        owner=owner, recorded_by=account, posted_to_finance=False,
    )
    _append(contract, account, "recorded", "Record only. Not a signed instrument and not posted to finance.")
    contract.save()
    _link_document(account, business, doc, "contract")
    _event(business, account, "contract_recorded", contract.title)
    return contract


def update_contract(*, account, contract: CommercialContract, changes: dict) -> CommercialContract:
    """Ending or disputing keeps the record. Disputing does not open a governance case."""
    business = contract.business
    require(account, business, "edit:contracts")
    if "title" in changes:
        contract.title = (changes.get("title") or "").strip()
        if not contract.title:
            raise ValidationPlatformError("A contract needs a title.")
    if "kind" in changes:
        if changes["kind"] not in CommercialContract.Kind.values:
            raise ValidationPlatformError("Choose customer, supplier or other.")
        contract.kind = changes["kind"]
    if "party" in changes:
        party = changes["party"]
        if party is not None and party.business_id != business.id:
            raise ValidationPlatformError("That party is not in this business.")
        contract.party = party
    if "starts_on" in changes:
        contract.starts_on = _date(changes.get("starts_on"))
    if "ends_on" in changes:
        contract.ends_on = _date(changes.get("ends_on"))
        contract.reminded_on = None  # the new end date can be reminded once
    if contract.starts_on and contract.ends_on and contract.ends_on < contract.starts_on:
        raise ValidationPlatformError("The end date is before the start date.")
    if "value_reference" in changes:
        contract.value_reference = str(changes.get("value_reference") or "").strip()[:128]
    if "document_id" in changes:
        doc = _doc(account, business.family_group, changes.get("document_id"))
        contract.document_id = str(doc) if doc else ""
    if "owner" in changes and changes["owner"] is not None:
        contract.owner = _workspace_user(business, changes["owner"], "contract owner")
    note = (changes.get("note") or "").strip()
    if "status" in changes:
        status = changes["status"]
        if status not in CommercialContract.Status.values:
            raise ValidationPlatformError("Unknown contract status.")
        before = contract.status
        contract.status = status
        _append(contract, account, f"status_{status}", note or before)
        _event(business, account, f"contract_{status}", contract.title)
    else:
        _append(contract, account, "updated", note)
    contract.posted_to_finance = False
    contract.save()
    return contract


def add_project(*, account, business, name, lead=None, status="planned", starts_on=None, ends_on=None, members=None,
                task_id="") -> BusinessProject:
    require(account, business, "edit:projects")
    name = (name or "").strip()
    if not name:
        raise ValidationPlatformError("A project needs a name.")
    if status not in (BusinessProject.Status.PLANNED, BusinessProject.Status.ACTIVE, BusinessProject.Status.PAUSED):
        raise ValidationPlatformError("Open the project as planned, active or paused. Completing needs a note; cancelling needs a reason.")
    lead = _workspace_user(business, lead or account, "project lead")
    people = _unique_members(business, members)
    start, end = _date(starts_on), _date(ends_on)
    if start and end and end < start:
        raise ValidationPlatformError("The end date is before the start date.")
    project = BusinessProject(
        business=business, name=name, status=status, lead=lead, starts_on=start, ends_on=end, recorded_by=account,
        task_id=_task_ref(account, business.family_group, task_id),
    )
    _append(project, account, "opened", name)
    project.save()
    if people:
        project.members.set(people)
    _event(business, account, "project_opened", project.name)
    return project


def update_project(*, account, project: BusinessProject, changes: dict) -> BusinessProject:
    """Completing does not complete milestones. Cancelling keeps the record."""
    business = project.business
    require(account, business, "edit:projects")
    if "name" in changes:
        project.name = (changes.get("name") or "").strip()
        if not project.name:
            raise ValidationPlatformError("A project needs a name.")
    if "lead" in changes and changes["lead"] is not None:
        project.lead = _workspace_user(business, changes["lead"], "project lead")
    if "starts_on" in changes:
        project.starts_on = _date(changes.get("starts_on"))
    if "ends_on" in changes:
        project.ends_on = _date(changes.get("ends_on"))
    if project.starts_on and project.ends_on and project.ends_on < project.starts_on:
        raise ValidationPlatformError("The end date is before the start date.")
    if "task_id" in changes:
        project.task_id = _task_ref(account, business.family_group, changes.get("task_id"))
    people = _unique_members(business, changes["members"]) if "members" in changes else None
    note = (changes.get("note") or "").strip()
    reason = (changes.get("reason") or "").strip()
    if "status" in changes:
        status = changes["status"]
        if status not in BusinessProject.Status.values:
            raise ValidationPlatformError("Unknown project status.")
        if status == BusinessProject.Status.COMPLETED and not note:
            raise ValidationPlatformError("Completing a project needs a note.")
        if status == BusinessProject.Status.CANCELLED and not reason:
            raise ValidationPlatformError("Cancelling a project needs a reason.")
        project.status = status
        if status == BusinessProject.Status.COMPLETED:
            project.completion_note = note
            _append(project, account, "completed", note)
        elif status == BusinessProject.Status.CANCELLED:
            project.cancel_reason = reason
            _append(project, account, "cancelled", reason)
        else:
            _append(project, account, f"status_{status}", note)
        # Milestones stay as they are.
    if people is not None:
        _append(project, account, "members_updated", ", ".join(m.username for m in people))
    project.save()
    if people is not None:
        project.members.set(people)
    return project


def add_milestone(*, account, project: BusinessProject, name, due_on=None) -> ProjectMilestone:
    require(account, project.business, "edit:projects")
    name = (name or "").strip()
    if not name:
        raise ValidationPlatformError("Name the milestone.")
    milestone = ProjectMilestone.objects.create(project=project, name=name, due_on=_date(due_on))
    _append(project, account, "milestone_added", milestone.name)
    project.save(update_fields=["history", "updated_at"])
    return milestone


def update_milestone(*, account, milestone: ProjectMilestone, status: str) -> ProjectMilestone:
    require(account, milestone.project.business, "edit:projects")
    if status not in ProjectMilestone.Status.values:
        raise ValidationPlatformError("A milestone is open or done.")
    milestone.status = status
    milestone.save(update_fields=["status", "updated_at"])
    _append(milestone.project, account, f"milestone_{status}", milestone.name)
    milestone.project.save(update_fields=["history", "updated_at"])
    return milestone


def business_daily(today=None) -> dict:
    """Licences expiring within 30 days (and not renewed) are flagged once;
    contract end dates are reminded once to operations, which does not renew
    them; external professionals' access reviews fall due."""
    today = today or timezone.localdate()
    n = 0
    for lic in Licence.objects.filter(expires_on__lte=today + datetime.timedelta(days=30), renewed_by__isnull=True,
                                      reminded_on__isnull=True).select_related("business"):
        b = lic.business
        when = "expired" if lic.expires_on < today else f"expires {lic.expires_on:%d %b %Y}"
        compliance = [m.account for m in active_members(b).filter(role=ROLE.COMPLIANCE)]
        _notify([lic.responsible, *_managers(b), *compliance], b, f"{b.name}: {lic.name} {when}", priority="high")
        lic.reminded_on = today
        lic.save(update_fields=["reminded_on", "updated_at"])
        n += 1
    reviews = 0
    for m in BusinessMember.objects.filter(role=ROLE.PROFESSIONAL, ended_at__isnull=True, review_due__lte=today).select_related("business", "account"):
        _notify(_managers(m.business), m.business, f"Review {m.account.username}'s professional access to {m.business.name}")
        m.review_due = today + datetime.timedelta(days=90)
        m.save(update_fields=["review_due", "updated_at"])
        reviews += 1
    contracts = 0
    horizon = today + datetime.timedelta(days=30)
    for c in CommercialContract.objects.filter(
        ends_on__isnull=False, ends_on__lte=horizon, reminded_on__isnull=True,
        status__in=[CommercialContract.Status.DRAFT, CommercialContract.Status.ACTIVE],
    ).select_related("business"):
        ops = [m.account for m in active_members(c.business).filter(role=ROLE.OPERATIONS).select_related("account")]
        if not ops:
            continue  # remind operations once; wait until someone holds that role
        when = "has ended" if c.ends_on < today else f"ends {c.ends_on:%d %b %Y}"
        _notify(ops, c.business, f"{c.business.name}: contract {c.title} {when}. This reminder does not renew it.", priority="high")
        c.reminded_on = today
        c.save(update_fields=["reminded_on", "updated_at"])
        contracts += 1
    return {"licence_reminders": n, "access_reviews": reviews, "contract_reminders": contracts}


# --- shared services and finance link -------------------------------------------------------------


def arrange_service(*, account, client, provider, service, modules, review_on, responsibilities="", ends_on=None) -> SharedService:
    require(account, client, "manage")
    # A provider the arranger can't see is never named, so the answer can't reveal a private business.
    if provider.family_group_id != client.family_group_id or provider.id == client.id or (provider.ownership == "private" and "basic" not in actions_for(account, provider)):
        raise ValidationPlatformError("Choose another business of this family as the provider.")
    if provider.review_status != R.APPROVED:
        raise ValidationPlatformError("The provider's registration must be approved first.")
    mods = [m for m in MODULES if m in set(modules or [])]
    if not mods or not (service or "").strip():
        raise ValidationPlatformError("Name the service and the modules the provider may see.")
    review = _date(review_on, "review date", required=True)
    s = SharedService.objects.create(client=client, provider=provider, service=service.strip(), modules=mods, review_on=review,
                                     ends_on=_date(ends_on), responsibilities=responsibilities or "", authorised_by=account)
    _event(client, account, "shared_service_arranged", f"{provider.name}: {service} ({', '.join(mods)})")
    who = "A private business" if client.ownership == "private" else client.name
    _notify(_managers(provider), provider, f"{who} has arranged {service} from {provider.name}")
    return s


def end_service(*, account, service: SharedService, reason: str) -> SharedService:
    require(account, service.client, "manage")
    if service.terminated_at or not (reason or "").strip():
        raise ValidationPlatformError("Give a reason (and it must still be running).")
    service.terminated_at, service.termination_reason = timezone.now(), reason.strip()
    service.save()
    _event(service.client, account, "shared_service_ended", reason)
    return service


def link_finance(*, account, business, entity_id, reason="") -> Business:
    """Point the business at its one Finance book. The rules (manage on both sides, same family, not personal, not used by
    another business or property) are Finance's, in finance/area_money.py; Finance's own access rules still decide who
    sees the money."""
    from apps.departments.finance import area_money

    area_money.set_book(actor=account, family=business.family_group, kind="business", area_id=business.id, entity_id=entity_id, reason=reason)
    business.refresh_from_db()
    return business
