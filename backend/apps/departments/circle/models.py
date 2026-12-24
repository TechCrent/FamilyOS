"""Family Circle: the wider family.

People with a Family Circle account (realm "outside") are relatives, in-laws, friends of the family,
business partners, workers and professionals who don't carry the Family name. The console keeps a
profile for each: what kind of member they are, which family members they're connected through, and
how to reach them. Profiles are the console's alone; Circle people never see each other.
"""

from django.conf import settings
from django.db import models

from apps.platform.common.models import TimeStampedModel, UUIDPrimaryKeyModel


class CircleMemberType(UUIDPrimaryKeyModel, TimeStampedModel):
    """One of the family's member types (an editable list): Relative, Business partner, Worker…
    A retired type stays on the people who have it, marked retired."""

    family_group = models.ForeignKey("families.FamilyGroup", on_delete=models.CASCADE, related_name="circle_types")
    name = models.CharField(max_length=80)
    description = models.CharField(max_length=255, blank=True)
    position = models.PositiveIntegerField(default=0)
    retired_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["position", "name"]
        constraints = [models.UniqueConstraint(fields=["family_group", "name"], name="uniq_circle_type_name")]

    def __str__(self):
        return self.name


class CircleProfile(UUIDPrimaryKeyModel, TimeStampedModel):
    """A Family Circle account's place in the family's circle."""

    family_group = models.ForeignKey("families.FamilyGroup", on_delete=models.CASCADE, related_name="circle_profiles")
    account = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="circle_profile")
    types = models.ManyToManyField(CircleMemberType, blank=True, related_name="people")
    # The family members they're connected through: at least one.
    connected_through = models.ManyToManyField("identity.Person", blank=True, related_name="circle_connections")
    phone = models.CharField(max_length=40, blank=True)
    email = models.EmailField(blank=True)
    notes = models.TextField(blank=True, help_text="For the console only.")
    invited_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    # Their own photo. Stored like other files.
    photo = models.ForeignKey("files.FileAsset", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    # Messages, off until the console turns them on.
    messages_enabled = models.BooleanField(default=False)

    class Meta:
        ordering = ["account__username"]


class CircleProfileChange(UUIDPrimaryKeyModel, TimeStampedModel):
    """One change to a Circle person's details, from what to what, by whom.
    Kept for their own edits in Family Circle and the console's edits alike."""

    profile = models.ForeignKey(CircleProfile, on_delete=models.CASCADE, related_name="changes")
    field = models.CharField(max_length=32)
    old_value = models.CharField(max_length=320, blank=True)
    new_value = models.CharField(max_length=320, blank=True)
    changed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["-created_at"]


class CircleRequest(UUIDPrimaryKeyModel, TimeStampedModel):
    """A family member's request to bring someone into the Circle, or to take someone out of it. The console holder
    decides."""

    class Kind(models.TextChoices):
        INVITE = "invite", "Invite"
        REMOVAL = "removal", "Removal"

    class Status(models.TextChoices):
        WAITING = "waiting", "Waiting"
        APPROVED = "approved", "Approved"
        REFUSED = "refused", "Refused"
        WITHDRAWN = "withdrawn", "Withdrawn"

    family_group = models.ForeignKey("families.FamilyGroup", on_delete=models.CASCADE, related_name="circle_requests")
    kind = models.CharField(max_length=16, choices=Kind.choices)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.WAITING, db_index=True)
    requested_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    # An invite: who the member wants to bring in.
    legal_name = models.CharField(max_length=200, blank=True)
    date_of_birth = models.DateField(null=True, blank=True, help_text="If the member knows it; the console confirms it.")
    phone = models.CharField(max_length=40, blank=True)
    types = models.ManyToManyField(CircleMemberType, blank=True, related_name="+")
    note = models.CharField(max_length=500, blank=True, help_text="From the member, for the console.")
    # The invite code is only in the QR; only its hash is kept. Good for one phone, recorded when it first opens it.
    code_hash = models.CharField(max_length=128, blank=True, db_index=True)
    expires_at = models.DateTimeField(null=True, blank=True)
    phone_hash = models.CharField(max_length=128, blank=True, help_text="The device that opened the invite.")
    phone_label = models.CharField(max_length=120, blank=True)
    opened_at = models.DateTimeField(null=True, blank=True)
    # After approval: the account made, and its sign-in code, encrypted, until the waiting phone collects it.
    account = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
                                help_text="The Circle account made (invite) or to remove (removal).")
    handoff_encrypted = models.TextField(blank=True)
    collected_at = models.DateTimeField(null=True, blank=True)
    # A removal: why.
    reason = models.CharField(max_length=500, blank=True)
    decided_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    decided_at = models.DateTimeField(null=True, blank=True)
    decision_note = models.CharField(max_length=500, blank=True)

    class Meta:
        ordering = ["-created_at"]
