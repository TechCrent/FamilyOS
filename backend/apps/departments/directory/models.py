"""D18 Family Application and Service Directory (spec §26).

Phase 1: application catalogue, service providers, service listings,
categories, tags and scopes, ownership and permissions, search.

Phases 2–4: reviews and recommendations (§5.2), directory requests (§10),
subscription and licence metadata (§6), saved collections (§9) and guides (§11).

A listing is information about a thing, not a relationship to it (rule 1):
it establishes no ownership, subscription, approval or access. The roles
around it are kept apart (§3.1, rule 2). No credentials are ever stored
here; those belong in the D12 vault (§16, rule 5). A review is not a
verified fact (rule 11). A subscription record is not a payment (rule 6).
"""

from __future__ import annotations

from django.conf import settings
from django.db import models

from apps.platform.common.home import home_currency
from apps.platform.common.models import SoftArchiveModel, TimeStampedModel, UUIDPrimaryKeyModel


class Scope(models.TextChoices):  # §3, §15
    PERSONAL = "personal", "Personal"
    HOUSEHOLD = "household", "Household"
    FAMILY = "family", "Family-wide"
    BRANCH = "branch", "Family branch"
    DEPARTMENT = "department", "Department"
    BUSINESS = "business", "Business"
    PROPERTY = "property", "Property"
    PROJECT = "project", "Project"
    ORGANISATION = "organisation", "Organisation (legal entity)"
    CUSTOM = "custom", "Custom group"


class InfoSource(models.TextChoices):  # §5.2, rules 11, 13
    MEMBER = "member_submitted", "Submitted by a family member"
    PROVIDER = "official_provider", "Official provider information"
    IMPORTED = "imported", "Imported (not verified)"
    VERIFIED = "independently_verified", "Independently verified"


class DirectoryCategory(UUIDPrimaryKeyModel, TimeStampedModel, SoftArchiveModel):
    class Kind(models.TextChoices):
        APPLICATION = "application", "Applications"
        SERVICE = "service", "Services"

    family_group = models.ForeignKey(
        "families.FamilyGroup", null=True, blank=True, on_delete=models.CASCADE, related_name="directory_categories"
    )
    kind = models.CharField(max_length=16, choices=Kind.choices)
    code = models.SlugField(max_length=64)
    name = models.CharField(max_length=255)
    parent = models.ForeignKey("self", null=True, blank=True, on_delete=models.PROTECT, related_name="children")
    is_system = models.BooleanField(default=False)

    class Meta:
        ordering = ["kind", "name"]
        constraints = [models.UniqueConstraint(fields=["family_group", "kind", "code"], name="uniq_directory_category")]


class ScopedListing(UUIDPrimaryKeyModel, TimeStampedModel, SoftArchiveModel):
    """Fields shared by applications and providers: scope, ownership, source."""

    family_group = models.ForeignKey("families.FamilyGroup", on_delete=models.CASCADE, related_name="+")
    name = models.CharField(max_length=255)
    description = models.TextField(blank=True)
    category = models.ForeignKey(DirectoryCategory, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    tags = models.JSONField(default=list, blank=True)
    website = models.URLField(blank=True)
    scope = models.CharField(max_length=16, choices=Scope.choices, default=Scope.FAMILY)
    scope_object_id = models.CharField(
        max_length=64, blank=True, help_text="The household, branch, business, property or legal entity it belongs to."
    )
    shared_with = models.ManyToManyField(settings.AUTH_USER_MODEL, blank=True, related_name="+")
    # §3.1 roles, kept apart:
    catalogue_owner = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+", help_text="Maintains this listing."
    )
    service_owner = models.CharField(max_length=255, blank=True, help_text="Who is responsible for the account or relationship.")
    account_holder = models.CharField(max_length=255, blank=True)
    administrator = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    info_source = models.CharField(max_length=24, choices=InfoSource.choices, default=InfoSource.MEMBER)
    vault_reference = models.CharField(
        max_length=64, blank=True, help_text="A D12 secret id, for the account's credentials. Never the credentials."
    )
    notes = models.TextField(blank=True)
    last_reviewed_on = models.DateField(null=True, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")

    class Meta:
        abstract = True
        ordering = ["name"]


class ApplicationListing(ScopedListing):
    class Status(models.TextChoices):  # §5, §12.1
        PROPOSED = "proposed", "Proposed"
        UNDER_REVIEW = "under_review", "Under review"
        APPROVED = "approved", "Approved"
        APPROVED_RESTRICTED = "approved_with_restrictions", "Approved with restrictions"
        ACTIVE = "active", "Active"
        RESTRICTED = "restricted", "Restricted"
        DEPRECATED = "deprecated", "Deprecated"
        RETIRED = "retired", "Retired"
        BLOCKED = "blocked", "Blocked"

    PLATFORMS = ("web", "windows", "macos", "linux", "ios", "android", "other")

    publisher = models.CharField(max_length=255, blank=True)
    platforms = models.JSONField(default=list, blank=True)
    licence_type = models.CharField(max_length=64, blank=True)
    subscription_model = models.CharField(max_length=64, blank=True)
    pricing_reference = models.CharField(max_length=255, blank=True)
    intended_audience = models.CharField(max_length=255, blank=True)
    languages = models.CharField(max_length=255, blank=True)
    documentation_url = models.URLField(blank=True)
    support_url = models.URLField(blank=True)
    known_limitations = models.TextField(blank=True)
    alternatives = models.TextField(blank=True)
    status = models.CharField(max_length=32, choices=Status.choices, default=Status.PROPOSED, db_index=True)
    restrictions = models.TextField(blank=True)
    status_reason = models.TextField(blank=True)


class ServiceProvider(ScopedListing):
    class ProviderType(models.TextChoices):
        UTILITY = "utility", "Utility"
        TELECOM = "telecom", "Telecommunications"
        HEALTHCARE = "healthcare", "Healthcare"
        LEGAL = "legal", "Legal"
        FINANCIAL = "financial", "Financial"
        EDUCATION = "education", "Education"
        CONTRACTOR = "contractor", "Contractor or trade"
        GOVERNMENT = "government", "Government service"
        TRANSPORT = "transport", "Transport"
        RETAIL = "retail", "Retail"
        PROFESSIONAL = "professional", "Professional services"
        OTHER = "other", "Other"

    class Status(models.TextChoices):  # §12.2
        PROPOSED = "proposed", "Proposed"
        UNDER_VERIFICATION = "under_verification", "Under verification"
        ACTIVE = "active", "Active"
        UNAVAILABLE = "temporarily_unavailable", "Temporarily unavailable"
        SUSPENDED = "suspended", "Suspended"
        UNDER_REVIEW = "under_review", "Under review"
        DISPUTED = "disputed", "Disputed"
        RETIRED = "retired", "Retired"

    class Verification(models.TextChoices):  # §7.2
        UNVERIFIED = "unverified", "Unverified submission"
        IDENTITY = "identity_checked", "Identity checked"
        CONTACT = "contact_checked", "Contact details checked"
        REGISTRATION = "registration_checked", "Business registration checked"
        CREDENTIALS = "credentials_checked", "Professional credentials checked"
        LICENCE = "licence_checked", "Licence checked"
        FAMILY_REFERENCED = "family_referenced", "Family-referenced provider"
        INDEPENDENT = "independently_verified", "Independently verified"
        EXPIRED = "verification_expired", "Verification expired"
        DISPUTED = "verification_disputed", "Verification disputed"

    provider_type = models.CharField(max_length=16, choices=ProviderType.choices, default=ProviderType.OTHER)
    contact_id = models.CharField(max_length=64, blank=True, help_text="The D04 contact identity (canonical contact details).")
    coverage = models.CharField(max_length=255, blank=True)
    operating_hours = models.CharField(max_length=255, blank=True)
    languages = models.CharField(max_length=255, blank=True)
    referral_source = models.CharField(max_length=255, blank=True)
    status = models.CharField(max_length=32, choices=Status.choices, default=Status.PROPOSED, db_index=True)
    verification = models.CharField(max_length=32, choices=Verification.choices, default=Verification.UNVERIFIED)


class ProviderVerification(UUIDPrimaryKeyModel):
    """What was checked, by whom, when, and on what evidence (§7.2, rule 10)."""

    created_at = models.DateTimeField(auto_now_add=True)
    provider = models.ForeignKey(ServiceProvider, on_delete=models.CASCADE, related_name="verifications")
    level = models.CharField(max_length=32, choices=ServiceProvider.Verification.choices)
    what_was_checked = models.TextField()
    evidence = models.TextField()
    checked_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    valid_until = models.DateField(null=True, blank=True)


class ServiceListing(UUIDPrimaryKeyModel, TimeStampedModel, SoftArchiveModel):
    """One service a provider offers (§8). It shares its provider's visibility."""

    provider = models.ForeignKey(ServiceProvider, on_delete=models.CASCADE, related_name="services")
    name = models.CharField(max_length=255)
    description = models.TextField(blank=True)
    category = models.ForeignKey(DirectoryCategory, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    areas_served = models.CharField(max_length=255, blank=True)
    eligibility = models.TextField(blank=True)
    availability = models.CharField(max_length=255, blank=True)
    pricing = models.CharField(max_length=255, blank=True)
    delivery_time = models.CharField(max_length=128, blank=True)
    required_documents = models.TextField(blank=True)
    booking_url = models.URLField(blank=True)
    limitations = models.TextField(blank=True)
    related_application = models.ForeignKey(
        ApplicationListing, null=True, blank=True, on_delete=models.SET_NULL, related_name="services"
    )

    class Meta:
        ordering = ["name"]


class ListingEvent(UUIDPrimaryKeyModel):
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    family_group = models.ForeignKey("families.FamilyGroup", on_delete=models.CASCADE, related_name="+")
    object_type = models.CharField(max_length=24)
    object_id = models.CharField(max_length=64, db_index=True)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    action = models.CharField(max_length=40)
    detail = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["created_at"]


class Review(UUIDPrimaryKeyModel, TimeStampedModel):
    """A person's opinion of a listing they can see (§5.2, rules 11 and 17).

    There is deliberately no field for independent verification or an official
    provider fact. Those are not reviews. Display copy must say this is not a
    guarantee; that sentence is not a column a client can overwrite.
    """

    NOT_A_GUARANTEE = "A review is not a guarantee of security, quality or suitability."

    class Basis(models.TextChoices):
        PERSONAL = "personal_recommendation", "Personal recommendation"
        USER = "user_review", "User review"
        FAMILY = "family_approved", "Family-approved recommendation"
        DEPARTMENT = "department_approved", "Department-approved recommendation"

    class Moderation(models.TextChoices):
        VISIBLE = "visible", "Visible"
        HIDDEN = "hidden", "Hidden"
        REMOVED = "removed", "Removed"

    family_group = models.ForeignKey("families.FamilyGroup", on_delete=models.CASCADE, related_name="directory_reviews")
    application = models.ForeignKey(
        ApplicationListing, null=True, blank=True, on_delete=models.PROTECT, related_name="reviews"
    )
    provider = models.ForeignKey(ServiceProvider, null=True, blank=True, on_delete=models.PROTECT, related_name="reviews")
    service = models.ForeignKey(ServiceListing, null=True, blank=True, on_delete=models.PROTECT, related_name="reviews")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    rating = models.PositiveSmallIntegerField(null=True, blank=True)
    body = models.TextField(blank=True)
    advantages = models.TextField(blank=True)
    disadvantages = models.TextField(blank=True)
    use_cases = models.TextField(blank=True)
    alternatives = models.TextField(blank=True)
    basis = models.CharField(max_length=24, choices=Basis.choices, default=Basis.USER)
    department_scope_note = models.TextField(
        blank=True, help_text="Required when the basis is a department-approved recommendation."
    )
    moderation = models.CharField(max_length=16, choices=Moderation.choices, default=Moderation.VISIBLE, db_index=True)
    moderated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(application__isnull=False, provider__isnull=True, service__isnull=True)
                    | models.Q(application__isnull=True, provider__isnull=False, service__isnull=True)
                    | models.Q(application__isnull=True, provider__isnull=True, service__isnull=False)
                ),
                name="directory_review_one_target",
            ),
        ]


class ReviewRevision(UUIDPrimaryKeyModel):
    """Prior text of a review. Revising never deletes this row."""

    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    review = models.ForeignKey(Review, on_delete=models.CASCADE, related_name="revisions")
    editor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    rating = models.PositiveSmallIntegerField(null=True, blank=True)
    body = models.TextField(blank=True)
    advantages = models.TextField(blank=True)
    disadvantages = models.TextField(blank=True)
    use_cases = models.TextField(blank=True)
    alternatives = models.TextField(blank=True)
    basis = models.CharField(max_length=24)
    department_scope_note = models.TextField(blank=True)

    class Meta:
        ordering = ["created_at"]


class DirectoryRequest(UUIDPrimaryKeyModel, TimeStampedModel):
    """A request for a catalogue decision (§10). The decision records a view;
    it does not install, purchase, pay, grant access, or change a listing.
    """

    class Type(models.TextChoices):
        ADD_APPLICATION = "add_application", "Add an application"
        REVIEW_APPLICATION = "review_application", "Review an application"
        USE_RESTRICTED = "use_restricted", "Use a restricted application"
        ADD_PROVIDER = "add_provider", "Add a provider"
        VERIFY_PROVIDER = "verify_provider", "Verify a provider"
        NEW_CATEGORY = "new_category", "New category"
        EVALUATE_SUBSCRIPTION = "evaluate_subscription", "Evaluate a subscription"
        REPLACE_LISTING = "replace_listing", "Replace a listing"
        RETIRE_LISTING = "retire_listing", "Retire a listing"

    class Status(models.TextChoices):
        SUBMITTED = "submitted", "Submitted"
        UNDER_REVIEW = "under_review", "Under review"
        DECIDED = "decided", "Decided"
        WITHDRAWN = "withdrawn", "Withdrawn"

    class Decision(models.TextChoices):
        APPROVED = "approved", "Approved"
        DECLINED = "declined", "Declined"
        DEFERRED = "deferred", "Deferred"

    family_group = models.ForeignKey("families.FamilyGroup", on_delete=models.CASCADE, related_name="directory_requests")
    request_type = models.CharField(max_length=32, choices=Type.choices)
    requester = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    reason = models.TextField()
    intended_users = models.TextField(blank=True)
    scope = models.CharField(max_length=16, choices=Scope.choices, default=Scope.FAMILY)
    scope_object_id = models.CharField(max_length=64, blank=True)
    justification = models.TextField(blank=True)
    estimated_cost = models.CharField(
        max_length=255, blank=True, help_text="A note about cost. Not a ledger entry and not a payment."
    )
    evidence = models.TextField(blank=True)
    alternatives = models.TextField(blank=True)
    risks = models.TextField(blank=True)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.SUBMITTED, db_index=True)
    decision = models.CharField(max_length=16, choices=Decision.choices, blank=True)
    rationale = models.TextField(blank=True)
    decided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    decided_at = models.DateTimeField(null=True, blank=True)
    application = models.ForeignKey(
        ApplicationListing, null=True, blank=True, on_delete=models.SET_NULL, related_name="requests"
    )
    provider = models.ForeignKey(
        ServiceProvider, null=True, blank=True, on_delete=models.SET_NULL, related_name="requests"
    )

    class Meta:
        ordering = ["-created_at"]


class Subscription(UUIDPrimaryKeyModel, TimeStampedModel):
    """Licence and subscription metadata (§6). Not a payment and not proof one happened (§6.1)."""

    class Frequency(models.TextChoices):
        NONE = "none", "None"
        WEEKLY = "weekly", "Weekly"
        MONTHLY = "monthly", "Monthly"
        QUARTERLY = "quarterly", "Quarterly"
        YEARLY = "yearly", "Yearly"
        LIFETIME = "lifetime", "Lifetime"

    class Status(models.TextChoices):
        TRIAL = "trial", "Trial"
        ACTIVE = "active", "Active"
        CANCELLED = "cancelled", "Cancelled"
        EXPIRED = "expired", "Expired"
        LIFETIME = "lifetime", "Lifetime"

    family_group = models.ForeignKey("families.FamilyGroup", on_delete=models.CASCADE, related_name="directory_subscriptions")
    name = models.CharField(max_length=255)
    application = models.ForeignKey(
        ApplicationListing, null=True, blank=True, on_delete=models.SET_NULL, related_name="subscriptions"
    )
    provider = models.ForeignKey(
        ServiceProvider, null=True, blank=True, on_delete=models.SET_NULL, related_name="subscriptions"
    )
    scope = models.CharField(max_length=16, choices=Scope.choices, default=Scope.FAMILY)
    scope_object_id = models.CharField(max_length=64, blank=True)
    shared_with = models.ManyToManyField(settings.AUTH_USER_MODEL, blank=True, related_name="+")
    tier = models.CharField(max_length=128, blank=True)
    seats = models.PositiveIntegerField(null=True, blank=True)
    renewal_frequency = models.CharField(max_length=16, choices=Frequency.choices, default=Frequency.NONE)
    start_on = models.DateField(null=True, blank=True)
    end_on = models.DateField(null=True, blank=True)
    renewal_on = models.DateField(null=True, blank=True, db_index=True)
    cancellation_deadline = models.DateField(null=True, blank=True)
    trial_ends_on = models.DateField(null=True, blank=True, db_index=True)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.ACTIVE, db_index=True)
    pricing_reference = models.CharField(max_length=255, blank=True)
    currency = models.CharField(max_length=3, default=home_currency)
    contract_reference = models.CharField(max_length=255, blank=True)
    renewal_instructions = models.TextField(blank=True)
    support_url = models.URLField(blank=True)
    notes = models.TextField(blank=True)
    account_owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    catalogue_administrator = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    finance_reference = models.CharField(
        max_length=64, blank=True, help_text="A D07 record id. Storing it does not create a payment."
    )
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    last_reminded_on = models.DateField(null=True, blank=True)

    class Meta:
        ordering = ["name"]


class Collection(UUIDPrimaryKeyModel, TimeStampedModel):
    """A saved list of applications and providers (§9). Personal lists stay private."""

    class Kind(models.TextChoices):
        PERSONAL = "personal", "Personal"
        FAMILY = "family", "Family"

    family_group = models.ForeignKey("families.FamilyGroup", on_delete=models.CASCADE, related_name="directory_collections")
    name = models.CharField(max_length=255)
    kind = models.CharField(max_length=16, choices=Kind.choices, default=Kind.PERSONAL)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    shared_with = models.ManyToManyField(settings.AUTH_USER_MODEL, blank=True, related_name="+")

    class Meta:
        ordering = ["name"]


class CollectionItem(UUIDPrimaryKeyModel, TimeStampedModel):
    collection = models.ForeignKey(Collection, on_delete=models.CASCADE, related_name="items")
    application = models.ForeignKey(
        ApplicationListing, null=True, blank=True, on_delete=models.CASCADE, related_name="+"
    )
    provider = models.ForeignKey(ServiceProvider, null=True, blank=True, on_delete=models.CASCADE, related_name="+")
    added_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["collection", "application"],
                condition=models.Q(application__isnull=False),
                name="uniq_directory_collection_application",
            ),
            models.UniqueConstraint(
                fields=["collection", "provider"],
                condition=models.Q(provider__isnull=False),
                name="uniq_directory_collection_provider",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(application__isnull=False, provider__isnull=True)
                    | models.Q(application__isnull=True, provider__isnull=False)
                ),
                name="directory_collection_item_one_target",
            ),
        ]


class Guide(UUIDPrimaryKeyModel, TimeStampedModel):
    """Onboarding text attached to an application (§11). Not a credential store."""

    class Kind(models.TextChoices):
        GETTING_STARTED = "getting_started", "Getting started"
        INSTALL = "install", "Install"
        ACCOUNT_SETUP = "account_setup", "Account setup"
        CONFIGURATION = "configuration", "Configuration"
        USAGE = "usage", "Usage"

    family_group = models.ForeignKey("families.FamilyGroup", on_delete=models.CASCADE, related_name="directory_guides")
    application = models.ForeignKey(ApplicationListing, on_delete=models.PROTECT, related_name="guides")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    kind = models.CharField(max_length=24, choices=Kind.choices)
    title = models.CharField(max_length=255)
    body = models.TextField()
    version = models.PositiveIntegerField(default=1)
    reviewed_on = models.DateField(null=True, blank=True)

    class Meta:
        ordering = ["kind", "-version"]
