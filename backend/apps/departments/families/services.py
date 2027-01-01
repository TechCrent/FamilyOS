"""D02 Family and Members, Stage 2 rules.

Who may do what (§6 operational rules):
  - any active member may submit a new person, a relationship, a life event,
    an archive item or a correction; submissions about people wait for a
    member manager (d02.members.manage) unless the family's submission policy
    is "open" (family settings ``submission_policy``);
  - membership decisions, branches and the family profile need
    d02.members.manage, and nobody decides their own membership;
  - verifying relationships, life events and sensitive identity corrections
    needs d02.genealogy.verify, and never by whoever recorded the claim or a
    person it is about; sensitive claims need a document as evidence (§3.11);
  - restricted archive material and restriction requests need
    d02.archive.manage;
  - identity merges are proposed and approved by two different people with
    d02.members.manage, and never happen automatically (§3.1).

Privacy (§5): global identity never implies global visibility. A person is
visible only to active members of a family they belong to; profile fields
follow the person's own choice where they hold an account.
"""

from __future__ import annotations

import datetime
import re
from collections import deque

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.platform.audit.services import record_audit
from apps.platform.authz.record_visibility import can_view_record
from apps.platform.authz.services import has_active_membership, has_permission
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.platform.identity.models import Person, PersonNameVariation

from . import kinship
from .models import (
    ArchiveCollection,
    ArchiveItem,
    ArchiveRevision,
    Evidence,
    FamilyBranch,
    FamilyGroup,
    FamilyLifeEvent,
    FamilyMembership,
    FamilyMembershipEvent,
    FamilyRelationship,
    HistoricalAccount,
    HistoricalAccountNote,
    IdentityCorrection,
    IdentityMerge,
    RestrictionRequest,
    VerificationEvent,
)
from .models_stage2 import ARCHIVE_CATEGORIES, DIGITISATION

PERM_MANAGE = "d02.members.manage"
PERM_VERIFY = "d02.genealogy.verify"
PERM_ARCHIVE = "d02.archive.manage"
MS = FamilyMembership.MembershipStatus
RT = FamilyRelationship.RelationshipType
VS = FamilyRelationship.VerificationStatus
PRECISIONS = {"exact", "month", "year", "estimated", "range", "unknown"}

# Who may move a membership from one status to another (§3.3).
TRANSITIONS = {
    MS.PENDING: {MS.ACTIVE, MS.ARCHIVED, MS.DECEASED},
    MS.ACTIVE: {MS.INACTIVE, MS.SUSPENDED, MS.DECEASED, MS.ARCHIVED},
    MS.INACTIVE: {MS.ACTIVE, MS.DECEASED, MS.ARCHIVED},
    MS.SUSPENDED: {MS.ACTIVE, MS.INACTIVE, MS.DECEASED, MS.ARCHIVED},
    MS.DECEASED: {MS.ARCHIVED},
    MS.ARCHIVED: {MS.PENDING},
}
REASON_NEEDED = {MS.SUSPENDED, MS.INACTIVE, MS.ARCHIVED, MS.DECEASED}

# Relationship types whose verification needs a document, and whose changes
# need a verifier (§3.11, §6 "sensitive relationship changes").
SENSITIVE_RELATIONSHIPS = {RT.ADOPTIVE_PARENT, RT.ADOPTIVE_SIBLING, RT.GUARDIAN, RT.LEGAL_DEPENDANT, *kinship.COUPLES}
PARENT_TYPES = {RT.BIOLOGICAL_PARENT, RT.ADOPTIVE_PARENT, RT.STEP_PARENT}
# Recorded without telling everyone: people hear these from someone, not from a phone notice. A death also has its own
# confirmation, which children are kept out of.
QUIET_EVENTS = {"death", "divorce", "adoption"}
SYMMETRIC = {RT.EXTENDED, RT.CUSTOM, *kinship.COUPLES, *kinship.SIBLINGS}
LIFE_EVENT_TYPES = [
    "birth", "naming_ceremony", "education_milestone", "graduation", "employment", "marriage", "divorce",
    "birth_of_child", "relocation", "achievement", "retirement", "contribution", "death", "custom",
]
SENSITIVE_EVENTS = {"birth", "marriage", "divorce", "death", "adoption"}

# Profile fields and who sees them by default. "family": active members of a
# shared family; "private": the person themselves only. People without an
# account (ancestors, children) cannot choose, so their details follow the
# family default.
GENDERS = ("male", "female")
PROFILE_FIELDS = ["date_of_birth", "gender", "place_of_birth", "nationality", "occupation", "residence_town", "biography"]
PROFILE_DEFAULTS = {"date_of_birth": "private", "gender": "family", "place_of_birth": "family", "nationality": "family",
                    "occupation": "family", "residence_town": "private", "biography": "family"}
# Identity fields that always go through review when someone else's (or a
# legal detail of one's own) record is corrected.
CORRECTABLE = {"legal_name", "preferred_name", "date_of_birth", "birth_date_precision", "date_of_death",
               "gender", "place_of_birth", "place_of_death", "nationality", "occupation", "biography"}
SENSITIVE_IDENTITY = {"legal_name", "date_of_birth", "date_of_death"}


# --- helpers --------------------------------------------------------------------------------------


def _perm(account, fg, code) -> bool:
    return has_permission(account=account, family_group=fg, permission_code=code)


def can_manage(account, fg) -> bool:
    return _perm(account, fg, PERM_MANAGE)


def can_verify(account, fg) -> bool:
    return _perm(account, fg, PERM_VERIFY)


def can_curate(account, fg) -> bool:
    return _perm(account, fg, PERM_ARCHIVE)


def require_member(account, fg):
    if not has_active_membership(person=account.person, family_group=fg):
        raise PermissionDeniedError("No active membership in this family group.")


def _require(ok: bool, message: str = "You are not authorised to perform this operation."):
    if not ok:
        raise PermissionDeniedError(message)


def _text(value, name, *, required=True, minimum=0, maximum=10000) -> str:
    s = (value or "").strip() if isinstance(value, str) or value is None else str(value).strip()
    if required and not s:
        raise ValidationPlatformError(f"{name} is required.")
    if minimum and len(s) < minimum:
        raise ValidationPlatformError(f"{name} needs at least {minimum} characters.")
    if len(s) > maximum:
        raise ValidationPlatformError(f"{name} is too long.")
    return s


def _date(value, name):
    if value in (None, ""):
        return None
    if isinstance(value, datetime.date):
        return value
    try:
        return datetime.date.fromisoformat(str(value))
    except ValueError as exc:
        raise ValidationPlatformError(f"{name} must be a date (YYYY-MM-DD).") from exc


def _gender(value) -> str:
    g = _text(value, "Gender", required=False, maximum=32).lower()
    if g and g not in GENDERS:
        raise ValidationPlatformError("Gender must be male or female.")
    return g


def _precision(value) -> str:
    p = (value or "exact").strip()
    if p not in PRECISIONS:
        raise ValidationPlatformError("Date precision must be exact, month, year, estimated, range or unknown.")
    return p


def _audit(account, fg, action, summary, obj_type="", obj_id="", **meta):
    record_audit(department="D02", action=action, summary=summary, actor=account, family_group=fg,
                 object_type=obj_type, object_id=str(obj_id), metadata=meta or None)


def family_person_ids(fg, *, include_pending=False) -> set:
    qs = FamilyMembership.objects.filter(family_group=fg, is_archived=False).exclude(status=MS.ARCHIVED)
    if not include_pending:
        qs = qs.exclude(status=MS.PENDING)
    return set(qs.values_list("person_id", flat=True))


def membership_of(fg, person):
    return FamilyMembership.objects.filter(family_group=fg, person=person, is_archived=False).first()


def visible_person(account, fg, person_id) -> Person:
    """A person in this family the viewer may see. Someone still waiting to be confirmed is seen by the whole
    family (confirmations.py), and by nobody outside it."""
    try:
        person = Person.objects.get(id=person_id, is_archived=False)
    except (Person.DoesNotExist, ValueError, TypeError) as exc:
        raise PermissionDeniedError("Person not found.") from exc
    m = membership_of(fg, person)
    if m is None or m.status == MS.ARCHIVED:
        raise PermissionDeniedError("Person not found.")
    if m.status == MS.PENDING and not (can_manage(account, fg) or has_active_membership(person=account.person, family_group=fg)):
        raise PermissionDeniedError("Person not found.")
    return person


def shares_family(account, person) -> bool:
    """True if the viewer is an active member of any family the person belongs to."""
    if person.id == account.person_id:
        return True
    from apps.surfaces.console import is_console_office

    if is_console_office(account):
        mine = FamilyGroup.objects.filter(is_archived=False).values("id")
    else:
        mine = FamilyMembership.objects.filter(person=account.person, status=MS.ACTIVE, is_archived=False).values("family_group_id")
    return FamilyMembership.objects.filter(person=person, family_group_id__in=mine, is_archived=False).exclude(
        status__in=[MS.ARCHIVED, MS.PENDING]).exists()


def _history(subject_type, obj, account, from_status, to_status, note=""):
    VerificationEvent.objects.create(family_group=obj.family_group, subject_type=subject_type, subject_id=obj.id,
                                     from_status=from_status or "", to_status=to_status, actor=account, note=note or "")


# --- family profile and branches ------------------------------------------------------------------


def update_family(*, account, fg: FamilyGroup, data: dict) -> FamilyGroup:
    _require(can_manage(account, fg))
    before = {"name": fg.name, "description": fg.description, "history": fg.history, "settings": dict(fg.settings)}
    if "name" in data:
        fg.name = _text(data.get("name"), "Family name", maximum=255)
    if "description" in data:
        fg.description = _text(data.get("description"), "Description", required=False)
    if "history" in data:
        fg.history = _text(data.get("history"), "History", required=False, maximum=50000)
    if "submission_policy" in data:
        policy = data.get("submission_policy")
        if policy not in ("approval", "open"):
            raise ValidationPlatformError("Submission policy must be approval or open.")
        fg.settings = {**fg.settings, "submission_policy": policy}
    fg.save()
    if fg.name != before["name"]:
        from .news import by, tell_family

        tell_family(fg, account, f"The family is now called {fg.name}", f"Changed by {by(account)}.", source_type="FamilyNews",
                    source_id=fg.id)
    _audit(account, fg, "family.updated", "Family profile updated", "FamilyGroup", fg.id, before=before)
    return fg


def submission_policy(fg) -> str:
    return (fg.settings or {}).get("submission_policy", "approval")


def create_branch(*, account, fg, name, description="", parent_id=None) -> FamilyBranch:
    _require(can_manage(account, fg))
    name = _text(name, "Branch name", maximum=255)
    if FamilyBranch.objects.filter(family_group=fg, name__iexact=name, is_archived=False).exists():
        raise ValidationPlatformError("A branch with this name already exists.")
    parent = None
    if parent_id:
        parent = FamilyBranch.objects.filter(id=parent_id, family_group=fg, is_archived=False).first()
        if parent is None:
            raise ValidationPlatformError("Parent branch not found.")
    branch = FamilyBranch.objects.create(family_group=fg, name=name, description=description or "", parent_branch=parent)
    _audit(account, fg, "branch.created", f"Branch {name} created", "FamilyBranch", branch.id)
    from .news import by, tell_family

    tell_family(fg, account, f"New family branch: {name}", f"Added by {by(account)}.", source_type="FamilyNews", source_id=fg.id)
    return branch


# --- membership -----------------------------------------------------------------------------------


def _event(m, account, event_type, from_status="", to_status="", reason="", **meta):
    FamilyMembershipEvent.objects.create(membership=m, event_type=event_type, from_status=from_status, to_status=to_status,
                                         actor=account, reason=reason or "", metadata=meta)


def possible_duplicates(fg, *, legal_name, date_of_birth=None, exclude=None) -> list[Person]:
    """Likely duplicates among this family's people (members, any status but
    archived). Similar names alone never merge anything (§3.1)."""
    name = (legal_name or "").strip()
    if len(name) < 3:
        return []
    ids = family_person_ids(fg, include_pending=True)
    tokens = [t for t in re.split(r"\s+", name.lower()) if len(t) > 1]
    qs = Person.objects.filter(id__in=ids, is_archived=False)
    if exclude:
        qs = qs.exclude(id=exclude)
    found = []
    variations = {}
    for v in PersonNameVariation.objects.filter(person_id__in=ids):
        variations.setdefault(v.person_id, []).append(v.name.lower())
    for p in qs:
        names = [p.legal_name.lower(), p.preferred_name.lower(), *variations.get(p.id, [])]
        same_name = any(n == name.lower() for n in names)
        overlap = any(all(t in n for t in tokens) for n in names if n)
        same_birth = date_of_birth and p.date_of_birth and p.date_of_birth == date_of_birth
        if same_name or (overlap and (same_birth or not date_of_birth or not p.date_of_birth)):
            found.append(p)
    return found


@transaction.atomic
def submit_person(*, account, fg, data: dict) -> FamilyMembership:
    """Any active member submits a new person (§6). Managers' submissions and
    'open' families make them members at once; otherwise they wait for review."""
    require_member(account, fg)
    legal_name = _text(data.get("legal_name"), "Legal name", maximum=255)
    dob = _date(data.get("date_of_birth"), "Date of birth")
    dod = _date(data.get("date_of_death"), "Date of death")
    deceased = bool(data.get("is_deceased")) or dod is not None
    if dob and dob > timezone.localdate():
        raise ValidationPlatformError("Date of birth cannot be in the future.")
    if dod and dob and dod < dob:
        raise ValidationPlatformError("Date of death cannot be before date of birth.")
    if not data.get("confirm_duplicate"):
        dupes = possible_duplicates(fg, legal_name=legal_name, date_of_birth=dob)
        if dupes:
            err = ValidationPlatformError(
                "This may be someone already recorded: " + ", ".join(p.display_name for p in dupes[:5])
                + ". Confirm to add them as a separate person.")
            err.code = "possible_duplicate"
            raise err
    branch = None
    if data.get("branch_id"):
        branch = FamilyBranch.objects.filter(id=data["branch_id"], family_group=fg, is_archived=False).first()
        if branch is None:
            raise ValidationPlatformError("Branch not found.")
    person = Person.objects.create(
        legal_name=legal_name, preferred_name=_text(data.get("preferred_name"), "Preferred name", required=False, maximum=255),
        date_of_birth=dob, birth_date_precision=_precision(data.get("birth_date_precision")), is_deceased=deceased,
        date_of_death=dod, gender=_gender(data.get("gender")),
        place_of_birth=_text(data.get("place_of_birth"), "Place of birth", required=False, maximum=255),
        occupation=_text(data.get("occupation"), "Occupation", required=False, maximum=255),
        biography=_text(data.get("biography"), "Biography", required=False, maximum=50000))
    # Someone added as deceased always waits for a second person, as any record of a death does.
    # Everyone else joins at once from a manager or an open family.
    direct = (can_manage(account, fg) or submission_policy(fg) == "open") and not deceased
    status = MS.ACTIVE if direct else MS.PENDING
    m = FamilyMembership.objects.create(family_group=fg, person=person, status=status, branch=branch, requested_by=account, needs_confirmation=True,
                                        is_temporary=bool(data.get("is_temporary")), is_honorary=bool(data.get("is_honorary")),
                                        joined_on=timezone.localdate() if status == MS.ACTIVE else None,
                                        notes=_text(data.get("notes"), "Notes", required=False))
    _event(m, account, "submitted", to_status=status, reason=data.get("reason") or "")
    rel = data.get("relationship") or {}
    if rel.get("other_person_id") and rel.get("relationship_type"):
        other = visible_person(account, fg, rel["other_person_id"])
        a, b = (other, person) if rel.get("direction", "other_to_new") == "other_to_new" else (person, other)
        record_relationship(account=account, fg=fg, data={"from_person_id": a.id, "to_person_id": b.id,
                                                          "relationship_type": rel["relationship_type"]}, allow_pending=True)
    _audit(account, fg, "person.submitted", f"{person.display_name} submitted ({status})", "Person", person.id)
    _index_member(m)
    from .confirmations import ask_family

    told = ask_family(m)
    if status == MS.PENDING:
        who = account.person.display_name if account.person_id else account.username
        what = f"{who} added {person.display_name} as deceased." if deceased else f"{who} submitted {person.display_name}."
        _notify_managers(fg, account, "A new person is waiting for review", what, told=told)
    return m


def _index_member(membership):
    """Keep this person in search for members who may see the family list."""
    from apps.platform.search.models import SearchIndexEntry
    from apps.platform.search.services import upsert_index_entry

    person = membership.person
    if membership.is_archived or membership.status == MS.ARCHIVED:
        SearchIndexEntry.objects.filter(
            family_group=membership.family_group,
            object_type="Person",
            object_id=str(person.id),
        ).delete()
        return
    name = person.display_name
    upsert_index_entry(
        family_group=membership.family_group,
        department="D02",
        object_type="Person",
        object_id=str(person.id),
        title=name,
        body=person.preferred_name or person.legal_name,
        indexed_text="\n".join(part for part in (person.legal_name, person.preferred_name, name) if part),
        required_permissions=["d02.members.view"],
    )


def _notify_managers(fg, actor, title, body, perm=PERM_MANAGE, told=()):
    from apps.platform.authz.audience import accounts_with_permission
    from apps.platform.notifications.services import create_notification

    for acc in accounts_with_permission(fg, perm, exclude=[actor]):
        if acc.id not in told:
            create_notification(recipient=acc, department="D02", title=title, body=body, family_group=fg,
                                locked_preview="Family records update")


@transaction.atomic
def add_existing_person(*, account, fg, public_id, status=MS.ACTIVE, branch_id=None, reason="") -> FamilyMembership:
    """A member manager adds someone who already has a platform identity (from
    another family, say) by the public ID they were given (§3.3)."""
    _require(can_manage(account, fg))
    person = Person.objects.filter(public_id=(public_id or "").strip().upper(), is_archived=False).first()
    if person is None:
        raise ValidationPlatformError("No person has that ID.")
    if status not in (MS.ACTIVE, MS.PENDING):
        raise ValidationPlatformError("New memberships start as active or pending.")
    m = FamilyMembership.objects.filter(family_group=fg, person=person).first()
    if m and not m.is_archived and m.status != MS.ARCHIVED:
        raise ValidationPlatformError("This person is already in the family.")
    branch = FamilyBranch.objects.filter(id=branch_id, family_group=fg).first() if branch_id else None
    if m:
        old = m.status
        m.is_archived, m.status, m.branch, m.left_on = False, status, branch, None
        m.joined_on = timezone.localdate() if status == MS.ACTIVE else None
        m.requested_by, m.needs_confirmation, m.confirmed_by, m.confirmed_at = account, True, None, None
        m.save()
        _event(m, account, "rejoined", from_status=old, to_status=status, reason=reason)
    else:
        m = FamilyMembership.objects.create(family_group=fg, person=person, status=status, branch=branch, requested_by=account,
                                            needs_confirmation=True,
                                            joined_on=timezone.localdate() if status == MS.ACTIVE else None)
        _event(m, account, "added", to_status=status, reason=reason)
    _audit(account, fg, "membership.added", f"{person.display_name} added", "FamilyMembership", m.id)
    _index_member(m)
    from .confirmations import ask_family

    ask_family(m)
    return m


@transaction.atomic
def change_membership(*, account, fg, membership: FamilyMembership, status: str, reason="", date_of_death=None,
                      left_on=None) -> FamilyMembership:
    _require(can_manage(account, fg))
    if membership.person_id == account.person_id and status != MS.INACTIVE:
        raise PermissionDeniedError("You can't decide your own membership.")
    was_pending = membership.status == MS.PENDING
    membership = move_membership(account=account, fg=fg, membership=membership, status=status, reason=reason,
                                 date_of_death=date_of_death, left_on=left_on)
    if was_pending and membership.status in (MS.ACTIVE, MS.DECEASED):
        from .confirmations import mark_confirmed

        mark_confirmed(account, membership)  # a second person approved them
    return membership


def move_membership(*, account, fg, membership: FamilyMembership, status: str, reason="", date_of_death=None,
                    left_on=None) -> FamilyMembership:
    """The change itself, once the caller has checked who may make it."""
    valid = {c.value for c in MS}
    if status not in valid:
        raise ValidationPlatformError("Invalid membership status.")
    old = membership.status
    if status == MS.ACTIVE and membership.person.is_deceased:
        # Approving or restoring someone who has died records them as deceased,
        # never as an active member.
        status = MS.DECEASED
        reason = reason or "Approved; recorded as deceased."
    if old == status:
        return membership
    if status not in TRANSITIONS.get(old, set()):
        raise ValidationPlatformError(f"A {old} membership can't become {status}.")
    if status in REASON_NEEDED:
        reason = _text(reason, "Reason", minimum=5)
    person = membership.person
    if old == MS.PENDING and person.is_deceased and membership.requested_by_id == account.id and status != MS.ARCHIVED:
        raise PermissionDeniedError("Someone else has to confirm a death you recorded.")
    if status == MS.DECEASED and not person.is_deceased and old != MS.PENDING:
        # Never one person's word: see life_status.report.
        raise ValidationPlatformError("A death is recorded once a second person confirms it, or a family vote passes.")
    if status == MS.DECEASED:
        dod = _date(date_of_death, "Date of death")
        person.is_deceased = True
        if dod:
            person.date_of_death = dod
        person.save()
        if not FamilyLifeEvent.objects.filter(family_group=fg, person=person, event_type="death", is_archived=False).exists():
            FamilyLifeEvent.objects.create(family_group=fg, person=person, event_type="death", title=f"Death of {person.display_name}",
                                           occurred_on=person.date_of_death, recorded_by=account,
                                           date_precision=person.death_date_precision if person.date_of_death else "unknown")
    if status == MS.ACTIVE and not membership.joined_on:
        membership.joined_on = timezone.localdate()
    if status in (MS.INACTIVE, MS.ARCHIVED):
        membership.left_on = _date(left_on, "Left on") or timezone.localdate()
    if status == MS.ACTIVE:
        membership.left_on = None
    membership.status = status
    membership.review_note = reason or membership.review_note
    membership.save()
    _event(membership, account, "status_changed", from_status=old, to_status=status, reason=reason)
    _audit(account, fg, "membership.status", f"{person.display_name}: {old} → {status}", "FamilyMembership", membership.id)
    _index_member(membership)
    if status in (MS.INACTIVE, MS.ARCHIVED, MS.DECEASED) and old != status:
        from apps.departments.households.handoff import person_left_family

        person_left_family(fg, person, f"{person.display_name} left the family", account)
    if old != status:
        from apps.departments.places.handover import on_membership

        on_membership(fg, person, old, status, account)
    if old == MS.PENDING and membership.requested_by_id and membership.requested_by_id != account.id:
        from apps.platform.notifications.services import create_notification

        create_notification(recipient=membership.requested_by, department="D02", family_group=fg,
                            title="Your submission was " + ("approved" if status != MS.ARCHIVED else "not accepted"),
                            body=f"{person.display_name}: {reason or status}", locked_preview="Family records update",
                            opens=("Person", person.id))
    return membership


def update_membership_details(*, account, fg, membership, data) -> FamilyMembership:
    _require(can_manage(account, fg))
    if "branch_id" in data:
        bid = data.get("branch_id")
        membership.branch = FamilyBranch.objects.filter(id=bid, family_group=fg, is_archived=False).first() if bid else None
        if bid and membership.branch is None:
            raise ValidationPlatformError("Branch not found.")
    if "family_role" in data:
        membership.family_role = _text(data.get("family_role"), "Family role", required=False, maximum=128)
    for flag in ("is_temporary", "is_honorary"):
        if flag in data:
            setattr(membership, flag, bool(data[flag]))
    for f in ("joined_on", "left_on"):
        if f in data:
            setattr(membership, f, _date(data.get(f), f))
    membership.save()
    _event(membership, account, "details_changed", reason=data.get("reason") or "",
           branch=membership.branch.name if membership.branch else None, family_role=membership.family_role)
    return membership


# --- profiles -------------------------------------------------------------------------------------


def field_visible(account, person, field) -> bool:
    if person.id == account.person_id:
        return True
    has_account = hasattr(person, "account")
    choice = (person.profile_privacy or {}).get(field) if has_account else None
    default = PROFILE_DEFAULTS.get(field, "family")
    if not has_account:
        # No one can choose for them: living children's birth dates stay private,
        # everyone else (ancestors, the deceased) follows the family default.
        return not (field in ("date_of_birth", "residence_town") and not person.is_deceased)
    return (choice or default) == "family"


def generations(fg) -> dict:
    """Generation number per person, counted from the earliest recorded
    ancestors (1) down through explicit parent links."""
    ids = family_person_ids(fg)
    parents: dict = {}
    for r in _graph(fg)[1]:
        if r.relationship_type in PARENT_TYPES and r.from_person_id in ids and r.to_person_id in ids:
            parents.setdefault(r.to_person_id, set()).add(r.from_person_id)
    memo: dict = {}

    def gen(pid, seen=()):
        if pid in memo:
            return memo[pid]
        ps = [p for p in parents.get(pid, ()) if p not in seen]
        memo[pid] = 1 if not ps else 1 + max(gen(p, (*seen, pid)) for p in ps)
        return memo[pid]

    return {pid: gen(pid) for pid in ids}


def profile(account, fg, person) -> dict:
    from .confirmations import adder_name, why_not

    m = membership_of(fg, person)
    mine = person.id == account.person_id
    data = {
        "id": str(person.id), "public_id": person.public_id, "legal_name": person.legal_name,
        "preferred_name": person.preferred_name, "display_name": person.display_name, "is_deceased": person.is_deceased,
        "has_photo": bool(person.photo_id),
        "date_of_death": person.date_of_death, "place_of_death": person.place_of_death,
        "death_date_precision": person.death_date_precision, "birth_date_precision": person.birth_date_precision,
        # Whether a birth date is recorded, never the date itself (which may be private).
        "has_account": hasattr(person, "account"), "has_birth_date": person.date_of_birth is not None, "is_me": mine,
        "membership": None if m is None else {
            "id": str(m.id), "status": m.status, "branch": m.branch.name if m.branch else None,
            "branch_id": str(m.branch_id) if m.branch_id else None, "family_role": m.family_role,
            "joined_on": m.joined_on, "left_on": m.left_on, "is_temporary": m.is_temporary, "is_honorary": m.is_honorary,
            "needs_confirmation": m.needs_confirmation, "added_by": adder_name(m) if m.needs_confirmation else None,
            "can_confirm": m.needs_confirmation and not why_not(account, m)},
        "name_variations": [{"name": v.name, "name_type": v.name_type} for v in person.name_variations.all()],
        "privacy": {f: ((person.profile_privacy or {}).get(f) or PROFILE_DEFAULTS[f]) for f in PROFILE_FIELDS} if mine else None,
        "hidden": [],
        # Whether their birthday (day and month only) is on the Birthdays calendar; theirs to choose.
        "birthday_on_calendar": (person.profile_privacy or {}).get("birthday_calendar") != "off" if mine else None,
    }
    for f in PROFILE_FIELDS:
        if field_visible(account, person, f):
            data[f] = getattr(person, f)
        else:
            data[f] = None
            data["hidden"].append(f)
    data["life_events"] = [life_event_payload(e) for e in visible_life_events(account, fg).filter(
        Q(person=person) | Q(associated_people=person)).distinct()[:100]]
    others = family_person_ids(fg, include_pending=True)
    data["relationships"] = [relationship_payload(r) for r in FamilyRelationship.objects.filter(
        family_group=fg, is_archived=False).filter(Q(from_person=person) | Q(to_person=person)).filter(
        from_person_id__in=others | {person.id}, to_person_id__in=others | {person.id}).select_related("from_person", "to_person", "recorded_by")]
    data["close_family"] = close_family(account, fg, person)
    # Corrections carry old and new values (a birth date, say), so only the
    # person, the submitter and reviewers see them.
    corrections = person.identity_corrections.filter(family_group=fg)
    if not (mine or can_manage(account, fg) or can_verify(account, fg)):
        corrections = corrections.filter(submitted_by=account)
    data["corrections"] = [correction_payload(c) for c in corrections[:50]]
    if m and (can_manage(account, fg) or mine):
        data["membership_history"] = [{"event": e.event_type, "from": e.from_status, "to": e.to_status, "reason": e.reason,
                                       "at": e.occurred_at, "by": e.actor.username if e.actor else None}
                                      for e in m.events.select_related("actor").order_by("occurred_at")]
    return data


def set_birthday_on_calendar(person, on: bool) -> None:
    """Their choice to be on the Birthdays calendar (day and month only). Does not save."""
    privacy = dict(person.profile_privacy or {})
    privacy["birthday_calendar"] = "on" if on else "off"
    person.profile_privacy = privacy


def update_own_profile(*, account, data) -> Person:
    """The person edits their own non-legal details and privacy directly; legal
    details go through a correction (§3.1)."""
    person = account.person
    for f in ("preferred_name", "gender", "place_of_birth", "nationality", "occupation", "residence_town", "biography"):
        if f == "gender" and f in data:
            person.gender = _gender(data[f])
        elif f in data:
            setattr(person, f, _text(data.get(f), f.replace("_", " ").capitalize(), required=False,
                                     maximum=50000 if f == "biography" else 255))
    if "privacy" in data:
        privacy = dict(person.profile_privacy or {})
        for f, v in (data.get("privacy") or {}).items():
            if f not in PROFILE_FIELDS or v not in ("family", "private"):
                raise ValidationPlatformError("Privacy choices are family or private for known profile fields.")
            privacy[f] = v
        person.profile_privacy = privacy
    if "birthday_on_calendar" in data:
        set_birthday_on_calendar(person, data.get("birthday_on_calendar") in (True, "true", "True", 1, "1"))
    person.save()
    return person


def add_name_variation(*, account, fg, person, name, name_type="alias") -> PersonNameVariation:
    require_member(account, fg)
    if person.id != account.person_id:
        _require(can_manage(account, fg) or not hasattr(person, "account"),
                 "Only the person or a member manager can add names to someone with an account.")
    if name_type not in ("alias", "historical", "nickname", "maiden", "other"):
        raise ValidationPlatformError("Unknown name type.")
    v = PersonNameVariation.objects.create(person=person, name=_text(name, "Name", maximum=255), name_type=name_type)
    _audit(account, fg, "person.name_added", f"Name {v.name} added to {person.display_name}", "Person", person.id)
    return v


# --- corrections ----------------------------------------------------------------------------------


def correction_payload(c: IdentityCorrection) -> dict:
    return {"id": str(c.id), "person_id": str(c.person_id), "person": c.person.display_name, "field": c.field,
            "old_value": c.old_value, "new_value": c.new_value, "reason": c.reason, "status": c.status,
            "submitted_by": c.submitted_by.username if c.submitted_by else None,
            "reviewed_by": c.reviewed_by.username if c.reviewed_by else None, "review_note": c.review_note,
            "created_at": c.created_at, "evidence": evidence_payload("correction", c.id)}


def _current(person, field):
    v = getattr(person, field)
    return "" if v is None else str(v)


def _apply(person, field, value):
    if field in ("date_of_birth", "date_of_death"):
        setattr(person, field, _date(value, field))
        if field == "date_of_death" and person.date_of_death:
            person.is_deceased = True
    elif field == "birth_date_precision":
        person.birth_date_precision = _precision(value)
    else:
        if field == "legal_name" and not (value or "").strip():
            raise ValidationPlatformError("Legal name can't be empty.")
        setattr(person, field, value or "")
    person.save()


@transaction.atomic
def submit_correction(*, account, fg, person, field, new_value, reason, document_id=None, source="") -> IdentityCorrection:
    require_member(account, fg)
    if field not in CORRECTABLE:
        raise ValidationPlatformError("That detail can't be corrected here.")
    if person.id != account.person_id and hasattr(person, "account") and field not in SENSITIVE_IDENTITY | {"place_of_birth", "date_of_death"}:
        raise PermissionDeniedError("Only they can change their own personal details.")
    reason = _text(reason, "Reason", minimum=10)
    new_value = "" if new_value is None else str(new_value).strip()
    if field in ("date_of_birth", "date_of_death"):
        _date(new_value, field)
    elif field == "gender":
        new_value = _gender(new_value)
    c = IdentityCorrection.objects.create(family_group=fg, person=person, field=field, old_value=_current(person, field),
                                          new_value=new_value, reason=reason, submitted_by=account)
    if document_id or source:
        add_evidence(account=account, fg=fg, subject_type="correction", subject=c, document_id=document_id, source=source)
    # Non-sensitive corrections in open families, or a manager's own fix of a
    # non-sensitive detail, apply straight away; everything else is reviewed.
    if field not in SENSITIVE_IDENTITY and (submission_policy(fg) == "open" or can_manage(account, fg)) and person.id != account.person_id:
        _decide_correction(c, account, approve=True, note="Applied directly under the family's policy.")
    else:
        _notify_managers(fg, account, "An identity correction is waiting for review",
                         f"{person.display_name}: {field.replace('_', ' ')}", perm=PERM_VERIFY if field in SENSITIVE_IDENTITY else PERM_MANAGE)
    _audit(account, fg, "correction.submitted", f"Correction to {person.display_name}'s {field}", "IdentityCorrection", c.id)
    return c


def _decide_correction(c, account, *, approve, note=""):
    c.reviewed_by, c.reviewed_at, c.review_note = account, timezone.now(), note or ""
    if approve:
        if _current(c.person, c.field) != c.old_value:
            raise ValidationPlatformError("This detail has changed since the correction was submitted; submit a fresh one.")
        if c.field == "legal_name" and c.old_value:
            PersonNameVariation.objects.get_or_create(person=c.person, name=c.old_value, defaults={"name_type": "historical"})
        _apply(c.person, c.field, c.new_value)
        c.status = IdentityCorrection.Status.APPLIED
    else:
        c.status = IdentityCorrection.Status.REJECTED
    c.save()


@transaction.atomic
def review_correction(*, account, fg, correction: IdentityCorrection, approve: bool, note="") -> IdentityCorrection:
    if correction.status != IdentityCorrection.Status.PENDING:
        raise ValidationPlatformError("This correction has already been decided.")
    sensitive = correction.field in SENSITIVE_IDENTITY
    _require(can_verify(account, fg) if sensitive else (can_manage(account, fg) or can_verify(account, fg)))
    if correction.submitted_by_id == account.id or correction.person_id == account.person_id:
        raise PermissionDeniedError("Someone else must review this correction.")
    if approve and sensitive and not Evidence.objects.filter(subject_type="correction", subject_id=correction.id,
                                                             document_id__isnull=False).exists():
        raise ValidationPlatformError("A correction to a legal detail needs a supporting document.")
    if not approve:
        note = _text(note, "Reason", minimum=5)
    _decide_correction(correction, account, approve=approve, note=note)
    _audit(account, fg, "correction.decided", f"Correction {correction.status}", "IdentityCorrection", correction.id,
           field=correction.field)
    return correction


# --- evidence and verification --------------------------------------------------------------------


def evidence_payload(subject_type, subject_id) -> list:
    return [{"id": str(e.id), "document_id": str(e.document_id) if e.document_id else None, "source": e.source,
             "submitted_by": e.submitted_by.username if e.submitted_by else None, "at": e.created_at}
            for e in Evidence.objects.filter(subject_type=subject_type, subject_id=subject_id).select_related("submitted_by")]


def add_evidence(*, account, fg, subject_type, subject, document_id=None, source="") -> Evidence:
    require_member(account, fg)
    source = (source or "").strip()
    if document_id:
        if not can_view_record(account=account, family_group=fg, object_type="Document", object_id=document_id):
            raise ValidationPlatformError("You can only attach a document you can see.")
    elif not source:
        raise ValidationPlatformError("Give a document or describe the source.")
    ev = Evidence.objects.create(family_group=fg, subject_type=subject_type, subject_id=subject.id,
                                 document_id=document_id or None, source=source, submitted_by=account)
    if subject_type in ("relationship", "life_event") and subject.verification_status in (VS.REPORTED, VS.UNVERIFIED):
        old = subject.verification_status
        subject.verification_status = VS.EVIDENCE_SUBMITTED
        subject.save(update_fields=["verification_status", "updated_at"])
        _history(subject_type, subject, account, old, VS.EVIDENCE_SUBMITTED, "Evidence submitted")
    return ev


def _parties(subject_type, obj) -> set:
    if subject_type == "relationship":
        return {obj.from_person_id, obj.to_person_id}
    people = {obj.person_id} if obj.person_id else set()
    return people | set(obj.associated_people.values_list("id", flat=True))


def _sensitive(subject_type, obj) -> bool:
    if subject_type == "relationship":
        return obj.relationship_type in SENSITIVE_RELATIONSHIPS
    return obj.event_type in SENSITIVE_EVENTS


@transaction.atomic
def verify(*, account, fg, subject_type, obj, decision: str, note="") -> object:
    """decision: review | verify | reject | resolve_verified | resolve_rejected."""
    _require(can_verify(account, fg))
    recorder = obj.recorded_by_id
    if recorder == account.id or account.person_id in _parties(subject_type, obj):
        raise PermissionDeniedError("Someone who didn't record it and isn't part of it must review this.")
    old = obj.verification_status
    if old in (VS.CORRECTED,):
        raise ValidationPlatformError("This record was corrected; review the current one.")
    if decision == "review":
        if old in (VS.VERIFIED, VS.REJECTED):
            raise ValidationPlatformError("This has already been decided.")
        new = VS.UNDER_REVIEW
    elif decision in ("verify", "resolve_verified"):
        if decision == "verify" and old == VS.DISPUTED:
            raise ValidationPlatformError("Resolve the dispute instead.")
        ev = Evidence.objects.filter(subject_type=subject_type, subject_id=obj.id)
        if _sensitive(subject_type, obj) and not ev.filter(document_id__isnull=False).exists():
            raise ValidationPlatformError("This needs a supporting document before it can be verified.")
        if not ev.exists():
            raise ValidationPlatformError("Add evidence or a source before verifying.")
        new = VS.VERIFIED
    elif decision in ("reject", "resolve_rejected"):
        note = _text(note, "Reason", minimum=5)
        new = VS.REJECTED
    else:
        raise ValidationPlatformError("Unknown decision.")
    if decision.startswith("resolve") and old != VS.DISPUTED:
        raise ValidationPlatformError("There is no dispute to resolve.")
    obj.verification_status = new
    if decision.startswith("resolve"):
        obj.is_disputed = False if subject_type == "relationship" else getattr(obj, "is_disputed", False)
    obj.save()
    _history(subject_type, obj, account, old, new, note)
    _audit(account, fg, f"{subject_type}.{new}", f"{subject_type.replace('_', ' ')} {old} → {new}", subject_type, obj.id)
    return obj


@transaction.atomic
def dispute(*, account, fg, subject_type, obj, reason) -> object:
    require_member(account, fg)
    reason = _text(reason, "Reason", minimum=10)
    if obj.verification_status in (VS.CORRECTED, VS.REJECTED):
        raise ValidationPlatformError("This record is no longer current.")
    old = obj.verification_status
    obj.verification_status = VS.DISPUTED
    obj.dispute_reason = reason
    if subject_type == "relationship":
        obj.is_disputed = True
    obj.save()
    _history(subject_type, obj, account, old, VS.DISPUTED, reason)
    _notify_managers(fg, account, "A family record is disputed", reason[:200], perm=PERM_VERIFY)
    return obj


# --- relationships --------------------------------------------------------------------------------


def relationship_payload(r: FamilyRelationship) -> dict:
    return {"id": str(r.id), "from_person_id": str(r.from_person_id), "from_person_name": r.from_person.display_name,
            "to_person_id": str(r.to_person_id), "to_person_name": r.to_person.display_name,
            "relationship_type": r.relationship_type, "custom_label": r.custom_label,
            "verification_status": r.verification_status, "is_estimated": r.is_estimated, "is_disputed": r.is_disputed,
            "start_date": r.start_date, "start_date_latest": r.start_date_latest, "end_date": r.end_date,
            "date_precision": r.date_precision, "source_notes": r.source_notes, "dispute_reason": r.dispute_reason,
            "recorded_by": r.recorded_by.username if r.recorded_by else None,
            "superseded_by": str(r.superseded_by_id) if r.superseded_by_id else None,
            "sensitive": r.relationship_type in SENSITIVE_RELATIONSHIPS}


@transaction.atomic
def record_relationship(*, account, fg, data, allow_pending=False, supersedes=None) -> FamilyRelationship:
    require_member(account, fg)
    rel_type = data.get("relationship_type")
    if rel_type not in {c.value for c in RT}:
        raise ValidationPlatformError("Unknown relationship type.")
    a_id, b_id = str(data.get("from_person_id") or ""), str(data.get("to_person_id") or "")
    if not a_id or not b_id:
        raise ValidationPlatformError("Both people are required.")
    if a_id == b_id:
        raise ValidationPlatformError("A person cannot have a relationship to themselves.")
    if allow_pending:
        a = Person.objects.get(id=a_id)
        b = Person.objects.get(id=b_id)
        for p in (a, b):
            m = membership_of(fg, p)
            if m is None or m.status == MS.ARCHIVED:
                raise PermissionDeniedError("Person not found.")
    else:
        a, b = visible_person(account, fg, a_id), visible_person(account, fg, b_id)
    if rel_type == RT.CUSTOM and not (data.get("custom_label") or "").strip():
        raise ValidationPlatformError("Name the custom relationship.")
    start, latest, end = _date(data.get("start_date"), "Start date"), _date(data.get("start_date_latest"), "Latest start"), _date(data.get("end_date"), "End date")
    if latest and start and latest < start:
        raise ValidationPlatformError("The date range ends before it starts.")
    if end and start and end < start:
        raise ValidationPlatformError("End date is before the start date.")
    pair = Q(from_person=a, to_person=b) | (Q(from_person=b, to_person=a) if rel_type in SYMMETRIC else Q(pk__in=[]))
    existing = FamilyRelationship.objects.filter(pair, family_group=fg, relationship_type=rel_type, is_archived=False,
                                                 superseded_by__isnull=True).exclude(verification_status=VS.REJECTED)
    if supersedes is not None:
        existing = existing.exclude(id=supersedes.id)
    if existing.exists():
        raise ValidationPlatformError("This relationship is already recorded.")
    if rel_type in kinship.SIBLINGS and supersedes is None:
        # Two people are siblings in one way only, whichever of them it's recorded from.
        known = FamilyRelationship.objects.filter(
            Q(from_person=a, to_person=b) | Q(from_person=b, to_person=a), family_group=fg, is_archived=False,
            relationship_type__in=kinship.SIBLINGS, superseded_by__isnull=True).exclude(verification_status=VS.REJECTED).first()
        if known is not None and known.relationship_type == RT.HALF_SIBLING and rel_type in kinship.HALF:
            # Saying which parent they share completes the record that didn't.
            return correct_relationship(account=account, fg=fg, rel=known, data={"relationship_type": rel_type},
                                        reason="Which parent they share was added.")
        if known is not None:
            raise ValidationPlatformError(f"They're already recorded as {known.get_relationship_type_display().lower()}. Correct that instead.")
    if rel_type in kinship.COUPLES and supersedes is None:
        # Partners who marry, or a couple who part: the new record replaces the old one, which is kept as history.
        known = FamilyRelationship.objects.filter(
            Q(from_person=a, to_person=b) | Q(from_person=b, to_person=a), family_group=fg, is_archived=False,
            relationship_type__in=kinship.COUPLES, superseded_by__isnull=True).exclude(verification_status=VS.REJECTED).first()
        if known is not None:
            return correct_relationship(account=account, fg=fg, rel=known, reason="How the couple stands has changed.",
                                        # The dates belong to how things stood before, so they don't carry over.
                                        data={k: data.get(k) or default for k, default in (
                                            ("relationship_type", rel_type), ("start_date", None), ("start_date_latest", None),
                                            ("end_date", None), ("date_precision", "exact"), ("source_notes", ""))})
    if rel_type in PARENT_TYPES:
        if a.date_of_birth and b.date_of_birth and a.date_of_birth >= b.date_of_birth and rel_type == RT.BIOLOGICAL_PARENT:
            raise ValidationPlatformError("A biological parent must be born before their child.")
        # A correction replaces the old record, so the old one can't stand in the way of swapping the two people.
        if _is_ancestor(fg, b.id, a.id, ignoring=supersedes):
            raise ValidationPlatformError("That would make someone their own ancestor.")
    r = FamilyRelationship.objects.create(
        family_group=fg, from_person=a, to_person=b, relationship_type=rel_type,
        custom_label=_text(data.get("custom_label"), "Label", required=False, maximum=255),
        start_date=start, start_date_latest=latest, end_date=end, date_precision=_precision(data.get("date_precision")),
        is_estimated=bool(data.get("is_estimated")) or data.get("date_precision") in ("estimated", "range"),
        source_notes=_text(data.get("source_notes"), "Source", required=False), recorded_by=account)
    _history("relationship", r, account, "", VS.REPORTED, "Recorded")
    if data.get("source_notes"):
        Evidence.objects.create(family_group=fg, subject_type="relationship", subject_id=r.id, source=r.source_notes,
                                submitted_by=account)
    _audit(account, fg, "relationship.recorded", f"{a.display_name} → {b.display_name} ({rel_type})", "FamilyRelationship", r.id)
    # Not for someone being added with their relationship: their own notice covers it.
    if not allow_pending:
        _tell_tree_changed(account, fg, rel_type)
    return r


def _tell_tree_changed(account, fg, rel_type) -> None:
    """Sensitive relationships stay quiet. No names: who someone's parent is may be news to them. The same words also
    make one notice of many changes."""
    if rel_type in SENSITIVE_RELATIONSHIPS or rel_type == RT.CUSTOM:
        return
    from .news import by, tell_family

    tell_family(fg, account, "The family tree was updated", f"By {by(account)}.",
                source_type="FamilyNews", source_id=fg.id, preview="Family records update")


def _is_ancestor(fg, maybe_ancestor_id, person_id, *, ignoring: FamilyRelationship | None = None) -> bool:
    """Is maybe_ancestor_id already an ancestor (or the same as) person_id? `ignoring` is a record being replaced."""
    parents: dict = {}
    links = FamilyRelationship.objects.filter(family_group=fg, is_archived=False, relationship_type__in=PARENT_TYPES,
                                              superseded_by__isnull=True).exclude(verification_status=VS.REJECTED)
    if ignoring is not None:
        links = links.exclude(id=ignoring.id)
    for f, t in links.values_list("from_person_id", "to_person_id"):
        parents.setdefault(str(t), set()).add(str(f))
    seen, todo = set(), deque([str(person_id)])
    while todo:
        cur = todo.popleft()
        if cur == str(maybe_ancestor_id):
            return True
        for p in parents.get(cur, ()):
            if p not in seen:
                seen.add(p)
                todo.append(p)
    return False


@transaction.atomic
def correct_relationship(*, account, fg, rel: FamilyRelationship, data, reason) -> FamilyRelationship:
    """A correction is a new record; the old one is kept, marked corrected (§3.5)."""
    require_member(account, fg)
    reason = _text(reason, "Reason", minimum=10)
    if rel.superseded_by_id or rel.verification_status == VS.CORRECTED:
        raise ValidationPlatformError("This relationship was already corrected.")
    sensitive = rel.relationship_type in SENSITIVE_RELATIONSHIPS or data.get("relationship_type") in SENSITIVE_RELATIONSHIPS
    if rel.verification_status == VS.VERIFIED or sensitive:
        _require(can_verify(account, fg), "Correcting a verified or sensitive relationship needs a genealogy verifier.")
    elif rel.recorded_by_id != account.id:
        _require(can_manage(account, fg) or can_verify(account, fg), "Only whoever recorded it, a manager or a verifier can correct it.")
    merged = {"from_person_id": rel.from_person_id, "to_person_id": rel.to_person_id, "relationship_type": rel.relationship_type,
              "custom_label": rel.custom_label, "start_date": rel.start_date, "start_date_latest": rel.start_date_latest,
              "end_date": rel.end_date, "date_precision": rel.date_precision, "source_notes": rel.source_notes}
    merged.update({k: v for k, v in data.items() if k in merged})
    new = record_relationship(account=account, fg=fg, data=merged, supersedes=rel)
    old = rel.verification_status
    rel.verification_status, rel.superseded_by = VS.CORRECTED, new
    rel.save()
    _history("relationship", rel, account, old, VS.CORRECTED, reason)
    return new


def archive_relationship(*, account, fg, rel, reason) -> None:
    reason = _text(reason, "Reason", minimum=5)
    own_unverified = rel.recorded_by_id == account.id and rel.verification_status not in (VS.VERIFIED,) \
        and rel.relationship_type not in SENSITIVE_RELATIONSHIPS
    _require(own_unverified or can_verify(account, fg), "Removing this relationship needs a genealogy verifier.")
    rel.is_archived = True
    rel.save()
    _history("relationship", rel, account, rel.verification_status, "removed", reason)
    _audit(account, fg, "relationship.removed", "Relationship removed", "FamilyRelationship", rel.id, reason=reason)
    _tell_tree_changed(account, fg, rel.relationship_type)


# --- genealogy navigation -------------------------------------------------------------------------


def _graph(fg):
    ids = family_person_ids(fg, include_pending=True)
    rels = list(FamilyRelationship.objects.filter(family_group=fg, is_archived=False, superseded_by__isnull=True).exclude(
        verification_status=VS.REJECTED).filter(from_person_id__in=ids, to_person_id__in=ids))
    births = dict(Person.objects.filter(id__in=ids, date_of_birth__isnull=False).values_list("id", "date_of_birth"))
    return ids, rels + kinship.worked_out(rels, births)


def _shown_genders(account, ids) -> dict:
    """Recorded genders this account may see; they choose between "mother" and "parent"."""
    spelled = {"f": "female", "woman": "female", "m": "male", "man": "male"}
    return {p.id: spelled.get((p.gender or "").lower(), (p.gender or "").lower()) for p in Person.objects.filter(id__in=ids).select_related("account")
            if field_visible(account, p, "gender")}


def close_family(account, fg, person) -> list:
    ids, rels = _graph(fg)
    ids = set(ids) | {person.id}
    names = {p.id: p.display_name for p in Person.objects.filter(id__in=ids)}
    return kinship.close_family(person.id, rels, names, _shown_genders(account, ids))


def lineage(fg, person_id, *, direction: str, depth: int = 6) -> list:
    """Ancestors (direction='up') or descendants ('down') by generation."""
    _, rels = _graph(fg)
    step: dict = {}
    for r in rels:
        if r.relationship_type in PARENT_TYPES:
            if direction == "up":
                step.setdefault(r.to_person_id, []).append((r.from_person_id, r))
            else:
                step.setdefault(r.from_person_id, []).append((r.to_person_id, r))
    names = dict(Person.objects.filter(id__in={r.from_person_id for r in rels} | {r.to_person_id for r in rels}).values_list("id", "preferred_name"))
    legal = dict(Person.objects.filter(id__in=names).values_list("id", "legal_name"))
    out, frontier, seen = [], [(person_id, None)], {person_id}
    for gen in range(1, max(1, min(depth, 12)) + 1):
        nxt = []
        for pid, _ in frontier:
            for other, r in step.get(pid, []):
                if other in seen:
                    continue
                seen.add(other)
                nxt.append((other, r))
                out.append({"generation": gen, "person_id": str(other), "name": names.get(other) or legal.get(other),
                            "via": str(pid), "relationship_type": r.relationship_type,
                            "verification_status": r.verification_status,
                            "side": None})
        frontier = nxt
        if not frontier:
            break
    if direction == "up":
        # Maternal/paternal side for the first generation, by recorded gender.
        genders = dict(Person.objects.filter(id__in=[o["person_id"] for o in out if o["generation"] == 1]).values_list("id", "gender"))
        side_of = {}
        for o in out:
            if o["generation"] == 1:
                g = (genders.get(_uuid(o["person_id"])) or "").lower()
                o["side"] = "maternal" if g in ("female", "f", "woman") else "paternal" if g in ("male", "m", "man") else None
            side_of[o["person_id"]] = o["side"] if o["generation"] == 1 else side_of.get(o["via"])
            o["side"] = side_of[o["person_id"]]
    return out


def _uuid(s):
    import uuid

    return uuid.UUID(str(s))


LABEL = {RT.BIOLOGICAL_PARENT: ("parent", "child"), RT.ADOPTIVE_PARENT: ("adoptive parent", "adopted child"),
         RT.STEP_PARENT: ("step-parent", "step-child"), RT.GUARDIAN: ("guardian", "ward"),
         RT.LEGAL_DEPENDANT: ("dependant", "responsible adult"), RT.SPOUSE: ("husband or wife", "husband or wife"),
         RT.FORMER_SPOUSE: ("former husband or wife", "former husband or wife"), RT.SIBLING: ("sibling", "sibling"),
         RT.PARTNER: ("partner", "partner"), RT.FORMER_PARTNER: ("former partner", "former partner"),
         RT.HALF_SIBLING: ("half-sibling", "half-sibling"),
         RT.MATERNAL_HALF_SIBLING: ("half-sibling (same mother)",) * 2, RT.PATERNAL_HALF_SIBLING: ("half-sibling (same father)",) * 2,
         RT.ADOPTIVE_SIBLING: ("adoptive sibling", "adoptive sibling"), RT.STEP_SIBLING: ("step-sibling", "step-sibling"), RT.EXTENDED: ("relative", "relative"), RT.CUSTOM: ("", "")}


def relationship_path(fg, a_id, b_id) -> list | None:
    """Shortest chain of explicit relationships between two people, each step
    labelled from the previous person's side. Derived only for display; never
    stored and never overrides a recorded relationship (§3.6)."""
    _, rels = _graph(fg)
    adj: dict = {}
    for r in rels:
        fwd, back = LABEL.get(r.relationship_type, ("relative", "relative"))
        if r.relationship_type == RT.CUSTOM:
            fwd = back = r.custom_label
        # Walking from -> to, the 'to' person is the from-person's <back> (e.g. child).
        adj.setdefault(r.from_person_id, []).append((r.to_person_id, back, r))
        adj.setdefault(r.to_person_id, []).append((r.from_person_id, fwd, r))
    a, b = _uuid(a_id), _uuid(b_id)
    prev = {a: None}
    q = deque([a])
    while q:
        cur = q.popleft()
        if cur == b:
            break
        for nxt, label, r in adj.get(cur, []):
            if nxt not in prev:
                prev[nxt] = (cur, label, r)
                q.append(nxt)
    if b not in prev:
        return None
    steps = []
    cur = b
    while prev[cur] is not None:
        p, label, r = prev[cur]
        steps.append((p, cur, label, r))
        cur = p
    steps.reverse()
    names = {p.id: p.display_name for p in Person.objects.filter(id__in={s[0] for s in steps} | {s[1] for s in steps})}
    return [{"from": names[f], "to": names[t], "to_is": label, "verification_status": r.verification_status}
            for f, t, label, r in steps]


def tree(account, fg, *, branch_id=None) -> dict:
    ids, rels = _graph(fg)
    gens = generations(fg)
    ms = FamilyMembership.objects.filter(family_group=fg, person_id__in=ids).select_related("person", "branch")
    if branch_id:
        ms = ms.filter(branch_id=branch_id)
    people = [{"id": str(m.person_id), "name": m.person.display_name, "status": m.status, "deceased": m.person.is_deceased,
               "unconfirmed": m.needs_confirmation,
               "branch": m.branch.name if m.branch else None, "generation": gens.get(m.person_id, 1),
               "gender": m.person.gender if field_visible(account, m.person, "gender") else "",
               "born": (m.person.date_of_birth.year if m.person.date_of_birth and field_visible(account, m.person, "date_of_birth") else None),
               "died": m.person.date_of_death.year if m.person.date_of_death else None} for m in ms]
    shown = {p["id"] for p in people}
    edges = [{"id": str(r.id), "from": str(r.from_person_id), "to": str(r.to_person_id), "type": r.relationship_type,
              "label": r.custom_label, "verification_status": r.verification_status,
              "derived": isinstance(r, kinship.Derived)}
             for r in rels if str(r.from_person_id) in shown and str(r.to_person_id) in shown]
    pairs = [(sorted(map(str, pair)), kind) for pair, (kind, _) in kinship.siblings(rels, _shown_genders(account, ids)).items()]
    return {"people": sorted(people, key=lambda p: (p["generation"], p["name"])), "relationships": edges,
            "siblings": [{"a": pair[0], "b": pair[1], "type": kind} for pair, kind in pairs
                         if len(pair) == 2 and pair[0] in shown and pair[1] in shown]}


# --- directory ------------------------------------------------------------------------------------


def directory(account, fg, params) -> list:
    ms = FamilyMembership.objects.filter(family_group=fg, is_archived=False).exclude(status=MS.ARCHIVED).select_related("person", "branch", "person__account")
    q = (params.get("q") or "").strip()
    if q:
        named = PersonNameVariation.objects.filter(name__icontains=q).values("person_id")
        ms = ms.filter(Q(person__legal_name__icontains=q) | Q(person__preferred_name__icontains=q) | Q(person_id__in=named))
    if params.get("branch"):
        ms = ms.filter(branch_id=params["branch"]) if _is_uuid(params["branch"]) else ms.none()
    if params.get("status"):
        ms = ms.filter(status=params["status"])
    if params.get("deceased") in ("true", "false"):
        ms = ms.filter(person__is_deceased=params["deceased"] == "true")
    if params.get("account") in ("true", "false"):
        ms = ms.filter(person__account__isnull=params["account"] == "false")
    gens = generations(fg) if params.get("generation") or params.get("with_generation", "true") == "true" else {}
    related = None
    if params.get("related_to") and _is_uuid(params["related_to"]):
        rid = params["related_to"]
        related = set(FamilyRelationship.objects.filter(family_group=fg, is_archived=False).filter(
            Q(from_person_id=rid) | Q(to_person_id=rid)).values_list("from_person_id", "to_person_id"))
        related = {x for pair in related for x in pair} - {_uuid(rid)}
    household_people = None
    if params.get("household"):
        from apps.departments.households.models import HouseholdMember

        hid = params["household"]
        if _is_uuid(hid) and can_view_record(account=account, family_group=fg, object_type="Household", object_id=hid):
            household_people = set(HouseholdMember.objects.filter(household_id=hid, status__in=list(HouseholdMember.CURRENT)).values_list("person_id", flat=True))
        else:
            household_people = set()
    # Member type (console Family mode): family member (living adult), under 18, steward, deceased.
    kind = params.get("kind") or ""
    if kind == "deceased":
        ms = ms.filter(person__is_deceased=True)
    elif kind in ("family", "minor"):
        ms = ms.filter(person__is_deceased=False)
    elif kind == "steward":
        from apps.platform.identity.models import ConsoleOffice

        ms = ms.filter(person_id__in=ConsoleOffice.objects.filter(steward__isnull=False).values("steward_id"))
    rows = []
    for m in ms:
        p = m.person
        if kind in ("family", "minor"):
            from apps.platform.authz.authority import is_minor

            if is_minor(p) != (kind == "minor"):
                continue
        if related is not None and p.id not in related:
            continue
        if params.get("generation") and str(gens.get(p.id)) != str(params["generation"]):
            continue
        occupation = p.occupation if field_visible(account, p, "occupation") else ""
        town = p.residence_town if field_visible(account, p, "residence_town") else ""
        if params.get("occupation") and params["occupation"].lower() not in occupation.lower():
            continue
        if params.get("location") and params["location"].lower() not in (town + " " + (p.place_of_birth if field_visible(account, p, "place_of_birth") else "")).lower():
            continue
        if household_people is not None and p.id not in household_people:
            continue
        # Usernames already appear wherever an account acts (tasks, approvals,
        # messages); pickers need it to fill username fields without typing.
        linked = p.account if hasattr(p, "account") else None
        rows.append({"membership_id": str(m.id), "person_id": str(p.id), "public_id": p.public_id, "display_name": p.display_name,
                     "status": m.status, "branch": m.branch.name if m.branch else None,
                     "branch_id": str(m.branch_id) if m.branch_id else None, "family_role": m.family_role,
                     "is_deceased": p.is_deceased, "has_account": linked is not None, "has_photo": bool(p.photo_id),
                     "username": linked.username if linked else None, "generation": gens.get(p.id),
                     "occupation": occupation, "location": town, "is_temporary": m.is_temporary, "is_honorary": m.is_honorary,
                     "unconfirmed": m.needs_confirmation,
                     "pending_mine": m.status == MS.PENDING and m.requested_by_id == account.id})
    return rows


def _is_uuid(v) -> bool:
    try:
        _uuid(v)
        return True
    except (ValueError, TypeError):
        return False


# --- life events ----------------------------------------------------------------------------------


def visible_life_events(account, fg):
    """family: active members; restricted: the person, people associated, the
    recorder and genealogy verifiers; private: the person and the recorder."""
    base = FamilyLifeEvent.objects.filter(family_group=fg, is_archived=False).select_related("person", "recorded_by")
    me = account.person_id
    mine = Q(person_id=me) | Q(recorded_by=account)
    restricted = mine | Q(associated_people=me)
    if can_verify(account, fg):
        restricted = restricted | Q(pk__isnull=False)
    return base.filter(Q(privacy="family") | (Q(privacy="restricted") & restricted) | (Q(privacy="private") & mine)).distinct()


def life_event_payload(e: FamilyLifeEvent) -> dict:
    return {"id": str(e.id), "event_type": e.event_type, "custom_label": e.custom_label, "title": e.title,
            "description": e.description, "occurred_on": e.occurred_on, "date_precision": e.date_precision,
            "is_estimated": e.is_estimated, "location": e.location, "person_id": str(e.person_id) if e.person_id else None,
            "person": e.person.display_name if e.person else None, "privacy": e.privacy,
            "verification_status": e.verification_status, "dispute_reason": e.dispute_reason,
            "recorded_by": e.recorded_by.username if e.recorded_by else None,
            "people": [{"id": str(p.id), "name": p.display_name} for p in e.associated_people.all()],
            "document_ids": e.document_ids, "sensitive": e.event_type in SENSITIVE_EVENTS}


@transaction.atomic
def record_life_event(*, account, fg, data) -> FamilyLifeEvent:
    require_member(account, fg)
    etype = (data.get("event_type") or "").strip()
    if etype not in LIFE_EVENT_TYPES and etype != "adoption":
        raise ValidationPlatformError("Unknown event type.")
    if etype == "custom" and not (data.get("custom_label") or "").strip():
        raise ValidationPlatformError("Name the custom event category.")
    privacy = data.get("privacy") or "family"
    if privacy not in ("family", "restricted", "private"):
        raise ValidationPlatformError("Privacy must be family, restricted or private.")
    person = visible_person(account, fg, data["person_id"]) if data.get("person_id") else None
    occurred = _date(data.get("occurred_on"), "Date")
    if occurred and occurred > timezone.localdate() + datetime.timedelta(days=366):
        raise ValidationPlatformError("That date is too far in the future.")
    docs = []
    for d in data.get("document_ids") or []:
        if not can_view_record(account=account, family_group=fg, object_type="Document", object_id=d):
            raise ValidationPlatformError("You can only attach documents you can see.")
        docs.append(str(d))
    e = FamilyLifeEvent.objects.create(
        family_group=fg, person=person, event_type=etype, custom_label=_text(data.get("custom_label"), "Label", required=False, maximum=128),
        title=_text(data.get("title"), "Title", maximum=255), description=_text(data.get("description"), "Description", required=False),
        occurred_on=occurred, date_precision=_precision(data.get("date_precision")),
        is_estimated=data.get("date_precision") in ("estimated", "range") or bool(data.get("is_estimated")),
        location=_text(data.get("location"), "Location", required=False, maximum=255), privacy=privacy,
        recorded_by=account, document_ids=docs)
    for pid in data.get("people_ids") or []:
        e.associated_people.add(visible_person(account, fg, pid))
    _history("life_event", e, account, "", VS.REPORTED, "Recorded")
    _audit(account, fg, "life_event.recorded", f"{e.title}", "FamilyLifeEvent", e.id)
    if privacy == "family" and etype not in QUIET_EVENTS:
        from .news import by, tell_family

        tell_family(fg, account, f"Family news: {e.title}", f"Recorded by {by(account)}.", source_type="FamilyNews", source_id=fg.id)
    return e


def get_life_event(account, fg, eid) -> FamilyLifeEvent:
    e = visible_life_events(account, fg).filter(id=eid).first() if _is_uuid(eid) else None
    if e is None:
        raise PermissionDeniedError("Event not found.")
    return e


def timeline(account, fg, *, person_id=None, branch_id=None) -> list:
    qs = visible_life_events(account, fg)
    if person_id:
        qs = qs.filter(Q(person_id=person_id) | Q(associated_people=person_id)).distinct()
    if branch_id:
        members = FamilyMembership.objects.filter(family_group=fg, branch_id=branch_id).values("person_id")
        qs = qs.filter(person_id__in=members)
    rows = [life_event_payload(e) for e in qs.prefetch_related("associated_people")[:500]]
    rows.sort(key=lambda r: (r["occurred_on"] is None, r["occurred_on"] or datetime.date.max))
    return rows


# --- identity merge -------------------------------------------------------------------------------

D02_MODELS = {"FamilyMembership", "FamilyRelationship", "FamilyLifeEvent", "PersonNameVariation", "ArchiveItem",
              "HistoricalAccount", "IdentityCorrection", "IdentityMerge", "ArchiveCollection"}


def outside_references(person) -> list[str]:
    """Records outside D02 that point at this person. A record with any can't
    be merged here, so nothing in another department is silently re-pointed."""
    found = []
    for rel in person._meta.get_fields():
        if not (rel.one_to_many or rel.one_to_one or rel.many_to_many) or not rel.auto_created:
            continue
        model = rel.related_model
        if model is Person or model.__name__ in D02_MODELS or model._meta.app_label == "families":
            continue
        if model.__name__ in ("PersonNameVariation",):
            continue
        try:
            accessor = rel.get_accessor_name()
            exists = getattr(person, accessor).exists() if not rel.one_to_one else hasattr(person, accessor)
        except Exception:  # noqa: BLE001 - a missing reverse one-to-one raises
            exists = False
        if exists:
            found.append(model._meta.verbose_name)
    return sorted(set(found))


def _refuse_own_merge(account, *people_ids) -> None:
    """Nobody merges their own record, not from the console they hold either."""
    from apps.surfaces.console import human_of

    me = human_of(account)
    if me is not None and me.id in people_ids:
        raise PermissionDeniedError("You can't merge your own record.")


def propose_merge(*, account, fg, keep, duplicate, reason) -> IdentityMerge:
    _require(can_manage(account, fg))
    if keep.id == duplicate.id:
        raise ValidationPlatformError("Pick two different records.")
    _refuse_own_merge(account, keep.id, duplicate.id)
    reason = _text(reason, "Reason", minimum=10)
    if hasattr(duplicate, "account"):
        raise ValidationPlatformError("The record being merged away has a sign-in account; merge the other way round.")
    blockers = outside_references(duplicate)
    if blockers:
        raise ValidationPlatformError("Other departments still refer to the duplicate (" + ", ".join(blockers)
                                      + "); move those first.")
    if IdentityMerge.objects.filter(family_group=fg, duplicate=duplicate, status="proposed").exists():
        raise ValidationPlatformError("A merge of this record is already proposed.")
    mg = IdentityMerge.objects.create(family_group=fg, keep=keep, duplicate=duplicate, reason=reason, proposed_by=account)
    _audit(account, fg, "merge.proposed", f"Merge {duplicate.display_name} into {keep.display_name} proposed", "IdentityMerge", mg.id)
    _notify_managers(fg, account, "An identity merge needs a second approval", f"{duplicate.display_name} → {keep.display_name}")
    return mg


@transaction.atomic
def withdraw_merge(*, account, fg, merge: IdentityMerge) -> IdentityMerge:
    """The proposer takes back a merge nobody has decided yet; it closes as rejected,
    with the note saying so, so the history stays in one place."""
    if merge.proposed_by_id != account.id:
        raise PermissionDeniedError("Only the person who proposed the merge can withdraw it.")
    if merge.status != "proposed":
        raise ValidationPlatformError("This merge was already decided.")
    merge.status, merge.decided_by, merge.decided_at = "rejected", account, timezone.now()
    merge.decision_note = "Withdrawn by the person who proposed it."
    merge.save(update_fields=["status", "decided_by", "decided_at", "decision_note", "updated_at"])
    return merge


def _carry_private(keep, dup) -> None:
    """What only its own people may know of goes with the person. It isn't a reason to refuse the merge and isn't counted in it, because
    whoever merges two people mustn't learn that there was any."""
    from apps.departments.finance import debts
    from apps.departments.households.models import DietaryNote

    debts.merged(keep, dup)
    DietaryNote.objects.filter(person=dup).update(person=keep)


@transaction.atomic
def decide_merge(*, account, fg, merge: IdentityMerge, approve: bool, note="") -> IdentityMerge:
    _require(can_manage(account, fg))
    if merge.status != "proposed":
        raise ValidationPlatformError("This merge was already decided.")
    if merge.proposed_by_id == account.id:
        raise PermissionDeniedError("A different person must approve the merge.")
    _refuse_own_merge(account, merge.keep_id, merge.duplicate_id)
    merge.decided_by, merge.decided_at, merge.decision_note = account, timezone.now(), note or ""
    if not approve:
        merge.decision_note = _text(note, "Reason", minimum=5)
        merge.status = "rejected"
        merge.save()
        return merge
    keep, dup = merge.keep, merge.duplicate
    if keep.is_archived or dup.is_archived:
        raise ValidationPlatformError("One of these records has since been archived or merged; propose the merge again.")
    blockers = outside_references(dup)
    if blockers or hasattr(dup, "account"):
        raise ValidationPlatformError("The duplicate is now referenced elsewhere; it can't be merged here.")
    moved = {"memberships": 0, "relationships": 0, "life_events": 0, "archive_items": 0, "accounts": 0, "names": 0}
    for m in FamilyMembership.objects.filter(person=dup):
        if FamilyMembership.objects.filter(family_group=m.family_group, person=keep).exists():
            m.is_archived, m.status = True, MS.ARCHIVED
            m.save()
            _event(m, account, "merged", to_status=MS.ARCHIVED, reason=f"Merged into {keep.public_id}")
        else:
            m.person = keep
            m.save()
            _event(m, account, "merged", reason=f"Moved from {dup.public_id}")
        moved["memberships"] += 1
    for r in FamilyRelationship.objects.filter(Q(from_person=dup) | Q(to_person=dup)):
        if r.from_person_id == dup.id:
            r.from_person = keep
        if r.to_person_id == dup.id:
            r.to_person = keep
        if r.from_person_id == r.to_person_id:
            r.is_archived = True
        r.save()
        moved["relationships"] += 1
    moved["life_events"] = FamilyLifeEvent.objects.filter(person=dup).update(person=keep)
    for e in FamilyLifeEvent.objects.filter(associated_people=dup):
        e.associated_people.remove(dup)
        e.associated_people.add(keep)
    for item in ArchiveItem.objects.filter(people=dup):
        item.people.remove(dup)
        item.people.add(keep)
        moved["archive_items"] += 1
    moved["accounts"] = HistoricalAccount.objects.filter(person=dup).update(person=keep)
    IdentityCorrection.objects.filter(person=dup).update(person=keep)
    moved["names"] = PersonNameVariation.objects.filter(person=dup).update(person=keep)
    for name in {dup.legal_name, dup.preferred_name} - {"", keep.legal_name, keep.preferred_name}:
        PersonNameVariation.objects.get_or_create(person=keep, name=name, defaults={"name_type": "other"})
    for f in ("date_of_birth", "place_of_birth", "gender", "occupation", "date_of_death", "biography"):
        if not getattr(keep, f) and getattr(dup, f):
            setattr(keep, f, getattr(dup, f))
    _carry_private(keep, dup)
    keep.is_deceased = keep.is_deceased or dup.is_deceased
    keep.save()
    dup.is_archived, dup.merged_into = True, keep
    dup.metadata = {**(dup.metadata or {}), "merged_by": [str(merge.proposed_by_id), str(account.id)], "merge_id": str(merge.id)}
    dup.save()
    merge.status, merge.summary = "completed", moved
    merge.save()
    _audit(account, fg, "merge.completed", f"{dup.public_id} merged into {keep.public_id}", "IdentityMerge", merge.id, **moved)
    return merge


# --- archive and oral history ---------------------------------------------------------------------


def archive_q(account, fg):
    """Items the viewer may see (§2.7, §6)."""
    if can_curate(account, fg):
        return Q(family_group=fg)
    me = account.person_id
    personal = Q(contributor=account) | Q(people=me) | Q(allowed_people=me) | Q(custodian_id=me)
    open_collection = Q(collection__isnull=True) | Q(collection__restricted=False) | Q(collection__allowed_people=me) | Q(collection__curator=account)
    return Q(family_group=fg) & ((Q(restricted=False) & open_collection) | personal)


def visible_items(account, fg):
    return ArchiveItem.objects.filter(archive_q(account, fg), is_archived=False).distinct()


def visible_collections(account, fg):
    qs = ArchiveCollection.objects.filter(family_group=fg, is_archived=False)
    if can_curate(account, fg):
        return qs
    me = account.person_id
    return qs.filter(Q(restricted=False) | Q(allowed_people=me) | Q(curator=account)).distinct()


def create_collection(*, account, fg, name, description="", restricted=False, allowed_people=()) -> ArchiveCollection:
    require_member(account, fg)
    if restricted:
        _require(can_curate(account, fg), "Restricted collections are set up by archive managers.")
    name = _text(name, "Collection name", maximum=255)
    if ArchiveCollection.objects.filter(family_group=fg, name__iexact=name).exists():
        raise ValidationPlatformError("A collection with this name already exists.")
    c = ArchiveCollection.objects.create(family_group=fg, name=name, description=description or "", restricted=bool(restricted), curator=account)
    for pid in allowed_people or []:
        c.allowed_people.add(visible_person(account, fg, pid))
    _audit(account, fg, "archive.collection", f"Collection {name}", "ArchiveCollection", c.id)
    return c


ITEM_FIELDS = ("title", "description", "tags", "date", "date_precision", "date_text", "source", "physical_location",
               "digitisation_status", "interview_date", "subjects", "transcript", "category")


def item_payload(account, fg, i: ArchiveItem, *, full=False) -> dict:
    data = {"id": str(i.id), "category": i.category, "title": i.title, "description": i.description, "tags": i.tags,
            "date": i.date, "date_precision": i.date_precision, "date_text": i.date_text,
            "collection": i.collection.name if i.collection else None, "collection_id": str(i.collection_id) if i.collection_id else None,
            "people": [{"id": str(p.id), "name": p.display_name} for p in i.people.all()],
            "branch": i.branch.name if i.branch else None, "life_event_id": str(i.life_event_id) if i.life_event_id else None,
            "contributor": i.contributor.username if i.contributor else None, "source": i.source,
            "physical_location": i.physical_location, "custodian": i.custodian.display_name if i.custodian else None,
            "digitisation_status": i.digitisation_status, "restricted": i.restricted or bool(i.collection and i.collection.restricted),
            "interview_date": i.interview_date, "subjects": i.subjects,
            "has_file": bool(i.document_id), "downloads_allowed": i.downloads_allowed,
            "pending_restriction": i.restriction_requests.filter(status="pending").exists(),
            "can_edit": i.contributor_id == account.id or can_curate(account, fg),
            "photos": _photos(account, fg, i)}
    if i.document_id:
        data["file_available"] = i.downloads_allowed and can_view_record(account=account, family_group=fg, object_type="Document",
                                                                          object_id=i.document_id)
        data["document_id"] = str(i.document_id) if data["file_available"] else None
    if full:
        data["transcript"] = i.transcript
        data["revisions"] = [{"at": r.created_at, "by": r.actor.username if r.actor else None, "snapshot": r.snapshot}
                             for r in i.revisions.select_related("actor")[:20]]
        data["restriction_requests"] = [{"id": str(r.id), "status": r.status, "reason": r.reason if (can_curate(account, fg) or r.requested_by_id == account.id) else "",
                                         "requested_by": r.requested_by.username if r.requested_by else None}
                                        for r in i.restriction_requests.select_related("requested_by")]
    return data


def _photos(account, fg, record) -> list:
    from .record_photos import photos_payload

    return photos_payload(account, fg, record)


def _item_fields(account, fg, item: ArchiveItem, data: dict):
    if "category" in data:
        if data["category"] not in ARCHIVE_CATEGORIES:
            raise ValidationPlatformError("Unknown archive category.")
        item.category = data["category"]
    if "title" in data:
        item.title = _text(data["title"], "Title", maximum=255)
    for f in ("description", "source", "subjects", "transcript"):
        if f in data:
            setattr(item, f, _text(data[f], f, required=False, maximum=200000))
    for f in ("date", "interview_date"):
        if f in data:
            setattr(item, f, _date(data[f], f))
    if "date_precision" in data:
        item.date_precision = _precision(data["date_precision"])
    for f, mx in (("date_text", 128), ("physical_location", 255)):
        if f in data:
            setattr(item, f, _text(data[f], f, required=False, maximum=mx))
    if "tags" in data:
        tags = data["tags"] if isinstance(data["tags"], list) else str(data["tags"]).split(",")
        item.tags = sorted({t.strip().lower() for t in tags if str(t).strip()})[:30]
    if "digitisation_status" in data:
        if data["digitisation_status"] not in DIGITISATION:
            raise ValidationPlatformError("Unknown digitisation status.")
        item.digitisation_status = data["digitisation_status"]
    if "collection_id" in data:
        cid = data["collection_id"]
        item.collection = visible_collections(account, fg).filter(id=cid).first() if cid and _is_uuid(cid) else None
        if cid and item.collection is None:
            raise ValidationPlatformError("Collection not found.")
    if "branch_id" in data:
        bid = data["branch_id"]
        item.branch = FamilyBranch.objects.filter(id=bid, family_group=fg).first() if bid and _is_uuid(bid) else None
    if "life_event_id" in data:
        lid = data["life_event_id"]
        item.life_event = get_life_event(account, fg, lid) if lid else None
    if "custodian_id" in data:
        item.custodian = visible_person(account, fg, data["custodian_id"]) if data["custodian_id"] else None
    if "document_id" in data:
        did = data["document_id"]
        if did and not can_view_record(account=account, family_group=fg, object_type="Document", object_id=did):
            raise ValidationPlatformError("You can only link a document you can see.")
        item.document_id = did or None
    if "downloads_allowed" in data:
        item.downloads_allowed = bool(data["downloads_allowed"])


@transaction.atomic
def add_item(*, account, fg, data) -> ArchiveItem:
    require_member(account, fg)
    if data.get("category") not in ARCHIVE_CATEGORIES:
        raise ValidationPlatformError("Unknown archive category.")
    item = ArchiveItem(family_group=fg, contributor=account, category=data["category"], title="")
    _item_fields(account, fg, item, {**data, "title": data.get("title")})
    if data.get("restricted"):
        item.restricted = True
    if item.collection and item.collection.restricted and not (can_curate(account, fg) or item.collection.curator_id == account.id
                                                              or item.collection.allowed_people.filter(id=account.person_id).exists()):
        raise PermissionDeniedError("You can't add to that collection.")
    item.save()
    for pid in data.get("people_ids") or []:
        item.people.add(visible_person(account, fg, pid))
    for pid in data.get("allowed_people_ids") or []:
        item.allowed_people.add(visible_person(account, fg, pid))
    _audit(account, fg, "archive.item_added", f"{item.title}", "ArchiveItem", item.id)
    return item


def get_item(account, fg, iid) -> ArchiveItem:
    i = visible_items(account, fg).filter(id=iid).first() if _is_uuid(iid) else None
    if i is None:
        raise PermissionDeniedError("Item not found.")
    return i


@transaction.atomic
def edit_item(*, account, fg, item: ArchiveItem, data) -> ArchiveItem:
    _require(item.contributor_id == account.id or can_curate(account, fg), "Only the contributor or an archive manager can edit this.")
    snapshot = {f: (str(getattr(item, f)) if getattr(item, f) is not None else None) for f in ITEM_FIELDS if f != "transcript"}
    snapshot["transcript_length"] = len(item.transcript or "")
    ArchiveRevision.objects.create(item=item, snapshot=snapshot, actor=account)
    _item_fields(account, fg, item, data)
    if "restricted" in data:
        if not data["restricted"] and item.restriction_requests.filter(status__in=["pending", "upheld"]).exists():
            _require(can_curate(account, fg), "A restriction request stands; an archive manager must decide it.")
        item.restricted = bool(data["restricted"])
    item.save()
    if "people_ids" in data:
        item.people.set([visible_person(account, fg, p) for p in data["people_ids"] or []])
    if "allowed_people_ids" in data:
        item.allowed_people.set([visible_person(account, fg, p) for p in data["allowed_people_ids"] or []])
    _audit(account, fg, "archive.item_edited", f"{item.title}", "ArchiveItem", item.id)
    return item


@transaction.atomic
def request_restriction(*, account, fg, item: ArchiveItem, reason) -> RestrictionRequest:
    """Contributors and the people shown can ask to restrict material (§6). The
    item is restricted at once, to them, its contributor and archive managers."""
    depicted = item.people.filter(id=account.person_id).exists()
    _require(depicted or item.contributor_id == account.id, "Only the contributor or someone it concerns can ask for this.")
    reason = _text(reason, "Reason", minimum=10)
    req = RestrictionRequest.objects.create(item=item, requested_by=account, reason=reason)
    item.restricted = True
    item.save(update_fields=["restricted", "updated_at"])
    item.allowed_people.add(account.person)
    _audit(account, fg, "archive.restriction_requested", f"Restriction requested on {item.title}", "ArchiveItem", item.id)
    _notify_managers(fg, account, "Someone asked to restrict archive material", item.title, perm=PERM_ARCHIVE)
    return req


def decide_restriction(*, account, fg, req: RestrictionRequest, uphold: bool, note="") -> RestrictionRequest:
    _require(can_curate(account, fg))
    if req.status != "pending":
        raise ValidationPlatformError("Already decided.")
    if req.requested_by_id == account.id:
        raise PermissionDeniedError("Someone else must decide your own request.")
    note = _text(note, "Reason", minimum=5)
    req.status, req.decided_by, req.decided_at, req.decision_note = ("upheld" if uphold else "lifted"), account, timezone.now(), note
    req.save()
    if not uphold and not req.item.restriction_requests.filter(status__in=["pending", "upheld"]).exists():
        req.item.restricted = False
        req.item.save(update_fields=["restricted", "updated_at"])
    _audit(account, fg, "archive.restriction_decided", f"Restriction {req.status}", "ArchiveItem", req.item_id, note=note)
    if req.requested_by:
        from apps.platform.notifications.services import create_notification

        create_notification(recipient=req.requested_by, department="D02", family_group=fg,
                            title="Your restriction request was " + req.status, body=note, locked_preview="Family archive update",
                            opens=("ArchiveItem", req.item_id))
    return req


def add_account(*, account, fg, data) -> HistoricalAccount:
    require_member(account, fg)
    person = visible_person(account, fg, data["person_id"]) if data.get("person_id") else None
    event = get_life_event(account, fg, data["life_event_id"]) if data.get("life_event_id") else None
    if not person and not event:
        raise ValidationPlatformError("Say who or what this account is about.")
    a = HistoricalAccount.objects.create(family_group=fg, person=person, life_event=event,
                                         title=_text(data.get("title"), "Title", maximum=255),
                                         text=_text(data.get("text"), "Account", minimum=10, maximum=200000),
                                         source=_text(data.get("source"), "Source", required=False),
                                         narrator=_text(data.get("narrator"), "Narrator", required=False, maximum=255),
                                         contributor=account)
    _audit(account, fg, "history.account_added", a.title, "HistoricalAccount", a.id)
    return a


def get_account(account, fg, aid) -> HistoricalAccount:
    """One story the viewer may see: about a person they may see, or an event they may see."""
    a = HistoricalAccount.objects.filter(id=aid, family_group=fg, is_archived=False).first() if _is_uuid(aid) else None
    if a is None:
        raise PermissionDeniedError("Story not found.")
    if a.person_id:
        visible_person(account, fg, a.person_id)
    if a.life_event_id:
        get_life_event(account, fg, a.life_event_id)
    return a


def accounts_for(account, fg, *, person_id=None, event_id=None) -> list:
    qs = HistoricalAccount.objects.filter(family_group=fg, is_archived=False).select_related("contributor", "person", "life_event").prefetch_related("photos")
    if person_id:
        visible_person(account, fg, person_id)
        qs = qs.filter(person_id=person_id)
    if event_id:
        get_life_event(account, fg, event_id)
        qs = qs.filter(life_event_id=event_id)
    if not person_id and not event_id:
        allowed_events = visible_life_events(account, fg).values("id")
        qs = qs.filter(Q(life_event__isnull=True) | Q(life_event_id__in=allowed_events))
    return [{"id": str(a.id), "title": a.title, "text": a.text, "source": a.source, "narrator": a.narrator,
             "person": a.person.display_name if a.person else None, "life_event": a.life_event.title if a.life_event else None,
             "contributor": a.contributor.username if a.contributor else None, "at": a.created_at,
             "can_edit": a.contributor_id == account.id, "photos": _photos(account, fg, a),
             "notes": [{"kind": n.kind, "text": n.text, "author": n.author.username if n.author else None, "at": n.created_at}
                       for n in a.notes.select_related("author")]} for a in qs[:200]]


def add_account_note(*, account, fg, acc: HistoricalAccount, kind, text) -> HistoricalAccountNote:
    require_member(account, fg)
    if kind not in ("context", "correction"):
        raise ValidationPlatformError("A note is context or a correction.")
    return HistoricalAccountNote.objects.create(account=acc, kind=kind, text=_text(text, "Note", minimum=5), author=account)
