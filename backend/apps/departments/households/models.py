"""D17 Household and Domestic Management, Stage 1 (spec §32): households,
household-property links, membership and occupancy, representatives and
roles, privacy, household rules.

A household is an operational arrangement, not property (rule 1): D05 owns
property and legal interests; a household only refers to them. Occupants
don't need accounts (§3.1). Membership grants access to shared household
information only, never to members' private records (rule 3, §24.1).

Representatives (§5): household roles carry explicit, named powers with
start and expiry dates and revocation, like the shared DelegatedAuthority.
That primitive models one person acting for another; a household role is
authority over the shared household, so it is recorded here. Acting for an
individual member (e.g. a child) still uses DelegatedAuthority.
"""

from __future__ import annotations

from django.conf import settings
from django.db import models

from apps.platform.common.home import home_currency
from apps.platform.common.models import TimeStampedModel, UUIDPrimaryKeyModel


class Household(UUIDPrimaryKeyModel, TimeStampedModel):
    class Category(models.TextChoices):  # §3
        FAMILY_RESIDENCE = "family_residence", "Family residence"
        BRANCH_RESIDENCE = "branch_residence", "Branch residence"
        INDIVIDUAL = "individual", "Individual household"
        SHARED = "shared", "Shared residence"
        MULTIGENERATIONAL = "multigenerational", "Multigenerational household"
        TEMPORARY = "temporary", "Temporary household"
        STAFF_MANAGED = "staff_managed", "Staff-managed residence"
        STUDENT = "student", "Student or accommodation household"
        CUSTOM = "custom", "Other arrangement"

    class Status(models.TextChoices):
        ACTIVE = "active", "Active"
        INACTIVE = "inactive", "Inactive"
        ARCHIVED = "archived", "Archived"

    family_group = models.ForeignKey("families.FamilyGroup", on_delete=models.CASCADE, related_name="households")
    name = models.CharField(max_length=255)
    category = models.CharField(max_length=24, choices=Category.choices)
    location = models.CharField(max_length=255, blank=True, help_text="Town or area; the address belongs to the D05 property.")
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.ACTIVE)
    description = models.TextField(blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")

    class Meta:
        ordering = ["name"]


class HouseholdProperty(UUIDPrimaryKeyModel, TimeStampedModel):
    """Which D05 property a household occupies, and on what basis (§3.2).
    Occupancy is not ownership."""

    class Basis(models.TextChoices):
        FAMILY_OWNED = "family_owned", "Family-owned"
        INDIVIDUALLY_OWNED = "individually_owned", "Owned by an individual"
        RENTED = "rented", "Rented"
        SHARED = "shared", "Shared"
        MANAGED = "managed_by_other", "Managed by another party"
        OTHER = "other", "Other"

    household = models.ForeignKey(Household, on_delete=models.CASCADE, related_name="properties")
    property = models.ForeignKey("properties.Property", on_delete=models.PROTECT, related_name="household_links")
    basis = models.CharField(max_length=24, choices=Basis.choices)
    is_primary = models.BooleanField(default=False)
    starts_on = models.DateField(null=True, blank=True)
    ended_on = models.DateField(null=True, blank=True)
    # A household living in someone's private home, or one part of it (home_asks.py). The people of the household never
    # learn more of that home than its owner lets them: its name, address, value and id stay with whoever may see it.
    component = models.ForeignKey("properties.PropertyComponent", null=True, blank=True, on_delete=models.PROTECT, related_name="household_links")
    private_home = models.BooleanField(default=False)


class HouseholdMember(UUIDPrimaryKeyModel, TimeStampedModel):
    class Occupancy(models.TextChoices):  # §4
        PERMANENT = "permanent_resident", "Permanent resident"
        TEMPORARY = "temporary_resident", "Temporary resident"
        CHILD = "child_dependant", "Child or dependant"
        RELATIVE = "relative", "Relative"
        PARTNER = "spouse_partner", "Spouse or partner"
        EMPLOYEE = "domestic_employee", "Domestic employee"
        CAREGIVER = "caregiver", "Caregiver"
        LIVE_IN_STAFF = "live_in_staff", "Live-in staff"
        GUEST = "guest", "Guest"
        OTHER = "other", "Other authorised occupant"

    STAFF = {Occupancy.EMPLOYEE, Occupancy.CAREGIVER, Occupancy.LIVE_IN_STAFF}
    LIMITED = STAFF | {Occupancy.GUEST}

    class Status(models.TextChoices):  # §4.2
        PROPOSED = "proposed", "Proposed"
        PENDING = "pending_approval", "Pending approval"
        ACTIVE = "active", "Active"
        ABSENT = "temporarily_absent", "Temporarily absent"
        SUSPENDED = "suspended", "Suspended"
        DEPARTING = "departing", "Departing"
        ENDED = "ended", "Ended"
        ARCHIVED = "archived", "Archived"

    CURRENT = {Status.ACTIVE, Status.ABSENT, Status.DEPARTING}

    household = models.ForeignKey(Household, on_delete=models.CASCADE, related_name="members")
    person = models.ForeignKey("identity.Person", on_delete=models.PROTECT, related_name="household_memberships")
    occupancy = models.CharField(max_length=24, choices=Occupancy.choices)
    status = models.CharField(max_length=24, choices=Status.choices, default=Status.PROPOSED, db_index=True)
    starts_on = models.DateField(null=True, blank=True)
    expected_end = models.DateField(null=True, blank=True)
    ended_on = models.DateField(null=True, blank=True)
    end_reason = models.TextField(blank=True)
    responsibilities = models.TextField(blank=True)
    added_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")

    class Meta:
        ordering = ["created_at"]


class HouseholdRole(UUIDPrimaryKeyModel, TimeStampedModel):
    """A representative's explicitly scoped authority (§5, rule 4)."""

    class Role(models.TextChoices):
        HEAD = "head", "Household head"
        ADMINISTRATOR = "administrator", "Household administrator"
        COORDINATOR = "coordinator", "Household coordinator"
        FINANCIAL = "financial_coordinator", "Financial coordinator"
        DOMESTIC = "domestic_supervisor", "Domestic supervisor"
        PROPERTY = "property_liaison", "Property liaison"
        CAREGIVING = "caregiving_coordinator", "Caregiving coordinator"
        CUSTOM = "custom", "Other"

    POWERS = (
        "manage_membership", "manage_rules", "manage_information", "coordinate_staff",
        "manage_supplies", "approve_requests", "report_maintenance", "organise_activities",
    )

    household = models.ForeignKey(Household, on_delete=models.CASCADE, related_name="roles")
    account = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="household_roles")
    role = models.CharField(max_length=24, choices=Role.choices)
    title = models.CharField(max_length=128, blank=True)
    powers = models.JSONField(default=list)
    purpose = models.TextField(blank=True)
    starts_at = models.DateTimeField(null=True, blank=True)
    expires_at = models.DateTimeField(null=True, blank=True)
    revoked_at = models.DateTimeField(null=True, blank=True)
    revoke_reason = models.TextField(blank=True)
    granted_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")


class HouseholdRule(UUIDPrimaryKeyModel, TimeStampedModel):
    """Household operating arrangements (§6). An amendment is a new rule that
    supersedes the old one, which stays on record."""

    class Category(models.TextChoices):
        EXPECTATIONS = "expectations", "General expectations"
        SHARED_SPACE = "shared_space", "Shared spaces"
        CLEANING = "cleaning", "Cleaning standards"
        VISITORS = "visitors", "Visitor procedures"
        QUIET_HOURS = "quiet_hours", "Quiet hours"
        RESOURCES = "shared_resources", "Shared resources"
        SECURITY = "security", "Security procedures"
        WASTE = "waste", "Waste disposal"
        KITCHEN = "kitchen", "Kitchen"
        STAFF = "staff", "Staff responsibilities"
        COMMUNICATION = "communication", "Household communication"
        OTHER = "other", "Other"

    STAFF_VISIBLE = {Category.CLEANING, Category.KITCHEN, Category.STAFF, Category.SECURITY, Category.WASTE, Category.VISITORS}

    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        IN_EFFECT = "in_effect", "In effect"
        SUPERSEDED = "superseded", "Superseded"
        EXPIRED = "expired", "Expired"
        ARCHIVED = "archived", "Archived"

    household = models.ForeignKey(Household, on_delete=models.CASCADE, related_name="rules")
    category = models.CharField(max_length=24, choices=Category.choices)
    title = models.CharField(max_length=255)
    text = models.TextField()
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.DRAFT)
    effective_from = models.DateField(null=True, blank=True)
    review_on = models.DateField(null=True, blank=True)
    expires_on = models.DateField(null=True, blank=True)
    supersedes = models.OneToOneField("self", null=True, blank=True, on_delete=models.PROTECT, related_name="superseded_by")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    approved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["category", "title"]


class HouseholdEvent(UUIDPrimaryKeyModel):
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    household = models.ForeignKey(Household, on_delete=models.CASCADE, related_name="events")
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    action = models.CharField(max_length=40)
    detail = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["created_at"]


# --- Stage 2: domestic operations -----------------------------------------------------------


class Responsibility(UUIDPrimaryKeyModel, TimeStampedModel):
    """§7: a domestic responsibility. D09 holds each occurrence's task."""

    class Area(models.TextChoices):
        CLEANING = "cleaning", "Cleaning"
        LAUNDRY = "laundry", "Laundry"
        DISHES = "dishes", "Dishwashing"
        WASTE = "waste", "Waste disposal"
        GARDEN = "garden", "Garden care"
        GROCERIES = "groceries", "Grocery replenishment"
        MEALS = "meals", "Meal preparation"
        INSPECTION = "inspection", "Household inspection"
        EQUIPMENT = "equipment", "Equipment checks"
        WATER = "water", "Water storage checks"
        CHILDCARE = "childcare", "Childcare"
        OTHER = "other", "Other"

    class Frequency(models.TextChoices):
        DAILY = "daily", "Daily"
        WEEKLY = "weekly", "Weekly"
        MONTHLY = "monthly", "Monthly"
        SEASONAL = "seasonal", "Every three months"
        ONCE = "once", "Once"

    household = models.ForeignKey(Household, on_delete=models.CASCADE, related_name="responsibilities")
    name = models.CharField(max_length=255)
    area = models.CharField(max_length=16, choices=Area.choices, default=Area.OTHER)
    description = models.TextField(blank=True)
    standard = models.TextField(blank=True, help_text="What 'done' looks like.")
    assignee = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    for_member = models.ForeignKey(HouseholdMember, null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
                                   help_text="Someone who can't open the app; the assignee passes it on.")
    frequency = models.CharField(max_length=16, choices=Frequency.choices, default=Frequency.WEEKLY)
    next_due = models.DateField()
    needs_review = models.BooleanField(default=False, help_text="Someone else verifies it in D09.")
    active = models.BooleanField(default=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["next_due", "name"]


class RoutineOccurrence(UUIDPrimaryKeyModel, TimeStampedModel):
    class Status(models.TextChoices):
        OPEN = "open", "Open"
        DONE = "done", "Done"
        MISSED = "missed", "Missed"

    responsibility = models.ForeignKey(Responsibility, on_delete=models.CASCADE, related_name="occurrences")
    due_on = models.DateField()
    task_id = models.UUIDField(null=True, blank=True)
    status = models.CharField(max_length=8, choices=Status.choices, default=Status.OPEN)
    reviewed_note = models.TextField(blank=True)

    class Meta:
        ordering = ["-due_on"]
        constraints = [models.UniqueConstraint(fields=["responsibility", "due_on"], name="uniq_routine_occurrence")]


class StaffArrangement(UUIDPrimaryKeyModel, TimeStampedModel):
    """§8: operational coordination only. Employment, pay and contracts live in
    D06, D07 and D11."""

    class Role(models.TextChoices):
        HOUSEKEEPER = "housekeeper", "Housekeeper"
        CLEANER = "cleaner", "Cleaner"
        COOK = "cook", "Cook"
        GARDENER = "gardener", "Gardener"
        DRIVER = "driver", "Driver"
        SECURITY = "security", "Security"
        CAREGIVER = "caregiver", "Caregiver"
        NANNY = "nanny", "Nanny"
        MANAGER = "house_manager", "House manager"
        MAINTENANCE = "maintenance", "Maintenance assistant"
        OTHER = "other", "Other"

    member = models.OneToOneField(HouseholdMember, on_delete=models.CASCADE, related_name="staff")
    role = models.CharField(max_length=16, choices=Role.choices)
    schedule = models.TextField(blank=True)
    duties = models.TextField(blank=True)
    qualifications = models.TextField(blank=True)
    emergency_contact = models.CharField(max_length=255, blank=True)
    arrangement_reference = models.CharField(max_length=255, blank=True, help_text="D06 employment or provider reference.")
    contract_document_id = models.UUIDField(null=True, blank=True)
    review_notes = models.JSONField(default=list, blank=True)


class InventoryItem(UUIDPrimaryKeyModel, TimeStampedModel):
    """§9. Estimated stock and physically counted stock are kept apart (rule 12)."""

    class Category(models.TextChoices):
        FOOD = "food", "Food"
        CLEANING = "cleaning", "Cleaning materials"
        TOILETRIES = "toiletries", "Toiletries"
        KITCHEN = "kitchen", "Kitchen supplies"
        BEDDING = "bedding", "Bedding and textiles"
        MAINTENANCE = "maintenance", "Maintenance supplies"
        STATIONERY = "stationery", "Stationery"
        MEDICAL = "medical", "Medical and first aid"
        GARDEN = "garden", "Garden supplies"
        GENERAL = "general", "General consumables"

    class Holding(models.TextChoices):  # §9.3
        SHARED = "shared", "Shared household"
        PERSONAL = "personal", "Someone's own"
        STAFF = "staff", "Staff-controlled"
        RESTRICTED = "restricted", "Restricted"

    household = models.ForeignKey(Household, on_delete=models.CASCADE, related_name="inventory")
    name = models.CharField(max_length=255)
    category = models.CharField(max_length=16, choices=Category.choices, default=Category.GENERAL)
    unit = models.CharField(max_length=32, default="each")
    quantity = models.DecimalField(max_digits=12, decimal_places=2, default=0, help_text="Estimated, from additions and use.")
    counted_quantity = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    counted_at = models.DateTimeField(null=True, blank=True)
    counted_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    location = models.CharField(max_length=128, blank=True)
    reorder_level = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    expires_on = models.DateField(null=True, blank=True)
    holding = models.CharField(max_length=16, choices=Holding.choices, default=Holding.SHARED)
    owner_person = models.ForeignKey("identity.Person", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    responsible = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    notes = models.TextField(blank=True)
    low_notified = models.BooleanField(default=False)
    archived = models.BooleanField(default=False)

    class Meta:
        ordering = ["category", "name"]


class StockMovement(UUIDPrimaryKeyModel):
    class Kind(models.TextChoices):
        ADD = "add", "Added"
        USE = "use", "Used"
        WASTE = "waste", "Wasted or damaged"
        ADJUST = "adjust", "Adjusted"
        COUNT = "count", "Physical count"
        TRANSFER_OUT = "transfer_out", "Transferred out"
        TRANSFER_IN = "transfer_in", "Transferred in"

    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    item = models.ForeignKey(InventoryItem, on_delete=models.CASCADE, related_name="movements")
    kind = models.CharField(max_length=16, choices=Kind.choices)
    quantity = models.DecimalField(max_digits=12, decimal_places=2)
    note = models.CharField(max_length=500, blank=True)
    by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["-created_at"]


class ShoppingItem(UUIDPrimaryKeyModel, TimeStampedModel):
    """§10. A request is not approved spending (rule 13)."""

    class Status(models.TextChoices):
        REQUESTED = "requested", "Requested"
        APPROVED = "approved", "Approved"
        DECLINED = "declined", "Declined"
        PURCHASED = "purchased", "Bought"
        CANCELLED = "cancelled", "Cancelled"

    household = models.ForeignKey(Household, on_delete=models.CASCADE, related_name="shopping")
    name = models.CharField(max_length=255)
    quantity = models.DecimalField(max_digits=12, decimal_places=2, default=1)
    unit = models.CharField(max_length=32, default="each")
    item = models.ForeignKey(InventoryItem, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    preferred_brand = models.CharField(max_length=128, blank=True)
    priority = models.CharField(max_length=8, default="normal")  # urgent | normal | low
    estimated_cost = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    actual_cost = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    currency = models.CharField(max_length=3, default=home_currency)
    receipt_reference = models.CharField(max_length=128, blank=True)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.REQUESTED)
    requested_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    automatic = models.BooleanField(default=False, help_text="Raised by a low-stock alert; still needs approval.")
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    shopper = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    task_id = models.UUIDField(null=True, blank=True)
    note = models.TextField(blank=True)

    class Meta:
        ordering = ["status", "-created_at"]


class MealPlan(UUIDPrimaryKeyModel, TimeStampedModel):
    class Slot(models.TextChoices):
        BREAKFAST = "breakfast", "Breakfast"
        LUNCH = "lunch", "Lunch"
        DINNER = "dinner", "Dinner"
        SNACK = "snack", "Snack"

    household = models.ForeignKey(Household, on_delete=models.CASCADE, related_name="meals")
    date = models.DateField()
    slot = models.CharField(max_length=12, choices=Slot.choices)
    dish = models.CharField(max_length=255)
    alternatives = models.CharField(max_length=500, blank=True, help_text="Not everyone eats the same food (§11.2).")
    ingredients = models.TextField(blank=True)
    cook = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["date", "slot"]


class DietaryNote(UUIDPrimaryKeyModel, TimeStampedModel):
    """§11.1. Recorded by the person (or their household coordinator); never a
    diagnosis. Allergies and medical needs are shared only where needed."""

    class Kind(models.TextChoices):
        PREFERENCE = "preference", "Personal preference"
        RELIGIOUS = "religious", "Religious or cultural practice"
        ALLERGY = "allergy", "Allergy"
        MEDICAL = "medical", "Medical dietary requirement"
        TEMPORARY = "temporary", "Temporary restriction"

    household = models.ForeignKey(Household, on_delete=models.CASCADE, related_name="dietary_notes")
    person = models.ForeignKey("identity.Person", on_delete=models.CASCADE, related_name="+")
    kind = models.CharField(max_length=16, choices=Kind.choices)
    text = models.CharField(max_length=500)
    share_with_cooks = models.BooleanField(default=False)
    until = models.DateField(null=True, blank=True)
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")


class HouseholdRequest(UUIDPrimaryKeyModel, TimeStampedModel):
    """§15: a household repair request. Building and structural work is
    escalated to D05, which then holds the record (no second source of truth)."""

    class Status(models.TextChoices):
        REPORTED = "reported", "Reported"
        ACKNOWLEDGED = "acknowledged", "Acknowledged"
        IN_PROGRESS = "in_progress", "In progress"
        RESOLVED = "resolved", "Resolved"
        ESCALATED = "escalated", "Passed to property management"
        CANCELLED = "cancelled", "Cancelled"

    household = models.ForeignKey(Household, on_delete=models.CASCADE, related_name="requests")
    location = models.CharField(max_length=255, blank=True)
    description = models.TextField()
    urgency = models.CharField(max_length=12, default="normal")  # emergency | urgent | normal | low
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.REPORTED)
    reported_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    coordinator = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    contractor = models.CharField(max_length=255, blank=True)
    estimated_cost = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    resolution = models.TextField(blank=True)
    property_request_id = models.UUIDField(null=True, blank=True, help_text="D05 MaintenanceRequest once escalated.")
    task_id = models.UUIDField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]


class Visit(UUIDPrimaryKeyModel, TimeStampedModel):
    """§21: guest coordination, limited to what the household needs (rule 16)."""

    class Status(models.TextChoices):
        EXPECTED = "expected", "Expected"
        ARRIVED = "arrived", "Arrived"
        DEPARTED = "departed", "Departed"
        CANCELLED = "cancelled", "Cancelled"

    household = models.ForeignKey(Household, on_delete=models.CASCADE, related_name="visits")
    guest_name = models.CharField(max_length=255)
    arrives_on = models.DateField()
    leaves_on = models.DateField(null=True, blank=True)
    host = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    accommodation = models.CharField(max_length=255, blank=True)
    requirements = models.TextField(blank=True)
    staff_preparation = models.TextField(blank=True, help_text="What staff need to know to prepare; they see only this.")
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.EXPECTED)

    class Meta:
        ordering = ["arrives_on"]


# --- Stage 3: cleaning, equipment, utilities, transport, budgets ---------------------------


class CleaningChecklist(UUIDPrimaryKeyModel, TimeStampedModel):
    """§12: a reusable list of labels. Each dated occurrence is the work;
    D09 owns the task. A missed occurrence stays on record."""

    household = models.ForeignKey(Household, on_delete=models.CASCADE, related_name="cleaning_checklists")
    name = models.CharField(max_length=255)
    tasks = models.JSONField(default=list, help_text="Labels, such as 'Mop the hall'.")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["name"]


class CleaningOccurrence(UUIDPrimaryKeyModel, TimeStampedModel):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        DONE = "done", "Done"
        MISSED = "missed", "Missed"

    checklist = models.ForeignKey(CleaningChecklist, on_delete=models.CASCADE, related_name="occurrences")
    due_on = models.DateField()
    assignee = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    for_member = models.ForeignKey(HouseholdMember, null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
                                   help_text="Someone who can't open the app; the assignee passes it on.")
    status = models.CharField(max_length=8, choices=Status.choices, default=Status.PENDING)
    task_id = models.UUIDField(null=True, blank=True)

    class Meta:
        ordering = ["-due_on"]
        constraints = [models.UniqueConstraint(fields=["checklist", "due_on"], name="uniq_cleaning_occurrence")]


class Appliance(UUIDPrimaryKeyModel, TimeStampedModel):
    """§14: household equipment. A warranty date is a reminder only, not a claim."""

    household = models.ForeignKey(Household, on_delete=models.CASCADE, related_name="appliances")
    name = models.CharField(max_length=255)
    location = models.CharField(max_length=255, blank=True)
    purchased_on = models.DateField(null=True, blank=True)
    warranty_until = models.DateField(null=True, blank=True)
    notes = models.TextField(blank=True)
    warranty_reminded = models.BooleanField(default=False)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["name"]


class UtilityAccount(UUIDPrimaryKeyModel, TimeStampedModel):
    """§13: operational account. The reference is never a credential, and
    staff and guests are not shown it."""

    class Kind(models.TextChoices):
        ELECTRICITY = "electricity", "Electricity"
        WATER = "water", "Water"
        GAS = "gas", "Gas"
        INTERNET = "internet", "Internet"
        TELEPHONE = "telephone", "Telephone"
        WASTE = "waste", "Waste collection"
        OTHER = "other", "Other"

    household = models.ForeignKey(Household, on_delete=models.CASCADE, related_name="utilities")
    kind = models.CharField(max_length=16, choices=Kind.choices)
    provider = models.CharField(max_length=255)
    reference = models.CharField(max_length=128)
    next_reading_on = models.DateField(null=True, blank=True)
    assignee = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    task_id = models.UUIDField(null=True, blank=True, help_text="D09 task once a reading is due for the assignee.")

    class Meta:
        ordering = ["kind", "provider"]


class UtilityReading(UUIDPrimaryKeyModel):
    """Append-only meter or usage reading. Rows are not edited or replaced."""

    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    account = models.ForeignKey(UtilityAccount, on_delete=models.CASCADE, related_name="readings")
    read_on = models.DateField()
    value = models.DecimalField(max_digits=14, decimal_places=2)
    unit = models.CharField(max_length=32)
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["read_on", "created_at"]


class HouseholdVehicle(UUIDPrimaryKeyModel, TimeStampedModel):
    """§17: a vehicle or arrangement the household uses. Not a tracker."""

    class Kind(models.TextChoices):
        CAR = "car", "Car"
        DRIVER = "driver", "Driver"
        OTHER = "other", "Other"

    household = models.ForeignKey(Household, on_delete=models.CASCADE, related_name="vehicles")
    name = models.CharField(max_length=255)
    kind = models.CharField(max_length=8, choices=Kind.choices, default=Kind.CAR)
    keeper = models.ForeignKey(HouseholdMember, on_delete=models.PROTECT, related_name="kept_vehicles")

    class Meta:
        ordering = ["name"]


class HouseholdTrip(UUIDPrimaryKeyModel, TimeStampedModel):
    """A log entry. Purpose is text the household typed. There is no GPS
    trace and no location history beyond that purpose."""

    vehicle = models.ForeignKey(HouseholdVehicle, on_delete=models.CASCADE, related_name="trips")
    when = models.DateTimeField()
    purpose = models.CharField(max_length=500)
    driver = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    private_note = models.TextField(blank=True, help_text="Keeper and household administrators only.")
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["-when"]


class HouseholdBudget(UUIDPrimaryKeyModel, TimeStampedModel):
    """§18: a household plan that may point at a D07 entity. It does not post
    journals and it is not a second ledger."""

    household = models.ForeignKey(Household, on_delete=models.CASCADE, related_name="budgets")
    name = models.CharField(max_length=255)
    finance_entity_id = models.CharField(max_length=64, blank=True)
    period_start = models.DateField()
    period_end = models.DateField()
    planned_amount = models.DecimalField(max_digits=14, decimal_places=2)
    currency = models.CharField(max_length=3, default=home_currency)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["-period_start", "name"]


from .models_home import HomeAsk  # noqa: E402,F401
