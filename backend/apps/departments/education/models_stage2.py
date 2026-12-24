"""D16 Stage 2 records. Person-owned records follow the Stage 1 privacy model
(sections, delegates, verification); family-level records (opportunities,
programmes, shared resources) are visible to the family."""

from __future__ import annotations

from django.conf import settings
from django.db import models

from apps.platform.common.models import TimeStampedModel, UUIDPrimaryKeyModel

USER = settings.AUTH_USER_MODEL
VERIFY = [("self_reported", "Self-reported"), ("documented", "Documented"), ("verified", "Verified by someone independent")]


class PersonRecord(UUIDPrimaryKeyModel, TimeStampedModel):
    """Common fields for records a person owns."""

    person = models.ForeignKey("identity.Person", on_delete=models.CASCADE, related_name="+")
    family_group = models.ForeignKey("families.FamilyGroup", on_delete=models.CASCADE, related_name="+")
    created_by = models.ForeignKey(USER, null=True, on_delete=models.SET_NULL, related_name="+")
    source = models.CharField(max_length=24, default="self")  # self | imported | institution
    verification = models.CharField(max_length=16, choices=VERIFY, default="self_reported")
    verified_by = models.ForeignKey(USER, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    verified_at = models.DateTimeField(null=True, blank=True)
    verification_note = models.TextField(blank=True)
    document_id = models.UUIDField(null=True, blank=True)
    history = models.JSONField(default=list, blank=True)
    archived = models.BooleanField(default=False)

    class Meta:
        abstract = True


class GradingSystem(UUIDPrimaryKeyModel, TimeStampedModel):
    """A grading scale, tied to its institution and period (§8.1). Changing it
    creates a new version; results keep the version they were graded under."""

    family_group = models.ForeignKey("families.FamilyGroup", on_delete=models.CASCADE, related_name="grading_systems")
    institution = models.ForeignKey("education.Institution", null=True, blank=True, on_delete=models.PROTECT, related_name="grading_systems")
    name = models.CharField(max_length=255)
    kind = models.CharField(max_length=16)  # percentage | letter | points | classification | pass_fail | competency
    bands = models.JSONField(default=list)  # [{label, min, max, points, pass}]
    max_points = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    applies_from = models.CharField(max_length=64, blank=True)
    version = models.PositiveIntegerField(default=1)
    superseded_by = models.ForeignKey("self", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    created_by = models.ForeignKey(USER, null=True, on_delete=models.SET_NULL, related_name="+")


class Course(PersonRecord):
    """A course, module or subject someone takes (§8). Registration is not completion (rule 6)."""

    enrolment = models.ForeignKey("education.Enrolment", null=True, blank=True, on_delete=models.SET_NULL, related_name="courses")
    code = models.CharField(max_length=32, blank=True)
    title = models.CharField(max_length=255)
    period = models.CharField(max_length=64, blank=True)
    credits = models.DecimalField(max_digits=6, decimal_places=2, null=True, blank=True)
    status = models.CharField(max_length=16, default="registered")
    grading_system = models.ForeignKey(GradingSystem, null=True, blank=True, on_delete=models.PROTECT, related_name="courses")
    final_mark = models.DecimalField(max_digits=6, decimal_places=2, null=True, blank=True)
    final_grade = models.CharField(max_length=32, blank=True)

    class Meta:
        ordering = ["period", "title"]


class Result(PersonRecord):
    """One assessment within a course."""

    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name="results")
    kind = models.CharField(max_length=16)
    title = models.CharField(max_length=255)
    taken_on = models.DateField(null=True, blank=True)
    score = models.DecimalField(max_digits=7, decimal_places=2, null=True, blank=True)
    max_score = models.DecimalField(max_digits=7, decimal_places=2, null=True, blank=True)
    grade = models.CharField(max_length=32, blank=True)
    weight = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)

    class Meta:
        ordering = ["taken_on", "created_at"]


class Qualification(PersonRecord):
    """A course, certification or qualification (§9). A certificate record is
    not proof of authenticity (rule 7)."""

    kind = models.CharField(max_length=32)  # "professional_certification" is 26 characters
    title = models.CharField(max_length=255)
    provider = models.CharField(max_length=255, blank=True)
    awarding_body = models.CharField(max_length=255, blank=True)
    level = models.CharField(max_length=64, blank=True)
    status = models.CharField(max_length=16, default="registered")
    started_on = models.DateField(null=True, blank=True)
    completed_on = models.DateField(null=True, blank=True)
    credential_id = models.CharField(max_length=128, blank=True)
    expires_on = models.DateField(null=True, blank=True)
    continuing_requirements = models.TextField(blank=True)
    renewal_warned_on = models.DateField(null=True, blank=True)

    class Meta:
        ordering = ["-completed_on", "-started_on"]


class AdmissionApplication(PersonRecord):
    """An application to a school, university or training programme (§10)."""

    institution = models.ForeignKey("education.Institution", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    institution_name = models.CharField(max_length=255)
    programme_name = models.CharField(max_length=255, blank=True)
    kind = models.CharField(max_length=24, default="university")
    status = models.CharField(max_length=24, default="researching")
    deadline = models.DateField(null=True, blank=True)
    submitted_on = models.DateField(null=True, blank=True)
    reference = models.CharField(max_length=128, blank=True)
    interview_on = models.DateField(null=True, blank=True)
    offer_details = models.TextField(blank=True)
    fee_reference = models.CharField(max_length=128, blank=True)
    checklist = models.JSONField(default=list, blank=True)  # [{item, document_id, done}]
    notes = models.TextField(blank=True)
    deadline_warned_on = models.DateField(null=True, blank=True)

    class Meta:
        ordering = ["deadline", "-created_at"]


class FundingOpportunity(UUIDPrimaryKeyModel, TimeStampedModel):
    """A scholarship, grant or bursary the family knows about (§11.1). Never
    verified just because it was imported."""

    family_group = models.ForeignKey("families.FamilyGroup", on_delete=models.CASCADE, related_name="funding_opportunities")
    name = models.CharField(max_length=255)
    sponsor = models.CharField(max_length=255, blank=True)
    kind = models.CharField(max_length=24)
    country = models.CharField(max_length=64, blank=True)
    eligibility = models.TextField(blank=True)
    coverage = models.TextField(blank=True)
    deadline = models.DateField(null=True, blank=True)
    source_url = models.CharField(max_length=500, blank=True)
    verification = models.CharField(max_length=16, default="unverified")
    last_checked_on = models.DateField(null=True, blank=True)
    imported = models.BooleanField(default=False)
    created_by = models.ForeignKey(USER, null=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["deadline", "name"]


class FundingApplication(PersonRecord):
    """Someone's application to a funding opportunity (§11.2). Amounts and
    payments stay in D07; welfare cases in D15 (rules 9-11)."""

    opportunity = models.ForeignKey(FundingOpportunity, on_delete=models.PROTECT, related_name="applications")
    status = models.CharField(max_length=16, default="preparing")
    submitted_on = models.DateField(null=True, blank=True)
    interview_on = models.DateField(null=True, blank=True)
    decision_note = models.TextField(blank=True)
    finance_reference = models.CharField(max_length=128, blank=True)
    welfare_reference = models.CharField(max_length=128, blank=True)
    renewal_due = models.DateField(null=True, blank=True)


class Skill(PersonRecord):
    """A skill with a descriptive level (§12). Levels are not qualifications."""

    name = models.CharField(max_length=128)
    category = models.CharField(max_length=32)
    level = models.CharField(max_length=32)
    basis = models.CharField(max_length=16, default="self")  # self | peer | professional | verified
    evidence = models.TextField(blank=True)
    last_practised = models.DateField(null=True, blank=True)
    development_goal = models.TextField(blank=True)


class LearningGoal(PersonRecord):
    """A personal learning plan (§13). Completing it doesn't verify competence."""

    title = models.CharField(max_length=255)
    category = models.CharField(max_length=32)
    objective = models.TextField(blank=True)
    reason = models.TextField(blank=True)
    current_level = models.CharField(max_length=64, blank=True)
    target_level = models.CharField(max_length=64, blank=True)
    target_date = models.DateField(null=True, blank=True)
    assessment_method = models.TextField(blank=True)
    milestones = models.JSONField(default=list, blank=True)  # [{title, due, done_on, task_id}]
    reflections = models.JSONField(default=list, blank=True)
    status = models.CharField(max_length=16, default="active")
    review_on = models.DateField(null=True, blank=True)


class ResearchProject(PersonRecord):
    title = models.CharField(max_length=255)
    question = models.TextField(blank=True)
    objective = models.TextField(blank=True)
    supervisor = models.CharField(max_length=255, blank=True)
    participants = models.TextField(blank=True)
    institution_name = models.CharField(max_length=255, blank=True)
    area = models.CharField(max_length=128, blank=True)
    milestones = models.JSONField(default=list, blank=True)
    publications = models.TextField(blank=True)
    ethics_note = models.TextField(blank=True)
    status = models.CharField(max_length=16, default="planning")


class Achievement(PersonRecord):
    """An award, honour, publication or other achievement (§19)."""

    kind = models.CharField(max_length=24)
    title = models.CharField(max_length=255)
    issuer = models.CharField(max_length=255, blank=True)
    achieved_on = models.DateField(null=True, blank=True)
    description = models.TextField(blank=True)
    portfolios = models.JSONField(default=list, blank=True)  # academic | professional | public | family


class Mentorship(UUIDPrimaryKeyModel, TimeStampedModel):
    """A voluntary mentoring arrangement (§15): private to its participants;
    a minor's needs consent from someone authorised for them."""

    family_group = models.ForeignKey("families.FamilyGroup", on_delete=models.CASCADE, related_name="mentorships")
    mentee = models.ForeignKey("identity.Person", on_delete=models.CASCADE, related_name="+")
    mentor_account = models.ForeignKey(USER, null=True, blank=True, on_delete=models.SET_NULL, related_name="mentoring")
    mentor_name = models.CharField(max_length=255, blank=True)
    purpose = models.TextField()
    goals = models.TextField(blank=True)
    scope = models.TextField(blank=True)
    frequency = models.CharField(max_length=64, blank=True)
    expectations = models.TextField(blank=True)
    starts_on = models.DateField(null=True, blank=True)
    review_on = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=16, default="proposed")  # proposed | active | completed | ended | declined
    proposed_by = models.ForeignKey(USER, null=True, on_delete=models.SET_NULL, related_name="+")
    mentor_agreed_at = models.DateTimeField(null=True, blank=True)
    mentee_agreed_at = models.DateTimeField(null=True, blank=True)
    guardian_consent_by = models.ForeignKey(USER, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    end_note = models.TextField(blank=True)


class MentorshipNote(UUIDPrimaryKeyModel, TimeStampedModel):
    mentorship = models.ForeignKey(Mentorship, on_delete=models.CASCADE, related_name="notes")
    author = models.ForeignKey(USER, null=True, on_delete=models.SET_NULL, related_name="+")
    text = models.TextField()
    private_to_author = models.BooleanField(default=False)


class LearningResource(UUIDPrimaryKeyModel, TimeStampedModel):
    """A learning resource in a private library or a shared family collection (§16)."""

    family_group = models.ForeignKey("families.FamilyGroup", on_delete=models.CASCADE, related_name="learning_resources")
    owner = models.ForeignKey(USER, null=True, blank=True, on_delete=models.CASCADE, related_name="learning_resources")
    shared_with_family = models.BooleanField(default=False)
    collection = models.CharField(max_length=128, blank=True)
    title = models.CharField(max_length=255)
    author = models.CharField(max_length=255, blank=True)
    provider = models.CharField(max_length=255, blank=True)
    kind = models.CharField(max_length=24)
    subject = models.CharField(max_length=128, blank=True)
    url = models.CharField(max_length=500, blank=True)
    language = models.CharField(max_length=32, blank=True)
    cost = models.CharField(max_length=64, blank=True)
    licence = models.CharField(max_length=128, blank=True)
    document_id = models.UUIDField(null=True, blank=True)
    notes = models.TextField(blank=True)
    last_verified_on = models.DateField(null=True, blank=True)

    class Meta:
        ordering = ["collection", "title"]


class FamilyProgramme(UUIDPrimaryKeyModel, TimeStampedModel):
    """A family or branch learning programme (§20)."""

    family_group = models.ForeignKey("families.FamilyGroup", on_delete=models.CASCADE, related_name="learning_programmes")
    branch = models.ForeignKey("families.FamilyBranch", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    title = models.CharField(max_length=255)
    kind = models.CharField(max_length=32)
    description = models.TextField(blank=True)
    agenda = models.TextField(blank=True)
    instructors = models.CharField(max_length=255, blank=True)
    organisers = models.ManyToManyField(USER, related_name="organised_programmes")
    sessions = models.JSONField(default=list, blank=True)  # [{id, title, on}]
    status = models.CharField(max_length=16, default="open")  # open | running | finished | cancelled
    certificate_on_completion = models.BooleanField(default=False)
    outcomes = models.TextField(blank=True)


class ProgrammeParticipant(UUIDPrimaryKeyModel, TimeStampedModel):
    programme = models.ForeignKey(FamilyProgramme, on_delete=models.CASCADE, related_name="participants")
    person = models.ForeignKey("identity.Person", on_delete=models.CASCADE, related_name="+")
    attended = models.JSONField(default=list, blank=True)  # session ids
    completed = models.BooleanField(default=False)
    certificate_issued_on = models.DateField(null=True, blank=True)
    feedback = models.TextField(blank=True)
    withdrawn = models.BooleanField(default=False)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["programme", "person"], name="uniq_programme_participant")]


class AssistanceRequest(UUIDPrimaryKeyModel, TimeStampedModel):
    """An educational need and how it is being supported (§21). Money moves in
    D07 and welfare cases live in D15; this keeps only references."""

    family_group = models.ForeignKey("families.FamilyGroup", on_delete=models.CASCADE, related_name="education_assistance")
    person = models.ForeignKey("identity.Person", on_delete=models.CASCADE, related_name="+")
    category = models.CharField(max_length=24)
    description = models.TextField()
    estimated_cost = models.CharField(max_length=64, blank=True)
    needed_by = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=16, default="requested")  # requested | under_review | arranged | declined | closed
    requested_by = models.ForeignKey(USER, null=True, on_delete=models.SET_NULL, related_name="+")
    coordinator = models.ForeignKey(USER, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    arrangement = models.TextField(blank=True)
    finance_reference = models.CharField(max_length=128, blank=True)
    welfare_reference = models.CharField(max_length=128, blank=True)
    history = models.JSONField(default=list, blank=True)
