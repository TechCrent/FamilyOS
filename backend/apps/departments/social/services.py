"""D03 Relationships and Social Connections, Stage 2.

Ownership decides access (§2, §18):
  - personal: the owner (by account or, for someone without one, by person)
    and people it is explicitly shared with; representatives act only through
    a D03 DelegatedAuthority scope and never see private notes; family
    administrators get nothing;
  - family and institutional: owned by the family; managed by relationship
    managers (d03.family.manage) or the named responsible person; seen by
    active members unless restricted to managers;
  - business: follow the business workspace's own roles (D06), never the
    personal permissions of whoever created them.
Trusted responsibilities, sensitive records and handover designations have
their own rules below. Nothing here monitors communications: interactions
are logged by hand, and a lack of them means nothing (§11.2).
"""

from __future__ import annotations

import csv
import datetime
import io
import re
from collections import deque

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.platform.audit.services import record_audit
from apps.platform.authz.authority import has_delegated_authority
from apps.platform.authz.record_visibility import can_view_record
from apps.platform.authz.services import has_active_membership, has_permission
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError

from .models import (
    HandoverDesignation,
    InstitutionRepresentative,
    RelationshipEvent,
    RelationshipReminder,
    RelationshipShare,
    ResponsibilityIncident,
    SensitiveAccess,
    SensitiveAccessLog,
    SensitiveRecord,
    SocialInteraction,
    SocialRelationship,
    TrustedResponsibility,
)
from .models_stage2 import CLASSIFICATIONS, HANDOVER_PARTS, RESPONSIBILITY_CATEGORIES, SENSITIVE_CATEGORIES

PERM_FAMILY = "d03.family.manage"
PERM_AUTHORISE = "d03.responsibilities.authorise"
PERM_RELEASE = "d03.handover.release"
SCOPES = {"personal", "family", "institutional", "business"}
STATUSES = {"active", "inactive", "former", "suspended", "deceased", "unknown", "archived"}
KINDS = {"person", "organisation", "family", "institution"}
IMPORTANCE = {"low", "normal", "high"}
PERSONAL_CATEGORIES = ["friend", "childhood_friend", "acquaintance", "mentor", "mentee", "adviser", "professional_associate",
                       "former_colleague", "business_associate", "neighbour", "community_connection", "religious_connection",
                       "social_connection"]
BUSINESS_CATEGORIES = ["business_partner", "supplier", "customer", "contractor", "investor", "consultant", "legal_adviser",
                       "financial_adviser", "accountant", "architect_engineer", "property_professional", "professional_mentor",
                       "former_colleague", "institutional_partner"]
INSTITUTION_TYPES = ["school_university", "religious", "community_association", "traditional_authority", "professional_association",
                     "government_agency", "financial_institution", "healthcare", "ngo_foundation", "club", "charity", "other"]
FAMILY_CATEGORIES = ["family_friend", "connected_family", "community_connection", "traditional_connection", "institution"]
INTERACTION_KINDS = ["call", "message", "email", "letter", "meeting", "visit", "business_engagement", "consultation",
                     "family_engagement", "social_engagement", "gift", "other"]
REMINDER_KINDS = ["follow_up", "call", "visit", "meeting", "birthday", "anniversary", "important_date", "recurring", "custom"]
T = TrustedResponsibility.Status
S = SensitiveRecord.Status
DELEGATION = ("D03", "relationship")


def _perm(account, fg, code) -> bool:
    return has_permission(account=account, family_group=fg, permission_code=code)


def _text(value, name, *, required=True, minimum=0, maximum=10000) -> str:
    s = "" if value is None else str(value).strip()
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
        return datetime.date.fromisoformat(str(value)[:10])
    except ValueError as exc:
        raise ValidationPlatformError(f"{name} must be a date (YYYY-MM-DD).") from exc


def _uuid_ok(v) -> bool:
    import uuid

    try:
        uuid.UUID(str(v))
        return True
    except (ValueError, TypeError):
        return False


def _audit(account, fg, action, summary, obj_type="", obj_id="", **meta):
    record_audit(department="D03", action=action, summary=summary, actor=account, family_group=fg,
                 object_type=obj_type, object_id=str(obj_id), metadata=meta or None)


def _notify(recipient, fg, title, body="", preview="Relationships update", rel=None):
    from apps.platform.notifications.services import create_notification

    if recipient is not None:
        create_notification(recipient=recipient, department="D03", title=title, body=body, family_group=fg, locked_preview=preview,
                            opens=("SocialRelationship", rel.id) if rel is not None else None)


def require_member(account, fg):
    if not has_active_membership(person=account.person, family_group=fg):
        raise PermissionDeniedError("No active membership in this family group.")


# --- access ---------------------------------------------------------------------------------------


def _who(account, fg) -> dict:
    member = has_active_membership(person=account.person, family_group=fg)
    return {"member": member, "manage": member and _perm(account, fg, PERM_FAMILY),
            "authorise": member and _perm(account, fg, PERM_AUTHORISE), "release": member and _perm(account, fg, PERM_RELEASE)}


def _represents(account, rel, action) -> bool:
    if not rel.owner_person_id or rel.owner_person_id == account.person_id or rel.family_group_id is None:
        return False
    return has_delegated_authority(representative_account=account, represented_person=rel.owner_person,
                                   family_group=rel.family_group, department=DELEGATION[0], resource_type=DELEGATION[1], action=action)


def access(account, rel: SocialRelationship, who=None) -> set[str]:
    """Tokens: view, interactions, edit, owner (sharing, handover, private notes), represent."""
    if rel.is_archived and rel.status != "archived":
        return set()
    if rel.scope == "personal":
        if rel.owner_account_id == account.id or (rel.owner_person_id and rel.owner_person_id == account.person_id):
            return {"view", "interactions", "edit", "owner"}
        acts: set[str] = set()
        if _represents(account, rel, "manage"):
            acts |= {"view", "interactions", "edit", "represent"}
        elif _represents(account, rel, "view"):
            acts |= {"view", "interactions", "represent"}
        today = timezone.localdate()
        share = rel.shares.filter(account=account, revoked_at__isnull=True).filter(
            Q(expires_on__isnull=True) | Q(expires_on__gte=today)).first()
        if share:
            acts.add("view")
            if share.include_interactions:
                acts.add("interactions")
        return acts
    fg = rel.family_group
    if rel.scope == "business":
        from apps.departments.businesses.services import actions_for as business_actions

        if rel.business is None:
            return set()
        b = business_actions(account, rel.business)
        acts = set()
        if "read:registry" in b or "manage" in b:
            acts |= {"view", "interactions"}
        if "manage" in b or "edit:registry" in b:
            acts |= {"edit"}
        return acts
    who = who or _who(account, fg)
    if not who["member"]:
        return set()
    involved = rel.responsible_account_id == account.id or rel.associated_people.filter(id=account.person_id).exists()
    if who["manage"] or rel.responsible_account_id == account.id:
        return {"view", "interactions", "edit"}
    if rel.visibility == "family" or involved:
        return {"view", "interactions"}
    return set()


def _require(acts, token, message="You can't do that with this relationship."):
    if token not in acts:
        raise PermissionDeniedError(message if acts else "Relationship not found.")


def get_relationship(account, rid) -> tuple[SocialRelationship, set]:
    rel = SocialRelationship.objects.filter(id=rid).select_related("owner_person", "business", "family_group").first() if _uuid_ok(rid) else None
    acts = access(account, rel) if rel else set()
    if not acts:
        raise PermissionDeniedError("Relationship not found.")
    return rel, acts


def visible_relationships(*, account, family_group=None, include_archived=False):
    """Every relationship this account may see. Personal records outside a
    family context still follow the owner/share rules."""
    today = timezone.localdate()
    shared = RelationshipShare.objects.filter(account=account, revoked_at__isnull=True).filter(
        Q(expires_on__isnull=True) | Q(expires_on__gte=today)).values("relationship_id")
    q = Q(scope="personal") & (Q(owner_account=account) | Q(owner_person_id=account.person_id) | Q(id__in=shared))
    if family_group is not None:
        who = _who(account, family_group)
        if who["member"]:
            fam = Q(family_group=family_group, scope__in=["family", "institutional"])
            if not who["manage"]:
                fam &= Q(visibility="family") | Q(responsible_account=account) | Q(associated_people=account.person_id)
            q |= fam
            # Representatives: personal records of people this account may represent.
            from apps.platform.authz.models import DelegatedAuthority

            represented = DelegatedAuthority.objects.filter(family_group=family_group, representative=account.person,
                                                            status="approved").values_list("represented_id", flat=True)
            rep_ids = [r.id for r in SocialRelationship.objects.filter(scope="personal", family_group=family_group,
                                                                          owner_person_id__in=list(represented))
                       if _represents(account, r, "view") or _represents(account, r, "manage")]
            if rep_ids:
                q |= Q(id__in=rep_ids)
            from apps.departments.businesses.models import Business
            from apps.departments.businesses.services import actions_for as business_actions

            biz = [b.id for b in Business.objects.filter(family_group=family_group, is_archived=False)
                   if {"read:registry", "manage"} & business_actions(account, b)]
            if biz:
                q |= Q(scope="business", business_id__in=biz)
    qs = SocialRelationship.objects.filter(q)
    if not include_archived:
        qs = qs.filter(is_archived=False)
    return qs.distinct()


# --- relationships --------------------------------------------------------------------------------


def _event(rel, account, action, changes=None, note="", on_behalf_of=None):
    RelationshipEvent.objects.create(relationship=rel, actor=account, action=action, changes=changes or {}, note=note or "",
                                     on_behalf_of=on_behalf_of)


def _norm(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (name or "").lower()).strip()


def duplicates(*, owner_q: Q, counterpart_name, counterpart_person=None, category="", exclude=None):
    qs = SocialRelationship.objects.filter(owner_q, is_archived=False)
    if exclude:
        qs = qs.exclude(id=exclude)
    if category:
        qs = qs.filter(relationship_category=category)
    n = _norm(counterpart_name)
    return [r for r in qs if (counterpart_person and r.counterpart_person_id == counterpart_person.id) or _norm(r.counterpart_name) == n]


@transaction.atomic
def create_relationship(*, account, fg, data: dict) -> SocialRelationship:
    require_member(account, fg)
    scope = data.get("scope") or "personal"
    if scope not in SCOPES:
        raise ValidationPlatformError("Ownership is personal, family, institutional or business.")
    name = _text(data.get("counterpart_name"), "Name", maximum=255)
    category = _text(data.get("relationship_category"), "Category", maximum=64).lower().replace(" ", "_")
    kind = data.get("counterpart_kind") or ("institution" if scope == "institutional" else "person")
    if kind not in KINDS:
        raise ValidationPlatformError("Unknown kind of connection.")
    owner_account, owner_person, business, on_behalf = None, None, None, None
    if scope == "personal":
        target = data.get("on_behalf_of")
        if target and str(target) != str(account.person_id):
            from apps.platform.identity.models import Person

            owner_person = Person.objects.filter(id=target).first() if _uuid_ok(target) else None
            probe = SocialRelationship(scope="personal", owner_person=owner_person, family_group=fg)
            if owner_person is None or not _represents(account, probe, "manage"):
                raise PermissionDeniedError("You aren't authorised to manage relationships for this person.")
            owner_account = getattr(owner_person, "account", None)
            on_behalf = owner_person
        else:
            owner_account, owner_person = account, account.person
        owner_q = Q(scope="personal", owner_person=owner_person)
    elif scope == "business":
        from apps.departments.businesses.models import Business
        from apps.departments.businesses.services import actions_for as business_actions

        business = Business.objects.filter(id=data.get("business_id"), family_group=fg).first() if _uuid_ok(data.get("business_id")) else None
        if business is None or not ({"manage", "edit:registry"} & business_actions(account, business)):
            raise PermissionDeniedError("Business relationships are kept by that business's authorised people.")
        owner_q = Q(scope="business", business=business)
    else:
        if not _perm(account, fg, PERM_FAMILY):
            raise PermissionDeniedError("Family and institutional relationships are kept by relationship managers.")
        owner_q = Q(scope=scope, family_group=fg)
    counterpart_person = None
    if data.get("counterpart_person_id"):
        from apps.departments.families.services import visible_person

        counterpart_person = visible_person(account, fg, data["counterpart_person_id"])
    if not data.get("confirm_duplicate"):
        dupes = duplicates(owner_q=owner_q, counterpart_name=name, counterpart_person=counterpart_person, category=category)
        if dupes:
            err = ValidationPlatformError(f"{name} is already recorded as {category.replace('_', ' ')}. Confirm to add another record.")
            err.code = "possible_duplicate"
            raise err
    status = data.get("status") or "active"
    if status not in STATUSES:
        raise ValidationPlatformError("Unknown status.")
    importance = data.get("importance") or "normal"
    if importance not in IMPORTANCE:
        raise ValidationPlatformError("Importance is low, normal or high.")
    visibility = data.get("visibility") or ("family" if scope in ("family", "institutional") else "family")
    if visibility not in ("family", "managers"):
        raise ValidationPlatformError("Visibility is family or managers.")
    rel = SocialRelationship.objects.create(
        owner_account=owner_account, owner_person=owner_person, scope=scope, family_group=fg, business=business,
        created_by=account, counterpart_person=counterpart_person, counterpart_name=name, relationship_category=category,
        counterpart_kind=kind, description=_text(data.get("description"), "Description", required=False),
        institution_type=_text(data.get("institution_type"), "Institution type", required=False, maximum=64),
        location=_text(data.get("location"), "Location", required=False, maximum=255),
        website=_text(data.get("website"), "Website", required=False, maximum=255),
        origin=_text(data.get("origin"), "Origin", required=False), start_date=_date(data.get("start_date"), "Start date"),
        status=status, importance=importance, source=_text(data.get("source"), "Source", required=False),
        private_notes=_text(data.get("private_notes"), "Private notes", required=False) if scope == "personal" and not on_behalf else "",
        sensitivity="sensitive" if data.get("sensitivity") == "sensitive" else "normal", visibility=visibility,
        responsible_account=account if scope in ("family", "institutional", "business") else None)
    for pid in data.get("associated_people_ids") or []:
        from apps.departments.families.services import visible_person

        rel.associated_people.add(visible_person(account, fg, pid))
    _event(rel, account, "created", {"scope": scope, "category": category}, on_behalf_of=on_behalf)
    _audit(account, fg, "relationship.created", f"{scope} relationship recorded", "SocialRelationship", rel.id,
           on_behalf_of=str(on_behalf.id) if on_behalf else None)
    return rel


EDITABLE = ("counterpart_name", "relationship_category", "description", "counterpart_kind", "institution_type", "location",
            "website", "origin", "start_date", "end_date", "status", "importance", "source", "visibility", "private_notes")


@transaction.atomic
def update_relationship(*, account, rel, acts, data, note="") -> SocialRelationship:
    _require(acts, "edit")
    changes = {}
    for f in EDITABLE:
        if f not in data:
            continue
        v = data[f]
        if f == "private_notes":
            if "owner" not in acts:
                raise PermissionDeniedError("Only the owner keeps private notes.")
            v = _text(v, "Private notes", required=False)
        elif f in ("start_date", "end_date"):
            v = _date(v, f)
        elif f == "status":
            if v not in STATUSES:
                raise ValidationPlatformError("Unknown status.")
        elif f == "importance":
            if v not in IMPORTANCE:
                raise ValidationPlatformError("Importance is low, normal or high.")
        elif f == "visibility":
            if v not in ("family", "managers"):
                raise ValidationPlatformError("Visibility is family or managers.")
        elif f == "counterpart_kind":
            if v not in KINDS:
                raise ValidationPlatformError("Unknown kind.")
        elif f == "relationship_category":
            v = _text(v, "Category", maximum=64).lower().replace(" ", "_")
        elif f == "counterpart_name":
            v = _text(v, "Name", maximum=255)
        else:
            v = _text(v, f, required=False)
        old = getattr(rel, f)
        if old != v:
            changes[f] = [str(old) if f != "private_notes" else "…", str(v) if f != "private_notes" else "…"]
            setattr(rel, f, v)
    if rel.end_date and rel.start_date and rel.end_date < rel.start_date:
        raise ValidationPlatformError("The end date is before the start date.")
    if "status" in changes:
        old, new = changes["status"]
        if new in ("former", "inactive") and not rel.end_date:
            rel.end_date = timezone.localdate()
        if new == "active" and old in ("former", "inactive", "archived"):
            rel.end_date = None
            changes["re_established"] = True
        rel.is_archived = new == "archived"
    rel.save()
    if changes:
        on_behalf = rel.owner_person if "represent" in acts else None
        _event(rel, account, "updated", changes, note, on_behalf_of=on_behalf)
        _audit(account, rel.family_group, "relationship.updated", "Relationship updated", "SocialRelationship", rel.id,
               fields=sorted(changes))
    return rel


def share(*, account, rel, acts, with_account, include_interactions=False, expires_on=None) -> RelationshipShare:
    _require(acts, "owner", "Only the owner can share a personal relationship.")
    if rel.scope != "personal":
        raise ValidationPlatformError("Family and business relationships follow their own permissions.")
    if with_account is None or with_account.id == account.id:
        raise ValidationPlatformError("Choose someone else to share with.")
    if rel.family_group and not has_active_membership(person=with_account.person, family_group=rel.family_group):
        raise ValidationPlatformError("You can only share with members of your family.")
    sh, created = RelationshipShare.objects.update_or_create(
        relationship=rel, account=with_account, revoked_at=None,
        defaults={"include_interactions": bool(include_interactions), "expires_on": _date(expires_on, "Expiry"), "granted_by": account})
    _event(rel, account, "shared", {"with": with_account.username, "interactions": bool(include_interactions)})
    _audit(account, rel.family_group, "relationship.shared", "Relationship shared", "SocialRelationship", rel.id, to=with_account.username)
    _notify(with_account, rel.family_group, "A relationship record was shared with you", rel=rel)
    return sh


def unshare(*, account, rel, acts, share_id) -> None:
    _require(acts, "owner")
    sh = rel.shares.filter(id=share_id, revoked_at__isnull=True).first() if _uuid_ok(share_id) else None
    if sh is None:
        raise ValidationPlatformError("No such share.")
    sh.revoked_at = timezone.now()
    sh.save(update_fields=["revoked_at", "updated_at"])
    _event(rel, account, "unshared", {"with": sh.account.username})
    _audit(account, rel.family_group, "relationship.unshared", "Sharing revoked", "SocialRelationship", rel.id)


@transaction.atomic
def merge_duplicates(*, account, keep, keep_acts, dup, dup_acts, reason) -> SocialRelationship:
    """The owner folds a duplicate record into another; history is kept (§16.3)."""
    _require(keep_acts, "edit")
    _require(dup_acts, "edit")
    if keep.id == dup.id:
        raise ValidationPlatformError("Pick two different records.")
    same_owner = (keep.scope == dup.scope and keep.owner_person_id == dup.owner_person_id and keep.business_id == dup.business_id
                  and keep.family_group_id == dup.family_group_id)
    if not same_owner:
        raise ValidationPlatformError("Only records with the same owner can be merged.")
    reason = _text(reason, "Reason", minimum=5)
    SocialInteraction.objects.filter(relationship=dup).update(relationship=keep)
    RelationshipReminder.objects.filter(relationship=dup).update(relationship=keep)
    InstitutionRepresentative.objects.filter(relationship=dup).update(relationship=keep)
    for sh in dup.shares.filter(revoked_at__isnull=True):
        if not keep.shares.filter(account=sh.account, revoked_at__isnull=True).exists():
            sh.relationship = keep
            sh.save()
    for e in dup.events.all():
        e.relationship = keep
        e.save()
    dup.is_archived, dup.status = True, "archived"
    dup.metadata = {**(dup.metadata or {}), "merged_into": str(keep.id)}
    dup.save()
    _event(keep, account, "merged", {"from": str(dup.id), "name": dup.counterpart_name}, reason)
    return keep


def payload(account, rel, acts, *, full=False) -> dict:
    data = {"id": str(rel.id), "scope": rel.scope, "counterpart_name": rel.counterpart_name, "counterpart_kind": rel.counterpart_kind,
            "relationship_category": rel.relationship_category, "description": rel.description, "status": rel.status,
            "importance": rel.importance, "verification_status": rel.verification_status, "location": rel.location,
            "start_date": rel.start_date, "end_date": rel.end_date, "sensitivity": rel.sensitivity,
            "owner": (rel.owner_person.display_name if rel.owner_person else None) if rel.scope == "personal" else
            (rel.business.name if rel.business else "Family"),
            "is_owner": "owner" in acts, "can_edit": "edit" in acts, "representing": "represent" in acts,
            "counterpart_person_id": str(rel.counterpart_person_id) if rel.counterpart_person_id else None,
            "business_id": str(rel.business_id) if rel.business_id else None, "institution_type": rel.institution_type,
            "visibility": rel.visibility, "responsible": rel.responsible_account.username if rel.responsible_account else None}
    if full:
        data.update({"origin": rel.origin, "source": rel.source, "website": rel.website,
                     "associated_people": [{"id": str(p.id), "name": p.display_name} for p in rel.associated_people.all()],
                     "representatives": [{"id": str(r.id), "name": r.name, "role": r.role, "starts_on": r.starts_on, "ends_on": r.ends_on}
                                         for r in rel.representatives.all()],
                     "history": [{"at": e.created_at, "by": e.actor.username if e.actor else None, "action": e.action, "changes": e.changes,
                                  "note": e.note, "on_behalf_of": e.on_behalf_of.display_name if e.on_behalf_of else None}
                                 for e in rel.events.select_related("actor", "on_behalf_of")],
                     "reminders": [reminder_payload(r) for r in rel.reminders.filter(cancelled=False)] if "interactions" in acts else [],
                     "interactions": [interaction_payload(account, i) for i in rel.interactions.filter(is_archived=False).order_by("-occurred_on", "-created_at")]
                     if "interactions" in acts else []})
        if "owner" in acts:
            data["private_notes"] = rel.private_notes
            data["shares"] = [{"id": str(s.id), "with": s.account.username, "include_interactions": s.include_interactions,
                               "expires_on": s.expires_on} for s in rel.shares.filter(revoked_at__isnull=True).select_related("account")]
            data["handovers"] = [handover_payload(h, owner_view=True) for h in rel.handovers.exclude(status="cancelled")]
    return data


# --- representatives ------------------------------------------------------------------------------


def add_representative(*, account, rel, acts, name, role="", person_id=None, starts_on=None, replaces_id=None) -> InstitutionRepresentative:
    _require(acts, "edit")
    if rel.counterpart_kind == "person":
        raise ValidationPlatformError("Representatives are for organisations, institutions and families.")
    person = None
    if person_id:
        from apps.departments.families.services import visible_person

        person = visible_person(account, rel.family_group, person_id)
    start = _date(starts_on, "Start") or timezone.localdate()
    if replaces_id:
        old = rel.representatives.filter(id=replaces_id, ends_on__isnull=True).first() if _uuid_ok(replaces_id) else None
        if old is None:
            raise ValidationPlatformError("No current representative to replace.")
        old.ends_on = start
        old.save(update_fields=["ends_on", "updated_at"])
    r = InstitutionRepresentative.objects.create(relationship=rel, name=_text(name, "Name", maximum=255), person=person,
                                                 role=_text(role, "Role", required=False, maximum=128), starts_on=start, recorded_by=account)
    _event(rel, account, "representative", {"added": r.name, "replaced": str(replaces_id) if replaces_id else None})
    return r


# --- interactions ---------------------------------------------------------------------------------


def interaction_payload(account, i: SocialInteraction) -> dict:
    return {"id": str(i.id), "title": i.title, "kind": i.kind, "occurred_on": i.occurred_on, "channel": i.channel,
            "participants": i.participants, "purpose": i.purpose, "summary": i.summary, "outcome": i.outcome,
            "follow_up": i.follow_up, "follow_up_task_id": str(i.follow_up_task_id) if i.follow_up_task_id else None,
            "recorded_by": i.recorded_by.username, "mine": i.recorded_by_id == account.id,
            "private_note": i.private_note if i.recorded_by_id == account.id else None,
            "corrected": bool((i.metadata or {}).get("corrections"))}


@transaction.atomic
def log_interaction(*, account, rel, acts=None, summary="", occurred_on=None, data=None) -> SocialInteraction:
    acts = acts if acts is not None else access(account, rel)
    if "edit" not in acts:
        raise PermissionDeniedError("Only people who keep this relationship may log interactions.")
    data = data or {}
    kind = data.get("kind") or "other"
    if kind not in INTERACTION_KINDS:
        raise ValidationPlatformError("Unknown interaction type.")
    docs = []
    for d in data.get("document_ids") or []:
        if not rel.family_group or not can_view_record(account=account, family_group=rel.family_group, object_type="Document", object_id=d):
            raise ValidationPlatformError("You can only attach documents you can see.")
        docs.append(str(d))
    i = SocialInteraction.objects.create(
        relationship=rel, recorded_by=account, summary=_text(summary or data.get("summary"), "Summary"),
        occurred_on=_date(occurred_on or data.get("occurred_on"), "Date") or timezone.localdate(),
        title=_text(data.get("title"), "Title", required=False, maximum=255), kind=kind,
        channel=_text(data.get("channel"), "Channel", required=False, maximum=255),
        participants=_text(data.get("participants"), "Participants", required=False),
        purpose=_text(data.get("purpose"), "Purpose", required=False), outcome=_text(data.get("outcome"), "Outcome", required=False),
        follow_up=_text(data.get("follow_up"), "Follow-up", required=False),
        private_note=_text(data.get("private_note"), "Private note", required=False), document_ids=docs)
    if data.get("create_task") and i.follow_up and rel.family_group:
        from apps.departments.tasks.services import create_task

        task = create_task(account=account, family_group=rel.family_group, title=f"Follow up: {rel.counterpart_name}"[:255],
                           description=i.follow_up, assignee=account, due_date=_date(data.get("follow_up_due"), "Due date"),
                           originating_department="D03", source_object_type="SocialInteraction", source_object_id=str(i.id))
        i.follow_up_task_id = task.id
        i.save(update_fields=["follow_up_task_id", "updated_at"])
    _event(rel, account, "interaction_logged", {"kind": kind}, on_behalf_of=rel.owner_person if "represent" in acts else None)
    return i


def correct_interaction(*, account, interaction, data) -> SocialInteraction:
    if interaction.recorded_by_id != account.id:
        raise PermissionDeniedError("Only whoever logged it can correct it.")
    changes = {}
    for f in ("title", "summary", "outcome", "follow_up", "private_note", "participants", "purpose"):
        if f in data and getattr(interaction, f) != (data[f] or ""):
            changes[f] = getattr(interaction, f) if f != "private_note" else "…"
            setattr(interaction, f, _text(data[f], f, required=f == "summary"))
    if changes:
        meta = dict(interaction.metadata or {})
        meta.setdefault("corrections", []).append({"at": timezone.now().isoformat(), "before": changes})
        interaction.metadata = meta
        interaction.save()
    return interaction


def timeline(account, fg, *, person_id=None) -> list:
    """All interactions the viewer may see, newest first (optionally about one person)."""
    rels = [r for r in visible_relationships(account=account, family_group=fg) if "interactions" in access(account, r)]
    if person_id:
        rels = [r for r in rels if str(r.counterpart_person_id) == str(person_id) or r.associated_people.filter(id=person_id).exists()]
    out = []
    for i in SocialInteraction.objects.filter(relationship__in=rels, is_archived=False).select_related("relationship", "recorded_by").order_by(
            "-occurred_on", "-created_at")[:300]:
        out.append({**interaction_payload(account, i), "relationship_id": str(i.relationship_id), "with": i.relationship.counterpart_name})
    return out


# --- reminders ------------------------------------------------------------------------------------


def reminder_payload(r: RelationshipReminder) -> dict:
    today = timezone.localdate()
    return {"id": str(r.id), "title": r.title, "kind": r.kind, "due_on": r.due_on, "repeat": r.repeat,
            "assigned_to": r.assigned_to.username if r.assigned_to else None, "completed": bool(r.completed_at),
            "overdue": not r.completed_at and r.due_on < today, "with": r.relationship.counterpart_name,
            "relationship_id": str(r.relationship_id)}


def add_reminder(*, account, rel, acts, title, due_on, kind="follow_up", repeat="none", assigned_to=None) -> RelationshipReminder:
    _require(acts, "edit")
    if kind not in REMINDER_KINDS:
        raise ValidationPlatformError("Unknown reminder type.")
    if repeat not in ("none", "weekly", "monthly", "yearly"):
        raise ValidationPlatformError("Repeat is none, weekly, monthly or yearly.")
    due = _date(due_on, "Due date")
    if due is None:
        raise ValidationPlatformError("Due date is required.")
    target = assigned_to or account
    if target.id != account.id and "view" not in access(target, rel):
        raise ValidationPlatformError("Reminders can only go to someone who can see this relationship.")
    return RelationshipReminder.objects.create(relationship=rel, created_by=account, assigned_to=target,
                                               title=_text(title, "Title", maximum=255), kind=kind, due_on=due, repeat=repeat)


def _next(d: datetime.date, repeat: str) -> datetime.date:
    if repeat == "weekly":
        return d + datetime.timedelta(days=7)
    if repeat == "monthly":
        y, m = (d.year + (d.month // 12), d.month % 12 + 1)
        import calendar

        return d.replace(year=y, month=m, day=min(d.day, calendar.monthrange(y, m)[1]))
    if repeat == "yearly":
        try:
            return d.replace(year=d.year + 1)
        except ValueError:
            return d.replace(year=d.year + 1, day=28)
    return d


def complete_reminder(*, account, reminder) -> RelationshipReminder:
    if account.id not in (reminder.assigned_to_id, reminder.created_by_id) and "edit" not in access(account, reminder.relationship):
        raise PermissionDeniedError("Not your reminder.")
    reminder.completed_at = timezone.now()
    reminder.save(update_fields=["completed_at", "updated_at"])
    if reminder.repeat != "none":
        RelationshipReminder.objects.create(relationship=reminder.relationship, created_by=reminder.created_by,
                                            assigned_to=reminder.assigned_to, title=reminder.title, kind=reminder.kind,
                                            due_on=_next(reminder.due_on, reminder.repeat), repeat=reminder.repeat)
    return reminder


def my_reminders(account) -> list:
    qs = RelationshipReminder.objects.filter(assigned_to=account, completed_at__isnull=True, cancelled=False).select_related("relationship")
    return [reminder_payload(r) for r in qs if access(account, r.relationship)][:100]


# --- trusted responsibilities ---------------------------------------------------------------------


def _resp_log(r, account, action, note=""):
    r.history = [*r.history, {"at": timezone.now().isoformat(), "by": account.username if account else "system", "action": action, "note": note}]


def resp_access(account, r: TrustedResponsibility, who=None) -> set:
    who = who or _who(account, r.family_group)
    if not who["member"]:
        return set()
    acts = set()
    if r.responsible_account_id == account.id:
        acts |= {"view", "responsible"}
    if r.proposed_by_id == account.id:
        acts |= {"view", "proposer"}
    if r.personal and r.proposed_by_id == account.id:
        acts |= {"authorise"}
    # Nobody authorises a family responsibility they proposed themselves.
    if who["authorise"] and not r.personal and account.id not in (r.responsible_account_id, r.proposed_by_id):
        acts |= {"view", "authorise"}
    if r.parent_id and r.parent.responsible_account_id == account.id:
        acts |= {"view"}
    return acts


def resp_payload(account, r, acts) -> dict:
    today = timezone.localdate()
    return {"id": str(r.id), "reference": r.reference, "category": r.category, "custom_label": r.custom_label, "scope": r.scope,
            "responsible": r.responsible_account.username if r.responsible_account else r.responsible_name,
            "related": r.related_label, "related_type": r.related_type, "personal": r.personal, "status": r.status,
            "starts_on": r.starts_on, "expires_on": r.expires_on, "review_on": r.review_on, "conditions": r.conditions,
            "requires_acceptance": r.requires_acceptance, "accepted": bool(r.accepted_at), "may_delegate": r.may_delegate,
            "proposed_by": r.proposed_by.username if r.proposed_by else None,
            "authorised_by": r.authorised_by.username if r.authorised_by else None,
            "expiring": bool(r.expires_on and r.status == T.ACTIVE and r.expires_on <= today + datetime.timedelta(days=14)),
            "completion_notes": r.completion_notes, "history": r.history, "parent": r.parent.reference if r.parent else None,
            "incidents": [{"at": i.created_at, "by": i.reported_by.username if i.reported_by else None, "description": i.description}
                          for i in r.incidents.select_related("reported_by")],
            "actions": sorted(acts), "not_legal_authority": True}


def _reference(fg) -> str:
    n = TrustedResponsibility.objects.filter(family_group=fg).count() + 1
    return f"TR-{n:04d}"


@transaction.atomic
def propose_responsibility(*, account, fg, data, parent=None) -> TrustedResponsibility:
    require_member(account, fg)
    category = data.get("category")
    if category not in RESPONSIBILITY_CATEGORIES:
        raise ValidationPlatformError("Unknown responsibility category.")
    if category == "other" and not (data.get("custom_label") or "").strip():
        raise ValidationPlatformError("Name the responsibility.")
    from apps.platform.identity.models import UserAccount

    responsible = UserAccount.objects.filter(username=data.get("responsible_username") or "").first() if data.get("responsible_username") else None
    if responsible is not None and not has_active_membership(person=responsible.person, family_group=fg):
        raise ValidationPlatformError("The responsible person must be a family member, or give an outside name instead.")
    external = _text(data.get("responsible_name"), "Responsible name", required=False, maximum=255)
    if not responsible and not external:
        raise ValidationPlatformError("Say who is responsible.")
    start, expires, review = (_date(data.get(k), k) for k in ("starts_on", "expires_on", "review_on"))
    if expires and start and expires < start:
        raise ValidationPlatformError("It expires before it starts.")
    evidence = data.get("evidence_document_id") or None
    if evidence and not can_view_record(account=account, family_group=fg, object_type="Document", object_id=evidence):
        raise ValidationPlatformError("You can only attach a document you can see.")
    rel = None
    if data.get("relationship_id"):
        rel, racts = get_relationship(account, data["relationship_id"])
    personal = bool(data.get("personal"))
    r = TrustedResponsibility.objects.create(
        family_group=fg, reference=_reference(fg), category=category, custom_label=_text(data.get("custom_label"), "Label", required=False, maximum=128),
        scope=_text(data.get("scope"), "Exact scope", minimum=10), responsible_account=responsible, responsible_name=external if not responsible else "",
        relationship=rel, related_type=_text(data.get("related_type"), "Related type", required=False, maximum=32),
        related_id=_text(data.get("related_id"), "Related id", required=False, maximum=64),
        related_label=_text(data.get("related_label"), "Related to", required=False, maximum=255), personal=personal,
        proposed_by=account, starts_on=start, expires_on=expires, review_on=review,
        conditions=_text(data.get("conditions"), "Conditions", required=False), evidence_document_id=evidence,
        requires_acceptance=bool(responsible) and data.get("requires_acceptance", True) is not False,
        may_delegate=bool(data.get("may_delegate")), parent=parent)
    _resp_log(r, account, "proposed")
    r.save(update_fields=["history"])
    _audit(account, fg, "responsibility.proposed", f"{r.reference} proposed", "TrustedResponsibility", r.id)
    if not personal:
        _notify_perm(fg, account, PERM_AUTHORISE, "A trusted responsibility needs authorisation", r.reference, exclude=responsible)
    return r


def _notify_perm(fg, actor, perm, title, body, exclude=None):
    from apps.platform.authz.models import DirectPermissionGrant, RoleAssignment

    accounts = {ra.account for ra in RoleAssignment.objects.filter(family_group=fg, is_archived=False, role__permissions__code=perm).select_related("account")}
    accounts |= {g.account for g in DirectPermissionGrant.objects.filter(family_group=fg, is_archived=False, permission__code=perm).select_related("account")}
    for a in accounts:
        if a.id != getattr(actor, "id", None) and (exclude is None or a.id != exclude.id) and _perm(a, fg, perm):
            _notify(a, fg, title, body)


@transaction.atomic
def act_responsibility(*, account, r: TrustedResponsibility, action: str, data: dict) -> TrustedResponsibility:
    acts = resp_access(account, r)
    if not acts:
        raise PermissionDeniedError("Responsibility not found.")
    fg = r.family_group
    note = ""
    if action == "authorise":
        if "authorise" not in acts:
            raise PermissionDeniedError("You can't authorise this.")
        if r.status != T.PROPOSED:
            raise ValidationPlatformError("Only a proposed responsibility can be authorised.")
        if r.responsible_account_id == account.id:
            raise PermissionDeniedError("You can't authorise a responsibility given to you.")
        r.authorised_by, r.authorised_at = account, timezone.now()
        r.status = T.AUTHORISED if r.requires_acceptance else T.ACTIVE
        _notify(r.responsible_account, fg, "You've been asked to take on a responsibility", r.reference)
    elif action == "accept":
        if "responsible" not in acts or r.status != T.AUTHORISED:
            raise ValidationPlatformError("There's nothing to accept.")
        r.accepted_at, r.status = timezone.now(), T.ACTIVE
        _notify(r.authorised_by, fg, "A responsibility was accepted", r.reference)
    elif action == "decline":
        if "responsible" not in acts or r.status not in (T.AUTHORISED, T.PROPOSED):
            raise ValidationPlatformError("There's nothing to decline.")
        note = _text(data.get("note"), "Reason", minimum=3)
        r.status = T.DECLINED
        _notify(r.authorised_by or r.proposed_by, fg, "A responsibility was declined", r.reference)
    elif action in ("revoke", "review", "renew", "reassign"):
        if "authorise" not in acts:
            raise PermissionDeniedError("Only an authoriser can do this.")
        if action == "revoke":
            if r.status in (T.REVOKED, T.COMPLETED, T.EXPIRED, T.DECLINED, T.REASSIGNED):
                raise ValidationPlatformError("This responsibility has already ended.")
            note = _text(data.get("note"), "Reason", minimum=5)
            r.status = T.REVOKED
            _notify(r.responsible_account, fg, "A responsibility of yours was revoked", r.reference)
        elif action == "review":
            if r.status not in (T.ACTIVE, T.UNDER_REVIEW):
                raise ValidationPlatformError("Only an active responsibility can be reviewed.")
            outcome = data.get("outcome")
            if outcome == "start":
                r.status = T.UNDER_REVIEW
            elif outcome == "continue":
                r.status, r.review_on = T.ACTIVE, _date(data.get("next_review"), "Next review")
            else:
                raise ValidationPlatformError("Review outcome is start or continue.")
            note = data.get("note") or ""
        elif action == "renew":
            if r.status not in (T.ACTIVE, T.UNDER_REVIEW, T.EXPIRED):
                raise ValidationPlatformError("Only an active or expired responsibility can be renewed.")
            new_exp = _date(data.get("expires_on"), "New expiry")
            if not new_exp or new_exp <= timezone.localdate():
                raise ValidationPlatformError("Give a future expiry date.")
            r.expires_on, r.status, r.expiry_warned_on = new_exp, T.ACTIVE, None
            note = f"renewed to {new_exp}"
        else:
            if r.status not in (T.ACTIVE, T.UNDER_REVIEW, T.AUTHORISED):
                raise ValidationPlatformError("Only a current responsibility can be reassigned.")
            from apps.platform.identity.models import UserAccount

            to = UserAccount.objects.filter(username=data.get("responsible_username") or "").first()
            if to is None or to.id == account.id:
                raise ValidationPlatformError("Choose someone else to take it on.")
            new = propose_responsibility(account=account, fg=fg, data={
                "category": r.category, "custom_label": r.custom_label, "scope": r.scope, "responsible_username": to.username,
                "related_type": r.related_type, "related_id": r.related_id, "related_label": r.related_label,
                "starts_on": timezone.localdate(), "expires_on": r.expires_on, "review_on": r.review_on, "conditions": r.conditions,
                "may_delegate": r.may_delegate})
            act_responsibility(account=account, r=new, action="authorise", data={})
            r.status, r.replaced_by = T.REASSIGNED, new
            note = f"reassigned to {to.username} ({new.reference})"
            _notify(r.responsible_account, fg, "A responsibility was passed to someone else", r.reference)
    elif action == "complete":
        if not ({"responsible", "authorise"} & acts) or r.status not in (T.ACTIVE, T.UNDER_REVIEW):
            raise ValidationPlatformError("Only an active responsibility can be completed.")
        r.completion_notes = _text(data.get("note"), "Completion notes", minimum=5)
        r.status = T.COMPLETED
        note = r.completion_notes
    elif action == "incident":
        if not ({"responsible", "authorise", "proposer"} & acts):
            raise PermissionDeniedError("You can't report on this.")
        ResponsibilityIncident.objects.create(responsibility=r, reported_by=account,
                                              description=_text(data.get("description"), "Description", minimum=10))
        if r.authorised_by and r.authorised_by_id != account.id:
            _notify(r.authorised_by, fg, "An incident was reported on a responsibility", r.reference)
        note = "incident reported"
    elif action == "delegate":
        if "responsible" not in acts or not r.may_delegate or r.status != T.ACTIVE:
            raise PermissionDeniedError("This responsibility can't be delegated.")
        child = propose_responsibility(account=account, fg=fg, parent=r, data={
            "category": r.category, "custom_label": r.custom_label, "scope": _text(data.get("scope"), "Scope delegated", minimum=10),
            "responsible_username": data.get("responsible_username"), "related_type": r.related_type, "related_id": r.related_id,
            "related_label": r.related_label, "expires_on": min(filter(None, [r.expires_on, _date(data.get("expires_on"), "Expiry")]), default=None),
            "personal": False})
        note = f"delegated as {child.reference}"
    else:
        raise ValidationPlatformError("Unknown action.")
    _resp_log(r, account, action, note)
    r.save()
    _audit(account, fg, f"responsibility.{action}", f"{r.reference} {action}", "TrustedResponsibility", r.id)
    return r


def responsibilities_for(account, fg) -> list:
    who = _who(account, fg)
    qs = TrustedResponsibility.objects.filter(family_group=fg, is_archived=False).select_related(
        "responsible_account", "proposed_by", "authorised_by", "parent")
    if not who["authorise"]:
        qs = qs.filter(Q(responsible_account=account) | Q(proposed_by=account) | Q(parent__responsible_account=account))
    return [resp_payload(account, r, resp_access(account, r, who)) for r in qs[:300] if resp_access(account, r, who)]


# --- sensitive records ----------------------------------------------------------------------------


def sensitive_access(account, rec: SensitiveRecord) -> set:
    if not has_active_membership(person=account.person, family_group=rec.family_group):
        return set()
    if rec.created_by_id == account.id:
        return {"view", "edit", "grant", "export"}
    a = rec.access.filter(account=account, revoked_at__isnull=True).first()
    if a is None:
        return set()
    acts = {"view"}
    if a.can_edit:
        acts.add("edit")
    if a.can_review:
        acts.add("review")
    if a.can_export:
        acts.add("export")
    return acts


def _log_access(rec, account, action):
    SensitiveAccessLog.objects.create(record=rec, account=account, action=action)


def get_sensitive(account, rid, action="viewed") -> tuple[SensitiveRecord, set]:
    rec = SensitiveRecord.objects.filter(id=rid).first() if _uuid_ok(rid) else None
    acts = sensitive_access(account, rec) if rec else set()
    if not acts:
        raise PermissionDeniedError("Not found.")
    _log_access(rec, account, action)
    return rec, acts


def _sens_hist(rec, account, action, note=""):
    rec.history = [*rec.history, {"at": timezone.now().isoformat(), "by": account.username, "action": action, "note": note}]


@transaction.atomic
def create_sensitive(*, account, fg, data) -> SensitiveRecord:
    require_member(account, fg)
    if data.get("category") not in SENSITIVE_CATEGORIES:
        raise ValidationPlatformError("Unknown category.")
    if data.get("classification") not in CLASSIFICATIONS:
        raise ValidationPlatformError("Say what kind of information this is (firsthand, reported, documentary, official finding, "
                                      "unverified allegation or disputed claim).")
    docs = []
    for d in data.get("evidence_document_ids") or []:
        if not can_view_record(account=account, family_group=fg, object_type="Document", object_id=d):
            raise ValidationPlatformError("You can only attach documents you can see.")
        docs.append(str(d))
    rec = SensitiveRecord.objects.create(
        family_group=fg, subject=_text(data.get("subject"), "Subject", maximum=255), category=data["category"],
        classification=data["classification"], description=_text(data.get("description"), "Description", minimum=10),
        matter_date=_date(data.get("matter_date"), "Date"), external_parties=_text(data.get("external_parties"), "External parties", required=False),
        source=_text(data.get("source"), "Source", required=False), purpose=_text(data.get("purpose"), "Purpose", minimum=5),
        evidence_document_ids=docs, created_by=account, retain_until=_date(data.get("retain_until"), "Retain until"))
    from apps.departments.families.services import visible_person

    for pid in data.get("people_ids") or []:
        rec.people.add(visible_person(account, fg, pid))
    _sens_hist(rec, account, "created")
    rec.save(update_fields=["history"])
    _log_access(rec, account, "created")
    _audit(account, fg, "sensitive.created", "Sensitive relationship record created", "SensitiveRecord", rec.id)
    return rec


def grant_sensitive(*, account, rec, acts, to_username, can_edit=False, can_review=False, can_export=False) -> SensitiveAccess:
    if "grant" not in acts:
        raise PermissionDeniedError("Only the person who created this record decides who sees it.")
    from apps.platform.identity.models import UserAccount

    to = UserAccount.objects.filter(username=to_username or "").first()
    if to is None or to.id == account.id or not has_active_membership(person=to.person, family_group=rec.family_group):
        raise ValidationPlatformError("Choose another member of the family.")
    a, _ = SensitiveAccess.objects.update_or_create(record=rec, account=to, revoked_at=None, defaults={
        "can_edit": bool(can_edit), "can_review": bool(can_review), "can_export": bool(can_export), "granted_by": account})
    _sens_hist(rec, account, "access_granted", to.username)
    rec.save(update_fields=["history"])
    _audit(account, rec.family_group, "sensitive.access_granted", "Access granted to a restricted record", "SensitiveRecord", rec.id, to=to.username)
    _notify(to, rec.family_group, "You were given access to a restricted record", preview="Restricted record")
    return a


def revoke_sensitive(*, account, rec, acts, access_id):
    if "grant" not in acts:
        raise PermissionDeniedError("Only the person who created this record decides who sees it.")
    a = rec.access.filter(id=access_id, revoked_at__isnull=True).first() if _uuid_ok(access_id) else None
    if a is None:
        raise ValidationPlatformError("No such access.")
    a.revoked_at = timezone.now()
    a.save(update_fields=["revoked_at", "updated_at"])
    _sens_hist(rec, account, "access_revoked", a.account.username)
    rec.save(update_fields=["history"])


SENSITIVE_FLOW = {
    "submit": ({S.DRAFT}, S.SUBMITTED, "edit"),
    "start_review": ({S.SUBMITTED, S.DISPUTED}, S.UNDER_REVIEW, "review"),
    "confirm": ({S.UNDER_REVIEW}, S.CONFIRMED, "review"),
    "dispute": ({S.SUBMITTED, S.UNDER_REVIEW, S.CONFIRMED}, S.DISPUTED, "view"),
    "resolve": ({S.UNDER_REVIEW, S.CONFIRMED, S.DISPUTED}, S.RESOLVED, "review"),
    "archive": ({S.DRAFT, S.RESOLVED, S.CONFIRMED}, S.ARCHIVED, "edit"),
}


def move_sensitive(*, account, rec, acts, action, note="") -> SensitiveRecord:
    if action not in SENSITIVE_FLOW:
        raise ValidationPlatformError("Unknown action.")
    allowed_from, to, need = SENSITIVE_FLOW[action]
    if need not in acts:
        raise PermissionDeniedError("You can't do that with this record.")
    if action in ("confirm", "resolve") and rec.created_by_id == account.id:
        raise PermissionDeniedError("Someone other than the author must review it.")
    if rec.status not in allowed_from:
        raise ValidationPlatformError(f"A {rec.status.replace('_', ' ')} record can't be moved that way.")
    if action in ("dispute", "resolve", "confirm"):
        note = _text(note, "Note", minimum=5)
    if action == "resolve":
        rec.resolution_notes = note
    rec.status = to
    _sens_hist(rec, account, action, note)
    rec.save()
    _log_access(rec, account, action)
    return rec


def sensitive_payload(account, rec, acts) -> dict:
    return {"id": str(rec.id), "subject": rec.subject, "category": rec.category, "classification": rec.classification,
            "description": rec.description, "matter_date": rec.matter_date, "status": rec.status,
            "people": [p.display_name for p in rec.people.all()], "external_parties": rec.external_parties,
            "source": rec.source, "purpose": rec.purpose, "evidence_document_ids": rec.evidence_document_ids,
            "resolution_notes": rec.resolution_notes, "created_by": rec.created_by.username if rec.created_by else None,
            "retain_until": rec.retain_until, "history": rec.history, "actions": sorted(acts),
            "note": "Statuses describe how the record is handled, not a judgement about anyone.",
            "access": [{"id": str(a.id), "username": a.account.username, "can_edit": a.can_edit, "can_review": a.can_review,
                        "can_export": a.can_export} for a in rec.access.filter(revoked_at__isnull=True).select_related("account")]
            if "grant" in acts else None,
            "access_log": [{"at": x.created_at, "by": x.account.username if x.account else None, "action": x.action}
                           for x in rec.access_log.select_related("account")[:50]] if "grant" in acts else None}


def my_sensitive(account, fg) -> list:
    ids = SensitiveAccess.objects.filter(account=account, revoked_at__isnull=True).values("record_id")
    qs = SensitiveRecord.objects.filter(Q(created_by=account) | Q(id__in=ids), family_group=fg)
    return [{"id": str(r.id), "subject": r.subject, "category": r.category, "status": r.status, "classification": r.classification,
             "mine": r.created_by_id == account.id} for r in qs]


# --- handover -------------------------------------------------------------------------------------


def handover_payload(h: HandoverDesignation, *, owner_view=False) -> dict:
    data = {"id": str(h.id), "relationship_id": str(h.relationship_id), "with": h.relationship.counterpart_name,
            "recipient": h.recipient.username, "replacement": h.replacement.username if h.replacement else None, "parts": h.parts,
            "condition": h.condition, "status": h.status, "released_at": h.released_at,
            "released_to": h.released_to.username if h.released_to else None}
    if owner_view:
        data.update({"instructions": h.instructions, "condition_detail": h.condition_detail, "effective_from": h.effective_from,
                     "expires_on": h.expires_on})
    return data


def designate_handover(*, account, rel, acts, recipient, parts, condition, instructions="", replacement=None,
                       condition_detail="", effective_from=None, expires_on=None) -> HandoverDesignation:
    allowed = "owner" in acts or ("represent" in acts and _represents(account, rel, "handover"))
    if not allowed:
        raise PermissionDeniedError("Only the owner designates a relationship for handover.")
    if rel.scope != "personal":
        raise ValidationPlatformError("Handover designation is for personal relationships.")
    parts = [p for p in (parts or []) if p in HANDOVER_PARTS]
    if not parts:
        raise ValidationPlatformError("Choose what to hand over.")
    if condition not in ("death", "incapacity", "other"):
        raise ValidationPlatformError("Release happens on death, incapacity or another stated condition.")
    if condition == "other":
        condition_detail = _text(condition_detail, "Condition", minimum=10)
    for who in filter(None, (recipient, replacement)):
        if who.person_id == rel.owner_person_id:
            raise ValidationPlatformError("Choose someone other than the owner.")
        if rel.family_group and not has_active_membership(person=who.person, family_group=rel.family_group):
            raise ValidationPlatformError("Recipients must be family members.")
    h = HandoverDesignation.objects.create(relationship=rel, owner=account, recipient=recipient, replacement=replacement, parts=parts,
                                           condition=condition, condition_detail=condition_detail or "",
                                           instructions=_text(instructions, "Instructions", required=False),
                                           effective_from=_date(effective_from, "From"), expires_on=_date(expires_on, "Until"))
    _event(rel, account, "handover_designated", {"recipient": recipient.username, "parts": parts, "condition": condition})
    _audit(account, rel.family_group, "handover.designated", "Relationship designated for handover", "HandoverDesignation", h.id)
    return h


def cancel_handover(*, account, h) -> None:
    if access(account, h.relationship) & {"owner"} == set() or h.status != "designated":
        raise PermissionDeniedError("Only the owner can cancel a pending handover.")
    h.status = "cancelled"
    h.save(update_fields=["status", "updated_at"])
    _event(h.relationship, account, "handover_cancelled", {"recipient": h.recipient.username})


def _snapshot(h: HandoverDesignation) -> dict:
    rel = h.relationship
    out: dict = {"with": rel.counterpart_name}
    parts = set(h.parts)
    if "basic" in parts:
        out["basic"] = {"name": rel.counterpart_name, "kind": rel.counterpart_kind, "category": rel.relationship_category,
                        "location": rel.location, "website": rel.website,
                        "contact_id": str(rel.counterpart_contact_id) if rel.counterpart_contact_id else None}
    if "context" in parts:
        out["context"] = {"description": rel.description, "origin": rel.origin, "start_date": str(rel.start_date or ""), "status": rel.status}
    if "history" in parts:
        out["history"] = [{"at": e.created_at.isoformat(), "action": e.action} for e in rel.events.all()]
    if "interactions" in parts:
        out["interactions"] = [{"on": str(i.occurred_on or ""), "kind": i.kind, "title": i.title, "summary": i.summary, "outcome": i.outcome}
                               for i in rel.interactions.filter(is_archived=False)]  # private notes never included
    if "follow_ups" in parts:
        out["follow_ups"] = [{"title": r.title, "due_on": str(r.due_on)} for r in rel.reminders.filter(completed_at__isnull=True, cancelled=False)]
    if "responsibilities" in parts:
        out["responsibilities"] = [{"reference": t.reference, "category": t.category, "scope": t.scope, "status": t.status}
                                   for t in rel.responsibilities.all()]
    if "instructions" in parts:
        out["instructions"] = h.instructions
    if "private_notes" in parts:
        out["private_notes"] = rel.private_notes
    return out


@transaction.atomic
def release_handover(*, account, h: HandoverDesignation, evidence: str) -> HandoverDesignation:
    """A handover releaser (d03.handover.release), who is neither the owner nor
    the recipient, confirms the stated condition. Death must already be
    recorded on the owner's person record (D02); temporary unavailability never
    qualifies (§15.5)."""
    rel = h.relationship
    fg = rel.family_group
    if not (fg and _perm(account, fg, PERM_RELEASE)):
        raise PermissionDeniedError("Releasing a handover needs handover authority.")
    if account.person_id == rel.owner_person_id or account.id in (h.recipient_id, h.replacement_id):
        raise PermissionDeniedError("The owner and recipients can't release a handover.")
    if h.status != "designated":
        raise ValidationPlatformError("This handover isn't waiting for release.")
    today = timezone.localdate()
    if h.effective_from and h.effective_from > today:
        raise ValidationPlatformError("This designation isn't in effect yet.")
    if h.expires_on and h.expires_on < today:
        raise ValidationPlatformError("This designation has expired.")
    evidence = _text(evidence, "Evidence of the condition", minimum=10)
    if h.condition == "death" and not (rel.owner_person and rel.owner_person.is_deceased):
        raise ValidationPlatformError("The owner's death must first be recorded and verified in the family records.")
    recipient = h.recipient
    if not (recipient.is_active and has_active_membership(person=recipient.person, family_group=fg)):
        recipient = h.replacement
        if recipient is None or not has_active_membership(person=recipient.person, family_group=fg):
            raise ValidationPlatformError("Neither the recipient nor the replacement can receive this now.")
    h.snapshot = _snapshot(h)
    h.status, h.released_at, h.released_by, h.released_to, h.release_evidence = "released", timezone.now(), account, recipient, evidence
    h.save()
    _event(rel, account, "handover_released", {"to": recipient.username, "parts": h.parts})
    _audit(account, fg, "handover.released", "Relationship handover released", "HandoverDesignation", h.id, to=recipient.username, parts=h.parts)
    _notify(recipient, fg, "Relationship information was handed over to you", "Open Relationships to see what was released.")
    return h


def handover_dashboard(account, fg) -> dict:
    mine = SocialRelationship.objects.filter(scope="personal", owner_person=account.person, is_archived=False)
    designated = HandoverDesignation.objects.filter(relationship__in=mine).exclude(status="cancelled").select_related("relationship", "recipient", "replacement", "released_to")
    received = HandoverDesignation.objects.filter(released_to=account, status="released").select_related("relationship", "recipient", "released_to")
    data = {"designated": [handover_payload(h, owner_view=True) for h in designated],
            "undesignated": [{"id": str(r.id), "name": r.counterpart_name} for r in mine.exclude(id__in=designated.values("relationship_id"))],
            "received": [{**handover_payload(h), "released": h.snapshot} for h in received],
            "my_responsibilities": [x for x in responsibilities_for(account, fg) if x["status"] in ("active", "authorised", "under_review")]}
    if fg and _perm(account, fg, PERM_RELEASE):
        # Releasers see that designations exist and their conditions, never their content.
        data["awaiting_release"] = [{"id": str(h.id), "owner": h.relationship.owner_person.display_name if h.relationship.owner_person else "",
                                     "owner_deceased": bool(h.relationship.owner_person and h.relationship.owner_person.is_deceased),
                                     "condition": h.condition, "recipient": h.recipient.username}
                                    for h in HandoverDesignation.objects.filter(relationship__family_group=fg, status="designated")
                                    .select_related("relationship__owner_person", "recipient")
                                    if h.relationship.owner_person_id != account.person_id]
    return data


# --- maps -----------------------------------------------------------------------------------------


def network(account, fg, *, kind="individual", business_id=None, include_former=False, category=None) -> dict:
    """Nodes and links built only from records the viewer may see (§14.4), so
    a private relationship can't be discovered through the map, mutual
    connections or paths."""
    rels = list(visible_relationships(account=account, family_group=fg).select_related("owner_person", "business", "counterpart_person"))
    if kind == "individual":
        rels = [r for r in rels if r.scope == "personal"]
    elif kind == "family":
        rels = [r for r in rels if r.scope in ("family", "institutional")]
    elif kind == "organisation":
        rels = [r for r in rels if r.scope == "business" and (not business_id or str(r.business_id) == str(business_id))]
    if not include_former:
        rels = [r for r in rels if r.status not in ("former", "archived")]
    if category:
        rels = [r for r in rels if r.relationship_category == category]
    nodes: dict = {}
    links = []

    def owner_node(r):
        if r.scope == "personal":
            return (f"p:{r.owner_person_id}", r.owner_person.display_name if r.owner_person else "?", "person")
        if r.scope == "business":
            return (f"b:{r.business_id}", r.business.name, "business")
        return (f"f:{r.family_group_id}", "Our family", "family")

    def counterpart_node(r):
        if r.counterpart_person_id:
            return (f"p:{r.counterpart_person_id}", r.counterpart_person.display_name, "person")
        return (f"x:{r.counterpart_kind}:{_norm(r.counterpart_name)}", r.counterpart_name, r.counterpart_kind)

    for r in rels:
        a, b = owner_node(r), counterpart_node(r)
        for nid, name, typ in (a, b):
            nodes.setdefault(nid, {"id": nid, "name": name, "type": typ})
        links.append({"id": str(r.id), "from": a[0], "to": b[0], "category": r.relationship_category, "status": r.status,
                      "verification": r.verification_status, "recorded": True, "historical": r.status in ("former", "inactive")})
    degree: dict = {}
    for link in links:
        degree.setdefault(link["to"], set()).add(link["from"])
    mutual = [{"node": nodes[n]["name"], "connected_through": sorted(nodes[x]["name"] for x in owners)}
              for n, owners in degree.items() if len(owners) > 1]
    return {"nodes": list(nodes.values()), "links": links, "mutual": mutual,
            "note": "Shows only records you may see. A connection is not an endorsement, trust or authority."}


def connection_path(account, fg, a_node, b_node) -> list | None:
    net = network(account, fg, kind="all", include_former=True)
    adj: dict = {}
    names = {n["id"]: n["name"] for n in net["nodes"]}
    for link in net["links"]:
        adj.setdefault(link["from"], []).append((link["to"], link["category"]))
        adj.setdefault(link["to"], []).append((link["from"], link["category"]))
    if a_node not in names or b_node not in names:
        return None
    prev = {a_node: None}
    q = deque([a_node])
    while q:
        cur = q.popleft()
        if cur == b_node:
            break
        for nxt, cat in adj.get(cur, []):
            if nxt not in prev:
                prev[nxt] = (cur, cat)
                q.append(nxt)
    if b_node not in prev:
        return None
    steps, cur = [], b_node
    while prev[cur] is not None:
        p, cat = prev[cur]
        steps.append({"from": names[p], "to": names[cur], "via": cat.replace("_", " ")})
        cur = p
    return list(reversed(steps))


# --- directory, export, import --------------------------------------------------------------------


def directory(account, fg, params) -> list:
    qs = visible_relationships(account=account, family_group=fg, include_archived=params.get("status") in ("archived",))
    if params.get("scope"):
        qs = qs.filter(scope=params["scope"])
    if params.get("q"):
        qs = qs.filter(Q(counterpart_name__icontains=params["q"]) | Q(description__icontains=params["q"]))
    for f in ("status", "importance", "verification_status", "counterpart_kind"):
        if params.get(f):
            qs = qs.filter(**{f: params[f]})
    if params.get("category"):
        qs = qs.filter(relationship_category=params["category"])
    if params.get("location"):
        qs = qs.filter(location__icontains=params["location"])
    from apps.platform.common.api.filters import person_ids

    people = person_ids(params)  # one or several people, by id or username
    if people is not None:
        qs = qs.filter(Q(associated_people__in=people) | Q(counterpart_person_id__in=people) | Q(owner_person_id__in=people)).distinct()
    if params.get("business") and _uuid_ok(params["business"]):
        qs = qs.filter(business_id=params["business"])
    if params.get("since"):
        qs = qs.filter(start_date__gte=_date(params["since"], "since"))
    rows = []
    for r in qs.select_related("owner_person", "business", "responsible_account")[:500]:
        acts = access(account, r)
        if acts:
            rows.append(payload(account, r, acts))
    return rows


def _cell(v) -> str:
    v = "" if v is None else str(v)
    return "'" + v if v[:1] in ("=", "+", "-", "@", "\t", "\r") else v


def export_csv(account, fg, params) -> str:
    rows = directory(account, fg, params)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["Name", "Kind", "Category", "Ownership", "Owner", "Status", "Importance", "Location", "Started", "Ended", "Verification"])
    for r in rows:
        w.writerow([_cell(r["counterpart_name"]), r["counterpart_kind"], _cell(r["relationship_category"]), r["scope"], _cell(r["owner"]),
                    r["status"], r["importance"], _cell(r["location"]), r["start_date"] or "", r["end_date"] or "", r["verification_status"]])
    _audit(account, fg, "relationships.exported", f"{len(rows)} relationships exported", "SocialRelationship", "")
    return buf.getvalue()


def import_personal(*, account, fg, text: str, apply: bool) -> dict:
    """CSV with columns name, category[, description, start_date, location]. A
    preview reports errors and likely duplicates; apply adds the clean rows."""
    require_member(account, fg)
    if len(text) > 1_000_000:
        raise ValidationPlatformError("The file is too large.")
    reader = csv.DictReader(io.StringIO(text))
    fields = {(f or "").strip().lower() for f in (reader.fieldnames or [])}
    if not {"name", "category"} <= fields:
        raise ValidationPlatformError("The file needs at least name and category columns.")
    out = {"ok": [], "errors": [], "duplicates": [], "created": 0}
    owner_q = Q(scope="personal", owner_person=account.person)
    for n, row in enumerate(reader, start=2):
        row = {(k or "").strip().lower(): (v or "").strip() for k, v in row.items()}
        if not row.get("name") or not row.get("category"):
            out["errors"].append(f"Row {n}: name and category are required.")
            continue
        try:
            start = _date(row.get("start_date"), "start_date")
        except ValidationPlatformError as exc:
            out["errors"].append(f"Row {n}: {exc.message}")
            continue
        cat = row["category"].lower().replace(" ", "_")[:64]
        if duplicates(owner_q=owner_q, counterpart_name=row["name"], category=cat):
            out["duplicates"].append(f"Row {n}: {row['name']} is already recorded.")
            continue
        out["ok"].append(row["name"])
        if apply:
            create_relationship(account=account, fg=fg, data={"counterpart_name": row["name"][:255], "relationship_category": cat,
                                                              "description": row.get("description", ""), "start_date": start,
                                                              "location": row.get("location", "")[:255], "source": "Imported"})
            out["created"] += 1
    return out


# --- background -----------------------------------------------------------------------------------


def social_daily(today: datetime.date | None = None) -> dict:
    today = today or timezone.localdate()
    counts = {"reminders": 0, "expired": 0, "warned": 0, "reviews": 0}
    for r in RelationshipReminder.objects.filter(completed_at__isnull=True, cancelled=False, due_on__lte=today).filter(
            Q(notified_on__isnull=True) | Q(notified_on__lt=today)).select_related("relationship", "assigned_to"):
        if r.assigned_to and access(r.assigned_to, r.relationship):
            # The notification never names a private relationship in its preview.
            _notify(r.assigned_to, r.relationship.family_group, "A relationship reminder is due", r.title, preview="Reminder",
                    rel=r.relationship)
            counts["reminders"] += 1
        r.notified_on = today
        r.save(update_fields=["notified_on", "updated_at"])
    for t in TrustedResponsibility.objects.filter(status__in=[T.ACTIVE, T.UNDER_REVIEW, T.AUTHORISED], expires_on__lt=today):
        t.status = T.EXPIRED
        _resp_log(t, None, "expired")
        t.save()
        _notify(t.responsible_account, t.family_group, "A responsibility has expired", t.reference)
        counts["expired"] += 1
    for t in TrustedResponsibility.objects.filter(status=T.ACTIVE, expires_on__lte=today + datetime.timedelta(days=14),
                                                  expires_on__gte=today, expiry_warned_on__isnull=True):
        for who in {t.responsible_account, t.authorised_by} - {None}:
            _notify(who, t.family_group, "A responsibility expires soon", f"{t.reference} on {t.expires_on}")
        t.expiry_warned_on = today
        t.save(update_fields=["expiry_warned_on", "updated_at"])
        counts["warned"] += 1
    for t in TrustedResponsibility.objects.filter(status=T.ACTIVE, review_on__lte=today):
        t.status = T.UNDER_REVIEW
        _resp_log(t, None, "review due")
        t.save()
        _notify(t.authorised_by, t.family_group, "A responsibility is due for review", t.reference)
        counts["reviews"] += 1
    return counts


# Backwards-compatible helpers used by the original endpoints.
def create_personal_relationship(*, account, counterpart_name, relationship_category, description="", sensitivity="normal",
                                 family_group=None):
    if not counterpart_name or not relationship_category:
        raise ValidationPlatformError("counterpart_name and relationship_category are required.")
    if family_group is None:
        return SocialRelationship.objects.create(owner_account=account, owner_person=account.person, created_by=account, scope="personal",
                                                 counterpart_name=counterpart_name, relationship_category=relationship_category,
                                                 description=description, sensitivity=sensitivity)
    return create_relationship(account=account, fg=family_group, data={
        "counterpart_name": counterpart_name, "relationship_category": relationship_category, "description": description,
        "sensitivity": sensitivity, "confirm_duplicate": True})


def get_relationship_for_user(*, relationship_id, account) -> SocialRelationship:
    rel, _ = get_relationship(account, relationship_id)
    return rel
