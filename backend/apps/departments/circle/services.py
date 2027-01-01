"""The console's Circle management.

Everything here is for the console only: the directory, profiles, member types and invitations. The
one thing others ever see is `circle_person_card`, shown beside something a Circle person took part in,
and only to people who can see that thing.
"""

from __future__ import annotations

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.platform.audit.services import record_audit
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError

from .models import CircleMemberType, CircleProfile, CircleProfileChange

DEFAULT_TYPES = [
    ("Relative", "Related by blood, without the Family name"),
    ("In-law", "Related by marriage"),
    ("Friend of the family", "Close to the family, not related"),
    ("Business partner", "Works with the family in business"),
    ("Worker", "Works for the family or a family business"),
    ("Professional", "A lawyer, accountant or other adviser"),
]


def require_console(account, family_group):
    from apps.surfaces.console import manages_family

    if not manages_family(account, family_group):
        raise PermissionDeniedError("Only the family affairs manager manages the circle.")


def _audit(actor, family_group, action, summary, object_type="CircleProfile", object_id=""):
    record_audit(department="D02", action=f"circle.{action}", summary=summary[:255], actor=actor, family_group=family_group,
                 object_type=object_type, object_id=str(object_id))


# --- member types --------------------------------------------------------------------------------


def member_types(family_group, include_retired=True):
    """The family's list, started with the defaults the first time it's asked for."""
    if not CircleMemberType.objects.filter(family_group=family_group).exists():
        CircleMemberType.objects.bulk_create([CircleMemberType(family_group=family_group, name=n, description=d, position=i)
                                              for i, (n, d) in enumerate(DEFAULT_TYPES)])
    qs = CircleMemberType.objects.filter(family_group=family_group)
    return list(qs if include_retired else qs.filter(retired_at__isnull=True))


def add_type(*, actor, family_group, name, description=""):
    require_console(actor, family_group)
    name = (name or "").strip()
    if not name:
        raise ValidationPlatformError("Give the type a name.")
    if CircleMemberType.objects.filter(family_group=family_group, name__iexact=name).exists():
        raise ValidationPlatformError("There's already a type with that name.")
    last = CircleMemberType.objects.filter(family_group=family_group).order_by("-position").first()
    t = CircleMemberType.objects.create(family_group=family_group, name=name[:80], description=(description or "").strip()[:255],
                                        position=(last.position + 1) if last else 0)
    _audit(actor, family_group, "type_added", f"Circle member type added: {t.name}", "CircleMemberType", t.id)
    return t


def change_type(*, actor, family_group, member_type, name=None, description=None, retired=None):
    require_console(actor, family_group)
    if name is not None:
        name = name.strip()
        if not name:
            raise ValidationPlatformError("Give the type a name.")
        if CircleMemberType.objects.filter(family_group=family_group, name__iexact=name).exclude(id=member_type.id).exists():
            raise ValidationPlatformError("There's already a type with that name.")
        member_type.name = name[:80]
    if description is not None:
        member_type.description = description.strip()[:255]
    if retired is not None:
        member_type.retired_at = timezone.now() if retired else None
    member_type.save()
    _audit(actor, family_group, "type_changed", f"Circle member type changed: {member_type.name}"
           + (" (retired)" if member_type.retired_at else ""), "CircleMemberType", member_type.id)
    return member_type


# --- the directory and profiles -------------------------------------------------------------------


def circle_accounts(family_group):
    """Every Family Circle account the family's console looks after: those with a profile in this
    family, and those without any profile yet ("Needs details")."""
    from apps.platform.identity.models import UserAccount

    return (UserAccount.objects.filter(realm="outside").filter(
        Q(circle_profile__family_group=family_group) | Q(circle_profile__isnull=True))
        .select_related("person").order_by("username"))


def _profile_of(account):
    return getattr(account, "circle_profile", None) if hasattr(account, "circle_profile") else None


def directory(*, actor, family_group, type_id=None, connected_id=None, q=""):
    require_console(actor, family_group)
    accounts = circle_accounts(family_group).prefetch_related("circle_profile__types", "circle_profile__connected_through")
    if type_id:
        accounts = accounts.filter(circle_profile__types__id=type_id)
    if connected_id:
        accounts = accounts.filter(circle_profile__connected_through__id=connected_id)
    q = (q or "").strip()
    if q:
        accounts = accounts.filter(Q(username__icontains=q) | Q(person__legal_name__icontains=q) | Q(person__preferred_name__icontains=q)
                                   | Q(circle_profile__phone__icontains=q) | Q(circle_profile__email__icontains=q))
    return list(accounts.distinct())


def _connected(family_group, person_ids):
    from apps.platform.authz.services import has_active_membership
    from apps.platform.identity.models import Person

    people = list(Person.objects.filter(id__in=[p for p in (person_ids or []) if p]))
    if not people:
        raise ValidationPlatformError("Name at least one family member they're connected through.")
    for p in people:
        if not has_active_membership(person=p, family_group=family_group):
            raise ValidationPlatformError(f"{p} isn't an active member of this family.")
    return people


def _types(family_group, type_ids):
    types = list(CircleMemberType.objects.filter(family_group=family_group, id__in=[t for t in (type_ids or []) if t]))
    if not types:
        raise ValidationPlatformError("Choose at least one member type.")
    return types


def save_profile(*, actor, family_group, account, type_ids, connected_ids, phone="", email="", notes=""):
    require_console(actor, family_group)
    if account.realm != "outside":
        raise ValidationPlatformError("Only Family Circle accounts have a circle profile.")
    existing = _profile_of(account)
    if existing is not None and existing.family_group_id != family_group.id:
        raise PermissionDeniedError("That person is in another family's circle.")
    types, people = _types(family_group, type_ids), _connected(family_group, connected_ids)
    with transaction.atomic():
        profile, made = CircleProfile.objects.get_or_create(account=account, defaults={"family_group": family_group, "invited_by": actor})
        new_phone, new_email = (phone or "").strip()[:40], (email or "").strip()
        if not made:
            _log(profile, actor, "phone", profile.phone, new_phone)
            _log(profile, actor, "email", profile.email, new_email)
        profile.phone, profile.email, profile.notes = new_phone, new_email, (notes or "").strip()
        profile.save()
        profile.types.set(types)
        profile.connected_through.set(people)
    _audit(actor, family_group, "profile_saved" if not made else "profile_added",
           f"{account.username}: {', '.join(t.name for t in types)}, through {', '.join(str(p) for p in people)}", object_id=profile.id)
    return profile


def invite(*, actor, family_group, username, legal_name, date_of_birth, type_ids, connected_ids, phone="", email="", notes=""):
    """Create a Family Circle account and its profile together, and give the sign-in code."""
    from apps.platform.authn.services import create_member_account

    require_console(actor, family_group)
    _types(family_group, type_ids)
    _connected(family_group, connected_ids)  # checked before the account exists
    with transaction.atomic():
        account, handoff = create_member_account(holder=actor, username=username, legal_name=legal_name, date_of_birth=date_of_birth,
                                                 realm="outside", family_group_id=None)
        save_profile(actor=actor, family_group=family_group, account=account, type_ids=type_ids, connected_ids=connected_ids,
                     phone=phone, email=email, notes=notes)
    return account, handoff


# --- what's shared with them --------------------------------------------------------------------


def shared_with(account, include_private=False) -> list[dict]:
    """Everything currently shared with this Circle person. Businesses today; funds, documents and
    chats join here as they're opened to the wider family. A private business is left out (the console must never
    learn it exists); `include_private` is for ending every share when a person is removed."""
    from apps.departments.businesses.models import BusinessMember

    rows = []
    shares = BusinessMember.objects.filter(account=account, ended_at__isnull=True).select_related("business", "appointed_by")
    if not include_private:
        shares = shares.exclude(business__ownership="private")
    for m in shares:
        rows.append({"kind": "business", "id": str(m.id), "record_id": str(m.business_id), "name": m.business.name,
                     "access": "Can edit" if m.can_edit else "Can view", "purpose": m.purpose,
                     "until": str(m.expires_on) if m.expires_on else None,
                     "shared_by": m.appointed_by.username if m.appointed_by_id else None, "since": m.created_at})
    from apps.departments.finance.services import active_grants

    labels = {"summary": "Sees the total", "member": "Linked member", "view": "Sees the records"}
    for g in active_grants().filter(account=account).select_related("entity", "granted_by"):
        rows.append({"kind": "fund", "id": str(g.id), "record_id": str(g.entity_id), "name": g.entity.name,
                     "access": labels.get(g.access_level, g.access_level), "purpose": g.reason,
                     "until": g.expires_at.date().isoformat() if g.expires_at else None,
                     "shared_by": g.granted_by.username if g.granted_by_id else None, "since": g.created_at})
    return rows


def take_back(*, actor, family_group, kind, share_id, reason):
    require_console(actor, family_group)
    if kind == "fund":
        from apps.departments.finance import services as fin
        from apps.departments.finance.models import FinancialAccessGrant

        g = FinancialAccessGrant.objects.filter(id=share_id, entity__family_group=family_group, account__realm="outside",
                                                is_archived=False).select_related("entity", "account").first()
        if g is None:
            raise PermissionDeniedError("Not found.")
        fin.revoke_access(account=actor, entity=g.entity, grant=g, reason=reason)
        fin._notify([g.account], g.entity, f"You no longer have access to {g.entity.name}", "")
        return g
    if kind != "business":
        raise ValidationPlatformError("Unknown kind of share.")
    from apps.departments.businesses import services as biz
    from apps.departments.businesses.models import BusinessMember

    m = BusinessMember.objects.filter(id=share_id, business__family_group=family_group, account__realm="outside").select_related(
        "business").first()
    if m is None or m.business.ownership == "private":
        raise PermissionDeniedError("Not found.")  # a private business is not the console's to see or change
    return biz.close_member(actor=actor, business=m.business, member_row=m, reason=reason)


def end_private_shares(actor, account) -> None:
    """Someone removed from the Circle also leaves any private business that added them. The owner is told; the console isn't."""
    from django.utils import timezone

    from apps.departments.businesses import services as biz
    from apps.departments.businesses.models import BusinessMember

    for m in BusinessMember.objects.filter(account=account, ended_at__isnull=True, business__ownership="private").select_related("business__owner_person"):
        m.ended_at, m.ended_by, m.end_reason = timezone.now(), actor, "Removed from the Circle"
        m.save(update_fields=["ended_at", "ended_by", "end_reason", "updated_at"])
        biz._notify([getattr(m.business.owner_person, "account", None)], m.business, f"{_person_name(account)} no longer has access to {m.business.name}")


def _person_name(account) -> str:
    return account.person.display_name if account.person_id else account.username


def share_business(*, actor, family_group, account, business_id, role, modules=None, expires_on=None, profession="",
                   organisation="", purpose="", can_edit=False):
    """The console adds a Family Circle person to a family business workspace, as staff or an external
    professional. Workspace managers can do the same from the
    workspace, by username."""
    require_console(actor, family_group)
    from apps.departments.businesses import services as biz
    from apps.departments.businesses.models import Business

    if getattr(account, "realm", "family") != "outside":
        raise ValidationPlatformError("Only Family Circle accounts are shared with here.")
    business = (Business.objects.filter(id=business_id, family_group=family_group, is_archived=False).exclude(ownership="private").first()
                if business_id else None)  # a private business is never offered to the console
    if business is None:
        raise ValidationPlatformError("Choose a business.")
    if business.review_status != Business.Review.APPROVED:
        raise ValidationPlatformError("That business isn't approved yet.")
    m = biz.place_member(actor=actor, business=business, member=account, role=role, modules=modules, expires_on=expires_on,
                         profession=profession, organisation=organisation, purpose=purpose, can_edit=can_edit)
    _audit(actor, family_group, "business_shared", f"{account.username}: {business.name} as {m.get_role_display()}",
           object_type="BusinessMember", object_id=m.id)
    return m


def businesses_to_share(*, actor, family_group) -> list:
    """Approved family businesses, for the console's "Add to a business"."""
    require_console(actor, family_group)
    from apps.departments.businesses.models import Business

    return [{"id": str(b.id), "name": b.name, "modules": list(b.modules or Business.MODULES)}
            for b in Business.objects.filter(family_group=family_group, is_archived=False, review_status=Business.Review.APPROVED)
            .exclude(ownership="private").order_by("name")]


# --- the one thing others see -----------------------------------------------------------------


def circle_person_card(account) -> dict | None:
    """Basic details of a Circle person, for family members who see something they took part in (a
    fund they recorded on, later a chat): name, member types, who they're connected through, and how
    to reach them. Never the rest of the profile."""
    if account is None or getattr(account, "realm", "family") != "outside":
        return None
    person = getattr(account, "person", None)
    profile = _profile_of(account)
    return {
        "username": account.username,
        "name": (person.preferred_name or person.legal_name) if person else account.username,
        "types": [t.name for t in profile.types.all()] if profile else [],
        "connected_through": [str(p) for p in profile.connected_through.all()] if profile else [],
        "phone": profile.phone if profile else "",
        "email": profile.email if profile else "",
        "circle": True,
    }


# --- their own profile, in Family Circle --------------

FIELD_LABELS = {"phone": "Phone", "email": "Email", "photo": "Photo"}
PHOTO_TYPES = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}
PHOTO_MAX_BYTES = 5 * 1024 * 1024


def _log(profile, actor, field, old, new):
    if (old or "") == (new or ""):
        return None
    return CircleProfileChange.objects.create(profile=profile, field=field, old_value=(old or "")[:320], new_value=(new or "")[:320],
                                              changed_by=actor)


def changes_of(profile, limit=50) -> list:
    return [{"field": c.field, "label": FIELD_LABELS.get(c.field, c.field), "from": c.old_value, "to": c.new_value,
             "by": c.changed_by.username if c.changed_by_id else None, "by_self": c.changed_by_id == profile.account_id,
             "at": c.created_at}
            for c in profile.changes.select_related("changed_by")[:limit]]


def own_profile(account):
    """A Circle person's own profile. Every Circle account has one; without it there's nothing to show."""
    if getattr(account, "realm", "family") != "outside":
        raise PermissionDeniedError("This is for Family Circle accounts.")
    profile = _profile_of(account)
    if profile is None:
        raise PermissionDeniedError("Your profile isn't ready yet. Contact the family for help.")
    return profile


def my_profile_dict(account) -> dict:
    """What Family Circle shows the person about themselves. Member types, connections and the change
    log are the console's (circle-app wording rule), so they aren't sent."""
    profile = own_profile(account)
    person = account.person
    return {
        "username": account.username,
        "name": (person.preferred_name or person.legal_name) if person else account.username,
        "legal_name": person.legal_name if person else "",
        "phone": profile.phone, "email": profile.email, "has_photo": profile.photo_id is not None,
        "photo_version": profile.photo.checksum_sha256[:12] if profile.photo_id else "",
        "messages": profile.messages_enabled,
        "since": profile.created_at,
    }


def update_own_contact(*, account, phone=None, email=None):
    """Their own phone and email. Each change is logged from what to what."""
    from django.core.exceptions import ValidationError
    from django.core.validators import validate_email

    profile = own_profile(account)
    changed = []
    with transaction.atomic():
        if phone is not None:
            new = (phone or "").strip()[:40]
            if new and not all(ch.isdigit() or ch in "+ -()" for ch in new):
                raise ValidationPlatformError("A phone number has digits, spaces and + - ( ) only.")
            if _log(profile, account, "phone", profile.phone, new):
                profile.phone = new
                changed.append("phone")
        if email is not None:
            new = (email or "").strip()
            if new:
                try:
                    validate_email(new)
                except ValidationError as exc:
                    raise ValidationPlatformError("That email address doesn't look right.") from exc
            if _log(profile, account, "email", profile.email, new):
                profile.email = new
                changed.append("email")
        if changed:
            profile.save(update_fields=[*changed, "updated_at"])
    if changed:
        _audit(account, profile.family_group, "own_details_changed", f"{account.username} changed their {', '.join(changed)}", object_id=profile.id)
    return profile


def set_own_photo(*, account, upload):
    """Their own photo: a JPEG, PNG or WebP up to 5 MB, checked like any upload. Logged."""
    import os

    from apps.departments.documents.lifecycle import checksum, inspect_upload
    from apps.platform.files.models import FileAsset

    profile = own_profile(account)
    if upload is None:
        raise ValidationPlatformError("Choose a photo.")
    ext = os.path.splitext(upload.name or "")[1].lower()
    if ext not in PHOTO_TYPES:
        raise ValidationPlatformError("A photo must be a JPEG, PNG or WebP image.")
    if upload.size > PHOTO_MAX_BYTES:
        raise ValidationPlatformError("That photo is too large. Use one under 5 MB.")
    inspect_upload(upload)
    digest = checksum(upload)
    with transaction.atomic():
        asset = FileAsset.objects.create(family_group=profile.family_group, uploaded_by=account, department="D02",
                                         original_filename=f"circle-photo{ext}", content_type=PHOTO_TYPES[ext], size_bytes=upload.size,
                                         checksum_sha256=digest, file=upload, storage_backend="local")
        _log(profile, account, "photo", "A photo" if profile.photo_id else "No photo", "A new photo")
        profile.photo = asset
        profile.save(update_fields=["photo", "updated_at"])
    _audit(account, profile.family_group, "own_photo_changed", f"{account.username} changed their photo", object_id=profile.id)
    return profile


def remove_own_photo(*, account):
    profile = own_profile(account)
    if profile.photo_id:
        _log(profile, account, "photo", "A photo", "No photo")
        profile.photo = None
        profile.save(update_fields=["photo", "updated_at"])
        _audit(account, profile.family_group, "own_photo_removed", f"{account.username} removed their photo", object_id=profile.id)
    return profile


def share_fund(*, actor, family_group, account, entity_id, level, reason="", expires_on=None):
    """The console gives a Family Circle person access to one fund: summary, linked member or view
. A fund's keeper or managers can do the same from the fund."""
    require_console(actor, family_group)
    import datetime

    from django.utils import timezone as tz

    from apps.departments.finance import services as fin
    from apps.departments.finance.models import FinancialEntity

    if getattr(account, "realm", "family") != "outside":
        raise ValidationPlatformError("Only Family Circle accounts are shared with here.")
    entity = FinancialEntity.objects.filter(id=entity_id, family_group=family_group, is_archived=False).first() if entity_id else None
    if entity is None:
        raise ValidationPlatformError("Choose a fund.")
    if not (reason or "").strip():
        raise ValidationPlatformError("Say why, so it's clear later.")
    expires_at = None
    if expires_on:
        try:
            day = datetime.date.fromisoformat(str(expires_on))
        except ValueError as exc:
            raise ValidationPlatformError("Dates are YYYY-MM-DD.") from exc
        expires_at = tz.make_aware(datetime.datetime.combine(day, datetime.time(23, 59)))
    g = fin.grant_access(account=actor, entity=entity, grantee=account, level=level, reason=reason.strip(), expires_at=expires_at)
    _audit(actor, family_group, "fund_shared", f"{account.username}: {entity.name} ({level})", object_type="FinancialAccessGrant", object_id=g.id)
    return g


def funds_to_share(*, actor, family_group) -> list:
    """Family and purpose funds the console looks after, for "Give fund access"."""
    require_console(actor, family_group)
    from apps.departments.finance.models import FinancialEntity
    from apps.departments.finance.services import CONSOLE_FUND_TYPES

    return [{"id": str(e.id), "name": e.name}
            for e in FinancialEntity.objects.filter(family_group=family_group, is_archived=False, entity_type__in=CONSOLE_FUND_TYPES,
                                                    status=FinancialEntity.Status.ACTIVE).order_by("name")]


# --- messages ---------------------------------------


def messages_on(account, family_group) -> bool:
    """A Family Circle person may use messages in this family: the console turned it on for them."""
    if getattr(account, "realm", "family") != "outside" or family_group is None:
        return False
    return CircleProfile.objects.filter(account=account, family_group=family_group, messages_enabled=True).exists()


def connected_accounts(account, family_group) -> list:
    """The family members a Circle person is connected through who have the app: the only people they
    may start a one-to-one chat with."""
    from apps.platform.authz.services import has_active_membership
    from apps.platform.identity.models import UserAccount

    profile = _profile_of(account)
    if profile is None or profile.family_group_id != getattr(family_group, "id", None):
        return []
    people = [p for p in profile.connected_through.all() if has_active_membership(person=p, family_group=family_group)]
    return list(UserAccount.objects.filter(person__in=people, is_active=True, realm="family", is_console_holder=False).select_related("person"))


def set_messages(*, actor, family_group, account, enabled: bool, reason: str):
    require_console(actor, family_group)
    profile = _profile_of(account)
    if profile is None or profile.family_group_id != family_group.id:
        raise PermissionDeniedError("Not found.")
    if not (reason or "").strip():
        raise ValidationPlatformError("Say why, so it's clear later.")
    if profile.messages_enabled == bool(enabled):
        return profile
    profile.messages_enabled = bool(enabled)
    profile.save(update_fields=["messages_enabled", "updated_at"])
    _audit(actor, family_group, "messages_on" if enabled else "messages_off", f"{account.username}: messages {'on' if enabled else 'off'} ({reason.strip()})",
           object_id=profile.id)
    from apps.platform.notifications.services import create_notification

    create_notification(recipient=account, department="D10", family_group=family_group,
                        title="Messages are now available" if enabled else "Messages are no longer available",
                        locked_preview="Account update", source_object_type="CircleProfile", source_object_id=str(profile.id))
    return profile
