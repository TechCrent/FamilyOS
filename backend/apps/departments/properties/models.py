"""D05 Estate and Property Management foundations.

Submitting a property does not establish ownership or grant management authority.
"""

from __future__ import annotations

import secrets

from django.conf import settings
from django.db import models

from apps.platform.common.home import home_currency
from apps.platform.common.models import SoftArchiveModel, TimeStampedModel, UUIDPrimaryKeyModel


class Property(UUIDPrimaryKeyModel, TimeStampedModel, SoftArchiveModel):
    class Status(models.TextChoices):  # §2.2
        PROPOSED = "proposed", "Proposed"
        UNDER_REVIEW = "under_review", "Under review"
        UNDER_ACQUISITION = "under_acquisition", "Under acquisition"
        PENDING_VERIFICATION = "pending_verification", "Acquired, pending verification"
        ACTIVE = "active", "Verified and active"
        UNDER_DEVELOPMENT = "under_development", "Under development"
        UNDER_CONSTRUCTION = "under_construction", "Under construction"
        OCCUPIED = "occupied", "Occupied"
        VACANT = "vacant", "Vacant"
        PARTIALLY_OCCUPIED = "partially_occupied", "Partially occupied"
        UNDER_MAINTENANCE = "under_maintenance", "Under maintenance"
        DISPUTED = "disputed", "Disputed"
        ABANDONED = "abandoned", "Abandoned"
        INACTIVE = "inactive", "Inactive"
        TRANSFERRED = "transferred", "Transferred"
        DISPOSED = "disposed", "Sold or disposed of"
        REJECTED = "rejected", "Registration rejected"
        ARCHIVED = "archived", "Archived"

    class Ownership(models.TextChoices):  # §5
        INDIVIDUAL = "individual", "Individually owned"
        COLLECTIVE = "collective", "Family / collectively owned"
        BUSINESS = "business", "Business or institutional"

    class Review(models.TextChoices):  # §2.3
        PENDING = "pending", "Awaiting review"
        NEEDS_INFORMATION = "needs_information", "More information requested"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"

    class PropertyType(models.TextChoices):
        RESIDENTIAL = "residential", "Residential"
        COMMERCIAL = "commercial", "Commercial"
        HOTEL = "hotel", "Hotel or guest house"
        OFFICE = "office", "Office"
        SHOP = "shop", "Shop"
        WAREHOUSE = "warehouse", "Warehouse"
        AGRICULTURAL = "agricultural", "Agricultural"
        FARM = "farm", "Farm"
        PLANTATION = "plantation", "Plantation"
        LAND = "land", "Undeveloped land"
        OTHER = "other", "Other"

    family_group = models.ForeignKey(
        "families.FamilyGroup",
        on_delete=models.CASCADE,
        related_name="properties",
    )
    public_id = models.CharField(max_length=32, unique=True, editable=False)
    name = models.CharField(max_length=255)
    property_type = models.CharField(
        max_length=32, choices=PropertyType.choices, default=PropertyType.RESIDENTIAL
    )
    status = models.CharField(
        max_length=32, choices=Status.choices, default=Status.PROPOSED, db_index=True
    )
    description = models.TextField(blank=True)
    country = models.CharField(max_length=64, blank=True)
    region = models.CharField(max_length=128, blank=True)
    city = models.CharField(max_length=128, blank=True)
    address_line = models.CharField(max_length=255, blank=True)
    proposed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="proposed_properties",
    )
    metadata = models.JSONField(default=dict, blank=True)
    ownership = models.CharField(max_length=16, choices=Ownership.choices, default=Ownership.COLLECTIVE)
    owner_person = models.ForeignKey("identity.Person", null=True, blank=True, on_delete=models.SET_NULL, related_name="owned_properties",
                                     help_text="For individually owned property: whose it is (a claim until verified).")
    business_id = models.UUIDField(null=True, blank=True, help_text="D06 business, when business-owned.")
    district = models.CharField(max_length=128, blank=True)
    locality = models.CharField(max_length=128, blank=True)
    latitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    longitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    title_reference = models.CharField(max_length=128, blank=True, db_index=True)
    parcel_reference = models.CharField(max_length=128, blank=True)
    land_area = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    area_unit = models.CharField(max_length=16, blank=True, default="sqm")
    acquired_on = models.DateField(null=True, blank=True)
    acquisition_method = models.CharField(max_length=64, blank=True)
    condition = models.CharField(max_length=64, blank=True)
    review_status = models.CharField(max_length=24, choices=Review.choices, default=Review.PENDING)
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    review_note = models.TextField(blank=True)
    currency = models.CharField(max_length=3, default=home_currency)
    maintenance_limit = models.DecimalField(max_digits=14, decimal_places=2, default=1000,
                                            help_text="Managers may approve maintenance up to this; above needs the owner's authority.")
    finance_entity_id = models.UUIDField(null=True, blank=True, help_text="Its one Finance book (business-and-property money).")

    class Meta:
        verbose_name_plural = "properties"
        ordering = ["name"]

    def save(self, *args, **kwargs):
        if not self.public_id:
            self.public_id = f"PROP-{secrets.token_hex(5).upper()}"
        super().save(*args, **kwargs)

    def __str__(self) -> str:
        return f"{self.public_id} {self.name}"


class PropertyComponent(UUIDPrimaryKeyModel, TimeStampedModel, SoftArchiveModel):
    """Flexible hierarchy component (block, unit, plot, etc.)."""

    property = models.ForeignKey(
        Property, on_delete=models.CASCADE, related_name="components"
    )
    parent = models.ForeignKey(
        "self",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="children",
    )
    name = models.CharField(max_length=255)
    component_type = models.CharField(max_length=64, blank=True)  # the layers are in parts.py
    description = models.TextField(blank=True)
    reference = models.CharField(max_length=64, blank=True)

    class Meta:
        ordering = ["name"]


class PropertyInterest(UUIDPrimaryKeyModel, TimeStampedModel, SoftArchiveModel):
    """Ownership / legal interest register entry.

    Distinct from property proposal, interests require verification workflows.
    """

    class InterestType(models.TextChoices):
        LEGAL_OWNERSHIP = "legal_ownership", "Registered legal ownership"
        BENEFICIAL = "beneficial", "Beneficial ownership"
        JOINT = "joint", "Joint ownership"
        CO_OWNERSHIP = "co_ownership", "Co-ownership"
        FAMILY_COLLECTIVE = "family_collective", "Family / collective ownership"
        BUSINESS_ENTITY = "business_entity", "Business / entity ownership"
        LEASEHOLD = "leasehold", "Leasehold"
        TRUSTEESHIP = "trusteeship", "Trusteeship"
        REPRESENTATIVE = "representative", "Representative or fiduciary"
        CUSTOMARY = "customary", "Customary interest"
        TENANCY = "tenancy", "Tenancy"
        OTHER = "other", "Other interest"

    class VerificationStatus(models.TextChoices):
        REPORTED = "reported", "Reported"
        UNDER_REVIEW = "under_review", "Under review"
        VERIFIED = "verified", "Verified"
        DISPUTED = "disputed", "Disputed"
        REJECTED = "rejected", "Rejected"

    property = models.ForeignKey(
        Property, on_delete=models.CASCADE, related_name="interests"
    )
    component = models.ForeignKey(
        PropertyComponent,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="interests",
    )
    interest_type = models.CharField(max_length=32, choices=InterestType.choices)
    holder_person = models.ForeignKey(
        "identity.Person",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="property_interests",
    )
    holder_name = models.CharField(max_length=255, blank=True)
    share_percentage = models.DecimalField(
        max_digits=6, decimal_places=3, null=True, blank=True
    )
    verification_status = models.CharField(
        max_length=32,
        choices=VerificationStatus.choices,
        default=VerificationStatus.REPORTED,
    )
    effective_from = models.DateField(null=True, blank=True)
    effective_to = models.DateField(null=True, blank=True)
    notes = models.TextField(blank=True)
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="recorded_property_interests",
    )
    verified_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    verified_at = models.DateTimeField(null=True, blank=True)
    verification_basis = models.TextField(blank=True)
    evidence_document_id = models.UUIDField(null=True, blank=True)
    restrictions = models.TextField(blank=True)
    source = models.CharField(max_length=255, blank=True)
    history = models.JSONField(default=list, blank=True)


class PropertyEvent(UUIDPrimaryKeyModel):
    """Status, review and access history (§2.2: status changes preserve history)."""

    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    property = models.ForeignKey(Property, on_delete=models.CASCADE, related_name="events")
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    action = models.CharField(max_length=64)
    from_status = models.CharField(max_length=32, blank=True)
    to_status = models.CharField(max_length=32, blank=True)
    note = models.TextField(blank=True)

    class Meta:
        ordering = ["created_at"]


class PropertyAccessGrant(UUIDPrimaryKeyModel, TimeStampedModel):
    """§5.4 delegated access: who, what, which components, why, until when."""

    ACTIONS = ("view", "edit", "tenants", "maintenance", "inspections", "finance", "documents")

    property = models.ForeignKey(Property, on_delete=models.CASCADE, related_name="grants")
    grantee = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    granted_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    actions = models.JSONField(default=list)
    component_ids = models.JSONField(default=list, blank=True, help_text="Empty: the whole property.")
    purpose = models.CharField(max_length=255)
    restrictions = models.TextField(blank=True)
    starts_on = models.DateField(null=True, blank=True)
    expires_on = models.DateField(null=True, blank=True)
    revoked_at = models.DateTimeField(null=True, blank=True)
    revoked_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    revoke_reason = models.TextField(blank=True)


class Encumbrance(UUIDPrimaryKeyModel, TimeStampedModel):
    """§4.3: recorded apart from ownership."""

    class Kind(models.TextChoices):
        MORTGAGE = "mortgage", "Mortgage"
        LIEN = "lien", "Lien"
        CAVEAT = "caveat", "Caveat"
        EASEMENT = "easement", "Easement / right of way"
        BOUNDARY = "boundary_claim", "Boundary claim"
        CUSTOMARY = "customary_claim", "Customary claim"
        RESTRICTION = "restriction", "Restriction"
        OTHER = "other", "Other"

    class Status(models.TextChoices):
        REPORTED = "reported", "Reported"
        VERIFIED = "verified", "Verified"
        DISPUTED = "disputed", "Disputed"
        DISCHARGED = "discharged", "Discharged"

    property = models.ForeignKey(Property, on_delete=models.CASCADE, related_name="encumbrances")
    component = models.ForeignKey(PropertyComponent, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    kind = models.CharField(max_length=24, choices=Kind.choices)
    holder_name = models.CharField(max_length=255, blank=True)
    description = models.TextField()
    amount = models.DecimalField(max_digits=16, decimal_places=2, null=True, blank=True)
    currency = models.CharField(max_length=3, blank=True)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.REPORTED)
    effective_from = models.DateField(null=True, blank=True)
    effective_to = models.DateField(null=True, blank=True)
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    review_note = models.TextField(blank=True)


class PropertyDocumentLink(UUIDPrimaryKeyModel, TimeStampedModel):
    """§6: D05 keeps the link; D11 keeps the document."""

    property = models.ForeignKey(Property, on_delete=models.CASCADE, related_name="document_links")
    component = models.ForeignKey(PropertyComponent, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    document_id = models.UUIDField()
    doc_type = models.CharField(max_length=64)
    original_location = models.CharField(max_length=255, blank=True, help_text="Where the physical original is kept.")
    custodian = models.CharField(max_length=255, blank=True)
    expires_on = models.DateField(null=True, blank=True)
    added_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["property", "document_id"], name="uniq_property_document")]


class Occupancy(UUIDPrimaryKeyModel, TimeStampedModel):
    """§7.1-7.2: who lives in or uses a property or unit. Separate from tenancy."""

    class Category(models.TextChoices):
        OWNER = "owner", "Owner-occupied"
        FAMILY = "family", "Family-occupied"
        TENANT = "tenant", "Tenant-occupied"
        CARETAKER = "caretaker", "Employee or caretaker"
        THIRD_PARTY = "third_party", "Authorised third party"
        GUEST = "guest", "Guest / temporary"
        UNAUTHORISED = "unauthorised", "Disputed or unauthorised"

    property = models.ForeignKey(Property, on_delete=models.CASCADE, related_name="occupancies")
    component = models.ForeignKey(PropertyComponent, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    occupant_person = models.ForeignKey("identity.Person", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    occupant_name = models.CharField(max_length=255, blank=True)
    category = models.CharField(max_length=16, choices=Category.choices)
    starts_on = models.DateField()
    ends_on = models.DateField(null=True, blank=True)
    authorised_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    access_arrangements = models.TextField(blank=True)
    handover_notes = models.TextField(blank=True)

    class Meta:
        ordering = ["-starts_on"]


class Tenancy(UUIDPrimaryKeyModel, TimeStampedModel):
    """§7.3-7.4. Records only: no rent is collected or moved here."""

    class Frequency(models.TextChoices):
        WEEKLY = "weekly", "Weekly"
        MONTHLY = "monthly", "Monthly"
        QUARTERLY = "quarterly", "Quarterly"
        HALF_YEARLY = "half_yearly", "Every six months"
        ANNUAL = "annual", "Annual"
        UPFRONT = "upfront", "Paid upfront for the term"

    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        ACTIVE = "active", "Active"
        NOTICE = "notice", "Notice given"
        ENDED = "ended", "Ended"

    property = models.ForeignKey(Property, on_delete=models.CASCADE, related_name="tenancies")
    component = models.ForeignKey(PropertyComponent, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    tenant_name = models.CharField(max_length=255)
    tenant_person = models.ForeignKey("identity.Person", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    tenant_contact = models.CharField(max_length=255, blank=True)
    rent_amount = models.DecimalField(max_digits=14, decimal_places=2)
    currency = models.CharField(max_length=3, default=home_currency)
    frequency = models.CharField(max_length=16, choices=Frequency.choices, default=Frequency.MONTHLY)
    deposit_amount = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    deposit_returned = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    deposit_deductions_note = models.TextField(blank=True)
    starts_on = models.DateField()
    ends_on = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.DRAFT)
    lease_document_id = models.UUIDField(null=True, blank=True)
    notice_note = models.TextField(blank=True)
    move_out_note = models.TextField(blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    history = models.JSONField(default=list, blank=True)

    class Meta:
        ordering = ["-starts_on"]


class RentCharge(UUIDPrimaryKeyModel, TimeStampedModel):
    """A charge is unpaid until Finance settles the payment request.

    Property code records the request. It never settles it.
    """

    class PayStatus(models.TextChoices):
        UNPAID = "unpaid", "Unpaid"
        PAYMENT_REQUESTED = "payment_requested", "Payment requested"
        PAID = "paid", "Paid through Finance"

    tenancy = models.ForeignKey(Tenancy, on_delete=models.CASCADE, related_name="charges")
    due_on = models.DateField()
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    waived = models.BooleanField(default=False)
    waive_reason = models.TextField(blank=True)
    payment_id = models.UUIDField(null=True, blank=True)
    status = models.CharField(max_length=24, choices=PayStatus.choices, default=PayStatus.UNPAID)

    class Meta:
        ordering = ["due_on"]
        constraints = [models.UniqueConstraint(fields=["tenancy", "due_on"], name="uniq_rent_charge_due")]


class RentPayment(UUIDPrimaryKeyModel, TimeStampedModel):
    class Status(models.TextChoices):
        RECORDED = "recorded", "Recorded, not yet verified"
        VERIFIED = "verified", "Verified"
        REJECTED = "rejected", "Rejected"

    tenancy = models.ForeignKey(Tenancy, on_delete=models.CASCADE, related_name="payments")
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    paid_on = models.DateField()
    method = models.CharField(max_length=32, blank=True)
    reference = models.CharField(max_length=128, blank=True)
    kind = models.CharField(max_length=16, default="rent")  # rent | deposit
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.RECORDED)
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    verified_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    verify_note = models.TextField(blank=True)
    # The Finance record it became, when someone chose to put it there. Free again when that record is undone.
    finance_transaction_id = models.UUIDField(null=True, blank=True)
    # A business renting it paid from its own book: that record, in the business's book. The owner's side never sees it.
    payer_transaction_id = models.UUIDField(null=True, blank=True)

    class Meta:
        ordering = ["-paid_on"]
        constraints = [models.UniqueConstraint(fields=["finance_transaction_id"], condition=models.Q(finance_transaction_id__isnull=False),
                                               name="uniq_rent_payment_finance_tx")]


class DepositReturn(UUIDPrimaryKeyModel, TimeStampedModel):
    """A deposit paid back (all or part), with any part kept. Its Finance record is the money out; kept money is income."""

    tenancy = models.ForeignKey(Tenancy, on_delete=models.CASCADE, related_name="deposit_returns")
    finance_transaction_id = models.UUIDField(null=True, blank=True, unique=True, help_text="The money paid back. None when all was kept.")
    journal_id = models.UUIDField(null=True, blank=True, unique=True, help_text="The journal entry when nothing was paid back (no cash moved).")
    returned = models.DecimalField(max_digits=14, decimal_places=2)
    kept = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    kept_reason = models.TextField(blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["-created_at"]


class MaintenanceSchedule(UUIDPrimaryKeyModel, TimeStampedModel):
    """§8.3 preventive maintenance."""

    property = models.ForeignKey(Property, on_delete=models.CASCADE, related_name="schedules")
    component = models.ForeignKey(PropertyComponent, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    name = models.CharField(max_length=255)
    category = models.CharField(max_length=24)
    every_months = models.PositiveSmallIntegerField(default=12)
    next_due = models.DateField()
    last_done = models.DateField(null=True, blank=True)
    responsible = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    active = models.BooleanField(default=True)
    overdue_notified_on = models.DateField(null=True, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")


class MaintenanceRequest(UUIDPrimaryKeyModel, TimeStampedModel):
    """§8.2-8.4."""

    class Category(models.TextChoices):
        STRUCTURAL = "structural", "Structural"
        ROOFING = "roofing", "Roofing"
        PLUMBING = "plumbing", "Plumbing"
        ELECTRICAL = "electrical", "Electrical"
        PAINTING = "painting", "Painting"
        LOCKS = "locks", "Locks and doors"
        WATER = "water", "Water systems"
        AIR_CONDITIONING = "air_conditioning", "Air conditioning"
        CLEANING = "cleaning", "Cleaning"
        LANDSCAPING = "landscaping", "Landscaping"
        PEST = "pest_control", "Pest control"
        WASTE = "waste", "Waste management"
        SECURITY = "security", "Security systems"
        FIRE = "fire_safety", "Fire safety equipment"
        POWER = "power", "Generators and solar"
        GENERAL = "general", "General repairs and inspections"

    class Priority(models.TextChoices):
        EMERGENCY = "emergency", "Emergency"
        URGENT = "urgent", "Urgent"
        NORMAL = "normal", "Medium"
        LOW = "low", "Low"

    class Status(models.TextChoices):
        REPORTED = "reported", "Reported"
        AWAITING_APPROVAL = "awaiting_approval", "Awaiting approval"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"
        IN_PROGRESS = "in_progress", "In progress"
        COMPLETED = "completed", "Completed, awaiting verification"
        VERIFIED = "verified", "Verified and closed"
        CANCELLED = "cancelled", "Cancelled"

    property = models.ForeignKey(Property, on_delete=models.CASCADE, related_name="maintenance")
    component = models.ForeignKey(PropertyComponent, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    reference = models.CharField(max_length=24)
    category = models.CharField(max_length=24, choices=Category.choices)
    description = models.TextField()
    priority = models.CharField(max_length=16, choices=Priority.choices, default=Priority.NORMAL)
    status = models.CharField(max_length=24, choices=Status.choices, default=Status.REPORTED, db_index=True)
    reported_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    manager = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    currency = models.CharField(max_length=3, default=home_currency)
    estimated_cost = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    approved_cost = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    actual_cost = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    approval_level = models.CharField(max_length=16, blank=True)  # manager | owner | emergency
    contractor_name = models.CharField(max_length=255, blank=True)
    contractor_account = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    completion_note = models.TextField(blank=True)
    verified_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    emergency_reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    emergency_review_note = models.TextField(blank=True)
    task_id = models.UUIDField(null=True, blank=True)
    schedule = models.ForeignKey(MaintenanceSchedule, null=True, blank=True, on_delete=models.SET_NULL, related_name="requests")
    history = models.JSONField(default=list, blank=True)
    # The Finance record it became ("Property and maintenance"), when someone chose to put it there.
    finance_transaction_id = models.UUIDField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(fields=["property", "reference"], name="uniq_maintenance_reference"),
            models.UniqueConstraint(fields=["finance_transaction_id"], condition=models.Q(finance_transaction_id__isnull=False),
                                    name="uniq_maintenance_finance_tx"),
        ]


class Contractor(UUIDPrimaryKeyModel, TimeStampedModel):
    """Family contractor register. A linked user still cannot approve their own maintenance."""

    class Status(models.TextChoices):
        ACTIVE = "active", "Active"
        SUSPENDED = "suspended", "Suspended"
        RETIRED = "retired", "Retired"

    family_group = models.ForeignKey("families.FamilyGroup", on_delete=models.CASCADE, related_name="contractors")
    name = models.CharField(max_length=255)
    trade = models.CharField(max_length=128)
    contact_reference = models.CharField(max_length=64, blank=True, help_text="D04 contact id, when there is one. Not a credential.")
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.ACTIVE)
    account = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
        help_text="The contractor's own login, when they have one.",
    )
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["name"]


class ContractorEngagement(UUIDPrimaryKeyModel, TimeStampedModel):
    """Work a contractor is engaged to do on one property."""

    property = models.ForeignKey(Property, on_delete=models.CASCADE, related_name="engagements")
    contractor = models.ForeignKey(Contractor, on_delete=models.CASCADE, related_name="engagements")
    scope = models.TextField()
    starts_on = models.DateField()
    ends_on = models.DateField(null=True, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["-starts_on"]


class Inspection(UUIDPrimaryKeyModel, TimeStampedModel):
    """Scheduled or one-off inspection. Status moves forward; history is kept."""

    class Timing(models.TextChoices):
        SCHEDULED = "scheduled", "Scheduled"
        ONE_OFF = "one_off", "One-off"

    class Status(models.TextChoices):
        SCHEDULED = "scheduled", "Scheduled"
        IN_PROGRESS = "in_progress", "In progress"
        COMPLETED = "completed", "Completed"
        CANCELLED = "cancelled", "Cancelled"

    property = models.ForeignKey(Property, on_delete=models.CASCADE, related_name="inspections")
    component = models.ForeignKey(PropertyComponent, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    timing = models.CharField(max_length=16, choices=Timing.choices, default=Timing.ONE_OFF)
    purpose = models.CharField(max_length=255)
    findings = models.TextField(blank=True)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.SCHEDULED, db_index=True)
    scheduled_on = models.DateField(null=True, blank=True)
    contractor = models.ForeignKey(
        Contractor, null=True, blank=True, on_delete=models.SET_NULL, related_name="inspections",
        help_text="The contractor this inspection is about, when it is about one.",
    )
    completed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    history = models.JSONField(default=list, blank=True)

    class Meta:
        ordering = ["-created_at"]


class Valuation(UUIDPrimaryKeyModel, TimeStampedModel):
    """An opinion of value. Not a sale and not an ownership change."""

    property = models.ForeignKey(Property, on_delete=models.CASCADE, related_name="valuations")
    component = models.ForeignKey(PropertyComponent, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    amount = models.DecimalField(max_digits=16, decimal_places=2)
    currency = models.CharField(max_length=3, default=home_currency)
    as_of = models.DateField()
    basis = models.TextField()
    valued_by = models.CharField(max_length=255)
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["-as_of"]


class InsurancePolicy(UUIDPrimaryKeyModel, TimeStampedModel):
    """Cover recorded against a property. A reminder is not a renewal."""

    property = models.ForeignKey(Property, on_delete=models.CASCADE, related_name="policies")
    provider_name = models.CharField(max_length=255)
    policy_reference = models.CharField(max_length=128)
    cover = models.TextField()
    starts_on = models.DateField()
    ends_on = models.DateField(db_index=True)
    premium_reference = models.CharField(max_length=128, blank=True, help_text="A reference only. Not a ledger entry.")
    last_reminded_on = models.DateField(null=True, blank=True)
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["ends_on"]


class UtilityAccount(UUIDPrimaryKeyModel, TimeStampedModel):
    class Kind(models.TextChoices):
        ELECTRICITY = "electricity", "Electricity"
        WATER = "water", "Water"
        GAS = "gas", "Gas"
        INTERNET = "internet", "Internet"
        OTHER = "other", "Other"

    property = models.ForeignKey(Property, on_delete=models.CASCADE, related_name="utilities")
    kind = models.CharField(max_length=16, choices=Kind.choices)
    account_reference = models.CharField(max_length=128)
    provider_name = models.CharField(max_length=255)
    notes = models.TextField(blank=True)
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["kind", "provider_name"]


class MeterReading(UUIDPrimaryKeyModel, TimeStampedModel):
    """Append-only. A later reading is a new row."""

    utility = models.ForeignKey(UtilityAccount, on_delete=models.CASCADE, related_name="readings")
    read_on = models.DateField()
    value = models.DecimalField(max_digits=14, decimal_places=3)
    unit = models.CharField(max_length=32)
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["read_on", "created_at"]

    def save(self, *args, **kwargs):
        from apps.platform.common.exceptions import ValidationPlatformError

        if self.pk and MeterReading.objects.filter(pk=self.pk).exists():
            raise ValidationPlatformError("Meter readings are kept as recorded. Add a new reading.")
        super().save(*args, **kwargs)


class FarmUnit(UUIDPrimaryKeyModel, TimeStampedModel):
    """Optional register of how a farm or piece of land is used. Not a map."""

    property = models.ForeignKey(Property, on_delete=models.CASCADE, related_name="farm_units")
    name = models.CharField(max_length=255)
    use = models.CharField(max_length=255)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["name"]


class LivestockGroup(UUIDPrimaryKeyModel, TimeStampedModel):
    """A head-count register. The count changes only through a movement."""

    property = models.ForeignKey(Property, on_delete=models.CASCADE, related_name="livestock")
    farm_unit = models.ForeignKey(FarmUnit, null=True, blank=True, on_delete=models.SET_NULL, related_name="livestock")
    species = models.CharField(max_length=128)
    count = models.PositiveIntegerField()
    as_of = models.DateField()
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["species"]

    def save(self, *args, **kwargs):
        from apps.platform.common.exceptions import ValidationPlatformError

        via_movement = getattr(self, "_count_via_movement", False)
        self._count_via_movement = False
        if self.pk and not via_movement:
            previous = LivestockGroup.objects.filter(pk=self.pk).values_list("count", flat=True).first()
            if previous is not None and int(previous) != int(self.count):
                raise ValidationPlatformError(
                    "Livestock numbers change only through a movement (born, died, sold, bought or transferred)."
                )
        super().save(*args, **kwargs)


class LivestockMovement(UUIDPrimaryKeyModel, TimeStampedModel):
    """Why a livestock count changed. This is a register, not a veterinary diagnosis."""

    class Kind(models.TextChoices):
        BORN = "born", "Born"
        DIED = "died", "Died"
        SOLD = "sold", "Sold"
        BOUGHT = "bought", "Bought"
        TRANSFERRED = "transferred", "Transferred"

    group = models.ForeignKey(LivestockGroup, on_delete=models.CASCADE, related_name="movements")
    kind = models.CharField(max_length=16, choices=Kind.choices)
    quantity = models.PositiveIntegerField()
    reason = models.TextField()
    count_after = models.PositiveIntegerField()
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["created_at"]


from .models_building import BuildCost, BuildPayment, BuildProject, BuildStage  # noqa: E402, F401
from .models_items import ItemMove, PropertyItem, RoomCheck, RoomTemplate  # noqa: E402, F401
from .models_operating import OperatingAgreement  # noqa: E402, F401
