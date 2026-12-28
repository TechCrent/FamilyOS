"""Authentication sessions and registered devices.

Device identifiers alone are never sufficient proof of identity.
Password credentials remain mandatory for account sign-in.
"""

from __future__ import annotations

import hashlib
import secrets

from django.conf import settings
from django.db import models
from django.utils import timezone

from apps.platform.common.models import TimeStampedModel, UUIDPrimaryKeyModel


def hash_token(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


class RegisteredDevice(UUIDPrimaryKeyModel, TimeStampedModel):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        AUTHORISED = "authorised", "Authorised"
        REVOKED = "revoked", "Revoked"
        SUSPENDED = "suspended", "Suspended"

    account = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="devices",
    )
    device_label = models.CharField(max_length=255)
    device_fingerprint_hash = models.CharField(max_length=128, db_index=True)
    platform = models.CharField(max_length=64, blank=True)
    status = models.CharField(
        max_length=32, choices=Status.choices, default=Status.PENDING, db_index=True
    )
    authorised_at = models.DateTimeField(null=True, blank=True)
    revoked_at = models.DateTimeField(null=True, blank=True)
    revoke_reason = models.TextField(blank=True)
    # How the device was verified before being trusted (D13 §5.2): approval from
    # the console, or for the console's own devices the first one, an
    # authenticator code, or approval from another signed-in console.
    verification_method = models.CharField(max_length=32, blank=True)
    last_seen_at = models.DateTimeField(null=True, blank=True)
    metadata = models.JSONField(default=dict, blank=True)

    class Meta:
        indexes = [
            models.Index(fields=["account", "status"]),
        ]

    def mark_authorised(self, method: str = ""):
        self.status = self.Status.AUTHORISED
        self.authorised_at = timezone.now()
        self.revoked_at = None
        self.verification_method = method
        self.save(
            update_fields=[
                "status",
                "authorised_at",
                "revoked_at",
                "verification_method",
                "updated_at",
            ]
        )

    def revoke(self, reason: str = ""):
        self.status = self.Status.REVOKED
        self.revoked_at = timezone.now()
        self.revoke_reason = reason
        self.save(
            update_fields=["status", "revoked_at", "revoke_reason", "updated_at"]
        )


class AuthSession(UUIDPrimaryKeyModel, TimeStampedModel):
    class Surface(models.TextChoices):
        CONSOLE = "console", "Admin console"
        FAMILY = "family", "Family app"
        OUTSIDER = "outsider", "Family Circle"
        # ADR 0005: the FamilyAI app, linked to a family session on the same phone; it reaches the assistant only.
        FAMILYAI = "familyai", "FamilyAI"
        # ADR 0007: the family app in a browser.
        FAMILY_WEB = "family_web", "Family app on the web"

    account = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="auth_sessions",
    )
    device = models.ForeignKey(
        RegisteredDevice,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="sessions",
    )
    token_hash = models.CharField(max_length=128, unique=True, db_index=True)
    # The device's public key ("ed25519:..." or "p256:..."): every request is signed with the private
    # key, which never leaves the device.
    proof_key = models.CharField(max_length=200, blank=True)
    family_group = models.ForeignKey(
        "families.FamilyGroup",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="active_sessions",
        help_text="Active family context for this session; does not grant other families.",
    )
    is_active = models.BooleanField(default=True, db_index=True)
    is_locked = models.BooleanField(default=False, db_index=True)
    locked_at = models.DateTimeField(null=True, blank=True)
    last_activity_at = models.DateTimeField(default=timezone.now)
    expires_at = models.DateTimeField(null=True, blank=True)
    revoked_at = models.DateTimeField(null=True, blank=True)
    user_agent = models.CharField(max_length=512, blank=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    # D13 §6.1: how this session was authenticated, e.g. ["password", "totp"].
    auth_methods = models.JSONField(default=list, blank=True)
    # D12 design §5.5: last time this session re-proved who it is (password,
    # plus second factor when enabled) for a sensitive operation.
    step_up_at = models.DateTimeField(null=True, blank=True)
    # ADR 0003: which surface this session was opened for. Console-only
    # endpoints accept console sessions only.
    surface = models.CharField(max_length=16, choices=Surface.choices, default=Surface.FAMILY)
    # ADR 0005 (C1-C3): a FamilyAI session works only while the family session it was linked from is active.
    parent = models.ForeignKey("self", null=True, blank=True, on_delete=models.CASCADE, related_name="linked_sessions")
    # ADR 0005 (C7): the public half of the phone's fingerprint-protected key ("p256:..." or "ed25519:...").
    unlock_key = models.CharField(max_length=200, blank=True)
    # When the FamilyAI app last proved the family app is still on the phone and signed in (a fresh link code
    # from it). If the family app is deleted nobody signs out, so this is how the server finds out.
    link_checked_at = models.DateTimeField(null=True, blank=True)
    # On a family session: the hash of the secret the family app's link service keeps in the phone's encrypted
    # storage. It can only ask for a 60-second link code for this session (ADR 0005, C2).
    link_secret_hash = models.CharField(max_length=128, blank=True, db_index=True)

    class Meta:
        indexes = [
            models.Index(fields=["account", "is_active"]),
        ]

    def has_recent_step_up(self, seconds: int) -> bool:
        return self.step_up_at is not None and (timezone.now() - self.step_up_at).total_seconds() <= seconds

    @property
    def auth_strength(self) -> str:
        methods = set(self.auth_methods or [])
        # A passkey is two in one: the device, and the face, finger or PIN that opens it.
        return "multi_factor" if len(methods) >= 2 or "passkey" in methods else "single_factor"

    @classmethod
    def issue(
        cls,
        *,
        account,
        device: RegisteredDevice | None = None,
        family_group=None,
        user_agent: str = "",
        ip_address: str | None = None,
        auth_methods: list[str] | None = None,
        surface: str = "family",
        proof_key: str = "",
    ) -> tuple["AuthSession", str]:
        raw = secrets.token_urlsafe(48)
        session = cls.objects.create(
            account=account,
            device=device,
            token_hash=hash_token(raw),
            family_group=family_group,
            user_agent=user_agent[:512],
            ip_address=ip_address,
            last_activity_at=timezone.now(),
            auth_methods=auth_methods or ["password"],
            surface=surface,
            proof_key=proof_key,
        )
        return session, raw

    def touch(self):
        self.last_activity_at = timezone.now()
        if self.is_locked:
            # Touch alone must not unlock; reauthentication is required.
            pass
        self.save(update_fields=["last_activity_at", "updated_at"])

    def lock(self):
        self.is_locked = True
        self.locked_at = timezone.now()
        self.save(update_fields=["is_locked", "locked_at", "updated_at"])

    def unlock_after_reauth(self):
        self.is_locked = False
        self.locked_at = None
        self.last_activity_at = timezone.now()
        self.save(update_fields=["is_locked", "locked_at", "last_activity_at", "updated_at"])

    def revoke(self):
        self.is_active = False
        self.revoked_at = timezone.now()
        self.save(update_fields=["is_active", "revoked_at", "updated_at"])
        # Ending a family session ends the FamilyAI sessions linked to it (ADR 0005, C3). Every request from a
        # linked session also checks its family session, so a bulk update that skips this still stops them.
        AuthSession.objects.filter(parent=self, is_active=True).update(is_active=False, revoked_at=self.revoked_at)


class FamilyAILinkCode(UUIDPrimaryKeyModel, TimeStampedModel):
    """A one-time, 60-second code the family app hands to the FamilyAI app on the same phone (ADR 0005, C2).
    Only its hash is stored."""

    code_hash = models.CharField(max_length=128, unique=True)
    family_session = models.ForeignKey(AuthSession, on_delete=models.CASCADE, related_name="familyai_link_codes")
    expires_at = models.DateTimeField()
    used_at = models.DateTimeField(null=True, blank=True)


class AuthenticationEvent(UUIDPrimaryKeyModel, TimeStampedModel):
    account = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="authentication_events",
    )
    event_type = models.CharField(max_length=64, db_index=True)
    success = models.BooleanField(default=False)
    device = models.ForeignKey(
        RegisteredDevice,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="authentication_events",
    )
    session = models.ForeignKey(
        AuthSession,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="authentication_events",
    )
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.CharField(max_length=512, blank=True)
    details = models.JSONField(default=dict, blank=True)


class TotpAuthenticator(UUIDPrimaryKeyModel, TimeStampedModel):
    """Authenticator-app (TOTP, RFC 6238) second factor. One per account.

    The seed is encrypted at rest (apps.platform.common.crypto). Unconfirmed until the
    holder proves they can generate codes.
    """

    account = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="totp"
    )
    secret_encrypted = models.TextField()
    confirmed_at = models.DateTimeField(null=True, blank=True)
    # Highest time step already accepted, so a code cannot be replayed.
    last_used_step = models.BigIntegerField(default=0)

    @property
    def is_confirmed(self) -> bool:
        return self.confirmed_at is not None


class MfaRecoveryCode(UUIDPrimaryKeyModel, TimeStampedModel):
    """Single-use recovery code, stored only as a hash."""

    account = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="mfa_recovery_codes"
    )
    code_hash = models.CharField(max_length=128, db_index=True)
    used_at = models.DateTimeField(null=True, blank=True)


class PasswordReset(UUIDPrimaryKeyModel, TimeStampedModel):
    """A single-use reset link sent to a verified email (D13 §4.2). Only a hash
    of the token is stored."""

    account = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="password_resets")
    token_hash = models.CharField(max_length=64, unique=True)
    expires_at = models.DateTimeField()
    used_at = models.DateTimeField(null=True, blank=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]


class AssistedRecovery(UUIDPrimaryKeyModel, TimeStampedModel):
    """Recovery for someone with no verified email or authenticator: one
    security officer starts it after checking who the person is, a second one
    approves, and a one-time code is handed over in person (D13 §4.2, §16).
    Nobody can start, approve or complete a recovery of their own account."""

    class Status(models.TextChoices):
        PENDING = "pending", "Awaiting second approval"
        APPROVED = "approved", "Approved - code issued"
        USED = "used", "Completed"
        CANCELLED = "cancelled", "Cancelled"
        EXPIRED = "expired", "Expired"

    account = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="assisted_recoveries")
    family_group = models.ForeignKey("families.FamilyGroup", on_delete=models.CASCADE, related_name="+")
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.PENDING)
    initiated_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    verification_method = models.CharField(max_length=64)
    verification_notes = models.TextField()
    reset_authenticator = models.BooleanField(default=False)
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    approved_at = models.DateTimeField(null=True, blank=True)
    code_hash = models.CharField(max_length=64, blank=True)
    expires_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    failed_attempts = models.PositiveSmallIntegerField(default=0)
    cancelled_reason = models.TextField(blank=True)

    class Meta:
        ordering = ["-created_at"]


class EnrolmentReveal(UUIDPrimaryKeyModel, TimeStampedModel):
    """One-time handoff of a member password.

    The console stores the handoff as a hash and the password sealed. The
    password is returned once, to the phone that presents the handoff code.
    """

    account = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="enrolment_reveals"
    )
    code_hash = models.CharField(max_length=256, blank=True)
    password_encrypted = models.TextField(blank=True)
    revealed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]


class PhoneLock(UUIDPrimaryKeyModel, TimeStampedModel):
    """Signing in and unlocking with the phone's own lock (fingerprint, face, PIN, pattern or password).

    The phone makes a key pair in its secure hardware that only works after its lock is passed, for every single
    use; the server keeps the public half only. One per approved phone and app, so two people on one phone each have
    their own, and one never opens the other's. It never replaces the password for a very sensitive act.
    """

    account = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="phone_locks")
    device = models.ForeignKey(RegisteredDevice, on_delete=models.CASCADE, related_name="phone_locks")
    # "family" or "outsider": the app it was turned on in. A lock never signs in to the other app.
    app = models.CharField(max_length=16)
    public_key = models.CharField(max_length=200)  # "p256:<SubjectPublicKeyInfo, base64url>"
    # What the phone says about the key's hardware ("strongbox" or "hardware"); a claim, not proof.
    protection = models.CharField(max_length=16, blank=True)
    # A keyed hash of the account's password hash when the password was last given on this phone. A changed or reset
    # password no longer matches, whichever way it was changed.
    password_stamp = models.CharField(max_length=64)
    password_proved_at = models.DateTimeField(default=timezone.now)
    last_used_at = models.DateTimeField(null=True, blank=True)
    revoked_at = models.DateTimeField(null=True, blank=True)
    revoked_reason = models.CharField(max_length=80, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["device", "app"], condition=models.Q(revoked_at__isnull=True),
                                    name="one_live_phone_lock_per_device_and_app"),
        ]
        indexes = [models.Index(fields=["account", "revoked_at"])]