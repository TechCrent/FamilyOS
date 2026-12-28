"""The family app on the web (ADR 0007): who may use it, their passkeys and browsers, and the time they've used."""

from __future__ import annotations

from django.conf import settings
from django.db import models
from django.utils import timezone

from apps.platform.common.models import TimeStampedModel, UUIDPrimaryKeyModel


class WebSettings(TimeStampedModel):
    """One row. `is_open` is the stop switch for everyone."""

    id = models.PositiveSmallIntegerField(primary_key=True, default=1, editable=False)
    is_open = models.BooleanField(default=False)
    # A daily limit for people who also have the Android app. Empty: no limit, which is how it starts.
    daily_minutes = models.PositiveSmallIntegerField(null=True, blank=True)

    @classmethod
    def current(cls) -> "WebSettings":
        return cls.objects.get_or_create(id=1)[0]


class WebAccess(UUIDPrimaryKeyModel, TimeStampedModel):
    account = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="web_access")
    enabled = models.BooleanField(default=False)
    # Replaces the usual daily limit for this person; empty means the usual one.
    daily_minutes = models.PositiveSmallIntegerField(null=True, blank=True)


class WebCode(UUIDPrimaryKeyModel, TimeStampedModel):
    """The one-time code the console gives someone to start on the web. Only its hash is kept."""

    account = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="web_codes")
    code_hash = models.CharField(max_length=256)
    expires_at = models.DateTimeField()
    used_at = models.DateTimeField(null=True, blank=True)


class WebRecoveryCode(UUIDPrimaryKeyModel, TimeStampedModel):
    account = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="web_recovery_codes")
    code_hash = models.CharField(max_length=128, db_index=True)
    used_at = models.DateTimeField(null=True, blank=True)


class WebPasskey(UUIDPrimaryKeyModel, TimeStampedModel):
    account = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="web_passkeys")
    credential_id = models.CharField(max_length=1400, unique=True)  # base64url
    public_key = models.BinaryField()
    sign_count = models.PositiveBigIntegerField(default=0)
    label = models.CharField(max_length=120)
    synced = models.BooleanField(default=False)
    last_used_at = models.DateTimeField(null=True, blank=True)


class WebLink(UUIDPrimaryKeyModel, TimeStampedModel):
    """A browser asking to be let in. The member reads the six digits to the console, which types them in."""

    class Purpose(models.TextChoices):
        START = "start", "First sign-in"
        RECOVER = "recover", "Lost every passkey"
        BROWSER = "browser", "Another browser"

    class Status(models.TextChoices):
        WAITING = "waiting", "Waiting for the console"
        APPROVED = "approved", "Approved"
        REFUSED = "refused", "Refused"
        USED = "used", "Used"

    device = models.ForeignKey("authn.RegisteredDevice", on_delete=models.CASCADE, related_name="web_links")
    purpose = models.CharField(max_length=16, choices=Purpose.choices)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.WAITING, db_index=True)
    token_hash = models.CharField(max_length=128, unique=True)
    number = models.CharField(max_length=6)
    wrong_numbers = models.PositiveSmallIntegerField(default=0)
    # The browser's signing key, fixed when it asks, so nobody can swap in another after approval.
    proof_key = models.CharField(max_length=200)
    shared_computer = models.BooleanField(default=False)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    expires_at = models.DateTimeField()

    @property
    def is_live(self) -> bool:
        return self.status in (self.Status.WAITING, self.Status.APPROVED) and self.expires_at > timezone.now()


class WebDayUse(models.Model):
    """Seconds used on the web in one day, kept only for people with a daily limit."""

    account = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="web_day_use")
    day = models.DateField()
    seconds = models.PositiveIntegerField(default=0)
    counted_to = models.DateTimeField()

    class Meta:
        constraints = [models.UniqueConstraint(fields=["account", "day"], name="one_web_day_use_per_day")]


class WebPush(models.Model):
    """Where one browser's notices go. The rest (whose, which browser, on or off) is on the contact."""

    contact = models.OneToOneField("notifications.ContactMethod", on_delete=models.CASCADE, primary_key=True, related_name="web_push")
    endpoint = models.TextField()
