"""D06 Business Management foundations.

Association with the family must not automatically imply ownership,
legal control or management authority. Interests start as reported.
"""

from __future__ import annotations

import secrets

from django.conf import settings
from django.db import models

from apps.platform.common.models import SoftArchiveModel, TimeStampedModel, UUIDPrimaryKeyModel


class Business(UUIDPrimaryKeyModel, TimeStampedModel, SoftArchiveModel):
    class Status(models.TextChoices):  # §3.3
        PROPOSED = "proposed", "Proposed"
        UNDER_REGISTRATION = "under_registration", "Under registration"
        ACTIVE = "active", "Active"
        SUSPENDED = "suspended", "Temporarily suspended"
        DORMANT = "dormant", "Dormant"
        RESTRUCTURING = "restructuring", "Restructuring"
        UNDER_ACQUISITION = "under_acquisition", "Under acquisition"
        UNDER_LIQUIDATION = "under_liquidation", "Under liquidation"
        INACTIVE = "inactive", "Inactive"
        DISSOLVED = "dissolved", "Dissolved"
        SOLD = "sold", "Sold"
        HISTORICAL = "historical", "Formerly associated with the family"
        REJECTED = "rejected", "Registration rejected"
        ARCHIVED = "archived", "Archived"

    class Structure(models.TextChoices):  # §3.2
        SOLE = "sole_proprietorship", "Sole proprietorship"
        PARTNERSHIP = "partnership", "Partnership"
        LLC = "llc", "Limited liability company"
        PRIVATE = "private_company", "Private company"
        PUBLIC = "public_company", "Public company"
        JV = "joint_venture", "Joint venture"
        COOPERATIVE = "cooperative", "Cooperative"
        TRUST = "trust", "Trust or investment vehicle"
        INFORMAL = "informal", "Informal business"
        UNINCORPORATED = "unincorporated", "Unincorporated enterprise"
        OTHER = "other", "Other"

    class Review(models.TextChoices):
        PENDING = "pending", "Awaiting review"
        NEEDS_INFORMATION = "needs_information", "More information requested"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"

    MODULES = (
        "registry", "ownership", "governance", "compliance", "documents", "finance", "people",
        "contracts", "projects",
    )

    family_group = models.ForeignKey(
        "families.FamilyGroup",
        on_delete=models.CASCADE,
        related_name="businesses",
    )
    public_id = models.CharField(max_length=32, unique=True, editable=False)
    name = models.CharField(max_length=255)
    description = models.TextField(blank=True)
    industry = models.CharField(max_length=128, blank=True)
    status = models.CharField(
        max_length=32, choices=Status.choices, default=Status.PROPOSED, db_index=True
    )
    country = models.CharField(max_length=64, blank=True)
    proposed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="proposed_businesses",
    )
    metadata = models.JSONField(default=dict, blank=True)
    trading_names = models.JSONField(default=list, blank=True)
    registered_name = models.CharField(max_length=255, blank=True)
    structure = models.CharField(max_length=32, choices=Structure.choices, default=Structure.OTHER)
    sector = models.CharField(max_length=128, blank=True)
    countries_of_operation = models.JSONField(default=list, blank=True)
    registration_number = models.CharField(max_length=128, blank=True, db_index=True)
    tax_identifier = models.CharField(max_length=128, blank=True)
    registered_address = models.TextField(blank=True)
    established_on = models.DateField(null=True, blank=True)
    review_status = models.CharField(max_length=24, choices=Review.choices, default=Review.PENDING)
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    review_note = models.TextField(blank=True)
    modules = models.JSONField(default=list, blank=True, help_text="Active modules; disabling keeps the records (§2.3).")
    finance_entity_id = models.UUIDField(null=True, blank=True, help_text="Its D07 ledger.")
    # Blank: registered before this was asked, so it keeps the behaviour it had until someone chooses.
    ownership = models.CharField(max_length=8, blank=True, default="", choices=[("private", "Private"), ("family", "Family")])
    owner_person = models.ForeignKey("identity.Person", null=True, blank=True, on_delete=models.SET_NULL, related_name="owned_businesses",
                                     help_text="For a private business: whose it is.")

    class Meta:
        verbose_name_plural = "businesses"
        ordering = ["name"]
        constraints = [models.UniqueConstraint(fields=["finance_entity_id"], condition=models.Q(finance_entity_id__isnull=False),
                                               name="uniq_business_finance_book")]

    def save(self, *args, **kwargs):
        if not self.public_id:
            self.public_id = f"BIZ-{secrets.token_hex(5).upper()}"
        super().save(*args, **kwargs)

    def __str__(self) -> str:
        return f"{self.public_id} {self.name}"


class LegalEntity(UUIDPrimaryKeyModel, TimeStampedModel, SoftArchiveModel):
    """Legal entity distinct from the commercial business activity."""

    family_group = models.ForeignKey(
        "families.FamilyGroup",
        on_delete=models.CASCADE,
        related_name="legal_entities",
    )
    business = models.ForeignKey(
        Business,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="legal_entities",
    )
    name = models.CharField(max_length=255)
    legal_form = models.CharField(max_length=128, blank=True)
    registration_number = models.CharField(max_length=128, blank=True)
    jurisdiction = models.CharField(max_length=128, blank=True)
    status = models.CharField(max_length=32, default="active")
    notes = models.TextField(blank=True)
    tax_identifier = models.CharField(max_length=128, blank=True)
    incorporated_on = models.DateField(null=True, blank=True)
    registered_address = models.TextField(blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        verbose_name_plural = "legal entities"
        ordering = ["name"]


class BusinessOwnershipInterest(UUIDPrimaryKeyModel, TimeStampedModel, SoftArchiveModel):
    class VerificationStatus(models.TextChoices):
        REPORTED = "reported", "Reported"
        UNDER_REVIEW = "under_review", "Under review"
        VERIFIED = "verified", "Verified"
        DISPUTED = "disputed", "Disputed"
        REJECTED = "rejected", "Rejected"

    business = models.ForeignKey(
        Business, on_delete=models.CASCADE, related_name="ownership_interests"
    )
    legal_entity = models.ForeignKey(
        LegalEntity,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="ownership_interests",
    )
    holder_person = models.ForeignKey(
        "identity.Person",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="business_interests",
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
    notes = models.TextField(blank=True)
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="recorded_business_interests",
    )
    class Kind(models.TextChoices):  # §4.1
        LEGAL = "legal", "Legal owner"
        BENEFICIAL = "beneficial", "Beneficial owner"
        SHAREHOLDER = "shareholder", "Shareholder"
        PARTNER = "partner", "Partner"
        INVESTOR = "investor", "Investor"
        TRUSTEE = "trustee", "Trustee"
        CORPORATE = "corporate", "Corporate shareholder"
        JV = "joint_venture", "Joint-venture participant"
        OTHER = "other", "Other recognised interest"

    kind = models.CharField(max_length=24, choices=Kind.choices, default=Kind.SHAREHOLDER)
    share_class = models.CharField(max_length=64, blank=True)
    shares = models.DecimalField(max_digits=18, decimal_places=4, null=True, blank=True)
    voting_percentage = models.DecimalField(max_digits=6, decimal_places=3, null=True, blank=True,
                                            help_text="Voting rights; not assumed equal to the economic share (§4.2).")
    acquired_on = models.DateField(null=True, blank=True)
    acquisition_cost = models.DecimalField(max_digits=18, decimal_places=2, null=True, blank=True)
    currency = models.CharField(max_length=3, blank=True)
    restrictions = models.TextField(blank=True)
    evidence_document_id = models.UUIDField(null=True, blank=True)
    verified_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    verification_basis = models.TextField(blank=True)
    ended_on = models.DateField(null=True, blank=True)
    history = models.JSONField(default=list, blank=True)


class BusinessEvent(UUIDPrimaryKeyModel):
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    business = models.ForeignKey(Business, on_delete=models.CASCADE, related_name="events")
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    action = models.CharField(max_length=64)
    from_status = models.CharField(max_length=32, blank=True)
    to_status = models.CharField(max_length=32, blank=True)
    note = models.TextField(blank=True)

    class Meta:
        ordering = ["created_at"]


class BusinessMember(UUIDPrimaryKeyModel, TimeStampedModel):
    """§6.1-6.4: the workspace's own people. Separate from ownership,
    directorship and employment (§2.4)."""

    class Role(models.TextChoices):
        OWNER = "owner", "Workspace owner"
        ADMIN = "administrator", "Business administrator"
        FINANCE = "finance_admin", "Finance administrator"
        HR = "hr_admin", "HR administrator"
        OPERATIONS = "operations_manager", "Operations manager"
        COMPLIANCE = "compliance_officer", "Compliance officer"
        AUDITOR = "auditor", "Auditor"
        REVIEWER = "reviewer", "Read-only reviewer"
        STAFF = "staff", "Staff"
        PROFESSIONAL = "professional", "External professional"

    business = models.ForeignKey(Business, on_delete=models.CASCADE, related_name="members")
    account = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    role = models.CharField(max_length=24, choices=Role.choices)
    modules = models.JSONField(default=list, blank=True, help_text="Modules this person may use; empty means the role's defaults.")
    can_edit = models.BooleanField(default=False)
    profession = models.CharField(max_length=128, blank=True)
    organisation = models.CharField(max_length=255, blank=True)
    purpose = models.CharField(max_length=255, blank=True)
    expires_on = models.DateField(null=True, blank=True)
    review_due = models.DateField(null=True, blank=True)
    appointed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    ended_at = models.DateTimeField(null=True, blank=True)
    ended_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    end_reason = models.TextField(blank=True)


class BusinessUnit(UUIDPrimaryKeyModel, TimeStampedModel):
    class Kind(models.TextChoices):
        BRANCH = "branch", "Branch"
        DIVISION = "division", "Division"
        UNIT = "unit", "Business unit"

    business = models.ForeignKey(Business, on_delete=models.CASCADE, related_name="units")
    kind = models.CharField(max_length=16, choices=Kind.choices)
    name = models.CharField(max_length=255)
    address = models.TextField(blank=True)
    opened_on = models.DateField(null=True, blank=True)
    closed_on = models.DateField(null=True, blank=True)


class EntityRelationship(UUIDPrimaryKeyModel, TimeStampedModel):
    """§2.2, §3.4: how legal entities and businesses relate, each with dates."""

    class Kind(models.TextChoices):
        OPERATES = "operates", "Legal entity operates the business"
        PARTICIPATES = "participates", "Legal entity participates in the business"
        PARENT = "parent", "Parent of"
        SUBSIDIARY = "subsidiary", "Subsidiary of"
        CONTROLS = "controls", "Controls"
        MANAGES = "manages", "Manages"

    business = models.ForeignKey(Business, on_delete=models.CASCADE, related_name="relationships")
    legal_entity = models.ForeignKey(LegalEntity, on_delete=models.CASCADE, related_name="relationships")
    kind = models.CharField(max_length=16, choices=Kind.choices)
    related_entity = models.ForeignKey(LegalEntity, null=True, blank=True, on_delete=models.CASCADE, related_name="+")
    starts_on = models.DateField(null=True, blank=True)
    ends_on = models.DateField(null=True, blank=True)
    evidence_document_id = models.UUIDField(null=True, blank=True)
    note = models.TextField(blank=True)
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")


class OwnershipChange(UUIDPrimaryKeyModel, TimeStampedModel):
    """§4.4: a change takes effect only once approved by someone independent."""

    class Status(models.TextChoices):
        PROPOSED = "proposed", "Proposed"
        APPROVED = "approved", "Approved and applied"
        REJECTED = "rejected", "Rejected"

    business = models.ForeignKey(Business, on_delete=models.CASCADE, related_name="ownership_changes")
    from_interest = models.ForeignKey(BusinessOwnershipInterest, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    to_holder_person = models.ForeignKey("identity.Person", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    to_holder_name = models.CharField(max_length=255, blank=True)
    percentage = models.DecimalField(max_digits=6, decimal_places=3)
    voting_percentage = models.DecimalField(max_digits=6, decimal_places=3, null=True, blank=True)
    value = models.DecimalField(max_digits=18, decimal_places=2, null=True, blank=True)
    currency = models.CharField(max_length=3, blank=True)
    effective_on = models.DateField()
    evidence_document_id = models.UUIDField(null=True, blank=True)
    reason = models.TextField()
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.PROPOSED)
    proposed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    decided_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    decision_note = models.TextField(blank=True)
    resulting_interest = models.ForeignKey(BusinessOwnershipInterest, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")


class Appointment(UUIDPrimaryKeyModel, TimeStampedModel):
    """§5.1: legal roles. They give no app permissions (§5.3)."""

    class Role(models.TextChoices):
        DIRECTOR = "director", "Director"
        SECRETARY = "secretary", "Company secretary"
        OFFICER = "officer", "Officer"
        SIGNATORY = "signatory", "Authorised signatory"
        BOARD = "board_member", "Board member"
        COMMITTEE = "committee_member", "Committee member"
        SENIOR_MANAGER = "senior_manager", "Senior manager"
        PARTNER = "partner", "Partner"
        OTHER = "other", "Other appointment"

    business = models.ForeignKey(Business, on_delete=models.CASCADE, related_name="appointments")
    legal_entity = models.ForeignKey(LegalEntity, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    role = models.CharField(max_length=24, choices=Role.choices)
    person = models.ForeignKey("identity.Person", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    name = models.CharField(max_length=255, blank=True)
    starts_on = models.DateField()
    ends_on = models.DateField(null=True, blank=True)
    authority = models.TextField(blank=True, help_text="What the appointment legally empowers, e.g. 'signs up to GHS 50,000 with one other'.")
    evidence_document_id = models.UUIDField(null=True, blank=True)
    basis = models.CharField(max_length=255, help_text="Board resolution, filing, partnership deed…")
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    removal_reason = models.TextField(blank=True)


class Licence(UUIDPrimaryKeyModel, TimeStampedModel):
    """§5.4: licences, permits, tax registrations and filings, with expiry."""

    class Kind(models.TextChoices):
        LICENCE = "licence", "Licence"
        PERMIT = "permit", "Permit"
        TAX = "tax_registration", "Tax registration"
        FILING = "filing", "Statutory filing"
        REGISTRATION = "registration", "Registration"
        OTHER = "other", "Other"

    business = models.ForeignKey(Business, on_delete=models.CASCADE, related_name="licences")
    kind = models.CharField(max_length=24, choices=Kind.choices)
    name = models.CharField(max_length=255)
    authority = models.CharField(max_length=255, blank=True)
    reference = models.CharField(max_length=128, blank=True)
    issued_on = models.DateField(null=True, blank=True)
    expires_on = models.DateField(null=True, blank=True)
    document_id = models.UUIDField(null=True, blank=True)
    responsible = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    reminded_on = models.DateField(null=True, blank=True)
    renewed_by = models.ForeignKey("self", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")


class SharedService(UUIDPrimaryKeyModel, TimeStampedModel):
    """§6.3: a provider business serves a client business, within scope."""

    client = models.ForeignKey(Business, on_delete=models.CASCADE, related_name="services_received")
    provider = models.ForeignKey(Business, on_delete=models.CASCADE, related_name="services_provided")
    service = models.CharField(max_length=64)
    modules = models.JSONField(default=list)
    responsibilities = models.TextField(blank=True)
    review_on = models.DateField()
    ends_on = models.DateField(null=True, blank=True)
    authorised_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    terminated_at = models.DateTimeField(null=True, blank=True)
    termination_reason = models.TextField(blank=True)


class CommercialParty(UUIDPrimaryKeyModel, TimeStampedModel):
    """A customer or supplier of one business. The D04 contact id is a link,
    not a copy of their phone numbers or addresses."""

    class Kind(models.TextChoices):
        CUSTOMER = "customer", "Customer"
        SUPPLIER = "supplier", "Supplier"
        BOTH = "both", "Customer and supplier"

    class Status(models.TextChoices):
        ACTIVE = "active", "Active"
        INACTIVE = "inactive", "Inactive"

    business = models.ForeignKey(Business, on_delete=models.CASCADE, related_name="parties")
    name = models.CharField(max_length=255)
    kind = models.CharField(max_length=16, choices=Kind.choices)
    contact_id = models.CharField(max_length=64, blank=True, help_text="D04 contact id. Details stay in the directory.")
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.ACTIVE)
    private_notes = models.TextField(blank=True)
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        verbose_name_plural = "commercial parties"
        ordering = ["name"]


class CommercialContract(UUIDPrimaryKeyModel, TimeStampedModel):
    """A commercial record. It is not itself a signed legal instrument, and
    its value is never posted to the finance ledger."""

    class Kind(models.TextChoices):
        CUSTOMER = "customer", "Customer"
        SUPPLIER = "supplier", "Supplier"
        OTHER = "other", "Other"

    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        ACTIVE = "active", "Active"
        ENDED = "ended", "Ended"
        DISPUTED = "disputed", "Disputed"

    business = models.ForeignKey(Business, on_delete=models.CASCADE, related_name="contracts")
    title = models.CharField(max_length=255)
    party = models.ForeignKey(CommercialParty, null=True, blank=True, on_delete=models.PROTECT, related_name="contracts")
    kind = models.CharField(max_length=16, choices=Kind.choices)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.DRAFT)
    starts_on = models.DateField(null=True, blank=True)
    ends_on = models.DateField(null=True, blank=True, db_index=True)
    value_reference = models.CharField(
        max_length=128, blank=True, help_text="Text amount for reference. Not a journal entry."
    )
    document_id = models.CharField(max_length=64, blank=True, help_text="D11 document id.")
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    posted_to_finance = models.BooleanField(default=False, help_text="Always false. Money stays in D07.")
    reminded_on = models.DateField(null=True, blank=True)
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    history = models.JSONField(default=list, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def save(self, *args, **kwargs):
        self.posted_to_finance = False
        fields = kwargs.get("update_fields")
        if fields is not None:
            kwargs["update_fields"] = list(set(fields) | {"posted_to_finance"})
        super().save(*args, **kwargs)


class BusinessProject(UUIDPrimaryKeyModel, TimeStampedModel):
    """Work inside one business workspace. Not a finance budget."""

    class Status(models.TextChoices):
        PLANNED = "planned", "Planned"
        ACTIVE = "active", "Active"
        PAUSED = "paused", "Paused"
        COMPLETED = "completed", "Completed"
        CANCELLED = "cancelled", "Cancelled"

    business = models.ForeignKey(Business, on_delete=models.CASCADE, related_name="projects")
    name = models.CharField(max_length=255)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.PLANNED)
    lead = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    starts_on = models.DateField(null=True, blank=True)
    ends_on = models.DateField(null=True, blank=True)
    members = models.ManyToManyField(settings.AUTH_USER_MODEL, blank=True, related_name="+")
    task_id = models.CharField(max_length=64, blank=True, help_text="D09 task id the actor can already see. Tasks are not created here.")
    completion_note = models.TextField(blank=True)
    cancel_reason = models.TextField(blank=True)
    history = models.JSONField(default=list, blank=True)
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["name"]


class ProjectMilestone(UUIDPrimaryKeyModel, TimeStampedModel):
    class Status(models.TextChoices):
        OPEN = "open", "Open"
        DONE = "done", "Done"

    project = models.ForeignKey(BusinessProject, on_delete=models.CASCADE, related_name="milestones")
    name = models.CharField(max_length=255)
    due_on = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=8, choices=Status.choices, default=Status.OPEN)

    class Meta:
        ordering = ["due_on", "name"]
