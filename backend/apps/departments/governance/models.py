"""D14 Governance, Administration and Succession, Stage 1 (spec §27): governance
bodies, instruments and versions, offices, appointments and terms, delegation
records and history.

Governance authority is kept apart from everything else (§10.1, rules 3-4):
holding an office or sitting on a council grants no platform permission, no
access to private records and no legal authority. Nobody becomes a leader by
default; age, birth order or gender confer nothing (§5.2).
"""

from __future__ import annotations

from django.conf import settings
from django.db import models

from apps.platform.common.models import TimeStampedModel, UUIDPrimaryKeyModel


class Visibility(models.TextChoices):
    FAMILY = "family", "Every active family member"
    RESTRICTED = "restricted", "Only the body's members and governance administrators"


class GovernanceBody(UUIDPrimaryKeyModel, TimeStampedModel):
    """A council, committee or other body (§3, §6). Its authority comes from
    its defined mandate, never from its place in a hierarchy (§3.1)."""

    class Kind(models.TextChoices):
        FAMILY_ASSEMBLY = "family_assembly", "Family-wide body"
        FAMILY_COUNCIL = "family_council", "Family council"
        BRANCH_COUNCIL = "branch_council", "Branch council"
        HOUSEHOLD_COMMITTEE = "household_committee", "Household or extended-family committee"
        COMMITTEE = "committee", "Committee"
        ADVISORY_BOARD = "advisory_board", "Advisory board"
        ELDERS_COUNCIL = "elders_council", "Elders' council"
        ADMINISTRATIVE_OFFICE = "administrative_office", "Administrative office"
        TASK_GROUP = "task_group", "Temporary task group"
        OTHER = "other", "Other"

    class Status(models.TextChoices):
        ACTIVE = "active", "Active"
        DISSOLVED = "dissolved", "Dissolved"

    family_group = models.ForeignKey("families.FamilyGroup", on_delete=models.CASCADE, related_name="governance_bodies")
    name = models.CharField(max_length=255)
    kind = models.CharField(max_length=32, choices=Kind.choices)
    purpose = models.TextField()
    jurisdiction = models.TextField(help_text="The matters this body may decide.")
    authority = models.TextField(blank=True, help_text="Its powers, and where they come from.")
    operating_rules = models.TextField(blank=True)
    parent = models.ForeignKey("self", null=True, blank=True, on_delete=models.PROTECT, related_name="subsidiaries")
    visibility = models.CharField(max_length=16, choices=Visibility.choices, default=Visibility.FAMILY)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.ACTIVE)
    established_on = models.DateField(null=True, blank=True)
    dissolved_on = models.DateField(null=True, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")

    class Meta:
        ordering = ["name"]


class BodyMembership(UUIDPrimaryKeyModel, TimeStampedModel):
    class Role(models.TextChoices):
        CHAIR = "chair", "Chairperson"
        DEPUTY = "deputy", "Deputy"
        SECRETARY = "secretary", "Secretary"
        VOTING = "voting_member", "Voting member"
        NON_VOTING = "non_voting_member", "Non-voting member"
        ADVISER = "adviser", "Adviser"
        OBSERVER = "observer", "Observer"

    NON_VOTING_ROLES = {Role.NON_VOTING, Role.ADVISER, Role.OBSERVER}

    body = models.ForeignKey(GovernanceBody, on_delete=models.CASCADE, related_name="memberships")
    person = models.ForeignKey("identity.Person", on_delete=models.PROTECT, related_name="governance_memberships")
    role = models.CharField(max_length=24, choices=Role.choices, default=Role.VOTING)
    starts_on = models.DateField()
    ends_on = models.DateField(null=True, blank=True, help_text="End of term; empty for an open-ended membership.")
    ended_on = models.DateField(null=True, blank=True, help_text="When the membership actually ended early.")
    end_reason = models.TextField(blank=True)
    appointed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    basis = models.TextField(blank=True, help_text="Election, resolution or other basis for the appointment.")

    class Meta:
        ordering = ["starts_on"]

    @property
    def has_vote(self) -> bool:
        return self.role not in self.NON_VOTING_ROLES


class Office(UUIDPrimaryKeyModel, TimeStampedModel):
    """A leadership or administrative position (§5.1)."""

    class Selection(models.TextChoices):
        ELECTION = "election", "Direct election"
        APPOINTMENT = "appointment", "Appointment"
        NOMINATION = "nomination_approval", "Nomination followed by approval"
        COUNCIL = "council_selection", "Selection by an authorised council"
        ROTATION = "rotation", "Rotation"
        SUCCESSION = "succession", "A defined succession procedure"
        CUSTOM = "custom", "Custom family-approved method"

    class Status(models.TextChoices):
        ACTIVE = "active", "Active"
        ABOLISHED = "abolished", "Abolished"

    family_group = models.ForeignKey("families.FamilyGroup", on_delete=models.CASCADE, related_name="governance_offices")
    body = models.ForeignKey(GovernanceBody, null=True, blank=True, on_delete=models.PROTECT, related_name="offices")
    title = models.CharField(max_length=255)
    description = models.TextField(blank=True)
    jurisdiction = models.TextField(blank=True)
    responsibilities = models.TextField(blank=True)
    authority = models.TextField(blank=True)
    limitations = models.TextField(blank=True)
    eligibility = models.TextField(blank=True, help_text="Eligibility rules in words; a documented source for any customary rule.")
    minimum_age = models.PositiveSmallIntegerField(null=True, blank=True)
    selection_method = models.CharField(max_length=24, choices=Selection.choices)
    term_months = models.PositiveSmallIntegerField(null=True, blank=True, help_text="Empty for an indefinite term.")
    renewable = models.BooleanField(default=True)
    max_consecutive_terms = models.PositiveSmallIntegerField(null=True, blank=True)
    seats = models.PositiveSmallIntegerField(default=1)
    delegable_powers = models.JSONField(
        default=list, blank=True,
        help_text="Named powers the holder may delegate (e.g. 'convene_meetings'). Nothing else can be delegated.",
    )
    reporting_obligations = models.TextField(blank=True)
    removal_procedure = models.TextField(blank=True)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.ACTIVE)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")

    class Meta:
        ordering = ["title"]


class Appointment(UUIDPrimaryKeyModel, TimeStampedModel):
    """Someone holding an office for a term (§5.3)."""

    class Kind(models.TextChoices):
        SUBSTANTIVE = "substantive", "Substantive"
        ACTING = "acting", "Acting (temporary)"

    class Status(models.TextChoices):
        ACTIVE = "active", "Active"
        SUSPENDED = "suspended", "Suspended"
        EXPIRED = "expired", "Term expired"
        RESIGNED = "resigned", "Resigned"
        REMOVED = "removed", "Removed"
        ENDED = "ended", "Ended"

    ENDED_STATUSES = {Status.EXPIRED, Status.RESIGNED, Status.REMOVED, Status.ENDED}

    office = models.ForeignKey(Office, on_delete=models.PROTECT, related_name="appointments")
    person = models.ForeignKey("identity.Person", on_delete=models.PROTECT, related_name="office_appointments")
    kind = models.CharField(max_length=16, choices=Kind.choices, default=Kind.SUBSTANTIVE)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.ACTIVE, db_index=True)
    starts_on = models.DateField()
    ends_on = models.DateField(null=True, blank=True)
    ended_on = models.DateField(null=True, blank=True)
    end_reason = models.TextField(blank=True)
    basis = models.TextField(help_text="How they were selected: election result, resolution, appointment decision.")
    appointed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")

    class Meta:
        ordering = ["-starts_on"]


class OfficeDelegation(UUIDPrimaryKeyModel, TimeStampedModel):
    """Links a shared DelegatedAuthority (§10) to the appointment it came from,
    so it ends when the appointment ends (§10.2)."""

    appointment = models.ForeignKey(Appointment, on_delete=models.CASCADE, related_name="delegations")
    delegation = models.OneToOneField("authz.DelegatedAuthority", on_delete=models.CASCADE, related_name="office_delegation")
    purpose = models.TextField()


class Instrument(UUIDPrimaryKeyModel, TimeStampedModel):
    """A constitution, charter, bylaw, policy or other governing text (§4)."""

    class Kind(models.TextChoices):
        CONSTITUTION = "constitution", "Constitution"
        CHARTER = "charter", "Charter"
        BYLAWS = "bylaws", "Bylaws"
        POLICY = "policy", "Governance policy"
        CODE_OF_CONDUCT = "code_of_conduct", "Code of conduct"
        LEADERSHIP_FRAMEWORK = "leadership_framework", "Leadership framework"
        ELECTION_RULES = "election_rules", "Election rules"
        MEMBERSHIP_RULES = "membership_rules", "Membership and representation rules"
        DISPUTE_PROCEDURE = "dispute_procedure", "Dispute-resolution procedure"
        SUCCESSION_POLICY = "succession_policy", "Succession policy"
        TERMS_OF_REFERENCE = "terms_of_reference", "Committee terms of reference"
        DELEGATION_INSTRUMENT = "delegation_instrument", "Delegation instrument"
        SPECIAL_RESOLUTION = "special_resolution", "Special resolution"
        DIRECTIVE = "directive", "Temporary governance directive"

    FOUNDATIONAL = {Kind.CONSTITUTION, Kind.CHARTER, Kind.BYLAWS}

    class Status(models.TextChoices):
        DRAFT = "draft", "No version in force yet"
        IN_FORCE = "in_force", "In force"
        SUSPENDED = "suspended", "Suspended"
        ARCHIVED = "archived", "Archived"

    family_group = models.ForeignKey("families.FamilyGroup", on_delete=models.CASCADE, related_name="governance_instruments")
    body = models.ForeignKey(
        GovernanceBody, null=True, blank=True, on_delete=models.PROTECT, related_name="instruments",
        help_text="The body responsible for it.",
    )
    kind = models.CharField(max_length=32, choices=Kind.choices)
    title = models.CharField(max_length=255)
    precedence = models.PositiveSmallIntegerField(default=100, help_text="Lower comes first when instruments conflict (§4.3).")
    amendment_procedure = models.TextField(blank=True)
    visibility = models.CharField(max_length=16, choices=Visibility.choices, default=Visibility.FAMILY)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.DRAFT)
    status_reason = models.TextField(blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")

    class Meta:
        ordering = ["precedence", "title"]


class InstrumentVersion(UUIDPrimaryKeyModel, TimeStampedModel):
    """One version of an instrument. Versions are never edited after they are
    proposed and never deleted; amendments are new versions (§4.1-4.2)."""

    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        PROPOSED = "proposed", "Proposed"
        APPROVED = "approved", "Approved, awaiting effective date"
        IN_FORCE = "in_force", "In force"
        SUPERSEDED = "superseded", "Superseded"
        REJECTED = "rejected", "Rejected"
        WITHDRAWN = "withdrawn", "Withdrawn"

    instrument = models.ForeignKey(Instrument, on_delete=models.CASCADE, related_name="versions")
    number = models.PositiveIntegerField()
    text = models.TextField()
    change_summary = models.TextField(blank=True)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.DRAFT)
    effective_from = models.DateField(null=True, blank=True)
    review_due = models.DateField(null=True, blank=True)
    approval_reference = models.TextField(blank=True, help_text="The decision that approved it (resolution, vote, meeting).")
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    approved_at = models.DateTimeField(null=True, blank=True)
    decision_reason = models.TextField(blank=True)
    supporting_document = models.ForeignKey(
        "documents.Document", null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
        help_text="The signed copy or evidence, kept in D11.",
    )
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")

    class Meta:
        ordering = ["instrument", "number"]
        constraints = [models.UniqueConstraint(fields=["instrument", "number"], name="uniq_instrument_version")]


class GovernanceEvent(UUIDPrimaryKeyModel):
    """Governance history (§17): what happened, to what, by whom, why."""

    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    family_group = models.ForeignKey("families.FamilyGroup", on_delete=models.CASCADE, related_name="+")
    object_type = models.CharField(max_length=32)
    object_id = models.CharField(max_length=64, db_index=True)
    action = models.CharField(max_length=48)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    detail = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["created_at"]


# ---- Phase 2: proceedings ------------------------------------------------------


class Meeting(UUIDPrimaryKeyModel, TimeStampedModel):
    """A governance meeting (§9). D14 keeps the proceedings; the calendar
    entry, if any, stays D08's."""

    class Kind(models.TextChoices):
        ORDINARY = "ordinary", "Ordinary"
        ANNUAL = "annual", "Annual"
        SPECIAL = "special", "Special"
        EMERGENCY = "emergency", "Emergency"

    class Status(models.TextChoices):
        SCHEDULED = "scheduled", "Scheduled"
        HELD = "held", "Held"
        CANCELLED = "cancelled", "Cancelled"

    class MinutesStatus(models.TextChoices):
        NONE = "none", "No minutes yet"
        DRAFT = "draft", "Draft minutes"
        APPROVED = "approved", "Approved minutes"

    # No body means the whole family: every active member is invited (see proceedings.call_family_meeting).
    body = models.ForeignKey(GovernanceBody, null=True, blank=True, on_delete=models.PROTECT, related_name="meetings")
    family_group = models.ForeignKey("families.FamilyGroup", on_delete=models.CASCADE, related_name="governance_meetings")
    title = models.CharField(max_length=255)
    kind = models.CharField(max_length=16, choices=Kind.choices, default=Kind.ORDINARY)
    starts_at = models.DateTimeField()
    location = models.CharField(max_length=500, blank=True)
    virtual_link = models.URLField(blank=True)
    agenda = models.JSONField(default=list, blank=True)
    quorum_percent = models.PositiveSmallIntegerField(default=50)
    confidential = models.BooleanField(default=False, help_text="Records restricted to the body's members.")
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.SCHEDULED)
    minutes = models.TextField(blank=True)
    minutes_status = models.CharField(max_length=16, choices=MinutesStatus.choices, default=MinutesStatus.NONE)
    minutes_approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")

    class Meta:
        ordering = ["-starts_at"]

    def save(self, *args, **kwargs):
        if self.family_group_id is None and self.body_id:
            self.family_group_id = self.body.family_group_id
        super().save(*args, **kwargs)


class MinutesVersion(UUIDPrimaryKeyModel, TimeStampedModel):
    """Every saved or corrected version of the minutes (§9.2)."""

    meeting = models.ForeignKey(Meeting, on_delete=models.CASCADE, related_name="minutes_versions")
    text = models.TextField()
    note = models.CharField(max_length=255, blank=True)
    author = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")


class MeetingAttendance(UUIDPrimaryKeyModel, TimeStampedModel):
    class Status(models.TextChoices):
        # Their own answer beforehand. It is not attendance and never counts towards the quorum.
        COMING = "coming", "Said they're coming"
        PRESENT = "present", "Present"
        REMOTE = "remote", "Present remotely"
        APOLOGIES = "apologies", "Sent apologies"
        ABSENT = "absent", "Absent"

    meeting = models.ForeignKey(Meeting, on_delete=models.CASCADE, related_name="attendance")
    person = models.ForeignKey("identity.Person", on_delete=models.PROTECT, related_name="+")
    status = models.CharField(max_length=16, choices=Status.choices)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["meeting", "person"], name="uniq_meeting_attendance")]


class Proposal(UUIDPrimaryKeyModel, TimeStampedModel):
    """A matter put to a body for decision (§7, §8). The decision rule and the
    electorate are frozen when voting opens (rule 8)."""

    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        CONSULTATION = "consultation", "Under consultation"
        VOTING = "voting", "Open for voting"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"
        NO_QUORUM = "no_quorum", "Failed: quorum not met"
        WITHDRAWN = "withdrawn", "Withdrawn"
        DEFERRED = "deferred", "Deferred"

    class Method(models.TextChoices):
        SIMPLE = "simple_majority", "Simple majority of votes cast"
        ABSOLUTE = "absolute_majority", "Absolute majority of all eligible voters"
        TWO_THIRDS = "two_thirds", "Two-thirds of votes cast"
        UNANIMOUS = "unanimous", "Unanimous (no votes against, no abstentions)"
        CONSENSUS = "consensus", "Consensus (no votes against)"

    body = models.ForeignKey(GovernanceBody, on_delete=models.PROTECT, related_name="proposals")
    meeting = models.ForeignKey(Meeting, null=True, blank=True, on_delete=models.SET_NULL, related_name="proposals")
    reference = models.CharField(max_length=24, unique=True)
    title = models.CharField(max_length=255)
    purpose = models.TextField()
    background = models.TextField(blank=True)
    proposed_action = models.TextField()
    financial_implications = models.TextField(blank=True)
    risks = models.TextField(blank=True)
    proposer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.DRAFT, db_index=True)
    method = models.CharField(max_length=24, choices=Method.choices, default=Method.SIMPLE)
    quorum_percent = models.PositiveSmallIntegerField(default=50)
    abstentions_count_for_quorum = models.BooleanField(default=True)
    secret_ballot = models.BooleanField(default=False)
    closes_at = models.DateTimeField(null=True, blank=True)
    opened_at = models.DateTimeField(null=True, blank=True)
    rule_snapshot = models.JSONField(default=dict, blank=True)
    electorate = models.JSONField(default=list, blank=True, help_text="Person ids eligible when voting opened.")
    result = models.JSONField(default=dict, blank=True)
    decided_at = models.DateTimeField(null=True, blank=True)
    status_reason = models.TextField(blank=True)
    outcome_disputed = models.BooleanField(
        default=False,
        help_text="An upheld dispute. The recorded result stays; it is no longer treated as settled.",
    )

    class Meta:
        ordering = ["-created_at"]


class VoteRecord(UUIDPrimaryKeyModel, TimeStampedModel):
    """That someone voted. For open votes it also holds their choice; for
    secret ballots the choice lives only in an unlinked Ballot (§7.2)."""

    proposal = models.ForeignKey(Proposal, on_delete=models.CASCADE, related_name="vote_records")
    person = models.ForeignKey("identity.Person", on_delete=models.PROTECT, related_name="+")
    choice = models.CharField(max_length=8, blank=True)
    # Open ballots only. A secret ballot leaves this at 1 so the weight can't be
    # joined back to the choice, which lives on Ballot.
    weight = models.PositiveIntegerField(default=1)
    via_proxy = models.BooleanField(default=False)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["proposal", "person"], name="one_vote_per_person")]


class Ballot(UUIDPrimaryKeyModel):
    """A secret ballot: the choice and a hash of the voter's receipt, with no
    link to who cast it. Ordering is random-looking (uuid) and no timestamp is
    kept, so ballots can't be matched to vote records by time."""

    proposal = models.ForeignKey(Proposal, on_delete=models.CASCADE, related_name="ballots")
    choice = models.CharField(max_length=8)
    weight = models.PositiveIntegerField(default=1)
    via_proxy = models.BooleanField(default=False)
    receipt_hash = models.CharField(max_length=64, unique=True)


class ConflictDeclaration(UUIDPrimaryKeyModel, TimeStampedModel):
    """A declared interest (§12). Recusal removes the person from the
    electorate. A declaration is never a finding of wrongdoing."""

    proposal = models.ForeignKey(Proposal, on_delete=models.CASCADE, related_name="conflicts")
    person = models.ForeignKey("identity.Person", on_delete=models.PROTECT, related_name="+")
    nature = models.TextField()
    recused = models.BooleanField(default=True)
    declared_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["proposal", "person"], name="one_declaration_per_person")]


class Resolution(UUIDPrimaryKeyModel, TimeStampedModel):
    """The formal outcome of an approved proposal (§8). D14 owns the decision;
    carrying it out stays with the responsible person or department."""

    class Implementation(models.TextChoices):
        PENDING = "pending", "Not started"
        IN_PROGRESS = "in_progress", "In progress"
        DONE = "done", "Done"

    proposal = models.OneToOneField(Proposal, on_delete=models.PROTECT, related_name="resolution")
    reference = models.CharField(max_length=24, unique=True)
    text = models.TextField()
    effective_on = models.DateField()
    responsible = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    review_on = models.DateField(null=True, blank=True)
    implementation = models.CharField(max_length=16, choices=Implementation.choices, default=Implementation.PENDING)
    task_id = models.UUIDField(null=True, blank=True)


class Election(UUIDPrimaryKeyModel, TimeStampedModel):
    """An election to an office (§5.2). The electorate is a body's voting
    members, frozen when voting opens; nominees must accept."""

    class Status(models.TextChoices):
        NOMINATIONS = "nominations", "Taking nominations"
        VOTING = "voting", "Voting"
        CLOSED = "closed", "Closed"
        CERTIFIED = "certified", "Certified"
        CANCELLED = "cancelled", "Cancelled"

    class Method(models.TextChoices):
        PLURALITY = "plurality", "Plurality"
        RANKED = "ranked", "Ranked (instant runoff)"

    office = models.ForeignKey(Office, on_delete=models.PROTECT, related_name="elections")
    electorate_body = models.ForeignKey(GovernanceBody, on_delete=models.PROTECT, related_name="elections")
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.NOMINATIONS)
    method = models.CharField(max_length=16, choices=Method.choices, default=Method.PLURALITY)
    secret_ballot = models.BooleanField(default=True)
    outcome_disputed = models.BooleanField(
        default=False,
        help_text="An upheld dispute. The winners field is left as certified; the result is no longer treated as settled.",
    )
    closes_at = models.DateTimeField(null=True, blank=True)
    electorate = models.JSONField(default=list, blank=True)
    result = models.JSONField(default=dict, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    certified_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")


class Candidate(UUIDPrimaryKeyModel, TimeStampedModel):
    election = models.ForeignKey(Election, on_delete=models.CASCADE, related_name="candidates")
    person = models.ForeignKey("identity.Person", on_delete=models.PROTECT, related_name="+")
    nominated_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    accepted = models.BooleanField(null=True, help_text="The nominee's own answer.")
    statement = models.TextField(blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["election", "person"], name="uniq_candidate")]


class ElectionVoteRecord(UUIDPrimaryKeyModel, TimeStampedModel):
    election = models.ForeignKey(Election, on_delete=models.CASCADE, related_name="vote_records")
    person = models.ForeignKey("identity.Person", on_delete=models.PROTECT, related_name="+")
    candidate = models.ForeignKey(Candidate, null=True, blank=True, on_delete=models.CASCADE, related_name="+")
    # Open ranked ballots only. A secret ranking is stored on ElectionBallot.
    ranking = models.JSONField(default=list, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["election", "person"], name="one_election_vote")]


class ElectionBallot(UUIDPrimaryKeyModel):
    """Secret ballot. Plurality stores one candidate; ranked stores the order.
    Neither is linked to the voter."""

    election = models.ForeignKey(Election, on_delete=models.CASCADE, related_name="ballots")
    candidate = models.ForeignKey(Candidate, null=True, blank=True, on_delete=models.CASCADE, related_name="+")
    ranking = models.JSONField(default=list, blank=True)
    receipt_hash = models.CharField(max_length=64, unique=True)


# ---- Stage 3: weights, proxies, disputes, succession ------------------------------------------


class WeightedElectorate(UUIDPrimaryKeyModel, TimeStampedModel):
    """An explicit voting weight, set before voting opens and then frozen.
    Absent rows mean every vote weighs 1."""

    proposal = models.ForeignKey(Proposal, on_delete=models.CASCADE, related_name="weights")
    person = models.ForeignKey("identity.Person", on_delete=models.PROTECT, related_name="+")
    weight = models.PositiveIntegerField()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["proposal", "person"], name="one_weight_per_voter"),
            models.CheckConstraint(condition=models.Q(weight__gte=1), name="gov_weight_at_least_one"),
        ]


class VoteProxy(UUIDPrimaryKeyModel, TimeStampedModel):
    """One voter appoints one other eligible voter to cast their single ballot.
    Holding a proxy grants no platform permission."""

    proposal = models.ForeignKey(Proposal, on_delete=models.CASCADE, related_name="proxies")
    principal = models.ForeignKey("identity.Person", on_delete=models.PROTECT, related_name="+")
    proxy = models.ForeignKey("identity.Person", on_delete=models.PROTECT, related_name="+")
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField()
    appointed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["proposal", "principal"], name="one_proxy_per_voter"),
            models.CheckConstraint(condition=~models.Q(principal_id=models.F("proxy_id")), name="gov_proxy_not_self"),
        ]


class Dispute(UUIDPrimaryKeyModel, TimeStampedModel):
    """A challenge to a declared proposal or a certified election (§11).
    The reason is the dispute itself, not a finding that anyone misconducted themselves."""

    class Status(models.TextChoices):
        OPEN = "open", "Open"
        UNDER_REVIEW = "under_review", "Under review"
        UPHELD = "upheld", "Upheld"
        DISMISSED = "dismissed", "Dismissed"

    proposal = models.ForeignKey(Proposal, null=True, blank=True, on_delete=models.PROTECT, related_name="disputes")
    election = models.ForeignKey(Election, null=True, blank=True, on_delete=models.PROTECT, related_name="disputes")
    reason = models.TextField()
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.OPEN, db_index=True)
    raised_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    reviewer = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    review_reason = models.TextField(blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(proposal__isnull=False, election__isnull=True)
                | models.Q(proposal__isnull=True, election__isnull=False),
                name="dispute_one_subject",
            ),
        ]


class SuccessionPlan(UUIDPrimaryKeyModel, TimeStampedModel):
    """An ordered list of people for one office (§14). Activating it appoints
    nobody and creates no hereditary right. The text says this record is not
    by itself a legal act."""

    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        ACTIVE = "active", "Active"
        SUPERSEDED = "superseded", "Superseded"

    office = models.ForeignKey(Office, on_delete=models.PROTECT, related_name="succession_plans")
    basis = models.TextField()
    text = models.TextField()
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.DRAFT, db_index=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")

    class Meta:
        ordering = ["-created_at"]


class SuccessionSuccessor(UUIDPrimaryKeyModel, TimeStampedModel):
    plan = models.ForeignKey(SuccessionPlan, on_delete=models.CASCADE, related_name="successors")
    person = models.ForeignKey("identity.Person", on_delete=models.PROTECT, related_name="+")
    position = models.PositiveSmallIntegerField()

    class Meta:
        ordering = ["position"]
        constraints = [
            models.UniqueConstraint(fields=["plan", "position"], name="succession_order"),
            models.UniqueConstraint(fields=["plan", "person"], name="succession_person_once"),
        ]


class IncapacityNote(UUIDPrimaryKeyModel, TimeStampedModel):
    """A family's note that someone could not perform a responsibility (§15.1).
    It is not a medical determination, and it does not remove them from office.
    An inactive account is not incapacity."""

    class Kind(models.TextChoices):
        TEMPORARY_ABSENCE = "temporary_absence", "Temporary absence"
        SPECIFIC_DUTY = "specific_duty", "Unable to perform a specific responsibility"
        PROLONGED = "prolonged", "Prolonged incapacity, as recorded by the family"
        LEGALLY_ESTABLISHED = "legally_established", "Legally established incapacity, as recorded"

    office = models.ForeignKey(Office, on_delete=models.PROTECT, related_name="incapacity_notes")
    person = models.ForeignKey("identity.Person", on_delete=models.PROTECT, related_name="+")
    kind = models.CharField(max_length=32, choices=Kind.choices)
    noted_on = models.DateField()
    note = models.TextField()
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")

    class Meta:
        ordering = ["-noted_on", "-created_at"]