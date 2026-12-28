"""D04 Contacts Directory, Stage 2.

A global identity is a reference, never a permission (§4.5). What someone
sees depends on who owns the contact record:
  - personal: the owner; members it is shared with, section by section
    (channels, addresses, notes, documents, sensitive); representatives with
    a D04 DelegatedAuthority scope (never the private notes);
  - family and institutional: every active member sees the basics; sensitive
    details (personal numbers, home addresses, private notes) need
    d04.contacts.view_sensitive; changes need d04.contacts.manage or the
    named responsible person;
  - business: the business workspace's own roles (D06).
Which channel and address types count as sensitive is configured per family.
Search, duplicate warnings, collections and exports only ever use what the
viewer may see (§13.5).
"""

from __future__ import annotations

import csv
import datetime
import io
import re

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.platform.audit.services import record_audit
from apps.platform.authz.authority import has_delegated_authority
from apps.platform.authz.record_visibility import can_view_record
from apps.platform.authz.services import has_active_membership, has_permission
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError

from .models import (
    ContactAddress,
    ContactChannel,
    ContactCollection,
    ContactHistory,
    ContactIdentity,
    ContactImport,
    ContactIntroduction,
    ContactRecord,
    ContactShare,
    IdentityMergeRecord,
    OrganisationRepresentative,
)
from .models_stage2 import SECTIONS

PERM_MANAGE = "d04.contacts.manage"
PERM_SENSITIVE = "d04.contacts.view_sensitive"
PERM_REVIEW = "d04.identities.review"
CHANNEL_TYPES = ["mobile", "personal_mobile", "landline", "phone", "whatsapp", "sms", "email", "work_email", "personal_email",
                 "website", "social", "professional", "other"]
ADDRESS_TYPES = ["residential", "office", "business", "postal", "branch", "temporary", "property", "other"]
CATEGORIES = ["personal", "family", "friends", "professional", "business", "legal", "medical", "education", "government",
              "religious", "community", "emergency", "property", "financial", "suppliers"]
EMERGENCY_KINDS = ["primary", "secondary", "medical", "security", "property_emergency", "fire", "police", "ambulance",
                   "hospital", "family_coordinator", "other"]
METHODS = ["call", "whatsapp", "email", "sms", "letter", "in_person"]
DEFAULT_SENSITIVE = {"channels": ["personal_mobile", "personal_email"], "addresses": ["residential", "temporary"]}
OWNERSHIP = ("personal", "family", "business", "institutional")
CONTACT = ("D04", "contact")


def _perm(account, fg, code) -> bool:
    return has_permission(account=account, family_group=fg, permission_code=code)


def _text(value, name, *, required=True, maximum=10000, minimum=0) -> str:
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


def _audit(account, fg, action, summary, obj_id="", **meta):
    record_audit(department="D04", action=action, summary=summary, actor=account, family_group=fg,
                 object_type="ContactRecord", object_id=str(obj_id), metadata=meta or None)


def _hist(record, account, action, detail=None, sensitive=False, on_behalf_of=None):
    ContactHistory.objects.create(record=record, actor=account, action=action, detail=detail or {}, sensitive=sensitive,
                                  on_behalf_of=on_behalf_of)


def require_member(account, fg):
    if not has_active_membership(person=account.person, family_group=fg):
        raise PermissionDeniedError("No active membership in this family group.")


def sensitive_config(fg) -> dict:
    cfg = ((fg.settings or {}).get("contacts") or {}) if fg else {}
    return {"channels": cfg.get("sensitive_channels", DEFAULT_SENSITIVE["channels"]),
            "addresses": cfg.get("sensitive_addresses", DEFAULT_SENSITIVE["addresses"])}


def set_sensitive_config(*, account, fg, channels, addresses):
    if not _perm(account, fg, PERM_MANAGE):
        raise PermissionDeniedError("Only contact managers decide which details are sensitive.")
    channels = [c for c in channels or [] if c in CHANNEL_TYPES]
    addresses = [a for a in addresses or [] if a in ADDRESS_TYPES]
    fg.settings = {**(fg.settings or {}), "contacts": {"sensitive_channels": channels, "sensitive_addresses": addresses}}
    fg.save(update_fields=["settings", "updated_at"])
    record_audit(department="D04", action="contacts.classification", summary="Sensitive contact fields reconfigured", actor=account,
                 family_group=fg, metadata={"channels": channels, "addresses": addresses})


# --- access ---------------------------------------------------------------------------------------


def _represents(account, record, action) -> bool:
    if not record.owner_person_id or record.owner_person_id == account.person_id or record.family_group_id is None:
        return False
    return has_delegated_authority(representative_account=account, represented_person=record.owner_person,
                                   family_group=record.family_group, department=CONTACT[0], resource_type=CONTACT[1], action=action)


def access(account, record: ContactRecord) -> set[str]:
    """Tokens: basic, channels, addresses, notes, documents, sensitive, private, edit, owner, represent."""
    if record.is_archived:
        return set()
    full = {"basic", "channels", "addresses", "notes", "documents", "sensitive"}
    if record.ownership_type == "personal":
        if record.owner_account_id == account.id or (record.owner_person_id and record.owner_person_id == account.person_id):
            return full | {"private", "edit", "owner"}
        if _represents(account, record, "manage"):
            return full | {"edit", "represent"}
        if _represents(account, record, "view"):
            return full | {"represent"}
        today = timezone.localdate()
        sh = record.shares.filter(account=account, revoked_at__isnull=True).filter(
            Q(expires_on__isnull=True) | Q(expires_on__gte=today)).first()
        if sh is None:
            return set()
        acts = {"basic", *[x for x in sh.sections if x in SECTIONS + ["sensitive"]]}
        if sh.can_edit:
            acts.add("edit")
        return acts
    if record.ownership_type == "business":
        from apps.departments.businesses.services import actions_for as business_actions

        if record.business is None:
            return set()
        b = business_actions(account, record.business)
        if "manage" in b:
            return full | {"edit", "private"}
        if "read:registry" in b:
            return {"basic", "channels", "addresses", "notes", "documents"} | ({"edit"} if "edit:registry" in b else set())
        return set()
    fg = record.family_group
    if fg is None or not has_active_membership(person=account.person, family_group=fg):
        return set()
    acts = {"basic", "channels", "addresses", "notes", "documents"}
    manage = _perm(account, fg, PERM_MANAGE)
    if manage or _perm(account, fg, PERM_SENSITIVE):
        acts |= {"sensitive", "private"}
    if manage or record.responsible_account_id == account.id:
        acts.add("edit")
    return acts


def get_record(account, rid) -> tuple[ContactRecord, set]:
    r = ContactRecord.objects.filter(id=rid).select_related("identity", "family_group", "business", "owner_person").first() if _uuid_ok(rid) else None
    acts = access(account, r) if r else set()
    if not acts:
        raise PermissionDeniedError("Contact not found.")
    return r, acts


def visible_contact_records(*, account, family_group=None, include_inactive=True):
    today = timezone.localdate()
    shared = ContactShare.objects.filter(account=account, revoked_at__isnull=True).filter(
        Q(expires_on__isnull=True) | Q(expires_on__gte=today)).values("record_id")
    q = Q(ownership_type="personal") & (Q(owner_account=account) | Q(owner_person_id=account.person_id) | Q(id__in=shared))
    if family_group is not None and has_active_membership(person=account.person, family_group=family_group):
        q |= Q(ownership_type__in=["family", "institutional"], family_group=family_group)
        from apps.platform.authz.models import DelegatedAuthority

        represented = list(DelegatedAuthority.objects.filter(family_group=family_group, representative=account.person, status="approved")
                           .values_list("represented_id", flat=True))
        if represented:
            rep = [r.id for r in ContactRecord.objects.filter(ownership_type="personal", family_group=family_group, owner_person_id__in=represented)
                   if _represents(account, r, "view") or _represents(account, r, "manage")]
            q |= Q(id__in=rep)
        from apps.departments.businesses.models import Business
        from apps.departments.businesses.services import actions_for as business_actions

        biz = [b.id for b in Business.objects.filter(family_group=family_group, is_archived=False)
               if {"read:registry", "manage"} & business_actions(account, b)]
        if biz:
            q |= Q(ownership_type="business", business_id__in=biz)
    qs = ContactRecord.objects.filter(q, is_archived=False)
    if not include_inactive:
        qs = qs.exclude(status="inactive")
    return qs.select_related("identity").distinct()


# --- serialisation --------------------------------------------------------------------------------


def _channel(c: ContactChannel) -> dict:
    return {"id": str(c.id), "channel_type": c.channel_type, "value": c.value, "label": c.label, "is_primary": c.is_primary,
            "is_preferred": c.is_preferred, "is_sensitive": c.is_sensitive, "verification_status": c.verification_status,
            "verified_at": c.verified_at, "status": c.status, "source": c.source, "valid_until": c.valid_until,
            "recorded_by": c.recorded_by.username if c.recorded_by else None, "reason": c.reason}


def _address(a: ContactAddress) -> dict:
    return {"id": str(a.id), "category": a.category, "label": a.label, "line1": a.line1, "line2": a.line2, "area": a.area,
            "city": a.city, "region": a.region, "postal_code": a.postal_code, "country": a.country, "is_sensitive": a.is_sensitive,
            "verification_status": a.verification_status, "status": a.status,
            "latitude": str(a.latitude) if a.latitude is not None else None, "longitude": str(a.longitude) if a.longitude is not None else None}


def serialize(account, r: ContactRecord, acts: set, *, full=False) -> dict:
    editor = "edit" in acts
    channels, addresses = [], []
    for c in r.channels.filter(is_archived=False).select_related("recorded_by"):
        if c.status != "current" and not (editor or (c.status == "proposed" and c.recorded_by_id == account.id)):
            continue
        if (c.is_sensitive and "sensitive" not in acts) or (not c.is_sensitive and "channels" not in acts):
            continue
        channels.append(_channel(c))
    for a in r.addresses.filter(is_archived=False):
        if a.status != "current" and not editor:
            continue
        if (a.is_sensitive and "sensitive" not in acts) or (not a.is_sensitive and "addresses" not in acts):
            continue
        addresses.append(_address(a))
    data = {
        "id": str(r.id), "ownership_type": r.ownership_type, "display_name": r.identity.display_name, "identity_id": str(r.identity_id),
        "identity_type": r.identity.identity_type, "organisation_name": r.organisation_name, "title": r.title, "occupation": r.occupation,
        "categories": r.categories or ([r.category] if r.category else []), "category": r.category, "tags": r.tags,
        "is_emergency": r.is_emergency, "emergency_kind": r.emergency_kind, "emergency_priority": r.emergency_priority,
        "is_important": r.is_important, "status": r.status, "verification_status": r.verification_status,
        "last_verified_on": r.last_verified_on, "next_review_on": r.next_review_on, "preferred_method": r.preferred_method,
        "owner": (r.owner_person.display_name if r.owner_person else None) if r.ownership_type == "personal"
        else (r.business.name if r.business else "Family"),
        "is_owner": "owner" in acts, "can_edit": editor, "representing": "represent" in acts,
        "linked_person_id": str(r.identity.linked_person_id) if r.identity.linked_person_id else None,
        "channels": channels, "addresses": addresses,
        "hidden_sensitive": "sensitive" not in acts and (r.channels.filter(is_sensitive=True, status="current").exists()
                                                         or r.addresses.filter(is_sensitive=True, status="current").exists()),
    }
    if "notes" in acts:
        data.update({"shared_notes": r.shared_notes, "instructions": r.instructions, "availability": r.availability,
                     "communication_restrictions": r.communication_restrictions})
    if "private" in acts and "represent" not in acts:
        data["private_notes"] = r.private_notes
    if full:
        data["aliases"] = r.identity.aliases
        data["website"] = r.identity.website
        data["description"] = r.identity.description
        data["documents"] = r.document_ids if "documents" in acts else []
        data["representatives"] = [{"id": str(x.id), "name": x.name, "role": x.role, "starts_on": x.starts_on, "ends_on": x.ends_on}
                                   for x in r.representatives.all()]
        data["collections"] = [{"id": str(c.id), "name": c.name} for c in r.collections.filter(is_archived=False)
                               if collection_visible(account, c)]
        if editor:
            data["history"] = [{"at": h.created_at, "by": h.actor.username if h.actor else None, "action": h.action,
                                "detail": h.detail if (not h.sensitive or "sensitive" in acts) else {"hidden": True},
                                "on_behalf_of": h.on_behalf_of.display_name if h.on_behalf_of else None}
                               for h in r.history.select_related("actor", "on_behalf_of")]
            data["review_every_days"] = r.review_every_days
        if "owner" in acts:
            data["shares"] = [{"id": str(s.id), "with": s.account.username, "sections": s.sections, "can_edit": s.can_edit,
                               "expires_on": s.expires_on} for s in r.shares.filter(revoked_at__isnull=True).select_related("account")]
    return data


# --- creating and editing -------------------------------------------------------------------------


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip()


def _digits(s: str) -> str:
    d = re.sub(r"\D", "", s or "")
    return d[-9:] if len(d) >= 9 else d


def possible_duplicates(account, fg, *, name, values=(), exclude=None) -> list[ContactRecord]:
    """Among records the viewer can see only, a warning never reveals someone
    else's private contact (§13.5)."""
    n = _norm(name)
    nums = {_digits(v) for v in values if _digits(v)}
    mails = {v.strip().lower() for v in values if "@" in (v or "")}
    out = []
    for r in visible_contact_records(account=account, family_group=fg):
        if exclude and r.id == exclude:
            continue
        acts = access(account, r)
        if _norm(r.identity.display_name) == n or n in [_norm(a) for a in r.identity.aliases or []]:
            out.append(r)
            continue
        for c in r.channels.filter(is_archived=False, status="current"):
            if (c.is_sensitive and "sensitive" not in acts) or (not c.is_sensitive and "channels" not in acts):
                continue
            if (_digits(c.value) and _digits(c.value) in nums) or c.value.strip().lower() in mails:
                out.append(r)
                break
    return out


def _identity_for(account, fg, data) -> ContactIdentity:
    """Reuse a D02 person's identity or one already on a record the viewer can
    see; otherwise create a new external identity (§4.4, §4.6)."""
    if data.get("linked_person_id"):
        from apps.departments.families.services import visible_person

        person = visible_person(account, fg, data["linked_person_id"])
        ident = ContactIdentity.objects.filter(linked_person=person, is_archived=False).first()
        return ident or ContactIdentity.objects.create(display_name=person.display_name, legal_name=person.legal_name, linked_person=person,
                                                       identity_type="person", created_by=account, source="Family records")
    if data.get("identity_id"):
        ok = visible_contact_records(account=account, family_group=fg).filter(identity_id=data["identity_id"]).exists() if _uuid_ok(data["identity_id"]) else False
        if not ok:
            raise ValidationPlatformError("You can only reuse an identity from a contact you can see.")
        return ContactIdentity.objects.get(id=data["identity_id"])
    itype = data.get("identity_type") or "person"
    if itype not in ContactIdentity.IdentityType.values:
        raise ValidationPlatformError("Unknown identity type.")
    aliases = data.get("aliases") or []
    if isinstance(aliases, str):
        aliases = [a.strip() for a in aliases.split(",") if a.strip()]
    return ContactIdentity.objects.create(
        display_name=_text(data.get("display_name"), "Name", maximum=255), legal_name=_text(data.get("legal_name"), "Legal name", required=False, maximum=255),
        identity_type=itype, aliases=aliases[:20], description=_text(data.get("description"), "Description", required=False),
        website=_text(data.get("website"), "Website", required=False, maximum=255),
        registration_reference=_text(data.get("registration_reference"), "Reference", required=False, maximum=128),
        source=_text(data.get("source"), "Source", required=False, maximum=255), created_by=account)


@transaction.atomic
def create_contact(*, account, fg, data: dict) -> ContactRecord:
    require_member(account, fg)
    ownership = data.get("ownership_type") or "personal"
    if ownership not in OWNERSHIP:
        raise ValidationPlatformError("Ownership is personal, family, business or institutional.")
    owner_account, owner_person, business, on_behalf = None, None, None, None
    if ownership == "personal":
        target = data.get("on_behalf_of")
        if target and str(target) != str(account.person_id):
            from apps.platform.identity.models import Person

            owner_person = Person.objects.filter(id=target).first() if _uuid_ok(target) else None
            probe = ContactRecord(ownership_type="personal", owner_person=owner_person, family_group=fg)
            if owner_person is None or not _represents(account, probe, "manage"):
                raise PermissionDeniedError("You aren't authorised to manage contacts for this person.")
            owner_account, on_behalf = getattr(owner_person, "account", None), owner_person
        else:
            owner_account, owner_person = account, account.person
    elif ownership == "business":
        from apps.departments.businesses.models import Business
        from apps.departments.businesses.services import actions_for as business_actions

        business = Business.objects.filter(id=data.get("business_id"), family_group=fg).first() if _uuid_ok(data.get("business_id")) else None
        if business is None or not ({"manage", "edit:registry"} & business_actions(account, business)):
            raise PermissionDeniedError("Business contacts are kept by that business's authorised people.")
    elif not _perm(account, fg, PERM_MANAGE):
        raise PermissionDeniedError("Family and institutional contacts are kept by contact managers.")
    name = _text(data.get("display_name"), "Name", maximum=255) if not data.get("linked_person_id") else (data.get("display_name") or "")
    values = [c.get("value", "") for c in data.get("channels") or []]
    if not data.get("confirm_duplicate"):
        dupes = possible_duplicates(account, fg, name=name or "", values=values)
        if dupes:
            err = ValidationPlatformError("You already have contacts that may be the same: "
                                          + ", ".join(sorted({d.identity.display_name for d in dupes})[:5]) + ". Confirm to add it anyway.")
            err.code = "possible_duplicate"
            raise err
    identity = _identity_for(account, fg, {**data, "display_name": name})
    categories = data.get("categories") or ([data["category"]] if data.get("category") else [])
    r = ContactRecord.objects.create(
        identity=identity, ownership_type=ownership, owner_account=owner_account, owner_person=owner_person, family_group=fg,
        business=business, created_by=account, responsible_account=account if ownership != "personal" else None,
        categories=[str(c).strip().lower()[:64] for c in categories][:20], category=(categories[0] if categories else "")[:64],
        tags=sorted({str(t).strip().lower() for t in (data.get("tags") or []) if str(t).strip()})[:30],
        organisation_name=_text(data.get("organisation_name"), "Organisation", required=False, maximum=255),
        title=_text(data.get("title"), "Title", required=False, maximum=128), occupation=_text(data.get("occupation"), "Occupation", required=False, maximum=128),
        preferred_method=data.get("preferred_method") if data.get("preferred_method") in METHODS else "",
        instructions=_text(data.get("instructions"), "Instructions", required=False), shared_notes=_text(data.get("shared_notes"), "Notes", required=False),
        private_notes=_text(data.get("private_notes"), "Private notes", required=False) if not on_behalf else "",
        availability=_text(data.get("availability"), "Availability", required=False),
        is_important=bool(data.get("is_important")), review_every_days=data.get("review_every_days") or None)
    if r.review_every_days:
        r.next_review_on = timezone.localdate() + datetime.timedelta(days=int(r.review_every_days))
        r.save(update_fields=["next_review_on"])
    for c in data.get("channels") or []:
        add_channel(account=account, record=r, acts=access(account, r) | {"edit"}, data={**c, "confirm_duplicate": True}, log=False)  # checked above
    for a in data.get("addresses") or []:
        add_address(account=account, record=r, acts=access(account, r) | {"edit"}, data=a, log=False)
    _hist(r, account, "created", {"ownership": ownership}, on_behalf_of=on_behalf)
    _audit(account, fg, "contact.created", f"{ownership} contact created", r.id)
    return r


RECORD_FIELDS = ("organisation_name", "title", "occupation", "preferred_method", "communication_restrictions", "availability",
                 "instructions", "shared_notes", "private_notes", "categories", "tags", "is_important", "review_every_days")


@transaction.atomic
def update_contact(*, account, record, acts, data, reason="") -> ContactRecord:
    if "edit" not in acts:
        raise PermissionDeniedError("You can't change this contact.")
    changes, sensitive = {}, False
    for f in RECORD_FIELDS:
        if f not in data:
            continue
        v = data[f]
        if f == "private_notes":
            if "private" not in acts or "represent" in acts:
                raise PermissionDeniedError("You can't change private notes here.")
            sensitive = True
        if f in ("categories", "tags"):
            v = v if isinstance(v, list) else [x for x in str(v).split(",")]
            v = sorted({str(x).strip().lower()[:64] for x in v if str(x).strip()})[:30]
        elif f == "is_important":
            v = bool(v)
        elif f == "review_every_days":
            v = int(v) if v not in (None, "", 0, "0") else None
            if v is not None and not 7 <= v <= 3650:
                raise ValidationPlatformError("Review every 7 to 3650 days.")
        elif f == "preferred_method":
            if v and v not in METHODS:
                raise ValidationPlatformError("Unknown contact method.")
        else:
            v = _text(v, f, required=False)
        old = getattr(record, f)
        if old != v:
            changes[f] = {"from": old if f != "private_notes" else "…", "to": v if f != "private_notes" else "…"}
            setattr(record, f, v)
    if "display_name" in data and record.identity.display_name != data["display_name"]:
        if record.identity.records.exclude(id=record.id).exists():
            raise ValidationPlatformError("Other contacts share this identity; ask an identity reviewer to correct the name.")
        changes["display_name"] = {"from": record.identity.display_name, "to": _text(data["display_name"], "Name", maximum=255)}
        record.identity.display_name = changes["display_name"]["to"]
        record.identity.save(update_fields=["display_name", "updated_at"])
    if "categories" in changes:
        record.category = (record.categories or [""])[0]
    if "review_every_days" in changes:
        record.next_review_on = (timezone.localdate() + datetime.timedelta(days=record.review_every_days)) if record.review_every_days else None
    record.save()
    if changes:
        _hist(record, account, "updated", {"changes": changes, "reason": reason}, sensitive=sensitive,
              on_behalf_of=record.owner_person if "represent" in acts else None)
    return record


def set_emergency(*, account, record, acts, kind, priority=None) -> ContactRecord:
    if "edit" not in acts:
        raise PermissionDeniedError("You can't change this contact.")
    if kind and kind not in EMERGENCY_KINDS:
        raise ValidationPlatformError("Unknown emergency category.")
    record.is_emergency = bool(kind)
    record.emergency_kind = kind or ""
    record.emergency_priority = int(priority) if priority not in (None, "") else None
    if kind and "emergency" not in (record.categories or []):
        record.categories = [*(record.categories or []), "emergency"]
    record.save()
    _hist(record, account, "emergency", {"kind": kind, "priority": record.emergency_priority})
    return record


def deactivate(*, account, record, acts, active: bool, reason="") -> ContactRecord:
    if "edit" not in acts:
        raise PermissionDeniedError("You can't change this contact.")
    if not active:
        reason = _text(reason, "Reason", minimum=3, maximum=255)
    record.status, record.inactive_reason = ("active", "") if active else ("inactive", reason)
    record.save(update_fields=["status", "inactive_reason", "updated_at"])
    _hist(record, account, "reactivated" if active else "deactivated", {"reason": reason})
    return record


def mark_verified(*, account, record, acts) -> ContactRecord:
    if "edit" not in acts:
        raise PermissionDeniedError("You can't verify this contact.")
    record.verification_status, record.last_verified_on = "verified", timezone.localdate()
    if record.review_every_days:
        record.next_review_on = timezone.localdate() + datetime.timedelta(days=record.review_every_days)
    record.save()
    _hist(record, account, "verified", {})
    return record


# --- channels and addresses (§7, §8, §10.5) -------------------------------------------------------


def _validate_channel(ctype, value):
    if ctype not in CHANNEL_TYPES:
        raise ValidationPlatformError("Unknown channel type.")
    value = _text(value, "Value", maximum=255)
    if ctype in ("email", "work_email", "personal_email") and not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", value):
        raise ValidationPlatformError("That doesn't look like an email address.")
    if ctype in ("mobile", "personal_mobile", "landline", "phone", "whatsapp", "sms") and len(re.sub(r"\D", "", value)) < 6:
        raise ValidationPlatformError("That doesn't look like a phone number.")
    return value


@transaction.atomic
def add_channel(*, account, record, acts, data, log=True) -> ContactChannel:
    """Editors add current details; anyone who can see a family contact may
    propose one, which waits for an editor to verify it."""
    ctype = data.get("channel_type") or "mobile"
    value = _validate_channel(ctype, data.get("value"))
    # A number or email another contact already has is named first; only
    # contacts the person can see are checked, so nothing private is revealed.
    if not data.get("confirm_duplicate") and not data.get("replaces_id"):
        dupes = possible_duplicates(account, record.family_group, name="\x00", values=[value], exclude=record.id)
        if dupes:
            err = ValidationPlatformError("Another contact already has this: "
                                          + ", ".join(sorted({d.identity.display_name for d in dupes})[:5]) + ". Confirm to add it anyway.")
            err.code = "possible_duplicate"
            raise err
    editor = "edit" in acts
    if not editor and record.ownership_type in ("personal", "business"):
        raise PermissionDeniedError("You can't change this contact.")
    cfg = sensitive_config(record.family_group)
    sensitive = bool(data["is_sensitive"]) if "is_sensitive" in data and editor else ctype in cfg["channels"]
    replaces = None
    if data.get("replaces_id"):
        replaces = record.channels.filter(id=data["replaces_id"], status="current").first() if _uuid_ok(data["replaces_id"]) else None
        if replaces is None:
            raise ValidationPlatformError("The detail being replaced wasn't found.")
    c = ContactChannel.objects.create(record=record, channel_type=ctype, value=value, label=_text(data.get("label"), "Label", required=False, maximum=64),
                                      is_primary=bool(data.get("is_primary")), is_preferred=bool(data.get("is_preferred")), is_sensitive=sensitive,
                                      source=_text(data.get("source"), "Source", required=False, maximum=255),
                                      status="current" if editor else "proposed", recorded_by=account, replaces=replaces,
                                      reason=_text(data.get("reason"), "Reason", required=False, maximum=255),
                                      valid_from=_date(data.get("valid_from"), "Valid from") or timezone.localdate())
    if editor and replaces:
        replaces.status, replaces.valid_until = "outdated", timezone.localdate()
        replaces.save(update_fields=["status", "valid_until", "updated_at"])
    if log:
        _hist(record, account, "channel_added" if editor else "channel_proposed",
              {"type": ctype, "value": value, "replaces": replaces.value if replaces else None, "source": c.source, "reason": c.reason},
              sensitive=sensitive, on_behalf_of=record.owner_person if "represent" in acts else None)
    if not editor:
        _notify_editors(record, account, "A contact detail was suggested", record.identity.display_name)
    return c


def _notify_editors(record, actor, title, body):
    from apps.platform.authz.models import DirectPermissionGrant, RoleAssignment
    from apps.platform.notifications.services import create_notification

    fg = record.family_group
    accounts = {ra.account for ra in RoleAssignment.objects.filter(family_group=fg, is_archived=False, role__permissions__code=PERM_MANAGE).select_related("account")}
    accounts |= {g.account for g in DirectPermissionGrant.objects.filter(family_group=fg, is_archived=False, permission__code=PERM_MANAGE).select_related("account")}
    if record.responsible_account:
        accounts.add(record.responsible_account)
    for a in accounts:
        if a.id != actor.id and "edit" in access(a, record):
            create_notification(recipient=a, department="D04", title=title, body=body, family_group=fg, locked_preview="Contacts update",
                                opens=("ContactRecord", record.id))


@transaction.atomic
def decide_channel(*, account, record, acts, channel, decision, reason="") -> ContactChannel:
    """verify | accept (a proposal) | reject | outdated | incorrect."""
    if "edit" not in acts:
        raise PermissionDeniedError("You can't change this contact.")
    if channel.is_sensitive and "sensitive" not in acts:
        raise PermissionDeniedError("This detail is restricted; someone allowed to see it must decide.")
    old_status = channel.status
    if decision == "accept":
        if channel.status != "proposed":
            raise ValidationPlatformError("Only a suggested detail can be accepted.")
        channel.status, channel.verification_status = "current", "verification_pending"
        if channel.replaces and channel.replaces.status == "current":
            channel.replaces.status, channel.replaces.valid_until = "outdated", timezone.localdate()
            channel.replaces.save(update_fields=["status", "valid_until", "updated_at"])
    elif decision == "verify":
        if channel.status != "current":
            raise ValidationPlatformError("Only a current detail can be verified.")
        channel.verification_status, channel.verified_at, channel.verified_by = "verified", timezone.now(), account
    elif decision in ("reject", "outdated", "incorrect"):
        reason = _text(reason, "Reason", minimum=3, maximum=255)
        channel.status = {"reject": "rejected", "outdated": "outdated", "incorrect": "incorrect"}[decision]
        channel.verification_status = "incorrect" if decision == "incorrect" else ("outdated" if decision == "outdated" else channel.verification_status)
        channel.valid_until = timezone.localdate()
        channel.reason = reason
    else:
        raise ValidationPlatformError("Unknown decision.")
    channel.save()
    _hist(record, account, f"channel_{decision}", {"value": channel.value, "from": old_status, "reason": reason}, sensitive=channel.is_sensitive)
    return channel


def decide_address(*, account, record, acts, address, decision, reason="") -> ContactAddress:
    """verify | outdated, as for phone numbers and emails. A change is a new address with replaces_id."""
    if "edit" not in acts:
        raise PermissionDeniedError("You can't change this contact.")
    if address.is_sensitive and "sensitive" not in acts:
        raise PermissionDeniedError("This detail is restricted; someone allowed to see it must decide.")
    if address.status != "current":
        raise ValidationPlatformError("Only a current address can be changed.")
    if decision == "verify":
        address.verification_status = "verified"
    elif decision == "outdated":
        reason = _text(reason, "Reason", minimum=3, maximum=255)
        address.status, address.verification_status, address.valid_until = "outdated", "outdated", timezone.localdate()
    else:
        raise ValidationPlatformError("Unknown decision.")
    address.save(update_fields=["status", "verification_status", "valid_until", "updated_at"])
    _hist(record, account, f"address_{decision}", {"category": address.category, "reason": reason}, sensitive=address.is_sensitive)
    return address


def add_address(*, account, record, acts, data, log=True) -> ContactAddress:
    if "edit" not in acts:
        raise PermissionDeniedError("You can't change this contact.")
    cat = data.get("category") or "office"
    if cat not in ADDRESS_TYPES:
        raise ValidationPlatformError("Unknown address type.")
    cfg = sensitive_config(record.family_group)
    sensitive = bool(data["is_sensitive"]) if "is_sensitive" in data else cat in cfg["addresses"]
    lat, lng = data.get("latitude"), data.get("longitude")
    try:
        lat = None if lat in (None, "") else round(float(lat), 6)
        lng = None if lng in (None, "") else round(float(lng), 6)
    except ValueError as exc:
        raise ValidationPlatformError("Coordinates must be numbers.") from exc
    if (lat is not None and not -90 <= lat <= 90) or (lng is not None and not -180 <= lng <= 180):
        raise ValidationPlatformError("Coordinates are out of range.")
    a = ContactAddress.objects.create(record=record, category=cat, label=_text(data.get("label"), "Label", required=False, maximum=64),
                                      line1=_text(data.get("line1"), "Address", maximum=255), line2=_text(data.get("line2"), "Line 2", required=False, maximum=255),
                                      area=_text(data.get("area"), "Area", required=False, maximum=128), city=_text(data.get("city"), "City", required=False, maximum=128),
                                      region=_text(data.get("region"), "Region", required=False, maximum=128),
                                      postal_code=_text(data.get("postal_code"), "Postal code", required=False, maximum=32),
                                      country=_text(data.get("country"), "Country", required=False, maximum=64), is_sensitive=sensitive,
                                      latitude=lat, longitude=lng, source=_text(data.get("source"), "Source", required=False, maximum=255),
                                      valid_from=_date(data.get("valid_from"), "Valid from") or timezone.localdate(), recorded_by=account)
    if data.get("replaces_id") and _uuid_ok(data["replaces_id"]):
        record.addresses.filter(id=data["replaces_id"], status="current").update(status="historical", valid_until=timezone.localdate())
    if log:
        _hist(record, account, "address_added", {"category": cat, "city": a.city}, sensitive=sensitive)
    return a


# --- sharing --------------------------------------------------------------------------------------


def share(*, account, record, acts, with_account, sections, can_edit=False, expires_on=None) -> ContactShare:
    if "owner" not in acts:
        raise PermissionDeniedError("Only the owner can share a personal contact.")
    if with_account is None or with_account.id == account.id:
        raise ValidationPlatformError("Choose someone else to share with.")
    if record.family_group and not has_active_membership(person=with_account.person, family_group=record.family_group):
        raise ValidationPlatformError("You can only share with members of your family.")
    sections = [s for s in sections or [] if s in SECTIONS + ["sensitive"]]
    sh, _ = ContactShare.objects.update_or_create(record=record, account=with_account, revoked_at=None, defaults={
        "sections": sections, "can_edit": bool(can_edit), "expires_on": _date(expires_on, "Expiry"), "granted_by": account})
    _hist(record, account, "shared", {"with": with_account.username, "sections": sections, "can_edit": bool(can_edit)})
    _audit(account, record.family_group, "contact.shared", "Contact shared", record.id, to=with_account.username)
    return sh


def unshare(*, account, record, acts, share_id):
    if "owner" not in acts:
        raise PermissionDeniedError("Only the owner can change sharing.")
    sh = record.shares.filter(id=share_id, revoked_at__isnull=True).first() if _uuid_ok(share_id) else None
    if sh is None:
        raise ValidationPlatformError("No such share.")
    sh.revoked_at = timezone.now()
    sh.save(update_fields=["revoked_at", "updated_at"])
    _hist(record, account, "unshared", {"with": sh.account.username})


# --- collections ----------------------------------------------------------------------------------


def collection_visible(account, c: ContactCollection) -> bool:
    if c.owner_account_id == account.id:
        return True
    return c.shared_with_family and has_active_membership(person=account.person, family_group=c.family_group)


def collection_editable(account, c: ContactCollection) -> bool:
    return c.owner_account_id == account.id or (c.shared_with_family and _perm(account, c.family_group, PERM_MANAGE))


def create_collection(*, account, fg, name, description="", shared_with_family=False, tags=None) -> ContactCollection:
    require_member(account, fg)
    if shared_with_family and not _perm(account, fg, PERM_MANAGE):
        raise PermissionDeniedError("Family collections are kept by contact managers.")
    return ContactCollection.objects.create(family_group=fg, owner_account=None if shared_with_family else account,
                                            shared_with_family=bool(shared_with_family), name=_text(name, "Name", maximum=255),
                                            description=_text(description, "Description", required=False), tags=list(tags or [])[:20])


def collection_add(*, account, c, record, remove=False):
    if not collection_editable(account, c):
        raise PermissionDeniedError("You can't change this collection.")
    if not access(account, record):
        raise PermissionDeniedError("Contact not found.")
    if remove:
        c.records.remove(record)
    else:
        if c.shared_with_family and record.ownership_type == "personal":
            raise ValidationPlatformError("A personal contact can't go into a family collection; share it instead.")
        c.records.add(record)


def collections_for(account, fg) -> list:
    qs = ContactCollection.objects.filter(family_group=fg, is_archived=False).filter(Q(owner_account=account) | Q(shared_with_family=True))
    out = []
    for c in qs:
        members = [r for r in c.records.filter(is_archived=False).select_related("identity") if access(account, r)]
        out.append({"id": str(c.id), "name": c.name, "description": c.description, "family": c.shared_with_family,
                    "editable": collection_editable(account, c), "tags": c.tags,
                    "contacts": [{"id": str(r.id), "name": r.identity.display_name} for r in members]})
    return out


# --- representatives, introductions, documents ----------------------------------------------------


def add_representative(*, account, record, acts, name, role="", representative_id=None, starts_on=None, ends_id=None, source=""):
    if "edit" not in acts:
        raise PermissionDeniedError("You can't change this contact.")
    if record.identity.identity_type == "person":
        raise ValidationPlatformError("Representatives are recorded for organisations.")
    rep = None
    if representative_id:
        rep, racts = get_record(account, representative_id)
    start = _date(starts_on, "Start") or timezone.localdate()
    if ends_id:
        old = record.representatives.filter(id=ends_id, ends_on__isnull=True).first() if _uuid_ok(ends_id) else None
        if old is None:
            raise ValidationPlatformError("No current representative to replace.")
        old.ends_on = start
        old.save(update_fields=["ends_on", "updated_at"])
    x = OrganisationRepresentative.objects.create(organisation=record, representative=rep, name=_text(name, "Name", maximum=255),
                                                  role=_text(role, "Role", required=False, maximum=128), starts_on=start,
                                                  source=_text(source, "Source", required=False, maximum=255), recorded_by=account)
    _hist(record, account, "representative", {"name": x.name, "role": x.role, "replaces": str(ends_id) if ends_id else None})
    return x


def add_introduction(*, account, fg, data) -> ContactIntroduction:
    require_member(account, fg)
    first = get_record(account, data["first_id"])[0] if data.get("first_id") else None
    second = get_record(account, data["second_id"])[0] if data.get("second_id") else None
    if not (first or data.get("first_name")) or not (second or data.get("second_name")):
        raise ValidationPlatformError("Say who was introduced to whom.")
    return ContactIntroduction.objects.create(owner=account, family_group=fg, introducer=_text(data.get("introducer"), "Introduced by", maximum=255),
                                              first=first, first_name=_text(data.get("first_name"), "Name", required=False, maximum=255),
                                              second=second, second_name=_text(data.get("second_name"), "Name", required=False, maximum=255),
                                              introduced_on=_date(data.get("introduced_on"), "Date"), context=_text(data.get("context"), "Context", required=False),
                                              relationship_id=data.get("relationship_id") if _uuid_ok(data.get("relationship_id")) else None)


def introductions_for(account) -> list:
    def name(rec, fallback):
        return rec.identity.display_name if rec and access(account, rec) else fallback or "(a contact you can no longer see)"

    return [{"id": str(i.id), "introducer": i.introducer, "first": name(i.first, i.first_name), "second": name(i.second, i.second_name),
             "on": i.introduced_on, "context": i.context} for i in ContactIntroduction.objects.filter(owner=account).select_related("first__identity", "second__identity")]


def attach_document(*, account, record, acts, document_id):
    if "edit" not in acts:
        raise PermissionDeniedError("You can't change this contact.")
    if not record.family_group or not can_view_record(account=account, family_group=record.family_group, object_type="Document", object_id=document_id):
        raise ValidationPlatformError("You can only attach a document you can see.")
    record.document_ids = sorted({*record.document_ids, str(document_id)})
    record.save(update_fields=["document_ids", "updated_at"])
    _hist(record, account, "document_attached", {"document_id": str(document_id)})


def make_emergency_contact(*, account, record, acts, purpose="primary", relationship="") -> object:
    """Add this contact to your own D15 emergency contacts, so welfare uses one
    list (§11). Listing someone never gives them decisions or access."""
    from apps.departments.welfare.response import save_contact

    phone = next((c["value"] for c in serialize(account, record, acts)["channels"]
                  if c["channel_type"] in ("mobile", "personal_mobile", "phone", "landline", "whatsapp")), "")
    email = next((c["value"] for c in serialize(account, record, acts)["channels"] if "email" in c["channel_type"]), "")
    if not phone and not email:
        raise ValidationPlatformError("This contact has no phone number or email you can see.")
    linked = record.identity.linked_person
    return save_contact(account=account, data={"name": record.identity.display_name, "phone": phone[:40], "email": email,
                                               "purpose": purpose, "relationship": relationship[:120],
                                               "username": linked.account.username if linked and hasattr(linked, "account") else ""})


# --- search and maintenance -----------------------------------------------------------------------


def directory(account, fg, params) -> list:
    rows = []
    q = (params.get("q") or "").strip().lower()
    qd = _digits(q)
    coll = None
    if params.get("collection") and _uuid_ok(params["collection"]):
        coll = ContactCollection.objects.filter(id=params["collection"], family_group=fg).first()
        if coll is None or not collection_visible(account, coll):
            return []
    from apps.platform.common.api.filters import person_ids

    people = person_ids(params)  # the administrator view's person filter
    for r in visible_contact_records(account=account, family_group=fg).select_related(
        "identity", "business", "owner_person", "created_by", "responsible_account"
    )[:2000]:
        if coll is not None and not coll.records.filter(id=r.id).exists():
            continue
        if people is not None:
            related = {
                str(r.owner_person_id) if r.owner_person_id else None,
                str(r.created_by.person_id) if r.created_by_id and r.created_by.person_id else None,
                str(r.responsible_account.person_id) if r.responsible_account_id and r.responsible_account.person_id else None,
                str(r.identity.linked_person_id) if r.identity.linked_person_id else None,
            }
            if not (related & people):
                continue
        acts = access(account, r)
        d = serialize(account, r, acts)
        if params.get("ownership") and d["ownership_type"] != params["ownership"]:
            continue
        if params.get("type") and d["identity_type"] != params["type"]:
            continue
        if params.get("status") and d["status"] != params["status"]:
            continue
        if params.get("verification") and d["verification_status"] != params["verification"]:
            continue
        if params.get("category") and params["category"] not in d["categories"]:
            continue
        if params.get("emergency") == "true" and not d["is_emergency"]:
            continue
        if params.get("country") and not any(params["country"].lower() in (a["country"] or "").lower() for a in d["addresses"]):
            continue
        if params.get("verified_before"):
            lim = _date(params["verified_before"], "verified_before")
            if d["last_verified_on"] and d["last_verified_on"] >= lim:
                continue
        if q:
            text = " ".join([d["display_name"], d["organisation_name"], d["title"], d["occupation"], " ".join(d["categories"]),
                             " ".join(d["tags"]), *[c["value"] for c in d["channels"]],
                             *[f"{a['area']} {a['city']} {a['region']} {a['country']}" for a in d["addresses"]],
                             " ".join(r.identity.aliases or [])]).lower()
            if q not in text and not (qd and len(qd) >= 6 and any(qd in _digits(c["value"]) for c in d["channels"])):
                continue
        rows.append(d)
    rows.sort(key=lambda x: (x["status"] != "active", x["display_name"].lower()))
    return rows


def maintenance(account, fg) -> dict:
    """For people who keep contacts: reviews due, missing details, suggestions."""
    today = timezone.localdate()
    due, missing, proposals = [], [], []
    for r in visible_contact_records(account=account, family_group=fg, include_inactive=False):
        acts = access(account, r)
        if "edit" not in acts:
            continue
        if r.next_review_on and r.next_review_on <= today:
            due.append({"id": str(r.id), "name": r.identity.display_name, "due": r.next_review_on})
        if not r.channels.filter(status="current", is_archived=False).exists():
            missing.append({"id": str(r.id), "name": r.identity.display_name, "missing": "no current phone or email"})
        for c in r.channels.filter(status="proposed").select_related("recorded_by"):
            if (c.is_sensitive and "sensitive" not in acts):
                continue
            proposals.append({"contact_id": str(r.id), "name": r.identity.display_name, "channel_id": str(c.id), "value": c.value,
                              "type": c.channel_type, "by": c.recorded_by.username if c.recorded_by else None, "reason": c.reason})
    return {"reviews_due": due, "missing": missing, "proposals": proposals}


def emergency_directory(account, fg) -> list:
    rows = [d for d in directory(account, fg, {"emergency": "true"}) if d["status"] == "active"]
    return sorted(rows, key=lambda d: (d["emergency_priority"] or 99, d["display_name"]))


# --- identity review and merges -------------------------------------------------------------------


def identity_candidates(account, fg) -> list:
    """Possible duplicate identities among the family's shared contacts.
    Personal contacts never appear here (§4.5)."""
    if not _perm(account, fg, PERM_REVIEW):
        raise PermissionDeniedError("Identity review needs an identity reviewer.")
    recs = ContactRecord.objects.filter(family_group=fg, ownership_type__in=["family", "institutional"], is_archived=False).select_related("identity")
    idents: dict = {}
    for r in recs:
        if r.identity.merged_into_id:
            continue
        i = idents.setdefault(r.identity_id, {"identity": r.identity, "values": set(), "records": 0})
        i["records"] += 1
        for c in r.channels.filter(status="current"):
            i["values"].add(_digits(c.value) or c.value.lower())
    items = list(idents.values())
    pairs = []
    for n, a in enumerate(items):
        for b in items[n + 1:]:
            same_name = _norm(a["identity"].display_name) == _norm(b["identity"].display_name)
            shared = a["values"] & b["values"]
            if same_name or shared:
                pairs.append({"a": {"id": str(a["identity"].id), "name": a["identity"].display_name, "records": a["records"]},
                              "b": {"id": str(b["identity"].id), "name": b["identity"].display_name, "records": b["records"]},
                              "why": "same name" if same_name else "shared phone or email"})
    return pairs


@transaction.atomic
def merge_identities(*, account, fg, keep_id, dup_id, reason) -> IdentityMergeRecord:
    if not _perm(account, fg, PERM_REVIEW):
        raise PermissionDeniedError("Merging identities needs an identity reviewer.")
    if keep_id == dup_id:
        raise ValidationPlatformError("Pick two different identities.")
    keep = ContactIdentity.objects.filter(id=keep_id, merged_into__isnull=True).first() if _uuid_ok(keep_id) else None
    dup = ContactIdentity.objects.filter(id=dup_id, merged_into__isnull=True).first() if _uuid_ok(dup_id) else None
    if not keep or not dup:
        raise ValidationPlatformError("Identity not found.")
    # Reviewers may only merge identities the family's shared contacts use.
    fam = ContactRecord.objects.filter(family_group=fg, ownership_type__in=["family", "institutional"])
    if not fam.filter(identity=keep).exists() or not fam.filter(identity=dup).exists():
        raise PermissionDeniedError("Both identities must be used by the family's shared contacts.")
    if keep.linked_person_id and dup.linked_person_id and keep.linked_person_id != dup.linked_person_id:
        raise ValidationPlatformError("These are linked to two different family members; they can't be the same identity.")
    reason = _text(reason, "Reason", minimum=10)
    moved = list(ContactRecord.objects.filter(identity=dup).values_list("id", flat=True))
    ContactRecord.objects.filter(identity=dup).update(identity=keep)
    keep.aliases = sorted({*keep.aliases, dup.display_name, *dup.aliases} - {keep.display_name})
    if not keep.linked_person_id and dup.linked_person_id:
        keep.linked_person_id = dup.linked_person_id
    keep.save()
    dup.merged_into, dup.is_archived = keep, True
    dup.save()
    m = IdentityMergeRecord.objects.create(family_group=fg, keep=keep, duplicate=dup, moved_record_ids=[str(x) for x in moved], reason=reason,
                                           merged_by=account)
    for rid in moved:
        _hist(ContactRecord.objects.get(id=rid), account, "identity_merged", {"from": dup.display_name, "into": keep.display_name})
    record_audit(department="D04", action="identity.merged", summary=f"{dup.display_name} merged into {keep.display_name}", actor=account,
                 family_group=fg, object_type="IdentityMergeRecord", object_id=str(m.id))
    return m


@transaction.atomic
def undo_merge(*, account, fg, merge: IdentityMergeRecord, reason) -> IdentityMergeRecord:
    if not _perm(account, fg, PERM_REVIEW):
        raise PermissionDeniedError("Undoing a merge needs an identity reviewer.")
    if merge.undone_at:
        raise ValidationPlatformError("Already undone.")
    reason = _text(reason, "Reason", minimum=10)
    ContactRecord.objects.filter(id__in=merge.moved_record_ids).update(identity=merge.duplicate)
    dup = merge.duplicate
    dup.merged_into, dup.is_archived = None, False
    dup.save()
    keep = merge.keep
    keep.aliases = [a for a in keep.aliases if a != dup.display_name]
    keep.save(update_fields=["aliases", "updated_at"])
    merge.undone_at, merge.undone_by, merge.undo_reason = timezone.now(), account, reason
    merge.save()
    return merge


# --- import and export ----------------------------------------------------------------------------


def _cell(v) -> str:
    v = "" if v is None else str(v)
    return "'" + v if v[:1] in ("=", "+", "-", "@", "\t", "\r") and not re.match(r"^\+\d[\d\s()-]+$", v) else v


def export_csv(account, fg, params) -> str:
    rows = directory(account, fg, params)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["Name", "Organisation", "Title", "Ownership", "Categories", "Phones", "Emails", "Addresses", "Status", "Verified"])
    for d in rows:
        phones = "; ".join(c["value"] for c in d["channels"] if "email" not in c["channel_type"] and c["channel_type"] not in ("website", "social", "professional"))
        mails = "; ".join(c["value"] for c in d["channels"] if "email" in c["channel_type"])
        addrs = "; ".join(", ".join(x for x in (a["line1"], a["city"], a["country"]) if x) for a in d["addresses"])
        w.writerow([_cell(d["display_name"]), _cell(d["organisation_name"]), _cell(d["title"]), d["ownership_type"], _cell(", ".join(d["categories"])),
                    _cell(phones), _cell(mails), _cell(addrs), d["status"], d["last_verified_on"] or ""])
    record_audit(department="D04", action="contacts.exported", summary=f"{len(rows)} contacts exported (CSV)", actor=account, family_group=fg)
    return buf.getvalue()


def _vesc(s: str) -> str:
    return (s or "").replace("\\", "\\\\").replace(",", "\\,").replace(";", "\\;").replace("\n", "\\n")


def export_vcard(account, fg, params) -> str:
    out = []
    for d in directory(account, fg, params):
        out += ["BEGIN:VCARD", "VERSION:3.0", f"FN:{_vesc(d['display_name'])}"]
        if d["organisation_name"]:
            out.append(f"ORG:{_vesc(d['organisation_name'])}")
        if d["title"]:
            out.append(f"TITLE:{_vesc(d['title'])}")
        for c in d["channels"]:
            if "email" in c["channel_type"]:
                out.append(f"EMAIL;TYPE={'WORK' if c['channel_type'] == 'work_email' else 'INTERNET'}:{_vesc(c['value'])}")
            elif c["channel_type"] == "website":
                out.append(f"URL:{_vesc(c['value'])}")
            elif c["channel_type"] in ("mobile", "personal_mobile", "landline", "phone", "whatsapp", "sms"):
                out.append(f"TEL;TYPE={'CELL' if 'mobile' in c['channel_type'] or c['channel_type'] == 'whatsapp' else 'VOICE'}:{_vesc(c['value'])}")
        for a in d["addresses"]:
            out.append(f"ADR;TYPE={'HOME' if a['category'] == 'residential' else 'WORK'}:;;{_vesc(a['line1'])};{_vesc(a['city'])};{_vesc(a['region'])};"
                       f"{_vesc(a['postal_code'])};{_vesc(a['country'])}")
        out.append("END:VCARD")
    record_audit(department="D04", action="contacts.exported", summary="Contacts exported (vCard)", actor=account, family_group=fg)
    return "\r\n".join(out) + ("\r\n" if out else "")


def _parse_vcards(text: str) -> tuple[list, list]:
    rows, errors, cur = [], [], None
    lines = []
    for raw in text.replace("\r\n", "\n").split("\n"):
        if raw[:1] in (" ", "\t") and lines:
            lines[-1] += raw[1:]
        else:
            lines.append(raw)
    for n, line in enumerate(lines, start=1):
        if not line.strip():
            continue
        key, _, val = line.partition(":")
        name = key.split(";")[0].upper()
        val = val.replace("\\n", "\n").replace("\\,", ",").replace("\\;", ";")
        if name == "BEGIN":
            cur = {"name": "", "organisation": "", "title": "", "phones": [], "emails": [], "addresses": [], "notes": ""}
        elif name == "END" and cur is not None:
            if cur["name"]:
                rows.append(cur)
            else:
                errors.append(f"Card ending on line {n} has no name.")
            cur = None
        elif cur is None:
            continue
        elif name == "FN":
            cur["name"] = val.strip()[:255]
        elif name == "ORG":
            cur["organisation"] = val.split(";")[0].strip()[:255]
        elif name == "TITLE":
            cur["title"] = val.strip()[:128]
        elif name == "TEL":
            cur["phones"].append(val.strip()[:64])
        elif name == "EMAIL":
            cur["emails"].append(val.strip()[:255])
        elif name == "ADR":
            parts = (val.split(";") + [""] * 7)[:7]
            cur["addresses"].append({"line1": parts[2], "city": parts[3], "region": parts[4], "postal_code": parts[5], "country": parts[6],
                                     "category": "residential" if "HOME" in key.upper() else "office"})
        elif name == "NOTE":
            cur["notes"] = val[:2000]
    return rows, errors


def _parse_csv(text: str) -> tuple[list, list]:
    reader = csv.DictReader(io.StringIO(text))
    fields = {(f or "").strip().lower() for f in (reader.fieldnames or [])}
    if "name" not in fields:
        raise ValidationPlatformError("The CSV needs a name column.")
    rows, errors = [], []
    for n, raw in enumerate(reader, start=2):
        row = {(k or "").strip().lower(): (v or "").strip() for k, v in raw.items()}
        if not row.get("name"):
            errors.append(f"Row {n}: no name.")
            continue
        rows.append({"name": row["name"][:255], "organisation": row.get("organisation", "")[:255], "title": row.get("title", "")[:128],
                     "phones": [p for p in (row.get("phone", ""), row.get("mobile", "")) if p], "emails": [e for e in (row.get("email", ""),) if e],
                     "addresses": [{"line1": row["address"], "city": row.get("city", ""), "country": row.get("country", ""), "category": "office"}]
                     if row.get("address") else [], "notes": row.get("notes", ""), "category": row.get("category", "")})
    return rows, errors


def import_preview(*, account, fg, text, file_name, ownership="personal") -> ContactImport:
    require_member(account, fg)
    if ownership not in ("personal", "family"):
        raise ValidationPlatformError("Import into your own contacts or the family's.")
    if ownership == "family" and not _perm(account, fg, PERM_MANAGE):
        raise PermissionDeniedError("Only contact managers import family contacts.")
    if len(text) > 2_000_000:
        raise ValidationPlatformError("The file is too large.")
    fmt = "vcf" if "BEGIN:VCARD" in text[:5000].upper() else "csv"
    rows, errors = _parse_vcards(text) if fmt == "vcf" else _parse_csv(text)
    for r in rows:
        bad = []
        for p in r["phones"]:
            if len(re.sub(r"\D", "", p)) < 6:
                bad.append(f"phone '{p}'")
        for e in r["emails"]:
            if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", e):
                bad.append(f"email '{e}'")
        r["problems"] = bad
        r["duplicates"] = sorted({d.identity.display_name for d in possible_duplicates(account, fg, name=r["name"], values=r["phones"] + r["emails"])})
    return ContactImport.objects.create(family_group=fg, owner=account, ownership_type=ownership, file_name=(file_name or "")[:255], file_format=fmt,
                                        rows=rows[:5000], errors=errors[:500])


def import_payload(imp: ContactImport) -> dict:
    return {"id": str(imp.id), "format": imp.file_format, "ownership": imp.ownership_type, "status": imp.status, "errors": imp.errors,
            "rows": [{"n": n, "name": r["name"], "organisation": r["organisation"], "phones": r["phones"], "emails": r["emails"],
                      "problems": r["problems"], "duplicates": r["duplicates"]} for n, r in enumerate(imp.rows)],
            "created": len(imp.created_ids)}


@transaction.atomic
def import_apply(*, account, fg, imp: ContactImport, skip=()) -> ContactImport:
    if imp.owner_id != account.id or imp.status != "preview":
        raise ValidationPlatformError("This import can't be applied.")
    skip = {int(x) for x in skip or []}
    created = []
    for n, r in enumerate(imp.rows):
        if n in skip or r["problems"]:
            continue
        rec = create_contact(account=account, fg=fg, data={
            "ownership_type": imp.ownership_type, "display_name": r["name"], "organisation_name": r["organisation"], "title": r["title"],
            "categories": [r["category"]] if r.get("category") else [], "shared_notes": r["notes"] if imp.ownership_type == "family" else "",
            "private_notes": r["notes"] if imp.ownership_type == "personal" else "", "confirm_duplicate": True,
            "channels": [{"channel_type": "mobile", "value": p, "source": f"Import {imp.file_name}"} for p in r["phones"]]
            + [{"channel_type": "email", "value": e, "source": f"Import {imp.file_name}"} for e in r["emails"]],
            "addresses": [{**a, "source": f"Import {imp.file_name}"} for a in r["addresses"] if a.get("line1")]})
        created.append(str(rec.id))
    imp.created_ids, imp.status, imp.applied_at = created, "applied", timezone.now()
    imp.save()
    record_audit(department="D04", action="contacts.imported", summary=f"{len(created)} contacts imported", actor=account, family_group=fg,
                 object_type="ContactImport", object_id=str(imp.id))
    return imp


@transaction.atomic
def import_rollback(*, account, fg, imp: ContactImport) -> dict:
    """Remove imported contacts nobody has touched since; keep the rest."""
    if imp.owner_id != account.id or imp.status != "applied":
        raise ValidationPlatformError("Only an applied import of yours can be rolled back.")
    removed, kept = 0, 0
    for rid in imp.created_ids:
        r = ContactRecord.objects.filter(id=rid, is_archived=False).first()
        if r is None:
            continue
        if r.history.exclude(action="created").exists():
            kept += 1
            continue
        r.is_archived = True
        r.save(update_fields=["is_archived", "updated_at"])
        removed += 1
    imp.status = "rolled_back"
    imp.save(update_fields=["status", "updated_at"])
    return {"removed": removed, "kept": kept}


# --- background -----------------------------------------------------------------------------------


def contacts_daily(today: datetime.date | None = None) -> int:
    from apps.platform.notifications.services import create_notification

    today = today or timezone.localdate()
    n = 0
    for r in ContactRecord.objects.filter(is_archived=False, status="active", next_review_on__lte=today).select_related("identity", "family_group"):
        who = r.owner_account if r.ownership_type == "personal" else r.responsible_account
        if who is not None and access(who, r):
            create_notification(recipient=who, department="D04", title="A contact is due for review", body=r.identity.display_name,
                                family_group=r.family_group, locked_preview="Contacts reminder", opens=("ContactRecord", r.id))
            n += 1
        r.next_review_on = today + datetime.timedelta(days=r.review_every_days or 30)
        r.save(update_fields=["next_review_on", "updated_at"])
    return n


# Backwards-compatible helpers.
def create_personal_contact(*, account, display_name: str, channel_type: str, value: str, family_group=None):
    if not display_name or not value:
        raise ValidationPlatformError("display_name and channel value are required.")
    if family_group is not None:
        return create_contact(account=account, fg=family_group, data={"display_name": display_name, "confirm_duplicate": True,
                                                                      "channels": [{"channel_type": channel_type or "mobile", "value": value, "is_primary": True}]})
    identity = ContactIdentity.objects.create(display_name=display_name, created_by=account)
    record = ContactRecord.objects.create(identity=identity, ownership_type="personal", owner_account=account, owner_person=account.person,
                                          created_by=account)
    ContactChannel.objects.create(record=record, channel_type=channel_type or "phone", value=value, is_primary=True, recorded_by=account)
    return record


def serialize_record(*, record, account, family_group=None) -> dict:
    return serialize(account, record, access(account, record))
