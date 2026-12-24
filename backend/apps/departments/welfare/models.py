"""D15 Family Welfare and Emergency, Stage 1 (spec §30): categories,
beneficiary references, case records, lifecycle, assignment, privacy and
permissions, audit history.

Welfare records are private by default (rule 1). Family membership, family
administration and governance leadership give no access to anyone's case
(rule 2, §22.3). General case information (a short summary) is kept apart
from the situation details and case notes, which only the case team sees
(§5.2). Categories describe a need; they are not judgments about a person (§3).
"""

from __future__ import annotations

from django.conf import settings
from django.db import models

from apps.platform.common.models import SoftArchiveModel, TimeStampedModel, UUIDPrimaryKeyModel


class WelfareCategory(UUIDPrimaryKeyModel, TimeStampedModel, SoftArchiveModel):
    family_group = models.ForeignKey(
        "families.FamilyGroup", null=True, blank=True, on_delete=models.CASCADE, related_name="welfare_categories"
    )
    code = models.SlugField(max_length=64)
    name = models.CharField(max_length=255)
    is_system = models.BooleanField(default=False)

    class Meta:
        ordering = ["name"]
        constraints = [models.UniqueConstraint(fields=["family_group", "code"], name="uniq_welfare_category")]


class WelfareCase(UUIDPrimaryKeyModel, TimeStampedModel):
    class BeneficiaryType(models.TextChoices):  # §4
        PERSON = "person", "An individual"
        HOUSEHOLD = "household", "A household"
        BRANCH = "branch", "A family branch"
        OTHER = "other", "Another person covered by a family programme"

    class Urgency(models.TextChoices):
        ROUTINE = "routine", "Routine"
        SOON = "soon", "Needs attention soon"
        URGENT = "urgent", "Urgent"
        EMERGENCY = "emergency", "Emergency"

    class Status(models.TextChoices):  # §5.3
        DRAFT = "draft", "Draft"
        SUBMITTED = "submitted", "Submitted"
        AWAITING_REVIEW = "awaiting_review", "Awaiting initial review"
        UNDER_ASSESSMENT = "under_assessment", "Under assessment"
        AWAITING_INFORMATION = "awaiting_information", "Awaiting additional information"
        ELIGIBLE = "eligible", "Eligible"
        INELIGIBLE = "ineligible", "Ineligible"
        AWAITING_APPROVAL = "awaiting_approval", "Awaiting approval"
        APPROVED = "approved", "Approved"
        ASSISTANCE_IN_PROGRESS = "assistance_in_progress", "Assistance in progress"
        AWAITING_FOLLOW_UP = "awaiting_follow_up", "Awaiting follow-up"
        UNDER_REVIEW = "under_review", "Under review"
        RESOLVED = "resolved", "Resolved"
        DECLINED = "declined", "Declined"
        WITHDRAWN = "withdrawn", "Withdrawn"
        REOPENED = "reopened", "Reopened"
        ARCHIVED = "archived", "Archived"

    class Consent(models.TextChoices):  # §22.1 (Stage 1: recorded on the case)
        GIVEN = "given", "Beneficiary consented"
        REPRESENTATIVE = "representative", "Consented through an authorised representative"
        NOT_YET_SOUGHT = "not_yet_sought", "Not yet sought"
        NOT_SAFE = "not_safe", "Not sought: not safe or appropriate yet"
        DECLINED = "declined", "Beneficiary declined"
        WITHDRAWN = "withdrawn", "Consent withdrawn"

    family_group = models.ForeignKey("families.FamilyGroup", on_delete=models.CASCADE, related_name="welfare_cases")
    reference = models.CharField(max_length=24, db_index=True)
    category = models.ForeignKey(WelfareCategory, on_delete=models.PROTECT, related_name="cases")

    beneficiary_type = models.CharField(max_length=16, choices=BeneficiaryType.choices)
    beneficiary_person = models.ForeignKey(
        "identity.Person", null=True, blank=True, on_delete=models.PROTECT, related_name="welfare_cases"
    )
    beneficiary_branch = models.ForeignKey(
        "families.FamilyBranch", null=True, blank=True, on_delete=models.PROTECT, related_name="welfare_cases"
    )
    beneficiary_description = models.CharField(
        max_length=255, blank=True, help_text="For a household or other beneficiary: who, in a few words."
    )

    # General information: seen by everyone with any access to the case.
    summary = models.CharField(max_length=255)
    # Restricted information: the case team, the beneficiary, emergency access.
    details = models.TextField(blank=True)
    immediate_needs = models.TextField(blank=True)
    requested_assistance = models.TextField(blank=True)

    urgency = models.CharField(max_length=16, choices=Urgency.choices, default=Urgency.ROUTINE)
    confidential = models.BooleanField(
        default=False,
        help_text="Even welfare officers see it only if they own it or are added to it.",
    )
    status = models.CharField(max_length=24, choices=Status.choices, default=Status.DRAFT, db_index=True)
    status_before_archive = models.CharField(max_length=24, blank=True)

    reported_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="welfare_cases_reported")
    reporting_basis = models.TextField(
        blank=True, help_text="Why someone other than the beneficiary raised it (§5.1)."
    )
    consent = models.CharField(max_length=16, choices=Consent.choices, default=Consent.NOT_YET_SOUGHT)
    consent_note = models.TextField(blank=True)

    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="welfare_cases_owned",
        help_text="The accountable case officer (§5.4).",
    )
    follow_up_on = models.DateField(null=True, blank=True)
    outcome = models.TextField(blank=True)
    closure_reason = models.TextField(blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [models.UniqueConstraint(fields=["family_group", "reference"], name="uniq_welfare_reference")]
        indexes = [models.Index(fields=["family_group", "status"])]


class CaseParticipant(UUIDPrimaryKeyModel, TimeStampedModel):
    """Someone explicitly added to a case, with scoped access (§5.4)."""

    class Access(models.TextChoices):
        GENERAL = "general", "Summary and status only"
        FULL = "full", "Full case, including details and notes"

    class Role(models.TextChoices):
        CONTRIBUTOR = "contributor", "Contributor"
        REVIEWER = "reviewer", "Reviewer"
        REPRESENTATIVE = "representative", "Beneficiary's representative"
        SUPPORTER = "supporter", "Supporter"

    case = models.ForeignKey(WelfareCase, on_delete=models.CASCADE, related_name="participants")
    account = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="welfare_participations")
    role = models.CharField(max_length=16, choices=Role.choices, default=Role.CONTRIBUTOR)
    access = models.CharField(max_length=8, choices=Access.choices, default=Access.GENERAL)
    added_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    removed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["case", "account"], name="uniq_case_participant")]


class CaseNote(UUIDPrimaryKeyModel):
    """Append-only case notes. A correction is a new note pointing at the one
    it corrects; the original stays (§23). Reported and verified information
    are kept distinct (§6.1, rule 10)."""

    class Source(models.TextChoices):
        REPORTED = "reported", "Reported (not verified)"
        VERIFIED = "verified", "Verified"
        OBSERVATION = "observation", "Case officer's observation"
        BENEFICIARY = "beneficiary", "The beneficiary's own account"

    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    case = models.ForeignKey(WelfareCase, on_delete=models.CASCADE, related_name="notes")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    text = models.TextField()
    source = models.CharField(max_length=16, choices=Source.choices, default=Source.OBSERVATION)
    source_detail = models.CharField(max_length=255, blank=True, help_text="Who said it, or what verified it.")
    internal = models.BooleanField(default=False, help_text="Hidden from the beneficiary (e.g. safeguarding).")
    corrects = models.ForeignKey("self", null=True, blank=True, on_delete=models.PROTECT, related_name="corrections")

    class Meta:
        ordering = ["created_at"]


class CaseEvent(UUIDPrimaryKeyModel):
    """Case history: who did what, when, and why. Holds no welfare content."""

    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    case = models.ForeignKey(WelfareCase, on_delete=models.CASCADE, related_name="events")
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    action = models.CharField(max_length=40)
    from_status = models.CharField(max_length=24, blank=True)
    to_status = models.CharField(max_length=24, blank=True)
    reason = models.TextField(blank=True)
    via_emergency_access = models.BooleanField(default=False)

    class Meta:
        ordering = ["created_at"]


# ---- Stage 2 ---------------------------------------------------------------------


class Assistance(UUIDPrimaryKeyModel, TimeStampedModel):
    """Help given on a case (§8). A request isn't an approval, an approval
    isn't payment, and payment isn't delivery (rules 3-4). Money moves only
    through D07's payment controls (rule 15)."""

    class Kind(models.TextChoices):
        FINANCIAL = "financial", "Financial"
        MATERIAL = "material", "Goods or supplies"
        SERVICE = "service", "Service or practical help"

    class Status(models.TextChoices):
        REQUESTED = "requested", "Requested"
        APPROVED = "approved", "Approved"
        DECLINED = "declined", "Declined"
        PAYMENT_REQUESTED = "payment_requested", "Payment requested in Finance"
        PAID = "paid", "Paid (confirmed in Finance)"
        PREPARED = "prepared", "Prepared"
        DISPATCHED = "dispatched", "Dispatched"
        DELIVERED = "delivered", "Delivered"
        CONFIRMED = "confirmed", "Receipt confirmed"
        CANCELLED = "cancelled", "Cancelled"

    case = models.ForeignKey(WelfareCase, on_delete=models.CASCADE, related_name="assistance")
    kind = models.CharField(max_length=16, choices=Kind.choices)
    description = models.CharField(max_length=500)
    amount = models.DecimalField(max_digits=18, decimal_places=2, null=True, blank=True)
    currency = models.CharField(max_length=3, blank=True)
    status = models.CharField(max_length=24, choices=Status.choices, default=Status.REQUESTED)
    requested_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    decision_reason = models.TextField(blank=True)
    emergency_route = models.BooleanField(default=False)
    emergency_reason = models.TextField(blank=True)
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    review_note = models.TextField(blank=True)
    payment_id = models.UUIDField(null=True, blank=True, help_text="The D07 payment request.")
    delivered_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    confirmed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    history = models.JSONField(default=list, blank=True)

    class Meta:
        ordering = ["-created_at"]


class Incident(UUIDPrimaryKeyModel, TimeStampedModel):
    """An emergency (§10-11). Reporting it isn't proof anyone was contacted;
    an alert being delivered isn't acknowledgement; resolving needs a written
    confirmation (rules 6, 7, 18)."""

    class Kind(models.TextChoices):
        MEDICAL = "medical", "Medical emergency"
        ACCIDENT = "accident", "Accident or injury"
        FIRE = "fire", "Fire"
        FLOOD = "flood", "Flooding or severe weather"
        MISSING = "missing_person", "Missing person"
        SAFETY = "safety", "Personal safety threat"
        HOUSING = "housing", "Loss of accommodation"
        DEATH = "death", "Death or bereavement"
        OTHER = "other", "Other serious emergency"

    class Priority(models.TextChoices):
        CRITICAL = "critical", "Critical - threat to life"
        HIGH = "high", "High"
        ELEVATED = "elevated", "Elevated"
        NORMAL = "normal", "Normal"
        LOW = "low", "Low"  
        INFO = "info", "For information"

    class Status(models.TextChoices):
        REPORTED = "reported", "Reported"
        ACKNOWLEDGED = "acknowledged", "Acknowledged by a responder"
        RESPONDING = "responding", "Response under way"
        STABILISED = "stabilised", "Stabilised"
        RECOVERY = "recovery", "Recovery in progress"
        RESOLVED = "resolved", "Resolved"
        CLOSED = "closed", "Closed"

    family_group = models.ForeignKey("families.FamilyGroup", on_delete=models.CASCADE, related_name="incidents")
    reference = models.CharField(max_length=24)
    kind = models.CharField(max_length=24, choices=Kind.choices)
    priority = models.CharField(max_length=12, choices=Priority.choices, default=Priority.HIGH)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.REPORTED, db_index=True)
    description = models.TextField(blank=True)
    location = models.CharField(max_length=500, blank=True)
    immediate_danger = models.BooleanField(default=False)
    action_taken = models.TextField(blank=True, help_text="E.g. 'Called 112 at 14:05'.")
    help_needed = models.TextField(blank=True)
    affected = models.ManyToManyField("identity.Person", blank=True, related_name="incidents")
    reporter = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    coordinator = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    acknowledged_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    acknowledged_at = models.DateTimeField(null=True, blank=True)
    escalated_at = models.DateTimeField(null=True, blank=True)
    resolution = models.TextField(blank=True)
    resolved_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    case = models.ForeignKey(WelfareCase, null=True, blank=True, on_delete=models.SET_NULL, related_name="incidents")

    class Meta:
        ordering = ["-created_at"]
        constraints = [models.UniqueConstraint(fields=["family_group", "reference"], name="uniq_incident_reference_per_family")]


class IncidentResponder(UUIDPrimaryKeyModel, TimeStampedModel):
    incident = models.ForeignKey(Incident, on_delete=models.CASCADE, related_name="responders")
    account = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    role = models.CharField(max_length=255, help_text="What they're doing, e.g. 'Drive to the hospital'.")
    task_id = models.UUIDField(null=True, blank=True)
    added_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["incident", "account"], name="uniq_incident_responder")]


class IncidentUpdate(UUIDPrimaryKeyModel):
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    incident = models.ForeignKey(Incident, on_delete=models.CASCADE, related_name="updates")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    kind = models.CharField(max_length=16, default="update")  # update | status | assignment | escalation
    text = models.TextField()

    class Meta:
        ordering = ["created_at"]


class EmergencyContact(UUIDPrimaryKeyModel, TimeStampedModel):
    """Who to reach for a person in an emergency (§12). Being listed, being
    allowed to receive information, being allowed to decide, and being a
    legal representative are recorded separately and never implied."""

    class Purpose(models.TextChoices):
        PRIMARY = "primary", "Primary emergency contact"
        SECONDARY = "secondary", "Secondary emergency contact"
        MEDICAL = "medical", "Medical emergency contact"
        CAREGIVER = "caregiver", "Caregiver"
        TRUSTED = "trusted", "Trusted representative"
        LOCAL = "local", "Local support person"

    person = models.ForeignKey("identity.Person", on_delete=models.CASCADE, related_name="emergency_contacts")
    name = models.CharField(max_length=255)
    account = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
                                help_text="If they're a family member with an account.")
    relationship = models.CharField(max_length=120, blank=True)
    phone = models.CharField(max_length=40, blank=True)
    email = models.EmailField(blank=True)
    purpose = models.CharField(max_length=16, choices=Purpose.choices, default=Purpose.PRIMARY)
    may_receive_information = models.BooleanField(default=False)
    may_make_decisions = models.BooleanField(default=False)
    legal_representative_reference = models.CharField(max_length=255, blank=True,
                                                       help_text="Only if legally recognised: the document or order.")
    consent_given = models.BooleanField(default=False, help_text="They agreed to be listed.")
    last_checked = models.DateField(null=True, blank=True)
    notes = models.CharField(max_length=500, blank=True)

    class Meta:
        ordering = ["purpose", "name"]


# ---- Stage 3 ---------------------------------------------------------------------
# Assessments, eligibility, caregiving, safeguarding, bereavement, volunteers.
# These hang off a case the actor can already see, or they are family
# configuration for welfare officers. Nothing here grants a login, a
# delegation, or an assistance payment. Safeguarding stays restricted.


class AssessmentTemplate(UUIDPrimaryKeyModel, TimeStampedModel):
    """Questions a family uses for a welfare assessment (§6). Officers write
    them. A template is not a score and not a judgment about a person."""

    family_group = models.ForeignKey(
        "families.FamilyGroup", on_delete=models.CASCADE, related_name="assessment_templates"
    )
    name = models.CharField(max_length=255)
    questions = models.JSONField(default=list, help_text="List of {key, prompt}.")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")

    class Meta:
        ordering = ["name"]
        constraints = [models.UniqueConstraint(fields=["family_group", "name"], name="uniq_assessment_template_name")]


class Assessment(UUIDPrimaryKeyModel, TimeStampedModel):
    """One filled template on a case. Submitted answers stay; a correction is
    a new row (§6.1)."""

    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        SUBMITTED = "submitted", "Submitted"

    case = models.ForeignKey(WelfareCase, on_delete=models.CASCADE, related_name="assessments")
    template = models.ForeignKey(AssessmentTemplate, on_delete=models.PROTECT, related_name="assessments")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    answers = models.JSONField(default=dict)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.DRAFT)

    class Meta:
        ordering = ["-created_at"]


class AssessmentCorrection(UUIDPrimaryKeyModel):
    """Appended when a submitted assessment changes. Does not replace answers."""

    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    assessment = models.ForeignKey(Assessment, on_delete=models.CASCADE, related_name="corrections")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    answers = models.JSONField(default=dict)
    note = models.TextField(blank=True)

    class Meta:
        ordering = ["created_at"]


class EligibilityRule(UUIDPrimaryKeyModel, TimeStampedModel):
    """A named rule in the officer's own words (§4). Not an engine: nothing
    here matches a person against the text or declines them."""

    family_group = models.ForeignKey(
        "families.FamilyGroup", on_delete=models.CASCADE, related_name="eligibility_rules"
    )
    name = models.CharField(max_length=255)
    description = models.TextField(blank=True)
    conditions = models.TextField(help_text="The conditions the officer wrote, as text.")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")

    class Meta:
        ordering = ["name"]
        constraints = [models.UniqueConstraint(fields=["family_group", "name"], name="uniq_eligibility_rule_name")]


class EligibilityDecision(UUIDPrimaryKeyModel, TimeStampedModel):
    """A human decision on one case. Eligible is not approved, and
    insufficient information is not a rejection (§4)."""

    class Outcome(models.TextChoices):
        ELIGIBLE = "eligible", "Eligible for consideration"
        INELIGIBLE = "ineligible", "Not eligible"
        INSUFFICIENT = "insufficient_information", "Not enough information yet (not a rejection)"

    case = models.ForeignKey(WelfareCase, on_delete=models.CASCADE, related_name="eligibility_decisions")
    rule = models.ForeignKey(EligibilityRule, on_delete=models.PROTECT, related_name="decisions")
    outcome = models.CharField(max_length=32, choices=Outcome.choices)
    reason = models.TextField()
    decided_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")

    class Meta:
        ordering = ["-created_at"]


class CareArrangement(UUIDPrimaryKeyModel, TimeStampedModel):
    """Ongoing care for the beneficiary (§17). Consent is recorded before it
    starts. Ending keeps the row. This is not a login and not a delegation."""

    class Status(models.TextChoices):
        PROPOSED = "proposed", "Proposed"
        ACTIVE = "active", "Active"
        ENDED = "ended", "Ended"

    case = models.ForeignKey(WelfareCase, on_delete=models.CASCADE, related_name="care_arrangements")
    caregiver = models.ForeignKey("identity.Person", on_delete=models.PROTECT, related_name="care_given")
    recipient = models.ForeignKey("identity.Person", on_delete=models.PROTECT, related_name="care_received")
    schedule = models.TextField(blank=True)
    tasks = models.TextField(blank=True, help_text="Care tasks the caregiver is allowed to see.")
    start = models.DateField()
    end = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.PROPOSED)
    consented_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    consented_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]


class SafeguardingConcern(UUIDPrimaryKeyModel, TimeStampedModel):
    """A confidential allegation (§13.2). Always restricted. The subject is
    not told automatically. Officers without safeguarding access see nothing."""

    class Status(models.TextChoices):
        RECORDED = "recorded", "Recorded"
        UNDER_REVIEW = "under_review", "Under review"
        CLOSED = "closed", "Closed"

    family_group = models.ForeignKey(
        "families.FamilyGroup", on_delete=models.CASCADE, related_name="safeguarding_concerns"
    )
    case = models.ForeignKey(
        WelfareCase, null=True, blank=True, on_delete=models.CASCADE, related_name="safeguarding_concerns"
    )
    person = models.ForeignKey(
        "identity.Person", null=True, blank=True, on_delete=models.PROTECT, related_name="safeguarding_concerns"
    )
    summary = models.TextField()
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.RECORDED)
    restricted = models.BooleanField(default=True)
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    closure_note = models.TextField(blank=True)
    closed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(condition=models.Q(restricted=True), name="safeguarding_always_restricted"),
            models.CheckConstraint(
                condition=models.Q(case__isnull=False) | models.Q(person__isnull=False),
                name="safeguarding_case_or_person",
            ),
        ]

    def save(self, *args, **kwargs):
        self.restricted = True
        super().save(*args, **kwargs)


class BereavementSupport(UUIDPrimaryKeyModel, TimeStampedModel):
    """Coordination after a death already recorded in D02 (§15). This does not
    decide that someone has died and does not change their identity."""

    class Kind(models.TextChoices):
        PRACTICAL = "practical", "Practical support"
        GATHERING = "gathering", "A gathering"
        ONGOING = "ongoing", "Ongoing support"

    case = models.ForeignKey(WelfareCase, on_delete=models.CASCADE, related_name="bereavement_support")
    person = models.ForeignKey("identity.Person", on_delete=models.PROTECT, related_name="bereavement_support")
    membership = models.ForeignKey(
        "families.FamilyMembership", on_delete=models.PROTECT, related_name="bereavement_support"
    )
    kind = models.CharField(max_length=16, choices=Kind.choices)
    coordinator = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    notes = models.TextField(blank=True, help_text="Private to welfare officers on the case.")

    class Meta:
        ordering = ["-created_at"]


class Volunteer(UUIDPrimaryKeyModel, TimeStampedModel):
    """Someone offering practical help (§19). Not employment, and not medical."""

    class Status(models.TextChoices):
        ACTIVE = "active", "Active"
        PAUSED = "paused", "Paused"
        ENDED = "ended", "Ended"

    family_group = models.ForeignKey("families.FamilyGroup", on_delete=models.CASCADE, related_name="volunteers")
    person = models.ForeignKey("identity.Person", on_delete=models.PROTECT, related_name="volunteer_profiles")
    roles = models.TextField(blank=True)
    availability = models.TextField(blank=True)
    skills = models.TextField(blank=True)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.ACTIVE)

    class Meta:
        ordering = ["person__legal_name"]
        constraints = [models.UniqueConstraint(fields=["family_group", "person"], name="uniq_volunteer_person")]


class VolunteerAssignment(UUIDPrimaryKeyModel, TimeStampedModel):
    """A volunteer on a non-confidential case, at summary level only.
    Assigning them does not approve assistance."""

    volunteer = models.ForeignKey(Volunteer, on_delete=models.CASCADE, related_name="assignments")
    case = models.ForeignKey(WelfareCase, on_delete=models.CASCADE, related_name="volunteer_assignments")
    role = models.CharField(max_length=255)
    assigned_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    summary_only = models.BooleanField(default=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [models.UniqueConstraint(fields=["volunteer", "case"], name="uniq_volunteer_case")]

    def save(self, *args, **kwargs):
        self.summary_only = True
        super().save(*args, **kwargs)