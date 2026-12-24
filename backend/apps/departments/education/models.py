"""D16 Education and Personal Development, Stage 1 (spec §32): profiles,
institutions, programmes, enrolments, academic history, privacy.

People own their education records (rule 1). Profiles are private by
default; the owner chooses which sections the family sees and may share
sections with named people (§4.2). Family membership and family leadership
grant nothing (rule 2, §24.2). Parents and guardians act only through an
explicit delegation (the shared DelegatedAuthority), which ends at 18 (§24.1).
"""

from __future__ import annotations

from django.conf import settings
from django.db import models

from apps.platform.common.models import TimeStampedModel, UUIDPrimaryKeyModel

SECTIONS = ("current_study", "history", "qualifications", "results", "applications", "skills", "goals", "projects", "achievements")


class EducationProfile(UUIDPrimaryKeyModel, TimeStampedModel):
    class CurrentStatus(models.TextChoices):
        NOT_STATED = "not_stated", "Not stated"
        PRESCHOOL = "preschool", "Pre-school"
        SCHOOL = "school", "At school"
        TERTIARY = "tertiary", "In higher education"
        VOCATIONAL = "vocational", "In vocational or technical training"
        PROFESSIONAL = "professional", "In professional training"
        WORKING_AND_STUDYING = "working_and_studying", "Working and studying"
        NOT_IN_EDUCATION = "not_in_education", "Not currently in education"

    person = models.OneToOneField("identity.Person", on_delete=models.CASCADE, related_name="education_profile")
    current_status = models.CharField(max_length=24, choices=CurrentStatus.choices, default=CurrentStatus.NOT_STATED)
    learning_interests = models.TextField(blank=True)
    family_visible_sections = models.JSONField(
        default=list, blank=True,
        help_text="Sections every member of the owner's families may see. Empty = private.",
    )


class ProfileShare(UUIDPrimaryKeyModel, TimeStampedModel):
    """Selective, revocable sharing with one person (§4.2)."""

    profile = models.ForeignKey(EducationProfile, on_delete=models.CASCADE, related_name="shares")
    account = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="education_shares")
    sections = models.JSONField(default=list)
    granted_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    expires_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["profile", "account"], name="uniq_education_share")]


class Institution(UUIDPrimaryKeyModel, TimeStampedModel):
    """Reusable within a family (§5): one record per school, shared by every
    member who attended. Knowing an institution exists reveals no one's records."""

    class Kind(models.TextChoices):
        PRESCHOOL = "preschool", "Nursery or pre-school"
        PRIMARY = "primary", "Primary school"
        SECONDARY = "secondary", "Secondary school"
        TECHNICAL = "technical", "Technical or vocational institution"
        UNIVERSITY = "university", "University"
        COLLEGE = "college", "College"
        PROFESSIONAL = "professional", "Professional training institution"
        ONLINE = "online", "Online learning platform"
        RESEARCH = "research", "Research institution"
        INDEPENDENT = "independent", "Independent training provider"
        OTHER = "other", "Other"

    family_group = models.ForeignKey("families.FamilyGroup", on_delete=models.CASCADE, related_name="education_institutions")
    name = models.CharField(max_length=255)
    kind = models.CharField(max_length=16, choices=Kind.choices)
    country = models.CharField(max_length=64, blank=True)
    city = models.CharField(max_length=128, blank=True)
    website = models.URLField(blank=True)
    accreditation = models.TextField(blank=True)
    contact_id = models.CharField(max_length=64, blank=True, help_text="D04 contact record for its contact details.")
    notes = models.TextField(blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(fields=["family_group", "name", "country"], name="uniq_education_institution")
        ]


class Programme(UUIDPrimaryKeyModel, TimeStampedModel):
    """A programme as offered by an institution (§7). Enrolments keep their own
    copy of the programme name, so a later change doesn't rewrite history."""

    class Qualification(models.TextChoices):
        SCHOOL_CERTIFICATE = "school_certificate", "School certificate"
        CERTIFICATE = "certificate", "Certificate"
        DIPLOMA = "diploma", "Diploma"
        ASSOCIATE = "associate", "Associate degree"
        BACHELORS = "bachelors", "Bachelor's degree"
        MASTERS = "masters", "Master's degree"
        DOCTORATE = "doctorate", "Doctorate"
        VOCATIONAL = "vocational", "Vocational qualification"
        PROFESSIONAL = "professional", "Professional qualification"
        NONE = "none", "No formal qualification"
        OTHER = "other", "Other"

    class Structure(models.TextChoices):
        SEMESTER = "semester", "Semesters"
        TRIMESTER = "trimester", "Trimesters"
        TERM = "term", "Terms"
        MODULAR = "modular", "Modules"
        CONTINUOUS = "continuous", "Continuous"
        OTHER = "other", "Other"

    institution = models.ForeignKey(Institution, on_delete=models.PROTECT, related_name="programmes")
    name = models.CharField(max_length=255)
    qualification_type = models.CharField(max_length=24, choices=Qualification.choices, default=Qualification.OTHER)
    department = models.CharField(max_length=255, blank=True)
    duration_months = models.PositiveSmallIntegerField(null=True, blank=True)
    structure = models.CharField(max_length=16, choices=Structure.choices, default=Structure.OTHER)
    entry_requirements = models.TextField(blank=True)
    completion_requirements = models.TextField(blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")

    class Meta:
        ordering = ["name"]


class Verification(models.TextChoices):  # rules 3, 7, 18
    SELF_REPORTED = "self_reported", "Self-reported"
    DOCUMENTED = "documented", "Documented (supporting document attached)"
    VERIFIED = "verified", "Verified by someone independent"


class Enrolment(UUIDPrimaryKeyModel, TimeStampedModel):
    class Status(models.TextChoices):  # §6.1
        PLANNED = "planned", "Planned"
        APPLICATION_PREPARING = "application_preparing", "Application in preparation"
        APPLICATION_SUBMITTED = "application_submitted", "Application submitted"
        AWAITING_ADMISSION = "awaiting_admission", "Awaiting admission"
        ADMITTED = "admitted", "Admitted"
        ENROLLED = "enrolled", "Enrolled"
        ACTIVE = "active", "Active"
        DEFERRED = "deferred", "Deferred"
        SUSPENDED = "suspended", "Suspended"
        WITHDRAWN = "withdrawn", "Withdrawn"
        COMPLETED = "completed", "Completed"
        GRADUATED = "graduated", "Graduated"
        TERMINATED = "terminated", "Terminated"
        ARCHIVED = "archived", "Archived"

    class StudyMode(models.TextChoices):
        FULL_TIME = "full_time", "Full-time"
        PART_TIME = "part_time", "Part-time"
        DISTANCE = "distance", "Distance"
        ONLINE = "online", "Online"
        BOARDING = "boarding", "Boarding"
        OTHER = "other", "Other"

    person = models.ForeignKey("identity.Person", on_delete=models.CASCADE, related_name="enrolments")
    family_group = models.ForeignKey("families.FamilyGroup", on_delete=models.CASCADE, related_name="enrolments")
    institution = models.ForeignKey(Institution, on_delete=models.PROTECT, related_name="enrolments")
    programme = models.ForeignKey(Programme, null=True, blank=True, on_delete=models.PROTECT, related_name="enrolments")
    programme_name = models.CharField(max_length=255, help_text="As it was when enrolled.")
    qualification_sought = models.CharField(max_length=255, blank=True)
    department = models.CharField(max_length=255, blank=True)
    campus = models.CharField(max_length=255, blank=True)
    level = models.CharField(max_length=64, blank=True, help_text="e.g. Year 2, Form 3, Level 200.")
    study_mode = models.CharField(max_length=16, choices=StudyMode.choices, default=StudyMode.FULL_TIME)
    status = models.CharField(max_length=24, choices=Status.choices, default=Status.PLANNED, db_index=True)
    status_before_archive = models.CharField(max_length=24, blank=True)
    admitted_on = models.DateField(null=True, blank=True)
    starts_on = models.DateField(null=True, blank=True)
    expected_completion = models.DateField(null=True, blank=True)
    completed_on = models.DateField(null=True, blank=True)
    award = models.CharField(max_length=255, blank=True, help_text="The qualification actually awarded, if any.")
    funding_reference = models.CharField(max_length=255, blank=True, help_text="Reference to a D07 or D15 record; no amounts here.")
    notes = models.TextField(blank=True)

    verification = models.CharField(max_length=16, choices=Verification.choices, default=Verification.SELF_REPORTED)
    verification_note = models.TextField(blank=True)
    verified_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    verified_at = models.DateTimeField(null=True, blank=True)
    supporting_document = models.ForeignKey(
        "documents.Document", null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
    )
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")

    class Meta:
        ordering = ["-starts_on", "-created_at"]


class EnrolmentChange(UUIDPrimaryKeyModel):
    """Enrolment history (rule 15): provenance of every change."""

    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    enrolment = models.ForeignKey(Enrolment, on_delete=models.CASCADE, related_name="history")
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    action = models.CharField(max_length=32)
    changes = models.JSONField(default=dict, blank=True)
    reason = models.TextField(blank=True)

    class Meta:
        ordering = ["created_at"]


from .models_stage2 import (  # noqa: E402,F401
    Achievement,
    AdmissionApplication,
    AssistanceRequest,
    Course,
    FamilyProgramme,
    FundingApplication,
    FundingOpportunity,
    GradingSystem,
    LearningGoal,
    LearningResource,
    Mentorship,
    MentorshipNote,
    ProgrammeParticipant,
    Qualification,
    ResearchProject,
    Result,
    Skill,
)
