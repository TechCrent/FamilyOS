"""D18 Phase 1 services.

Who sees a listing (§15):
  - its catalogue owner, administrator, creator, and people it's shared with;
  - by scope: family -> every active member; household -> people who can see
    that household (D17); branch -> members of that branch; business,
    property, organisation -> people who can see that record;
  - personal, department, project and custom listings -> only the people above
    (directory administrators see everything except personal listings:
    a family administrator gets no one's private subscriptions, §15).
Catalogue status: d18.catalogue.approve sets review outcomes. Blocking, and
lifting a block, needs the security permission d13.applications.block;
ordinary catalogue administrators can't override it (rule 18).
"""

from __future__ import annotations

import uuid

from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.validators import URLValidator
from django.db.models import Q

from apps.platform.common.home import home_currency
from apps.platform.audit.services import record_audit
from apps.platform.authz.record_visibility import can_view_record
from apps.platform.authz.services import has_active_membership, has_permission
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.departments.ops.logging import redact

from .models import (
    ApplicationListing,
    Collection,
    CollectionItem,
    DirectoryCategory,
    DirectoryRequest,
    Guide,
    ListingEvent,
    ProviderVerification,
    Review,
    ReviewRevision,
    Scope,
    ServiceListing,
    ServiceProvider,
    Subscription,
)

PERM_ADMIN = "d18.directory.administer"
PERM_APPROVE = "d18.catalogue.approve"
PERM_VERIFY = "d18.providers.verify"
PERM_BLOCK = "d13.applications.block"

SCOPE_RECORD = {Scope.BUSINESS: "Business", Scope.PROPERTY: "Property", Scope.ORGANISATION: "LegalEntity"}
App = ApplicationListing.Status
Prov = ServiceProvider.Status


class Ctx:
    def __init__(self, account, family_group):
        self.account = account
        self.family_group = family_group
        self.member = has_active_membership(person=account.person, family_group=family_group)
        perm = lambda code: self.member and has_permission(account=account, family_group=family_group, permission_code=code)  # noqa: E731
        self.admin = perm(PERM_ADMIN)
        self.approver = perm(PERM_APPROVE)
        self.verifier = perm(PERM_VERIFY)
        self.blocker = perm(PERM_BLOCK)
        self._branch = None

    @property
    def branch_id(self):
        if self._branch is None:
            from apps.departments.families.models import FamilyMembership

            m = FamilyMembership.objects.filter(person=self.account.person, family_group=self.family_group).first()
            self._branch = str(m.branch_id) if m and m.branch_id else ""
        return self._branch


def _is_party(ctx: Ctx, listing) -> bool:
    me = ctx.account.id
    return (
        listing.catalogue_owner_id == me
        or listing.created_by_id == me
        or listing.administrator_id == me
        or listing.shared_with.filter(id=me).exists()
    )


def _scoped_visible(ctx: Ctx, obj, party: bool) -> bool:
    """Shared visibility for listings and subscription records (§15, rule 14)."""
    if not ctx.member or obj.family_group_id != ctx.family_group.id:
        return False
    if party:
        return True
    if obj.scope == Scope.PERSONAL:
        return False
    if ctx.admin:
        return True
    if obj.scope == Scope.FAMILY:
        return True
    if obj.scope == Scope.HOUSEHOLD:
        from apps.departments.households.models import Household
        from apps.departments.households.services import Ctx as HCtx, view_of

        household = Household.objects.filter(id=obj.scope_object_id, family_group=ctx.family_group).first()
        return household is not None and view_of(HCtx(ctx.account, ctx.family_group), household).level is not None
    if obj.scope == Scope.BRANCH:
        return bool(obj.scope_object_id) and ctx.branch_id == obj.scope_object_id
    if obj.scope in SCOPE_RECORD:
        return can_view_record(account=ctx.account, family_group=ctx.family_group,
                               object_type=SCOPE_RECORD[obj.scope], object_id=obj.scope_object_id)
    return False  # department, project, custom: the record's own people only


def can_see(ctx: Ctx, listing) -> bool:
    return _scoped_visible(ctx, listing, _is_party(ctx, listing))


def can_edit(ctx: Ctx, listing) -> bool:
    if not can_see(ctx, listing):
        return False
    me = ctx.account.id
    return listing.catalogue_owner_id == me or listing.administrator_id == me or (ctx.admin and listing.scope != Scope.PERSONAL)


def _log(listing, actor, action, summary, detail=None):
    object_type = type(listing).__name__
    ListingEvent.objects.create(family_group=listing.family_group, object_type=object_type, object_id=str(listing.id),
                                actor=actor, action=action, detail=detail or {})
    record_audit(department="D18", action=f"{object_type.lower()}.{action}", summary=summary, actor=actor,
                 family_group=listing.family_group, object_type=object_type, object_id=str(listing.id), after=detail)


def _index(listing):
    from apps.platform.search.models import SearchIndexEntry
    from apps.platform.search.services import upsert_index_entry

    object_type = "DirectoryApplication" if isinstance(listing, ApplicationListing) else "DirectoryProvider"
    if listing.is_archived:
        SearchIndexEntry.objects.filter(family_group=listing.family_group, object_type=object_type, object_id=str(listing.id)).delete()
        return
    upsert_index_entry(
        family_group=listing.family_group, department="D18", object_type=object_type, object_id=str(listing.id),
        title=listing.name, body=listing.description[:500],
        indexed_text=f"{listing.name}\n{listing.description}\n{' '.join(listing.tags or [])}",
    )


# ---- validation ---------------------------------------------------------------------

TEXT_FIELDS = {
    "name", "description", "notes", "publisher", "licence_type", "subscription_model", "pricing_reference",
    "intended_audience", "languages", "known_limitations", "alternatives", "service_owner", "account_holder",
    "coverage", "operating_hours", "referral_source",
}
URL_FIELDS = {"website", "documentation_url", "support_url"}


def _no_secrets(field: str, value: str):
    """§16: the directory is never a password store."""
    if value and redact(value) != value:
        raise ValidationPlatformError(
            f"'{field}' looks like it contains a password, key or token. Store credentials in the Vault and link to them."
        )


def _url(field, value):
    if not value:
        return ""
    try:
        URLValidator(schemes=["http", "https"])(value)
    except DjangoValidationError as exc:
        raise ValidationPlatformError(f"{field} must be a web address.") from exc
    return value[:200]


def _tags(value) -> list[str]:
    if value in (None, ""):
        return []
    if isinstance(value, str):
        value = value.split(",")
    tags = sorted({str(t).strip().lower()[:48] for t in value if str(t).strip()})
    if len(tags) > 20:
        raise ValidationPlatformError("At most 20 tags.")
    return tags


def _category(category_id, family_group, kind):
    if not category_id:
        return None
    cat = DirectoryCategory.objects.filter(Q(family_group__isnull=True) | Q(family_group=family_group), id=category_id,
                                           kind=kind, is_archived=False).first()
    if cat is None:
        raise ValidationPlatformError("Unknown category.")
    return cat


def _scope(ctx: Ctx, scope, scope_object_id):
    try:
        scope = Scope(scope or Scope.FAMILY).value
    except ValueError as exc:
        raise ValidationPlatformError("Unknown scope.") from exc
    scope_object_id = str(scope_object_id or "").strip()
    if scope == Scope.HOUSEHOLD:
        from apps.departments.households.models import Household
        from apps.departments.households.services import Ctx as HCtx, view_of

        h = Household.objects.filter(id=scope_object_id or None, family_group=ctx.family_group).first() if scope_object_id else None
        if h is None or view_of(HCtx(ctx.account, ctx.family_group), h).level is None:
            raise ValidationPlatformError("Choose a household you belong to.")
    elif scope == Scope.BRANCH:
        from apps.departments.families.models import FamilyBranch

        if not FamilyBranch.objects.filter(id=scope_object_id or None, family_group=ctx.family_group).exists():
            raise ValidationPlatformError("Choose a branch of this family.")
    elif scope in SCOPE_RECORD:
        if not scope_object_id or not can_view_record(account=ctx.account, family_group=ctx.family_group,
                                                      object_type=SCOPE_RECORD[scope], object_id=scope_object_id):
            raise ValidationPlatformError("The owning record was not found.")
    else:
        scope_object_id = ""
    return scope, scope_object_id


def _vault_reference(ctx: Ctx, value):
    """A link to a D12 secret the person can reach - never a secret itself."""
    if not value:
        return ""
    from apps.departments.vault.models import Secret, VaultKeyCopy

    try:
        secret_id = uuid.UUID(str(value))
    except ValueError as exc:
        raise ValidationPlatformError("vault_reference must be a vault entry's id.") from exc
    secret = Secret.objects.filter(id=secret_id, vault__family_group=ctx.family_group).first()
    if secret is None or not VaultKeyCopy.objects.filter(vault=secret.vault, account=ctx.account).exists():
        raise ValidationPlatformError("Vault entry not found.")
    return str(secret_id)


def _apply(ctx: Ctx, listing, data: dict, fields: set, kind: str):
    for f in fields & set(data):
        value = (data[f] or "").strip() if isinstance(data[f], str) or data[f] is None else data[f]
        if f in TEXT_FIELDS:
            _no_secrets(f, value)
            if f == "name" and not value:
                raise ValidationPlatformError("A listing needs a name.")
            setattr(listing, f, value)
        elif f in URL_FIELDS:
            setattr(listing, f, _url(f, value))
    if "tags" in data:
        listing.tags = _tags(data["tags"])
    if "category_id" in data:
        listing.category = _category(data["category_id"], ctx.family_group, kind)
    if "vault_reference" in data:
        listing.vault_reference = _vault_reference(ctx, data["vault_reference"])
    if "platforms" in data and isinstance(listing, ApplicationListing):
        platforms = data["platforms"] or []
        if not isinstance(platforms, list) or not set(platforms) <= set(ApplicationListing.PLATFORMS):
            raise ValidationPlatformError(f"Platforms must be from: {', '.join(ApplicationListing.PLATFORMS)}.")
        listing.platforms = sorted(set(platforms))
    if "provider_type" in data and isinstance(listing, ServiceProvider):
        try:
            listing.provider_type = ServiceProvider.ProviderType(data["provider_type"]).value
        except ValueError as exc:
            raise ValidationPlatformError("Unknown provider type.") from exc
    if "contact_id" in data and isinstance(listing, ServiceProvider):
        contact = str(data["contact_id"] or "").strip()
        if contact and not can_view_record(account=ctx.account, family_group=ctx.family_group, object_type="ContactRecord", object_id=contact):
            raise ValidationPlatformError("Contact not found.")
        listing.contact_id = contact


APP_FIELDS = TEXT_FIELDS | URL_FIELDS
PROVIDER_FIELDS = TEXT_FIELDS | {"website"}


def create_listing(*, account, family_group, model, data: dict):
    ctx = Ctx(account, family_group)
    if not ctx.member:
        raise PermissionDeniedError("You are not a member of this family group.")
    scope, scope_object_id = _scope(ctx, data.get("scope"), data.get("scope_object_id"))
    kind = "application" if model is ApplicationListing else "service"
    listing = model(family_group=family_group, scope=scope, scope_object_id=scope_object_id,
                    catalogue_owner=account, created_by=account, name="")
    _apply(ctx, listing, data, APP_FIELDS if model is ApplicationListing else PROVIDER_FIELDS, kind)
    if not listing.name:
        raise ValidationPlatformError("A listing needs a name.")
    listing.save()
    _log(listing, account, "created", f"Directory listing added: {listing.name}", {"scope": scope})
    _index(listing)
    return listing


def update_listing(*, account, listing, data: dict):
    ctx = Ctx(account, listing.family_group)
    if not can_edit(ctx, listing):
        raise PermissionDeniedError("You can't change this listing.")
    if "scope" in data or "scope_object_id" in data:
        listing.scope, listing.scope_object_id = _scope(ctx, data.get("scope", listing.scope), data.get("scope_object_id", listing.scope_object_id))
    kind = "application" if isinstance(listing, ApplicationListing) else "service"
    _apply(ctx, listing, data, APP_FIELDS if kind == "application" else PROVIDER_FIELDS, kind)
    listing.save()
    _log(listing, account, "updated", f"Directory listing updated: {listing.name}", {"changed": sorted(set(data))})
    _index(listing)
    return listing


def share_listing(*, account, listing, recipient, remove=False):
    ctx = Ctx(account, listing.family_group)
    if not can_edit(ctx, listing):
        raise PermissionDeniedError("You can't change who sees this listing.")
    if not has_active_membership(person=recipient.person, family_group=listing.family_group):
        raise ValidationPlatformError("You can share only with members of this family group.")
    (listing.shared_with.remove if remove else listing.shared_with.add)(recipient)
    _log(listing, account, "unshared" if remove else "shared", "Directory listing sharing changed", {"with": recipient.username})


def set_archived(*, account, listing, archived: bool, reason: str = ""):
    """Archiving keeps the listing and its history (rule 15)."""
    ctx = Ctx(account, listing.family_group)
    if not can_edit(ctx, listing):
        raise PermissionDeniedError("You can't archive this listing.")
    from django.utils import timezone

    listing.is_archived = archived
    listing.archived_at = timezone.now() if archived else None
    listing.archive_reason = (reason or "").strip() if archived else ""
    listing.save()
    _log(listing, account, "archived" if archived else "restored", f"Directory listing {'archived' if archived else 'restored'}: {listing.name}")
    _index(listing)
    return listing


# ---- status -------------------------------------------------------------------------------

NEEDS_TEXT = {App.APPROVED_RESTRICTED: "restrictions", App.RESTRICTED: "restrictions", App.BLOCKED: "reason", App.RETIRED: "reason"}


def set_application_status(*, account, listing: ApplicationListing, status: str, reason: str = "", restrictions: str = ""):
    ctx = Ctx(account, listing.family_group)
    if not can_see(ctx, listing):
        raise PermissionDeniedError("Listing not found.")
    try:
        status = App(status).value
    except ValueError as exc:
        raise ValidationPlatformError("Unknown status.") from exc
    old = listing.status
    if status == App.BLOCKED or old == App.BLOCKED:
        # Security restrictions are D13's (rule 18).
        if not ctx.blocker:
            raise PermissionDeniedError("Blocking an application, or lifting a block, is a security decision (d13.applications.block).")
    elif status == App.UNDER_REVIEW and old == App.PROPOSED and can_edit(ctx, listing):
        pass  # the owner may ask for review
    elif not ctx.approver:
        raise PermissionDeniedError("Setting catalogue status needs d18.catalogue.approve.")
    needed = NEEDS_TEXT.get(status)
    reason, restrictions = (reason or "").strip(), (restrictions or "").strip()
    if needed == "restrictions" and not restrictions:
        raise ValidationPlatformError("Describe the restrictions.")
    if needed == "reason" and not reason:
        raise ValidationPlatformError("Give a reason.")
    _no_secrets("restrictions", restrictions)
    listing.status = status
    listing.restrictions = restrictions if needed == "restrictions" else (listing.restrictions if status == old else "")
    listing.status_reason = reason
    listing.save()
    _log(listing, account, "status_changed", f"Catalogue status of {listing.name}: {status}", {"from": old, "to": status, "reason": reason})
    return listing


def set_provider_status(*, account, provider: ServiceProvider, status: str, reason: str = ""):
    ctx = Ctx(account, provider.family_group)
    if not can_see(ctx, provider):
        raise PermissionDeniedError("Listing not found.")
    try:
        status = Prov(status).value
    except ValueError as exc:
        raise ValidationPlatformError("Unknown status.") from exc
    owner_ok = can_edit(ctx, provider) and status in {Prov.UNAVAILABLE, Prov.ACTIVE, Prov.RETIRED, Prov.UNDER_VERIFICATION}
    if not (owner_ok or ctx.verifier):
        raise PermissionDeniedError("You can't change this provider's status.")
    if status in {Prov.SUSPENDED, Prov.DISPUTED, Prov.RETIRED} and not (reason or "").strip():
        raise ValidationPlatformError("Give a reason.")
    old = provider.status
    provider.status = status
    provider.save()
    _log(provider, account, "status_changed", f"Provider status of {provider.name}: {status}", {"from": old, "to": status, "reason": reason})
    return provider


def verify_provider(*, account, provider: ServiceProvider, level: str, what_was_checked: str, evidence: str, valid_until=None):
    """Records exactly what was checked, by whom, when, on what evidence
    (§7.2, rule 10). Using a provider's services isn't verification."""
    ctx = Ctx(account, provider.family_group)
    if not (ctx.verifier and can_see(ctx, provider)):
        raise PermissionDeniedError("Verifying providers needs d18.providers.verify.")
    try:
        level = ServiceProvider.Verification(level).value
    except ValueError as exc:
        raise ValidationPlatformError("Unknown verification level.") from exc
    if level == ServiceProvider.Verification.UNVERIFIED:
        raise ValidationPlatformError("Choose what was verified.")
    if level == ServiceProvider.Verification.INDEPENDENT and provider.catalogue_owner_id == account.id:
        raise PermissionDeniedError("Independent verification can't be done by the listing's own owner.")
    what, evidence = (what_was_checked or "").strip(), (evidence or "").strip()
    if not what or not evidence:
        raise ValidationPlatformError("Record what was checked and the evidence used.")
    _no_secrets("evidence", evidence)
    record = ProviderVerification.objects.create(provider=provider, level=level, what_was_checked=what, evidence=evidence,
                                                 checked_by=account, valid_until=valid_until)
    provider.verification = level
    provider.save(update_fields=["verification", "updated_at"])
    _log(provider, account, "verified", f"Provider verification recorded: {provider.name}", {"level": level})
    return record


# ---- services offered ------------------------------------------------------------------

SERVICE_TEXT = {"name", "description", "areas_served", "eligibility", "availability", "pricing", "delivery_time",
                "required_documents", "limitations"}


def add_service(*, account, provider: ServiceProvider, data: dict) -> ServiceListing:
    ctx = Ctx(account, provider.family_group)
    if not can_edit(ctx, provider):
        raise PermissionDeniedError("You can't change this provider's services.")
    name = (data.get("name") or "").strip()
    if not name:
        raise ValidationPlatformError("Name the service.")
    service = ServiceListing(provider=provider)
    for f in SERVICE_TEXT & set(data):
        value = (data[f] or "").strip()
        _no_secrets(f, value)
        setattr(service, f, value)
    service.booking_url = _url("booking_url", (data.get("booking_url") or "").strip())
    service.category = _category(data.get("category_id"), provider.family_group, "service")
    if data.get("related_application_id"):
        app = ApplicationListing.objects.filter(id=data["related_application_id"], family_group=provider.family_group).first()
        if app is None or not can_see(ctx, app):
            raise ValidationPlatformError("Application not found.")
        service.related_application = app
    service.save()
    _log(provider, account, "service_added", f"Service added to {provider.name}: {service.name}")
    return service


def visible(*, account, family_group, model, include_archived=False):
    ctx = Ctx(account, family_group)
    if not ctx.member:
        return []
    qs = model.objects.filter(family_group=family_group).select_related("category").prefetch_related("shared_with")
    if not include_archived:
        qs = qs.filter(is_archived=False)
    return [x for x in qs if can_see(ctx, x)]


# ---- phases 2–4: reviews, requests, subscriptions, collections, guides ----------------
# A review never changes catalogue status, verification, or access (rules 11, 17).
# A request decision records a view only (§10). A subscription is not a payment (§6.1).

RECORD_ONLY = "record_only"
APPROVED_BASIS = {Review.Basis.FAMILY, Review.Basis.DEPARTMENT}
_FACT_WORDS = ("verif", "official", "guarantee", "fact")
_REVIEW_TEXT = ("body", "advantages", "disadvantages", "use_cases", "alternatives", "department_scope_note")
_SUB_TEXT = {"name", "tier", "pricing_reference", "contract_reference", "renewal_instructions", "notes", "finance_reference"}
_SUB_DATES = ("start_on", "end_on", "renewal_on", "cancellation_deadline", "trial_ends_on")
REMINDER_BODY = (
    "This reminder is not confirmation that payment happened or that the subscription was renewed."
)


def _event(family_group, actor, object_type, object_id, action, summary, detail=None):
    """Audit and history without review text, rationale, or credentials."""
    detail = detail or {}
    ListingEvent.objects.create(
        family_group=family_group, object_type=object_type, object_id=str(object_id),
        actor=actor, action=action, detail=detail,
    )
    record_audit(
        department="D18", action=f"{object_type.lower()}.{action}", summary=summary, actor=actor,
        family_group=family_group, object_type=object_type, object_id=str(object_id), after=detail,
    )


def _day(field, value):
    if value in (None, ""):
        return None
    if hasattr(value, "year") and not isinstance(value, str):
        return value
    from django.utils.dateparse import parse_date

    parsed = parse_date(str(value)[:10])
    if parsed is None:
        raise ValidationPlatformError(f"{field} must be a date.")
    return parsed


def _member_account(ctx: Ctx, value, field: str):
    if value in (None, ""):
        return None
    from apps.platform.identity.models import UserAccount

    raw = str(value).strip()
    account = UserAccount.objects.filter(username=raw).first()
    if account is None:
        try:
            account = UserAccount.objects.filter(id=uuid.UUID(raw)).first()
        except ValueError:
            account = None
    if account is None or not has_active_membership(person=account.person, family_group=ctx.family_group):
        raise ValidationPlatformError(f"{field} must be a member of this family group.")
    return account


def _visible_listing(ctx: Ctx, model, raw):
    if not raw:
        return None
    try:
        obj = model.objects.filter(id=raw, family_group=ctx.family_group).first()
    except (ValueError, DjangoValidationError):
        raise PermissionDeniedError("Not found.") from None
    if obj is None or not can_see(ctx, obj):
        raise PermissionDeniedError("Not found.")
    return obj


def _cost(value) -> str:
    if value in (None, ""):
        return ""
    if isinstance(value, (dict, list)):
        raise ValidationPlatformError("Estimated cost is a note, not a ledger entry.")
    text = str(value).strip()[:255]
    _no_secrets("estimated_cost", text)
    return text


def _reject_payment_flag(data: dict):
    if "payment_confirmed" not in data:
        return
    if data.get("payment_confirmed") in (True, "true", "True", 1, "1"):
        raise ValidationPlatformError(
            "A directory subscription cannot be marked as payment confirmed. Active status is not proof of payment."
        )


def _parse_basis(basis: str) -> str:
    raw = (basis or "").strip()
    try:
        return Review.Basis(raw).value
    except ValueError as exc:
        if any(word in raw.lower() for word in _FACT_WORDS):
            raise ValidationPlatformError(
                "A review cannot be stored as independently verified or as an official provider fact."
            ) from exc
        raise ValidationPlatformError("Unknown review basis.") from exc


def _reject_fact_claims(data: dict):
    for key in ("independently_verified", "verified", "official", "official_provider", "info_source", "is_guarantee"):
        if key in data:
            raise ValidationPlatformError(
                "A review cannot be stored as independently verified or as an official provider fact."
            )


def _check_basis(ctx: Ctx, basis: str, note: str, *, author_changing_own: bool) -> str:
    basis = _parse_basis(basis)
    if basis in APPROVED_BASIS and author_changing_own:
        raise PermissionDeniedError("You can't approve your own review as a family or department recommendation.")
    if basis == Review.Basis.FAMILY and not ctx.approver:
        raise PermissionDeniedError("Family-approved recommendations need d18.catalogue.approve.")
    if basis == Review.Basis.DEPARTMENT:
        if not ctx.approver:
            raise PermissionDeniedError("Department-approved recommendations need d18.catalogue.approve.")
        if not (note or "").strip():
            raise ValidationPlatformError("Department-approved recommendations need an explicit department scope note.")
    return basis


def _review_fields(data: dict) -> dict:
    _reject_fact_claims(data)
    rating = data.get("rating", None)
    if rating in ("", "null"):
        rating = None
    if rating is not None:
        try:
            rating = int(rating)
        except (TypeError, ValueError) as exc:
            raise ValidationPlatformError("Rating must be a whole number from 1 to 5.") from exc
        if rating < 1 or rating > 5:
            raise ValidationPlatformError("Rating must be a whole number from 1 to 5.")
    cleaned = {"rating": rating}
    for field in _REVIEW_TEXT:
        if field not in data:
            continue
        value = "" if data.get(field) is None else str(data.get(field)).strip()
        _no_secrets(field, value)
        cleaned[field] = value
    return cleaned


def review_subject(review: Review):
    """Services are seen exactly when their provider is (§8)."""
    if review.application_id:
        return review.application
    if review.provider_id:
        return review.provider
    return review.service.provider


def can_see_review(ctx: Ctx, review: Review) -> bool:
    subject = review_subject(review)
    if not can_see(ctx, subject):
        return False
    if review.moderation == Review.Moderation.VISIBLE:
        return True
    if review.author_id == ctx.account.id:
        return True
    return bool(ctx.admin and subject.scope != Scope.PERSONAL)


def _one_review_target(application, provider, service):
    chosen = [x for x in (application, provider, service) if x is not None]
    if len(chosen) != 1:
        raise ValidationPlatformError("A review belongs to one application, provider, or service.")
    return chosen[0]


def create_review(*, account, application=None, provider=None, service=None, data: dict) -> Review:
    _one_review_target(application, provider, service)
    subject = service.provider if service is not None else (application or provider)
    family = subject.family_group
    ctx = Ctx(account, family)
    if not can_see(ctx, subject):
        raise PermissionDeniedError("Not found.")
    fields = _review_fields(data)
    note = fields.get("department_scope_note", (data.get("department_scope_note") or ""))
    basis = _check_basis(ctx, data.get("basis") or Review.Basis.USER, note, author_changing_own=False)
    if not (fields.get("body") or "").strip() and fields.get("rating") is None:
        raise ValidationPlatformError("A review needs a rating or some written feedback.")
    review = Review(
        family_group=family, author=account, basis=basis, rating=fields.get("rating"),
        body=fields.get("body", ""), advantages=fields.get("advantages", ""),
        disadvantages=fields.get("disadvantages", ""), use_cases=fields.get("use_cases", ""),
        alternatives=fields.get("alternatives", ""), department_scope_note=(note or "").strip(),
        application=application, provider=provider, service=service,
    )
    review.save()
    # Status, verification and access are left untouched on purpose.
    _event(family, account, "Review", review.id, "created", "Directory review added", {"basis": basis})
    return review


def visible_reviews(*, account, application=None, provider=None, service=None):
    _one_review_target(application, provider, service)
    subject = service.provider if service is not None else (application or provider)
    ctx = Ctx(account, subject.family_group)
    if not can_see(ctx, subject):
        raise PermissionDeniedError("Not found.")
    qs = Review.objects.select_related("author", "moderated_by", "service__provider")
    if application is not None:
        qs = qs.filter(application=application)
    elif provider is not None:
        qs = qs.filter(provider=provider)
    else:
        qs = qs.filter(service=service)
    return [r for r in qs if can_see_review(ctx, r)]


def revise_review(*, account, review: Review, data: dict) -> Review:
    ctx = Ctx(account, review.family_group)
    if not can_see_review(ctx, review):
        raise PermissionDeniedError("Not found.")
    if review.author_id != account.id:
        raise PermissionDeniedError("Only the author can revise this review.")
    merged = dict(data)
    if "rating" not in merged:
        merged["rating"] = review.rating
    fields = _review_fields(merged)
    note = fields.get("department_scope_note", review.department_scope_note)
    basis = review.basis
    if "basis" in data and (data.get("basis") or "") != review.basis:
        basis = _check_basis(ctx, data.get("basis") or "", note, author_changing_own=True)
    pending = {
        "rating": fields["rating"] if "rating" in data else review.rating,
        "body": fields["body"] if "body" in data else review.body,
        "advantages": fields["advantages"] if "advantages" in data else review.advantages,
        "disadvantages": fields["disadvantages"] if "disadvantages" in data else review.disadvantages,
        "use_cases": fields["use_cases"] if "use_cases" in data else review.use_cases,
        "alternatives": fields["alternatives"] if "alternatives" in data else review.alternatives,
        "department_scope_note": fields["department_scope_note"] if "department_scope_note" in data else review.department_scope_note,
        "basis": basis,
    }
    if not pending["body"] and pending["rating"] is None:
        raise ValidationPlatformError("A review needs a rating or some written feedback.")
    changed = any(getattr(review, key) != value for key, value in pending.items())
    if not changed:
        return review
    ReviewRevision.objects.create(
        review=review, editor=account, rating=review.rating, body=review.body, advantages=review.advantages,
        disadvantages=review.disadvantages, use_cases=review.use_cases, alternatives=review.alternatives,
        basis=review.basis, department_scope_note=review.department_scope_note,
    )
    for key, value in pending.items():
        setattr(review, key, value)
    review.save()
    _event(review.family_group, account, "Review", review.id, "revised", "Directory review revised", {"basis": review.basis})
    return review


def moderate_review(*, account, review: Review, moderation: str) -> Review:
    ctx = Ctx(account, review.family_group)
    if not can_see_review(ctx, review):
        raise PermissionDeniedError("Not found.")
    if not ctx.admin:
        raise PermissionDeniedError("Moderating reviews needs d18.directory.administer.")
    try:
        moderation = Review.Moderation(moderation).value
    except ValueError as exc:
        raise ValidationPlatformError("Moderation must be visible, hidden, or removed.") from exc
    review.moderation = moderation
    review.moderated_by = account
    review.save(update_fields=["moderation", "moderated_by", "updated_at"])
    _event(review.family_group, account, "Review", review.id, "moderated", "Directory review moderated", {"moderation": moderation})
    return review


def endorse_review(*, account, review: Review, basis: str, department_scope_note: str = "") -> Review:
    """A different person, with catalogue approval, may mark a recommendation family or department approved."""
    ctx = Ctx(account, review.family_group)
    if not can_see_review(ctx, review):
        raise PermissionDeniedError("Not found.")
    if review.author_id == account.id:
        raise PermissionDeniedError("You can't approve your own review as a family or department recommendation.")
    note = (department_scope_note or "").strip()
    _no_secrets("department_scope_note", note)
    basis = _check_basis(ctx, basis, note, author_changing_own=False)
    if basis not in APPROVED_BASIS:
        raise ValidationPlatformError("Endorsement only sets a family or department recommendation.")
    if review.basis != basis or (basis == Review.Basis.DEPARTMENT and note != review.department_scope_note):
        ReviewRevision.objects.create(
            review=review, editor=account, rating=review.rating, body=review.body, advantages=review.advantages,
            disadvantages=review.disadvantages, use_cases=review.use_cases, alternatives=review.alternatives,
            basis=review.basis, department_scope_note=review.department_scope_note,
        )
    review.basis = basis
    if basis == Review.Basis.DEPARTMENT:
        review.department_scope_note = note
    review.save(update_fields=["basis", "department_scope_note", "updated_at"])
    _event(review.family_group, account, "Review", review.id, "endorsed", "Directory review endorsed", {"basis": basis})
    return review


def can_see_request(ctx: Ctx, req: DirectoryRequest) -> bool:
    if not ctx.member or req.family_group_id != ctx.family_group.id:
        return False
    if req.requester_id == ctx.account.id or ctx.admin:
        return True
    if req.request_type == DirectoryRequest.Type.VERIFY_PROVIDER:
        return bool(ctx.verifier)
    return bool(ctx.approver)


def _require_decider(ctx: Ctx, req: DirectoryRequest):
    if not can_see_request(ctx, req):
        raise PermissionDeniedError("Not found.")
    if ctx.account.id == req.requester_id:
        raise PermissionDeniedError("You can't decide your own request.")
    if req.request_type == DirectoryRequest.Type.VERIFY_PROVIDER:
        if not ctx.verifier:
            raise PermissionDeniedError("Deciding a provider-verification request needs d18.providers.verify.")
    elif not ctx.approver:
        raise PermissionDeniedError("Deciding this request needs d18.catalogue.approve.")


def submit_request(*, account, family_group, data: dict) -> DirectoryRequest:
    ctx = Ctx(account, family_group)
    if not ctx.member:
        raise PermissionDeniedError("You are not a member of this family group.")
    try:
        request_type = DirectoryRequest.Type(data.get("request_type") or "").value
    except ValueError as exc:
        raise ValidationPlatformError("Unknown request type.") from exc
    reason = str(data.get("reason") or "").strip()
    if not reason:
        raise ValidationPlatformError("A request needs a reason.")
    _no_secrets("reason", reason)
    scope, scope_object_id = _scope(ctx, data.get("scope") or Scope.FAMILY, data.get("scope_object_id"))
    extra = {}
    for field in ("intended_users", "justification", "evidence", "alternatives", "risks"):
        value = str(data.get(field) or "").strip()
        _no_secrets(field, value)
        extra[field] = value
    req = DirectoryRequest(
        family_group=family_group, request_type=request_type, requester=account, reason=reason,
        scope=scope, scope_object_id=scope_object_id, estimated_cost=_cost(data.get("estimated_cost")),
        application=_visible_listing(ctx, ApplicationListing, data.get("application_id")),
        provider=_visible_listing(ctx, ServiceProvider, data.get("provider_id")),
        **extra,
    )
    req.save()
    _event(family_group, account, "DirectoryRequest", req.id, "submitted", f"Directory request submitted: {request_type}",
           {"type": request_type})
    return req


def visible_requests(*, account, family_group):
    ctx = Ctx(account, family_group)
    if not ctx.member:
        return []
    qs = DirectoryRequest.objects.filter(family_group=family_group).select_related("requester", "decided_by")
    return [r for r in qs if can_see_request(ctx, r)]


def mark_request_under_review(*, account, request: DirectoryRequest) -> DirectoryRequest:
    ctx = Ctx(account, request.family_group)
    _require_decider(ctx, request)
    if request.status != DirectoryRequest.Status.SUBMITTED:
        raise ValidationPlatformError("Only a submitted request can move under review.")
    request.status = DirectoryRequest.Status.UNDER_REVIEW
    request.save(update_fields=["status", "updated_at"])
    _event(request.family_group, account, "DirectoryRequest", request.id, "under_review",
           "Directory request under review", {"type": request.request_type})
    return request


def decide_request(*, account, request: DirectoryRequest, decision: str, rationale: str) -> DirectoryRequest:
    """Records the decision and stops there. No install, subscription, payment, access, or status change."""
    ctx = Ctx(account, request.family_group)
    _require_decider(ctx, request)
    if request.status not in {DirectoryRequest.Status.SUBMITTED, DirectoryRequest.Status.UNDER_REVIEW}:
        raise ValidationPlatformError("This request is already closed.")
    try:
        decision = DirectoryRequest.Decision(decision).value
    except ValueError as exc:
        raise ValidationPlatformError("Decision must be approved, declined, or deferred.") from exc
    rationale = (rationale or "").strip()
    if not rationale:
        raise ValidationPlatformError("Give a rationale.")
    _no_secrets("rationale", rationale)
    from django.utils import timezone

    from apps.platform.notifications.services import create_notification

    request.status = DirectoryRequest.Status.DECIDED
    request.decision = decision
    request.rationale = rationale
    request.decided_by = account
    request.decided_at = timezone.now()
    request.save()
    _event(request.family_group, account, "DirectoryRequest", request.id, "decided",
           f"Directory request decided: {decision}", {"decision": decision, "type": request.request_type})
    create_notification(
        recipient=request.requester, department="D18", title="Directory request decided",
        body=(
            "A directory request you submitted has a recorded decision. "
            "This records the decision only. It does not install an app, create a subscription, "
            "post money, grant access, or change a listing."
        ),
        family_group=request.family_group, source_object_type="DirectoryRequest", source_object_id=str(request.id),
    )
    return request


def withdraw_request(*, account, request: DirectoryRequest) -> DirectoryRequest:
    ctx = Ctx(account, request.family_group)
    if not ctx.member or request.family_group_id != ctx.family_group.id:
        raise PermissionDeniedError("Not found.")
    if request.requester_id != account.id:
        raise PermissionDeniedError("Only the requester can withdraw this request.")
    if request.status not in {DirectoryRequest.Status.SUBMITTED, DirectoryRequest.Status.UNDER_REVIEW}:
        raise ValidationPlatformError("A decided request can't be withdrawn.")
    request.status = DirectoryRequest.Status.WITHDRAWN
    request.save(update_fields=["status", "updated_at"])
    _event(request.family_group, account, "DirectoryRequest", request.id, "withdrawn", "Directory request withdrawn",
           {"type": request.request_type})
    return request


def _sub_party(ctx: Ctx, sub: Subscription) -> bool:
    me = ctx.account.id
    return (
        sub.account_owner_id == me
        or sub.created_by_id == me
        or sub.catalogue_administrator_id == me
        or sub.shared_with.filter(id=me).exists()
    )


def can_see_subscription(ctx: Ctx, sub: Subscription) -> bool:
    return _scoped_visible(ctx, sub, _sub_party(ctx, sub))


def can_edit_subscription(ctx: Ctx, sub: Subscription) -> bool:
    if not can_see_subscription(ctx, sub):
        return False
    me = ctx.account.id
    return (
        sub.account_owner_id == me
        or sub.created_by_id == me
        or sub.catalogue_administrator_id == me
        or (ctx.admin and sub.scope != Scope.PERSONAL)
    )


def _apply_subscription(ctx: Ctx, sub: Subscription, data: dict, *, creating: bool):
    _reject_payment_flag(data)
    if "name" in data or creating:
        name = str(data.get("name") or "").strip()
        _no_secrets("name", name)
        if not name:
            raise ValidationPlatformError("A subscription needs a name.")
        sub.name = name[:255]
    limits = {"tier": 128, "pricing_reference": 255, "contract_reference": 255, "finance_reference": 64}
    for field in _SUB_TEXT - {"name"}:
        if field not in data:
            continue
        value = str(data.get(field) or "").strip()
        _no_secrets(field, value)
        if field == "finance_reference":
            # A D07 id only. This does not look up or create a finance record.
            value = value[:64]
        setattr(sub, field, value[: limits[field]] if field in limits else value)
    if "support_url" in data:
        sub.support_url = _url("support_url", str(data.get("support_url") or "").strip())
    if "scope" in data or "scope_object_id" in data or creating:
        sub.scope, sub.scope_object_id = _scope(
            ctx, data.get("scope", sub.scope), data.get("scope_object_id", sub.scope_object_id)
        )
    if "seats" in data:
        raw = data.get("seats")
        if raw in (None, ""):
            sub.seats = None
        else:
            try:
                seats = int(raw)
            except (TypeError, ValueError) as exc:
                raise ValidationPlatformError("Seats must be a whole number.") from exc
            if seats < 0:
                raise ValidationPlatformError("Seats must be a whole number.")
            sub.seats = seats
    if "renewal_frequency" in data:
        try:
            sub.renewal_frequency = Subscription.Frequency(data.get("renewal_frequency") or Subscription.Frequency.NONE).value
        except ValueError as exc:
            raise ValidationPlatformError("Unknown renewal frequency.") from exc
    if "status" in data:
        try:
            sub.status = Subscription.Status(data.get("status") or "").value
        except ValueError as exc:
            raise ValidationPlatformError("Unknown subscription status.") from exc
    if "currency" in data or creating:
        code = str(data.get("currency") or sub.currency or home_currency()).strip().upper()
        if len(code) != 3 or not code.isalpha():
            raise ValidationPlatformError("Currency must be a 3-letter code.")
        sub.currency = code
    reminder_reset = False
    for field in _SUB_DATES:
        if field not in data:
            continue
        new = _day(field, data.get(field))
        if getattr(sub, field) != new and field in {"renewal_on", "trial_ends_on"}:
            reminder_reset = True
        setattr(sub, field, new)
    if reminder_reset:
        sub.last_reminded_on = None
    if "application_id" in data:
        sub.application = _visible_listing(ctx, ApplicationListing, data.get("application_id"))
    if "provider_id" in data:
        sub.provider = _visible_listing(ctx, ServiceProvider, data.get("provider_id"))
    if "account_owner" in data:
        owner = _member_account(ctx, data.get("account_owner"), "Account owner")
        if owner is None:
            raise ValidationPlatformError("A subscription needs an account owner.")
        sub.account_owner = owner
    if "catalogue_administrator" in data:
        sub.catalogue_administrator = _member_account(ctx, data.get("catalogue_administrator"), "Catalogue administrator")


def create_subscription(*, account, family_group, data: dict) -> Subscription:
    ctx = Ctx(account, family_group)
    if not ctx.member:
        raise PermissionDeniedError("You are not a member of this family group.")
    sub = Subscription(family_group=family_group, created_by=account, account_owner=account, name="", currency=home_currency())
    _apply_subscription(ctx, sub, data, creating=True)
    sub.save()
    _event(family_group, account, "Subscription", sub.id, "created", f"Subscription recorded: {sub.name}",
           {"scope": sub.scope, "status": sub.status})
    return sub


def update_subscription(*, account, subscription: Subscription, data: dict) -> Subscription:
    ctx = Ctx(account, subscription.family_group)
    if not can_edit_subscription(ctx, subscription):
        raise PermissionDeniedError("You can't change this subscription.")
    _apply_subscription(ctx, subscription, data, creating=False)
    subscription.save()
    _event(subscription.family_group, account, "Subscription", subscription.id, "updated",
           f"Subscription updated: {subscription.name}", {"changed": sorted(set(data) - {"payment_confirmed"})})
    return subscription


def share_subscription(*, account, subscription: Subscription, recipient, remove=False):
    ctx = Ctx(account, subscription.family_group)
    if not can_edit_subscription(ctx, subscription):
        raise PermissionDeniedError("You can't change who sees this subscription.")
    if not has_active_membership(person=recipient.person, family_group=subscription.family_group):
        raise ValidationPlatformError("You can share only with members of this family group.")
    (subscription.shared_with.remove if remove else subscription.shared_with.add)(recipient)
    _event(subscription.family_group, account, "Subscription", subscription.id,
           "unshared" if remove else "shared", "Subscription sharing changed", {"with": recipient.username})


def visible_subscriptions(*, account, family_group):
    ctx = Ctx(account, family_group)
    if not ctx.member:
        return []
    qs = Subscription.objects.filter(family_group=family_group).prefetch_related("shared_with")
    return [s for s in qs if can_see_subscription(ctx, s)]


def send_due_reminders(*, today=None) -> dict:
    """Tell the account owner once when a renewal or trial end is within 14 days.

    The wording must not claim that anyone paid or that the provider renewed (rule 12).
    """
    from datetime import timedelta

    from django.db import transaction
    from django.utils import timezone

    from apps.platform.notifications.services import create_notification

    today = today or timezone.localdate()
    horizon = today + timedelta(days=14)
    due = Subscription.objects.select_related("account_owner", "family_group").filter(
        Q(renewal_on__gte=today, renewal_on__lte=horizon) | Q(trial_ends_on__gte=today, trial_ends_on__lte=horizon),
        last_reminded_on__isnull=True,
    ).exclude(status__in=[Subscription.Status.CANCELLED, Subscription.Status.EXPIRED])
    reminded = 0
    for sub in due:
        body = f"{sub.name} has a renewal or trial end within 14 days. {REMINDER_BODY}"
        with transaction.atomic():
            create_notification(
                recipient=sub.account_owner, department="D18",
                title=f"Upcoming date for {sub.name}", body=body, family_group=sub.family_group,
                source_object_type="Subscription", source_object_id=str(sub.id),
            )
            sub.last_reminded_on = today
            sub.save(update_fields=["last_reminded_on", "updated_at"])
        reminded += 1
    return {"reminded": reminded}


def can_see_collection(ctx: Ctx, collection: Collection) -> bool:
    if not ctx.member or collection.family_group_id != ctx.family_group.id:
        return False
    if collection.kind == Collection.Kind.PERSONAL:
        return collection.owner_id == ctx.account.id or collection.shared_with.filter(id=ctx.account.id).exists()
    return True


def can_edit_collection(ctx: Ctx, collection: Collection) -> bool:
    if not can_see_collection(ctx, collection):
        return False
    if collection.owner_id == ctx.account.id:
        return True
    return collection.kind == Collection.Kind.FAMILY and bool(ctx.admin)


def create_collection(*, account, family_group, data: dict) -> Collection:
    ctx = Ctx(account, family_group)
    if not ctx.member:
        raise PermissionDeniedError("You are not a member of this family group.")
    name = str(data.get("name") or "").strip()
    if not name:
        raise ValidationPlatformError("A collection needs a name.")
    _no_secrets("name", name)
    try:
        kind = Collection.Kind(data.get("kind") or Collection.Kind.PERSONAL).value
    except ValueError as exc:
        raise ValidationPlatformError("A collection is personal or family.") from exc
    collection = Collection.objects.create(family_group=family_group, name=name[:255], kind=kind, owner=account)
    _event(family_group, account, "Collection", collection.id, "created", f"Collection added: {collection.name}", {"kind": kind})
    return collection


def share_collection(*, account, collection: Collection, recipient, remove=False):
    ctx = Ctx(account, collection.family_group)
    if collection.kind != Collection.Kind.PERSONAL:
        raise ValidationPlatformError("Family collections are already visible to members of this family.")
    if collection.owner_id != account.id:
        raise PermissionDeniedError("Only the owner can share a personal collection.")
    if not has_active_membership(person=recipient.person, family_group=collection.family_group):
        raise ValidationPlatformError("You can share only with members of this family group.")
    (collection.shared_with.remove if remove else collection.shared_with.add)(recipient)
    _event(collection.family_group, account, "Collection", collection.id, "unshared" if remove else "shared",
           "Collection sharing changed", {"with": recipient.username})


def visible_collections(*, account, family_group):
    ctx = Ctx(account, family_group)
    if not ctx.member:
        return []
    qs = Collection.objects.filter(family_group=family_group).prefetch_related("shared_with", "items__application", "items__provider")
    return [c for c in qs if can_see_collection(ctx, c)]


def add_collection_item(*, account, collection: Collection, application=None, provider=None) -> CollectionItem:
    ctx = Ctx(account, collection.family_group)
    if not can_edit_collection(ctx, collection):
        raise PermissionDeniedError("You can't change this collection.")
    if (application is None) == (provider is None):
        raise ValidationPlatformError("Add one application or one provider.")
    target = application or provider
    if target.family_group_id != collection.family_group_id or not can_see(ctx, target):
        raise PermissionDeniedError("Not found.")
    if application is not None and collection.items.filter(application=application).exists():
        raise ValidationPlatformError("That is already in this collection.")
    if provider is not None and collection.items.filter(provider=provider).exists():
        raise ValidationPlatformError("That is already in this collection.")
    item = CollectionItem.objects.create(
        collection=collection, application=application, provider=provider, added_by=account,
    )
    _event(collection.family_group, account, "Collection", collection.id, "item_added", "Collection item added",
           {"kind": "application" if application is not None else "provider"})
    return item


def collection_items_for(ctx: Ctx, collection: Collection) -> list[dict]:
    """Items the viewer cannot see are omitted, including their names."""
    rows = []
    for item in collection.items.select_related("application", "provider"):
        if item.application_id and item.application is not None and can_see(ctx, item.application):
            rows.append({"id": str(item.id), "kind": "application", "target_id": str(item.application_id), "name": item.application.name})
        elif item.provider_id and item.provider is not None and can_see(ctx, item.provider):
            rows.append({"id": str(item.id), "kind": "provider", "target_id": str(item.provider_id), "name": item.provider.name})
    return rows


def create_guide(*, account, application: ApplicationListing, data: dict) -> Guide:
    ctx = Ctx(account, application.family_group)
    if not can_edit(ctx, application):
        raise PermissionDeniedError("You can't add a guide to this application.")
    try:
        kind = Guide.Kind(data.get("kind") or "").value
    except ValueError as exc:
        raise ValidationPlatformError("Unknown guide kind.") from exc
    title = str(data.get("title") or "").strip()
    body = str(data.get("body") or "").strip()
    if not title or not body:
        raise ValidationPlatformError("A guide needs a title and some text.")
    _no_secrets("title", title)
    _no_secrets("body", body)
    previous = Guide.objects.filter(application=application, kind=kind).order_by("-version").values_list("version", flat=True).first()
    guide = Guide.objects.create(
        family_group=application.family_group, application=application, author=account, kind=kind,
        title=title[:255], body=body, version=(previous or 0) + 1, reviewed_on=_day("reviewed_on", data.get("reviewed_on")),
    )
    _event(application.family_group, account, "Guide", guide.id, "created", f"Guide added: {guide.title}",
           {"kind": kind, "version": guide.version})
    return guide


def guides_for(*, account, application: ApplicationListing):
    ctx = Ctx(account, application.family_group)
    if not can_see(ctx, application):
        raise PermissionDeniedError("Not found.")
    return list(application.guides.select_related("author"))
