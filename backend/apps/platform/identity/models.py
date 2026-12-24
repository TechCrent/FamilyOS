"""Global person identity and account identity.

A Person may exist without a UserAccount.
A UserAccount always references exactly one Person.
Membership in family groups is owned by D02 (families app).
"""

from __future__ import annotations

from django.contrib.auth.models import AbstractBaseUser, BaseUserManager, PermissionsMixin
from django.db import models
from django.utils import timezone

from apps.platform.common.models import SoftArchiveModel, TimeStampedModel, UUIDPrimaryKeyModel


class PersonManager(models.Manager):
    def active(self):
        return self.filter(is_archived=False)


class Person(UUIDPrimaryKeyModel, TimeStampedModel, SoftArchiveModel):
    """Canonical global person record (D02 ownership)."""

    public_id = models.CharField(max_length=32, unique=True, editable=False)
    legal_name = models.CharField(max_length=255)
    preferred_name = models.CharField(max_length=255, blank=True)
    date_of_birth = models.DateField(null=True, blank=True)
    date_of_death = models.DateField(null=True, blank=True)
    is_deceased = models.BooleanField(default=False)
    biography = models.TextField(blank=True)
    notes = models.TextField(blank=True)
    # D02 Stage 2 profile (§3.4). Dates may be exact, year-only, estimated or unknown.
    birth_date_precision = models.CharField(max_length=16, default="exact")
    death_date_precision = models.CharField(max_length=16, default="exact")
    gender = models.CharField(max_length=32, blank=True)
    place_of_birth = models.CharField(max_length=255, blank=True)
    place_of_death = models.CharField(max_length=255, blank=True)
    nationality = models.CharField(max_length=128, blank=True)
    occupation = models.CharField(max_length=255, blank=True)
    residence_town = models.CharField(max_length=255, blank=True)
    # Per-field visibility chosen by the person ("family" or "private"); see
    # apps.departments.families.services.PROFILE_DEFAULTS for the defaults.
    profile_privacy = models.JSONField(default=dict, blank=True)
    # Their own profile photo (develop-readiness R3), seen by the families they belong to.
    photo = models.ForeignKey("files.FileAsset", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    # Set when an authorised merge folded this record into another (never automatic).
    merged_into = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.SET_NULL, related_name="merged_records"
    )
    # Sensitive fields remain private by default; access controlled separately.
    metadata = models.JSONField(default=dict, blank=True)

    objects = PersonManager()

    class Meta:
        ordering = ["legal_name", "public_id"]
        indexes = [
            models.Index(fields=["legal_name"]),
            models.Index(fields=["preferred_name"]),
        ]

    def __str__(self) -> str:
        return self.display_name

    @property
    def display_name(self) -> str:
        return self.preferred_name or self.legal_name

    def save(self, *args, **kwargs):
        if not self.public_id:
            self.public_id = self._generate_public_id()
        if self.date_of_death and not self.is_deceased:
            self.is_deceased = True
        super().save(*args, **kwargs)

    @staticmethod
    def _generate_public_id() -> str:
        # Compact, human-readable platform ID. Collision handled by unique constraint + retry.
        import secrets

        return f"P-{secrets.token_hex(6).upper()}"


class PersonNameVariation(UUIDPrimaryKeyModel, TimeStampedModel):
    person = models.ForeignKey(Person, on_delete=models.CASCADE, related_name="name_variations")
    name = models.CharField(max_length=255)
    name_type = models.CharField(
        max_length=32,
        choices=[
            ("alias", "Alias"),
            ("historical", "Historical"),
            ("nickname", "Nickname"),
            ("maiden", "Maiden"),
            ("other", "Other"),
        ],
        default="alias",
    )
    is_primary_display = models.BooleanField(default=False)

    class Meta:
        ordering = ["name"]

    def __str__(self) -> str:
        return f"{self.name} ({self.person_id})"


def clean_password(raw: str | None) -> str:
    """Spaces before or after a password are slips, usually from a phone keyboard or a paste; they never count."""
    return (raw or "").strip()


class UserAccountManager(BaseUserManager):
    def filter(self, *args, **kwargs):
        """A username someone used to have still finds them: a phone or page loaded before the change may send it.
        Signing in doesn't come through here (it uses get), so only the current username signs in."""
        old = models.Q()
        if "username" in kwargs:
            name = kwargs.pop("username")
            old = models.Q(username=name) | models.Q(id__in=UsernameChange.objects.filter(old=name).values("account_id"))
        elif "username__in" in kwargs:
            names = list(kwargs.pop("username__in"))
            old = models.Q(username__in=names) | models.Q(id__in=UsernameChange.objects.filter(old__in=names).values("account_id"))
        return super().filter(old, *args, **kwargs)

    def create_user(self, username: str, password: str | None = None, **extra_fields):
        if not username:
            raise ValueError("Username is required.")
        if not password:
            raise ValueError("A password credential is mandatory before account sign-in.")
        # Date of birth is compulsory at account creation,
        # so every account holder has a known age (adult from 18). People without
        # accounts (e.g. ancestors) may still have an unknown date of birth.
        person = extra_fields.get("person")
        if person is None or person.date_of_birth is None:
            raise ValueError("A date of birth is required to create an account.")
        user = self.model(username=username, **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, username: str, password: str | None = None, **extra_fields):
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        extra_fields.setdefault("is_active", True)
        if extra_fields.get("is_staff") is not True:
            raise ValueError("Superuser must have is_staff=True.")
        if extra_fields.get("is_superuser") is not True:
            raise ValueError("Superuser must have is_superuser=True.")
        # Technical superuser must still be linked to a person record.
        person = extra_fields.pop("person", None)
        date_of_birth = extra_fields.pop("date_of_birth", None)
        if person is None:
            if date_of_birth is None:
                raise ValueError("A date of birth is required to create an account.")
            person = Person.objects.create(
                legal_name=extra_fields.get("display_label", username),
                preferred_name=extra_fields.get("display_label", username),
                date_of_birth=date_of_birth,
            )
        return self.create_user(username, password, person=person, **extra_fields)


class UserAccount(AbstractBaseUser, PermissionsMixin, UUIDPrimaryKeyModel, TimeStampedModel):
    """Application account identity.

    Technical system administration (is_staff/is_superuser) does not grant
    family-content authority. Family permissions are separate (authz app).
    """

    person = models.OneToOneField(
        Person,
        on_delete=models.PROTECT,
        related_name="account",
    )
    username = models.CharField(max_length=150, unique=True)
    email = models.EmailField(blank=True)
    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(
        default=False,
        help_text="Technical Django admin access only; not family-content authority.",
    )
    is_console_holder = models.BooleanField(
        default=False,
        help_text="The single console office. Independent of staff access.",
    )
    realm = models.CharField(
        max_length=16,
        default="family",
        help_text="family or outside. Device lists never cross this boundary.",
    )
    date_joined = models.DateTimeField(default=timezone.now)
    must_change_password = models.BooleanField(default=False)
    # When they first checked their own details (authn/my_details.py). Empty: the app shows them that screen first.
    details_confirmed_at = models.DateTimeField(null=True, blank=True)
    # Two-step sign-in is required for adult members; this is when it must be on by (authn/two_step.py).
    two_step_due_at = models.DateTimeField(null=True, blank=True)
    last_reauth_at = models.DateTimeField(null=True, blank=True)

    objects = UserAccountManager()

    USERNAME_FIELD = "username"
    REQUIRED_FIELDS: list[str] = []

    class Meta:
        verbose_name = "user account"
        verbose_name_plural = "user accounts"

    def __str__(self) -> str:
        return self.username

    def set_password(self, raw_password):
        super().set_password(None if raw_password is None else clean_password(raw_password))

    def check_password(self, raw_password):
        # As typed first: a password saved before spaces were ignored may still have some.
        if super().check_password(raw_password):
            return True
        cleaned = clean_password(raw_password)
        return cleaned != raw_password and super().check_password(cleaned)

    @property
    def is_technical_operator(self) -> bool:
        # The console office opens Operations. Staff access alone does not.
        return bool(self.is_active and self.is_console_holder)


class UsernameChange(UUIDPrimaryKeyModel, TimeStampedModel):
    """A username someone used to have. It stays theirs for good, so an old message, record or link never points at
    somebody else."""

    account = models.ForeignKey(UserAccount, on_delete=models.CASCADE, related_name="username_changes")
    old = models.CharField(max_length=150, db_index=True)
    new = models.CharField(max_length=150)
    # Chosen on the first sign-in, so it doesn't use up the month's change.
    at_first_sign_in = models.BooleanField(default=False)

    class Meta:
        ordering = ["created_at"]


class AccountStatusEvent(UUIDPrimaryKeyModel, TimeStampedModel):
    account = models.ForeignKey(UserAccount, on_delete=models.CASCADE, related_name="status_events")
    event_type = models.CharField(max_length=64)
    reason = models.TextField(blank=True)
    actor = models.ForeignKey(
        UserAccount,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="account_status_actions",
    )
    metadata = models.JSONField(default=dict, blank=True)


class ConsoleOffice(UUIDPrimaryKeyModel, TimeStampedModel):
    """The one console office. Succession lives here, not on a family plan."""

    holder = models.OneToOneField(
        UserAccount, on_delete=models.PROTECT, related_name="console_office"
    )
    # ADR 0003: the real family member who holds the office. The console
    # account itself is its own non-family person.
    steward = models.ForeignKey(
        Person,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="stewarded_console_offices",
    )


class ConsoleSuccessor(UUIDPrimaryKeyModel, TimeStampedModel):
    """The 1st, 2nd and 3rd successors, chosen from the family's members."""

    office = models.ForeignKey(ConsoleOffice, on_delete=models.CASCADE, related_name="successors")
    account = models.ForeignKey(
        UserAccount, on_delete=models.PROTECT, related_name="console_successions"
    )
    position = models.PositiveSmallIntegerField()  # 0 is the 1st successor
    declined_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["position"]
        constraints = [
            models.UniqueConstraint(fields=["office", "position"], name="console_successor_position"),
            models.UniqueConstraint(fields=["office", "account"], name="console_successor_account"),
        ]
