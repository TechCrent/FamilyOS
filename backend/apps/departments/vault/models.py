"""D12 Vault, Phase 2: personal vaults (ADR 0002; design docs/architecture/d12-vault-security-architecture.md).

Everything secret here is ciphertext produced on members' devices. The server
holds no key that opens any of it (ADR 0002 D1, D3). Each encrypted value is
stored as a base64 nonce + base64 ciphertext pair (XChaCha20-Poly1305, 24-byte
nonce), or as a libsodium sealed box for keys addressed to a person.

What the server can see: ids, owners, category, risk level, key versions,
timestamps and access events. Never titles, usernames, URLs, values or notes.
"""

from __future__ import annotations

from django.conf import settings
from django.db import models
from django.db.models.signals import post_delete
from django.dispatch import receiver

from apps.platform.common.models import TimeStampedModel, UUIDPrimaryKeyModel


class UserKeyset(UUIDPrimaryKeyModel, TimeStampedModel):
    """A person's vault key pair (design §5.2). The private key is stored only
    wrapped: by the passphrase key (Argon2id), by the recovery key, and per
    enrolled device. Vault setup is unfinished until the recovery kit is confirmed."""

    account = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="vault_keyset")
    public_key = models.CharField(max_length=64)  # X25519, base64
    kdf = models.JSONField(help_text="Argon2id parameters and salt: alg, salt, opslimit, memlimit.")
    passphrase_wrap_nonce = models.CharField(max_length=64)
    passphrase_wrap = models.CharField(max_length=128)
    recovery_wrap_nonce = models.CharField(max_length=64)
    recovery_wrap = models.CharField(max_length=128)
    recovery_confirmed_at = models.DateTimeField(null=True, blank=True)
    key_version = models.PositiveIntegerField(default=1)


class DeviceKeyWrap(UUIDPrimaryKeyModel, TimeStampedModel):
    """The private key wrapped by a key held in one device's secure storage.
    Deleted when the device is revoked (design §5.3)."""

    keyset = models.ForeignKey(UserKeyset, on_delete=models.CASCADE, related_name="device_wraps")
    device = models.ForeignKey("authn.RegisteredDevice", on_delete=models.CASCADE, related_name="vault_key_wraps")
    nonce = models.CharField(max_length=64)
    wrapped = models.CharField(max_length=128)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["keyset", "device"], name="uniq_device_key_wrap")]


class Vault(UUIDPrimaryKeyModel, TimeStampedModel):
    class Kind(models.TextChoices):
        PERSONAL = "personal", "Personal"
        # Family, business and organisational vaults arrive in Phase 3.

    id = models.UUIDField(primary_key=True, editable=False)  # chosen by the client (bound into ciphertexts)
    family_group = models.ForeignKey("families.FamilyGroup", on_delete=models.CASCADE, related_name="vaults")
    kind = models.CharField(max_length=16, choices=Kind.choices, default=Kind.PERSONAL)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="vaults_owned")
    name_nonce = models.CharField(max_length=64)
    name_ct = models.TextField()
    key_version = models.PositiveIntegerField(default=1)
    is_archived = models.BooleanField(default=False)
    # Someone who held this vault's key no longer should (vault review M1): the owner is asked
    # to change the key. Cleared by a rotation.
    rotation_due = models.BooleanField(default=False)


class VaultKeyCopy(UUIDPrimaryKeyModel, TimeStampedModel):
    """The vault key sealed to one person's public key. Holding a copy is what
    makes someone able to open the vault; server-side permissions alone can't."""

    class Role(models.TextChoices):
        OWNER = "owner", "Owner"
        # Inherited after an incapacity: can open, can't change.
        READER = "reader", "Read-only (inherited)"

    vault = models.ForeignKey(Vault, on_delete=models.CASCADE, related_name="key_copies")
    account = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="vault_key_copies")
    role = models.CharField(max_length=16, choices=Role.choices, default=Role.OWNER)
    key_version = models.PositiveIntegerField()
    sealed_key = models.CharField(max_length=128)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["vault", "account", "key_version"], name="uniq_vault_key_copy")
        ]


class Secret(TimeStampedModel):
    class Category(models.TextChoices):  # D12 §4, basic set for Phase 2
        LOGIN = "login", "Login"
        RECOVERY_CODES = "recovery_codes", "Recovery codes"
        API_KEY = "api_key", "API key"
        CARD = "card", "Payment card"
        BANK_ACCOUNT = "bank_account", "Bank or mobile-money account"
        WIFI = "wifi", "Wi-Fi"
        FILE = "file", "Files and pictures"
        IDENTITY = "identity", "Identity document"
        NOTE = "note", "Secure note"
        DIGITAL_ASSET = "digital_asset", "Digital asset (seed phrase, private key)"
        OTHER = "other", "Other"

    class Risk(models.TextChoices):
        NORMAL = "normal", "Normal"
        HIGH = "high", "High: re-authenticate to reveal"
        DIGITAL_ASSET = "digital_asset", "Digital asset: mobile app only, re-authenticate to reveal"

    id = models.UUIDField(primary_key=True, editable=False)  # chosen by the client (bound into ciphertexts)
    vault = models.ForeignKey(Vault, on_delete=models.CASCADE, related_name="secrets")
    category = models.CharField(max_length=24, choices=Category.choices, default=Category.LOGIN)
    risk = models.CharField(max_length=16, choices=Risk.choices, default=Risk.NORMAL)
    key_version = models.PositiveIntegerField()
    # Title and other labels, encrypted with the vault key: always sent to vault members.
    meta_nonce = models.CharField(max_length=64)
    meta_ct = models.TextField()
    # The item key, encrypted with the vault key; and the values, encrypted with the item key.
    # For high-risk secrets these two are withheld until each reveal (design §5.5).
    item_key_nonce = models.CharField(max_length=64)
    item_key_ct = models.CharField(max_length=128)
    payload_nonce = models.CharField(max_length=64)
    payload_ct = models.TextField()
    revision = models.PositiveIntegerField(default=1)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    is_archived = models.BooleanField(default=False, db_index=True)

    class Meta:
        ordering = ["created_at"]


def vault_file_upload_to(instance: "VaultFile", filename: str) -> str:
    # The name says nothing about the file: it's encrypted, and its real name is inside.
    return f"vault/{instance.vault_id}/{instance.id}.bin"


class VaultFile(TimeStampedModel):
    """A file or picture on a vault item.

    Encrypted on the phone in pieces with its own key; that key is wrapped with the vault key,
    and the file's name and type are encrypted with the file key. The server stores only
    ciphertext, and never serves it directly (D11 §22.1)."""

    id = models.UUIDField(primary_key=True, editable=False)  # chosen by the client (bound into ciphertexts)
    vault = models.ForeignKey(Vault, on_delete=models.CASCADE, related_name="files")
    secret = models.ForeignKey(Secret, on_delete=models.CASCADE, related_name="files")
    key_version = models.PositiveIntegerField()
    key_nonce = models.CharField(max_length=64)
    key_ct = models.CharField(max_length=128)
    meta_nonce = models.CharField(max_length=64)
    meta_ct = models.TextField()
    thumb_nonce = models.CharField(max_length=64, blank=True, default="")
    thumb_ct = models.TextField(blank=True, default="")
    blob = models.FileField(upload_to=vault_file_upload_to, max_length=200)
    # Encrypted size in bytes: what counts toward the storage limits.
    size = models.BigIntegerField()
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")

    class Meta:
        ordering = ["created_at"]


@receiver(post_delete, sender=VaultFile)
def _delete_vault_file_blob(sender, instance, **kwargs):
    # However the row goes (removed, or with its item or vault), its stored ciphertext goes too.
    if instance.blob:
        instance.blob.delete(save=False)


class VaultAccessEvent(UUIDPrimaryKeyModel, TimeStampedModel):
    """Access history (D12 §14). Never contains values. `source` says whether the
    server saw it happen or a client reported it (design §5.5)."""

    class Source(models.TextChoices):
        SERVER = "server", "Observed by the server"
        CLIENT = "client", "Reported by the app"

    vault = models.ForeignKey(Vault, null=True, on_delete=models.CASCADE, related_name="events")
    secret = models.ForeignKey(Secret, null=True, blank=True, on_delete=models.SET_NULL, related_name="events")
    account = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    session = models.ForeignKey("authn.AuthSession", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    device = models.ForeignKey("authn.RegisteredDevice", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    action = models.CharField(max_length=32)
    source = models.CharField(max_length=8, choices=Source.choices)
    result = models.CharField(max_length=16, default="ok")

    class Meta:
        ordering = ["-created_at"]


# ---- succession ------------------------------------------


class QuietKey(UUIDPrimaryKeyModel, TimeStampedModel):
    """A phone's own X25519 key, made silently at sign-in (§3a). The private half never
    leaves the phone. Every member has these, so having one reveals nothing; they let an
    owner seal a vault to a successor who hasn't been told and has no vault."""

    device = models.OneToOneField("authn.RegisteredDevice", on_delete=models.CASCADE, related_name="vault_quiet_key")
    public_key = models.CharField(max_length=64)


class SuccessionPlan(UUIDPrimaryKeyModel, TimeStampedModel):
    """An owner's successor line: one for all their vaults (vault empty), or one for a
    particular vault, which then takes precedence (§3)."""

    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="vault_succession_plans")
    vault = models.OneToOneField(Vault, null=True, blank=True, on_delete=models.CASCADE, related_name="succession_plan")
    waiting_hours = models.PositiveIntegerField(default=168)  # 7 days; 72 hours to 30 days

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["owner"], condition=models.Q(vault__isnull=True), name="one_default_succession_plan"),
        ]


class SuccessionEntry(UUIDPrimaryKeyModel, TimeStampedModel):
    """The 1st, 2nd or 3rd successor (position 0, 1, 2). They aren't told."""

    plan = models.ForeignKey(SuccessionPlan, on_delete=models.CASCADE, related_name="entries")
    successor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    position = models.PositiveSmallIntegerField()

    class Meta:
        ordering = ["position"]
        constraints = [
            models.UniqueConstraint(fields=["plan", "position"], name="succession_entry_position"),
            models.UniqueConstraint(fields=["plan", "successor"], name="succession_entry_successor"),
        ]


class SuccessionPackage(UUIDPrimaryKeyModel, TimeStampedModel):
    """A vault key sealed on the owner's phone to one of a successor's keys: a quiet key of
    one of their phones, or their own vault key. Kept apart from VaultKeyCopy so no
    ordinary key fetch can ever return one. Released only through SuccessionRelease."""

    class Target(models.TextChoices):
        QUIET = "quiet", "A phone's quiet key"
        KEYSET = "keyset", "Their vault key"

    vault = models.ForeignKey(Vault, on_delete=models.CASCADE, related_name="succession_packages")
    successor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    target = models.CharField(max_length=8, choices=Target.choices)
    quiet_key = models.ForeignKey(QuietKey, null=True, blank=True, on_delete=models.CASCADE, related_name="packages")
    sealed_to = models.CharField(max_length=64)  # the public key it was sealed to
    key_version = models.PositiveIntegerField()
    sealed_key = models.CharField(max_length=128)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["vault", "successor", "quiet_key"], condition=models.Q(target="quiet"),
                                    name="one_package_per_quiet_key"),
            models.UniqueConstraint(fields=["vault", "successor"], condition=models.Q(target="keyset"),
                                    name="one_package_per_keyset"),
        ]


class SuccessionRelease(UUIDPrimaryKeyModel, TimeStampedModel):
    """One vault passing on, after a confirmed death or incapacity (§5)."""

    class Status(models.TextChoices):
        WAITING = "waiting", "Waiting period"
        CANCELLED = "cancelled", "Cancelled by the owner"
        OFFERED = "offered", "Offered to a successor"
        ACCEPTED = "accepted", "Accepted, being opened"
        CLAIMED = "claimed", "Opened by the successor"
        OWNED = "owned", "Ownership passed"
        EXHAUSTED = "exhausted", "No successor could take it"
        ENDED = "ended", "Ended: the owner recovered"

    vault = models.ForeignKey(Vault, on_delete=models.CASCADE, related_name="succession_releases")
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    report = models.ForeignKey("families.LifeStatusReport", on_delete=models.PROTECT, related_name="+")
    kind = models.CharField(max_length=16)  # deceased or incapacitated
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.WAITING, db_index=True)
    waiting_until = models.DateTimeField()
    successor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    offered_at = models.DateTimeField(null=True, blank=True)
    offer_expires_at = models.DateTimeField(null=True, blank=True)
    passed_over = models.JSONField(default=list, blank=True)  # successor account ids who declined, timed out or couldn't
    accepted_at = models.DateTimeField(null=True, blank=True)
    ownership_at = models.DateTimeField(null=True, blank=True)
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    reviewed_at = models.DateTimeField(null=True, blank=True)
    review_note = models.TextField(blank=True)

    class Meta:
        ordering = ["-created_at"]
