"""D12 Vault Phase 2 services: the server side of end-to-end encrypted vaults.

The server's job (design §9) is the first of two gates: deciding who may fetch
which ciphertext and wrapped keys, and when. The second gate, holding a key
that opens it, is on the device. Nothing here can decrypt anything.

Inputs are checked strictly: only known fields are accepted, and every blob
must be base64 of the exact size its construction produces, so a client bug
can't quietly store a plaintext value (design §11 checklist).
"""

from __future__ import annotations

import base64
import binascii
import math
import uuid

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.db.models import Sum
from django.utils import timezone

from apps.platform.audit.services import record_audit
from apps.platform.authz.services import has_active_membership
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError

from .models import DeviceKeyWrap, Secret, UserKeyset, Vault, VaultAccessEvent, VaultFile, VaultKeyCopy

NONCE_BYTES = 24  # XChaCha20-Poly1305
TAG_BYTES = 16
KEY_BYTES = 32
SEAL_OVERHEAD = 48  # crypto_box_seal: ephemeral public key (32) + MAC (16)
MIN_OPSLIMIT = 3
MIN_MEMLIMIT = 64 * 1024 * 1024
MAX_META_BYTES = 4 * 1024
MAX_PAYLOAD_BYTES = 64 * 1024
# A vault's encrypted label: its name, plus its tags when it has any.
MAX_LABEL_BYTES = TAG_BYTES + 1024
MOBILE_PLATFORMS = {"ios", "android"}
MAX_ACTIVE_VAULTS = 20


def step_up_seconds() -> int:
    return int(getattr(settings, "VAULT_STEP_UP_SECONDS", 300))


def test_data_only() -> bool:
    """ADR 0002 D7: until the independent review signs off, vaults are for test data."""
    return not bool(getattr(settings, "VAULT_REVIEW_SIGNED_OFF", False))


# ---- strict input checking -----------------------------------------------------------


def strict(data: dict, allowed: set[str], required: set[str] | None = None) -> dict:
    unknown = set(data) - allowed
    if unknown:
        raise ValidationPlatformError(
            f"Unexpected fields: {', '.join(sorted(unknown))}. The vault accepts only encrypted data."
        )
    missing = (required or set()) - {k for k, v in data.items() if v not in (None, "")}
    if missing:
        raise ValidationPlatformError(f"Missing fields: {', '.join(sorted(missing))}.")
    return data


def _b64(value, label: str, *, exact: int | None = None, max_len: int | None = None, min_len: int = 1) -> str:
    if not isinstance(value, str):
        raise ValidationPlatformError(f"{label} must be base64 text.")
    try:
        raw = base64.b64decode(value, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ValidationPlatformError(f"{label} is not valid base64.") from exc
    if exact is not None and len(raw) != exact:
        raise ValidationPlatformError(f"{label} has the wrong size.")
    if len(raw) < min_len or (max_len is not None and len(raw) > max_len):
        raise ValidationPlatformError(f"{label} has the wrong size.")
    return value


def _nonce(value, label):
    return _b64(value, label, exact=NONCE_BYTES)


def _uuid(value, label) -> uuid.UUID:
    try:
        return uuid.UUID(str(value))
    except (ValueError, TypeError, AttributeError) as exc:
        raise ValidationPlatformError(f"{label} must be a UUID.") from exc


def _event(*, request, account, action, source, vault=None, secret=None, result="ok"):
    session = getattr(request, "auth_session", None) if request is not None else None
    VaultAccessEvent.objects.create(
        vault=vault, secret=secret, account=account, session=session,
        device=getattr(session, "device", None), action=action, source=source, result=result,
    )


def _audit(account, action, summary, vault=None, secret=None, family_group=None):
    # Identifiers and actions only, never values (D12 §14.2).
    record_audit(
        department="D12", action=action, summary=summary, actor=account,
        family_group=family_group or (vault.family_group if vault else None),
        object_type="Secret" if secret else ("Vault" if vault else "UserKeyset"),
        object_id=str(secret.id if secret else (vault.id if vault else account.id)),
    )


# ---- key set -------------------------------------------------------------------------------

KEYSET_FIELDS = {
    "public_key", "kdf", "passphrase_wrap_nonce", "passphrase_wrap", "recovery_wrap_nonce", "recovery_wrap",
}


def _check_kdf(kdf) -> dict:
    if not isinstance(kdf, dict):
        raise ValidationPlatformError("kdf must be an object.")
    strict(kdf, {"alg", "salt", "opslimit", "memlimit"}, {"alg", "salt", "opslimit", "memlimit"})
    if kdf["alg"] != "argon2id13":
        raise ValidationPlatformError("Only Argon2id is accepted.")
    _b64(kdf["salt"], "kdf.salt", exact=16)
    try:
        ops, mem = int(kdf["opslimit"]), int(kdf["memlimit"])
    except (TypeError, ValueError) as exc:
        raise ValidationPlatformError("kdf limits must be numbers.") from exc
    if ops < MIN_OPSLIMIT or mem < MIN_MEMLIMIT:
        raise ValidationPlatformError("Argon2id parameters are below the minimum (3 passes, 64 MiB).")
    return {"alg": "argon2id13", "salt": kdf["salt"], "opslimit": ops, "memlimit": mem}


def create_keyset(*, request, account, data: dict) -> UserKeyset:
    strict(data, KEYSET_FIELDS, KEYSET_FIELDS)
    if UserKeyset.objects.filter(account=account).exists():
        raise ValidationPlatformError("Your vault keys already exist.")
    wrapped_len = KEY_BYTES + TAG_BYTES
    try:
        keyset = UserKeyset.objects.create(
            account=account,
            public_key=_b64(data["public_key"], "public_key", exact=KEY_BYTES),
            kdf=_check_kdf(data["kdf"]),
            passphrase_wrap_nonce=_nonce(data["passphrase_wrap_nonce"], "passphrase_wrap_nonce"),
            passphrase_wrap=_b64(data["passphrase_wrap"], "passphrase_wrap", exact=wrapped_len),
            recovery_wrap_nonce=_nonce(data["recovery_wrap_nonce"], "recovery_wrap_nonce"),
            recovery_wrap=_b64(data["recovery_wrap"], "recovery_wrap", exact=wrapped_len),
        )
    except IntegrityError as exc:
        raise ValidationPlatformError("Your vault keys already exist.") from exc
    _event(request=request, account=account, action="keyset_created", source=VaultAccessEvent.Source.SERVER)
    _audit(account, "vault.keyset_created", "Vault keys created (recovery kit not yet confirmed)")
    return keyset


def get_keyset(account) -> UserKeyset:
    keyset = UserKeyset.objects.filter(account=account).first()
    if keyset is None:
        raise ValidationPlatformError("Set up your vault first.")
    return keyset


def confirm_recovery_kit(*, request, account) -> UserKeyset:
    keyset = get_keyset(account)
    if keyset.recovery_confirmed_at is None:
        keyset.recovery_confirmed_at = timezone.now()
        keyset.save(update_fields=["recovery_confirmed_at", "updated_at"])
        _event(request=request, account=account, action="recovery_kit_confirmed", source=VaultAccessEvent.Source.SERVER)
        _audit(account, "vault.recovery_kit_confirmed", "Vault recovery kit confirmed")
    return keyset


def change_passphrase(*, request, account, data: dict) -> UserKeyset:
    """Replace the passphrase-wrapped copy of the private key, e.g. after
    unlocking with the recovery kit. Needs a recent step-up, so a stolen
    session can't overwrite it (design §5.5). The recovery copy is untouched."""
    fields = {"kdf", "passphrase_wrap_nonce", "passphrase_wrap"}
    strict(data, fields, fields)
    session = getattr(request, "auth_session", None)
    if session is None or not session.has_recent_step_up(step_up_seconds()):
        raise PermissionDeniedError("Re-authenticate to change your vault passphrase.")
    keyset = get_keyset(account)
    keyset.kdf = _check_kdf(data["kdf"])
    keyset.passphrase_wrap_nonce = _nonce(data["passphrase_wrap_nonce"], "passphrase_wrap_nonce")
    keyset.passphrase_wrap = _b64(data["passphrase_wrap"], "passphrase_wrap", exact=KEY_BYTES + TAG_BYTES)
    keyset.save(update_fields=["kdf", "passphrase_wrap_nonce", "passphrase_wrap", "updated_at"])
    _event(request=request, account=account, action="passphrase_changed", source=VaultAccessEvent.Source.SERVER)
    _audit(account, "vault.passphrase_changed", "Vault passphrase changed")
    return keyset


def replace_recovery_key(*, request, account, data: dict) -> UserKeyset:
    """Issue a new recovery kit (the old one stops working). Once a kit has been
    confirmed this changes a recovery arrangement, so it needs a recent step-up
    (D12 §7.3). Either way the new kit must be confirmed again."""
    fields = {"recovery_wrap_nonce", "recovery_wrap"}
    strict(data, fields, fields)
    keyset = get_keyset(account)
    session = getattr(request, "auth_session", None)
    if keyset.recovery_confirmed_at is not None and (
        session is None or not session.has_recent_step_up(step_up_seconds())
    ):
        raise PermissionDeniedError("Re-authenticate to replace your recovery kit.")
    keyset.recovery_wrap_nonce = _nonce(data["recovery_wrap_nonce"], "recovery_wrap_nonce")
    keyset.recovery_wrap = _b64(data["recovery_wrap"], "recovery_wrap", exact=KEY_BYTES + TAG_BYTES)
    keyset.recovery_confirmed_at = None
    keyset.save(update_fields=["recovery_wrap_nonce", "recovery_wrap", "recovery_confirmed_at", "updated_at"])
    _event(request=request, account=account, action="recovery_kit_replaced", source=VaultAccessEvent.Source.SERVER)
    _audit(account, "vault.recovery_kit_replaced", "Vault recovery kit replaced (needs confirming)")
    return keyset


def _current_device(request, account):
    session = getattr(request, "auth_session", None)
    device = getattr(session, "device", None)
    from apps.platform.authn.models import RegisteredDevice

    if device is None or device.account_id != account.id or device.status != RegisteredDevice.Status.AUTHORISED:
        raise PermissionDeniedError("Use an authorised device.")
    return device


def save_device_wrap(*, request, account, data: dict) -> DeviceKeyWrap:
    """Let this device unlock with its own key (from OS secure storage) instead
    of the passphrase. Only ever for the device making the request."""
    strict(data, {"nonce", "wrapped"}, {"nonce", "wrapped"})
    keyset = get_keyset(account)
    device = _current_device(request, account)
    wrap, _ = DeviceKeyWrap.objects.update_or_create(
        keyset=keyset, device=device,
        defaults={"nonce": _nonce(data["nonce"], "nonce"), "wrapped": _b64(data["wrapped"], "wrapped", exact=KEY_BYTES + TAG_BYTES)},
    )
    _event(request=request, account=account, action="device_unlock_enabled", source=VaultAccessEvent.Source.SERVER)
    return wrap


def device_wrap_for(request, account):
    session = getattr(request, "auth_session", None)
    device = getattr(session, "device", None)
    if device is None:
        return None
    return DeviceKeyWrap.objects.filter(keyset__account=account, device=device).first()


def forget_device(*, account, device) -> int:
    """On device revocation: that device can no longer unlock vaults (design §5.3)."""
    deleted, _ = DeviceKeyWrap.objects.filter(keyset__account=account, device=device).delete()
    from .succession import forget_quiet_key

    forget_quiet_key(device)  # packages sealed to this phone can't be opened any more
    if deleted:
        VaultAccessEvent.objects.create(
            account=account, device=device, action="device_unlock_removed", source=VaultAccessEvent.Source.SERVER
        )
    return deleted


# ---- vaults --------------------------------------------------------------------------------


def _member_copy(account, vault):
    return VaultKeyCopy.objects.filter(vault=vault, account=account, key_version=vault.key_version).first()


def my_vaults(*, account, family_group, include_archived=False):
    if not has_active_membership(person=account.person, family_group=family_group):
        return []
    copies = VaultKeyCopy.objects.filter(
        account=account, vault__family_group=family_group
    ).select_related("vault")
    out = []
    for copy in copies:
        vault = copy.vault
        if copy.key_version != vault.key_version or (vault.is_archived and not include_archived):
            continue
        out.append((vault, copy))
    return out


def require_owner_copy(copy) -> None:
    """An inherited read-only copy can open the vault but not change it."""
    if copy.role != VaultKeyCopy.Role.OWNER:
        raise PermissionDeniedError("This inherited vault is read-only.")


def get_vault(*, account, vault_id, family_group):
    """A vault this account holds the current key for. Anything else is 'not found'.
    Family administrators and every permission give nothing here (§24 rule 2)."""
    try:
        vault = Vault.objects.get(id=vault_id, family_group=family_group)
    except (Vault.DoesNotExist, ValueError, ValidationPlatformError) as exc:
        raise PermissionDeniedError("Vault not found.") from exc
    if not has_active_membership(person=account.person, family_group=family_group):
        raise PermissionDeniedError("Vault not found.")
    copy = _member_copy(account, vault)
    if copy is None:
        raise PermissionDeniedError("Vault not found.")
    return vault, copy


VAULT_FIELDS = {"id", "name_nonce", "name_ct", "sealed_key"}


def create_personal_vault(*, request, account, family_group, data: dict) -> tuple[Vault, VaultKeyCopy]:
    strict(data, VAULT_FIELDS, VAULT_FIELDS)
    if not has_active_membership(person=account.person, family_group=family_group):
        raise PermissionDeniedError("You are not a member of this family group.")
    keyset = get_keyset(account)
    if keyset.recovery_confirmed_at is None:
        raise ValidationPlatformError("Confirm your recovery kit before creating a vault.")
    if Vault.objects.filter(owner=account, family_group=family_group, is_archived=False).count() >= MAX_ACTIVE_VAULTS:
        raise ValidationPlatformError(f"You can have up to {MAX_ACTIVE_VAULTS} vaults. Archive one you no longer use.")
    vault_id = _uuid(data["id"], "id")
    if Vault.objects.filter(id=vault_id).exists():
        raise ValidationPlatformError("That vault id is already in use.")
    with transaction.atomic():
        vault = Vault.objects.create(
            id=vault_id, family_group=family_group, owner=account,
            name_nonce=_nonce(data["name_nonce"], "name_nonce"),
            name_ct=_b64(data["name_ct"], "name_ct", min_len=TAG_BYTES + 1, max_len=MAX_LABEL_BYTES),
        )
        copy = VaultKeyCopy.objects.create(
            vault=vault, account=account, role=VaultKeyCopy.Role.OWNER, key_version=vault.key_version,
            sealed_key=_b64(data["sealed_key"], "sealed_key", exact=KEY_BYTES + SEAL_OVERHEAD),
        )
    _event(request=request, account=account, vault=vault, action="vault_created", source=VaultAccessEvent.Source.SERVER)
    _audit(account, "vault.created", "Vault created", vault=vault)
    return vault, copy


def _require_vault_step_up(request, what: str) -> None:
    session = getattr(request, "auth_session", None)
    if session is None or not session.has_recent_step_up(step_up_seconds()):
        raise PermissionDeniedError(f"Re-authenticate to {what}.")


RENAME_FIELDS = {"name_nonce", "name_ct"}


def rename_vault(*, request, account, vault, copy, data: dict) -> Vault:
    """A new name, encrypted on the owner's phone with the vault key (the server never sees it).
    Owner only, after a recent step-up."""
    strict(data, RENAME_FIELDS, RENAME_FIELDS)
    require_owner_copy(copy)
    _require_vault_step_up(request, "rename a vault")
    vault.name_nonce = _nonce(data["name_nonce"], "name_nonce")
    vault.name_ct = _b64(data["name_ct"], "name_ct", min_len=TAG_BYTES + 1, max_len=MAX_LABEL_BYTES)
    vault.save(update_fields=["name_nonce", "name_ct", "updated_at"])
    _event(request=request, account=account, vault=vault, action="vault_renamed", source=VaultAccessEvent.Source.SERVER)
    _audit(account, "vault.renamed", "Vault renamed", vault=vault)
    return vault


def set_vault_archived(*, request, account, vault, copy, archived: bool) -> Vault:
    """Archive (hide) or restore a vault. Owner only, after a recent step-up. An archived vault isn't passed
    on by succession, so its sealed packages are removed; restoring it reseals them at the next unlock."""
    require_owner_copy(copy)
    _require_vault_step_up(request, "archive or restore a vault")
    if archived == vault.is_archived:
        return vault
    if archived:
        others = Vault.objects.filter(owner=account, family_group=vault.family_group, is_archived=False).exclude(id=vault.id)
        if not others.exists():
            raise ValidationPlatformError("Keep at least one vault. Make another before archiving this one.")
    elif Vault.objects.filter(owner=account, family_group=vault.family_group, is_archived=False).count() >= MAX_ACTIVE_VAULTS:
        raise ValidationPlatformError(f"You can have up to {MAX_ACTIVE_VAULTS} vaults. Archive one first.")
    from .models import SuccessionPackage, SuccessionRelease
    from .succession import LIVE

    if SuccessionRelease.objects.filter(vault=vault, status__in=LIVE).exists():
        raise ValidationPlatformError("A succession for this vault is under way. It can't be archived or restored now.")
    with transaction.atomic():
        vault.is_archived = archived
        vault.save(update_fields=["is_archived", "updated_at"])
        if archived:
            SuccessionPackage.objects.filter(vault=vault).delete()
    action = "vault_archived" if archived else "vault_restored"
    _event(request=request, account=account, vault=vault, action=action, source=VaultAccessEvent.Source.SERVER)
    _audit(account, f"vault.{'archived' if archived else 'restored'}", f"Vault {'archived' if archived else 'restored'}", vault=vault)
    return vault


# ---- secrets -------------------------------------------------------------------------------

SECRET_CREATE_FIELDS = {
    "id", "category", "risk", "key_version", "meta_nonce", "meta_ct",
    "item_key_nonce", "item_key_ct", "payload_nonce", "payload_ct",
}
SECRET_UPDATE_FIELDS = SECRET_CREATE_FIELDS - {"id"} | {"revision"}
WITHHELD = {Secret.Risk.HIGH, Secret.Risk.DIGITAL_ASSET}


def _check_secret_blobs(data: dict, vault: Vault):
    if int(data["key_version"]) != vault.key_version:
        raise ValidationPlatformError("Encrypt with the vault's current key.")
    try:
        category = Secret.Category(data["category"]).value
        risk = Secret.Risk(data["risk"]).value
    except ValueError as exc:
        raise ValidationPlatformError("Unknown category or risk level.") from exc
    if category == Secret.Category.DIGITAL_ASSET and risk != Secret.Risk.DIGITAL_ASSET:
        # Seed phrases and private keys always get the strongest protection (§17.1).
        raise ValidationPlatformError("Digital-asset secrets must use the digital-asset risk level.")
    return {
        "category": category,
        "risk": risk,
        "meta_nonce": _nonce(data["meta_nonce"], "meta_nonce"),
        "meta_ct": _b64(data["meta_ct"], "meta_ct", min_len=TAG_BYTES + 1, max_len=MAX_META_BYTES),
        "item_key_nonce": _nonce(data["item_key_nonce"], "item_key_nonce"),
        "item_key_ct": _b64(data["item_key_ct"], "item_key_ct", exact=KEY_BYTES + TAG_BYTES),
        "payload_nonce": _nonce(data["payload_nonce"], "payload_nonce"),
        "payload_ct": _b64(data["payload_ct"], "payload_ct", min_len=TAG_BYTES + 1, max_len=MAX_PAYLOAD_BYTES),
    }


def list_secrets(*, vault, include_archived=False):
    qs = vault.secrets.all()
    if not include_archived:
        qs = qs.filter(is_archived=False)
    return list(qs)


def create_secret(*, request, account, vault, data: dict) -> Secret:
    strict(data, SECRET_CREATE_FIELDS, SECRET_CREATE_FIELDS)
    secret_id = _uuid(data["id"], "id")
    fields = _check_secret_blobs(data, vault)
    if Secret.objects.filter(id=secret_id).exists():
        raise ValidationPlatformError("That secret id is already in use.")
    secret = Secret.objects.create(
        id=secret_id, vault=vault, key_version=vault.key_version, created_by=account, updated_by=account, **fields
    )
    _event(request=request, account=account, vault=vault, secret=secret, action="secret_created", source=VaultAccessEvent.Source.SERVER)
    _audit(account, "vault.secret_created", f"Secret added ({secret.get_category_display()})", vault=vault, secret=secret)
    return secret


def get_secret(*, vault, secret_id) -> Secret:
    try:
        return vault.secrets.get(id=secret_id)
    except (Secret.DoesNotExist, ValueError, ValidationPlatformError) as exc:
        raise PermissionDeniedError("Secret not found.") from exc


def update_secret(*, request, account, vault, secret, data: dict) -> Secret:
    strict(data, SECRET_UPDATE_FIELDS, SECRET_UPDATE_FIELDS)
    if secret.is_archived:
        raise ValidationPlatformError("Restore this secret before changing it.")
    if int(data["revision"]) != secret.revision:
        # Someone else saved first; the client must reload rather than overwrite.
        raise ValidationPlatformError("This secret changed since you opened it. Reload and try again.")
    if secret.risk in WITHHELD:
        _require_reveal_rights(request, secret)
    for field, value in _check_secret_blobs(data, vault).items():
        setattr(secret, field, value)
    secret.key_version = vault.key_version
    secret.revision += 1
    secret.updated_by = account
    secret.save()
    _event(request=request, account=account, vault=vault, secret=secret, action="secret_updated", source=VaultAccessEvent.Source.SERVER)
    _audit(account, "vault.secret_updated", "Secret changed", vault=vault, secret=secret)
    return secret


def set_secret_archived(*, request, account, vault, secret, archived: bool) -> Secret:
    secret.is_archived = archived
    secret.save(update_fields=["is_archived", "updated_at"])
    verb = "archived" if archived else "restored"
    _event(request=request, account=account, vault=vault, secret=secret, action=f"secret_{verb}", source=VaultAccessEvent.Source.SERVER)
    _audit(account, f"vault.secret_{verb}", f"Secret {verb}", vault=vault, secret=secret)
    return secret


def _require_reveal_rights(request, secret):
    session = getattr(request, "auth_session", None)
    if session is None or not session.has_recent_step_up(step_up_seconds()):
        raise PermissionDeniedError("Re-authenticate to reveal this secret.")
    if secret.risk == Secret.Risk.DIGITAL_ASSET:
        device = getattr(session, "device", None)
        # ADR 0002 D5: seed phrases and private keys only in the mobile app.
        if device is None or (device.platform or "").lower() not in MOBILE_PLATFORMS:
            raise PermissionDeniedError("Digital-asset secrets can be revealed only in the mobile app.")


def reveal_high_risk(*, request, account, vault, secret) -> Secret:
    """Release a high-risk secret's item key and values for one reveal. The
    server sees each one, so this audit record is reliable (design §5.5)."""
    if secret.risk not in WITHHELD:
        raise ValidationPlatformError("This secret is not high-risk; it comes with the vault.")
    try:
        _require_reveal_rights(request, secret)
    except PermissionDeniedError:
        _event(request=request, account=account, vault=vault, secret=secret, action="reveal", source=VaultAccessEvent.Source.SERVER, result="refused")
        raise
    _event(request=request, account=account, vault=vault, secret=secret, action="reveal", source=VaultAccessEvent.Source.SERVER)
    _audit(account, "vault.secret_revealed", "High-risk secret released for reveal", vault=vault, secret=secret)
    return secret


# ---- key rotation (vault review M1, design §5.3) --------------------------------------------


def _require_rotation_rights(request, vault, copy):
    require_owner_copy(copy)
    session = getattr(request, "auth_session", None)
    if session is None or not session.has_recent_step_up(step_up_seconds()):
        raise PermissionDeniedError("Re-authenticate to change this vault's key.")
    if vault.secrets.filter(risk=Secret.Risk.DIGITAL_ASSET).exists():
        device = getattr(session, "device", None)
        if device is None or (device.platform or "").lower() not in MOBILE_PLATFORMS:
            raise PermissionDeniedError("This vault holds digital assets: change its key in the mobile app.")
    from .models import SuccessionRelease
    from .succession import LIVE

    if SuccessionRelease.objects.filter(vault=vault, status__in=LIVE).exists():
        raise ValidationPlatformError("A succession for this vault is under way. Cancel it before changing the key.")


def _readers(vault):
    """Read-only holders of the current key, with the public key a new copy would be sealed to.
    The phone checks these keys itself before sealing (review H1)."""
    out = []
    for c in vault.key_copies.filter(key_version=vault.key_version, role=VaultKeyCopy.Role.READER).select_related("account__person"):
        keyset = UserKeyset.objects.filter(account=c.account).first()
        if keyset is None:
            continue
        person = c.account.person
        out.append({"account_id": str(c.account_id), "name": person.display_name if person else c.account.username,
                    "public_key": keyset.public_key})
    return out


def rotation_material(*, request, account, vault, copy):
    """Everything the owner's phone needs to re-encrypt: every secret with its item key."""
    _require_rotation_rights(request, vault, copy)
    _event(request=request, account=account, vault=vault, action="rotation_started", source=VaultAccessEvent.Source.SERVER)
    return {"key_version": vault.key_version, "secrets": list(vault.secrets.all()), "readers": _readers(vault),
            "files": list(vault.files.all())}


ROTATE_FIELDS = {"key_version", "name_nonce", "name_ct", "sealed_key", "readers", "secrets", "files"}
ROTATE_REQUIRED = ROTATE_FIELDS - {"files"}  # a vault without files may leave it out
ROTATED_FILE_FIELDS = {"id", "key_nonce", "key_ct"}
ROTATED_SECRET_FIELDS = {"id", "meta_nonce", "meta_ct", "item_key_nonce", "item_key_ct"}


def rotate_vault(*, request, account, vault, copy, data: dict) -> Vault:
    strict(data, ROTATE_FIELDS, ROTATE_REQUIRED)
    with transaction.atomic():
        vault = Vault.objects.select_for_update().get(id=vault.id)
        _require_rotation_rights(request, vault, copy)
        new_version = int(data["key_version"])
        if new_version != vault.key_version + 1:
            raise ValidationPlatformError("This vault's key changed since you started. Unlock it again and retry.")

        secrets_in = data["secrets"] if isinstance(data["secrets"], list) else None
        if secrets_in is None:
            raise ValidationPlatformError("secrets must be a list.")
        by_id = {}
        for item in secrets_in:
            if not isinstance(item, dict):
                raise ValidationPlatformError("Each secret must be an object.")
            strict(item, ROTATED_SECRET_FIELDS, ROTATED_SECRET_FIELDS)
            by_id[str(_uuid(item["id"], "secrets.id"))] = item
        current = {str(s.id): s for s in vault.secrets.select_for_update()}
        if set(by_id) != set(current):
            # Half a rotation would leave secrets only the old key can open.
            raise ValidationPlatformError("Every secret in the vault must be re-encrypted, and nothing else.")

        files_in = data.get("files", [])
        if not isinstance(files_in, list):
            raise ValidationPlatformError("files must be a list.")
        file_wraps = {}
        for item in files_in:
            if not isinstance(item, dict):
                raise ValidationPlatformError("Each file must be an object.")
            strict(item, ROTATED_FILE_FIELDS, ROTATED_FILE_FIELDS)
            file_wraps[str(_uuid(item["id"], "files.id"))] = item
        current_files = {str(f.id): f for f in vault.files.select_for_update()}
        if set(file_wraps) != set(current_files):
            raise ValidationPlatformError("Every file's key in the vault must be re-wrapped, and nothing else.")

        allowed_readers = {r["account_id"] for r in _readers(vault)}
        readers_in = data["readers"] if isinstance(data["readers"], list) else None
        if readers_in is None:
            raise ValidationPlatformError("readers must be a list.")
        readers = {}
        for item in readers_in:
            if not isinstance(item, dict):
                raise ValidationPlatformError("Each reader must be an object.")
            strict(item, {"account_id", "sealed_key"}, {"account_id", "sealed_key"})
            rid = str(_uuid(item["account_id"], "readers.account_id"))
            if rid not in allowed_readers:
                raise ValidationPlatformError("Only someone who already reads this vault can keep a copy.")
            readers[rid] = _b64(item["sealed_key"], "readers.sealed_key", exact=KEY_BYTES + SEAL_OVERHEAD)

        name_nonce = _nonce(data["name_nonce"], "name_nonce")
        name_ct = _b64(data["name_ct"], "name_ct", min_len=TAG_BYTES + 1, max_len=MAX_LABEL_BYTES)
        sealed_key = _b64(data["sealed_key"], "sealed_key", exact=KEY_BYTES + SEAL_OVERHEAD)

        for sid, item in by_id.items():
            s = current[sid]
            s.meta_nonce = _nonce(item["meta_nonce"], "meta_nonce")
            s.meta_ct = _b64(item["meta_ct"], "meta_ct", min_len=TAG_BYTES + 1, max_len=MAX_META_BYTES)
            s.item_key_nonce = _nonce(item["item_key_nonce"], "item_key_nonce")
            s.item_key_ct = _b64(item["item_key_ct"], "item_key_ct", exact=KEY_BYTES + TAG_BYTES)
            s.key_version = new_version
            s.save(update_fields=["meta_nonce", "meta_ct", "item_key_nonce", "item_key_ct", "key_version", "updated_at"])

        for fid, item in file_wraps.items():
            f = current_files[fid]
            f.key_nonce = _nonce(item["key_nonce"], "files.key_nonce")
            f.key_ct = _b64(item["key_ct"], "files.key_ct", exact=KEY_BYTES + TAG_BYTES)
            f.key_version = new_version
            f.save(update_fields=["key_nonce", "key_ct", "key_version", "updated_at"])

        dropped = VaultKeyCopy.objects.filter(vault=vault, role=VaultKeyCopy.Role.READER).exclude(account_id__in=readers.keys())
        dropped_count = dropped.values("account_id").distinct().count()
        # Every old copy goes: they open only the old key.
        VaultKeyCopy.objects.filter(vault=vault).delete()
        VaultKeyCopy.objects.create(vault=vault, account=account, role=VaultKeyCopy.Role.OWNER,
                                    key_version=new_version, sealed_key=sealed_key)
        for rid, sk in readers.items():
            VaultKeyCopy.objects.create(vault=vault, account_id=rid, role=VaultKeyCopy.Role.READER,
                                        key_version=new_version, sealed_key=sk)
        from .models import SuccessionPackage

        # Packages sealed the old key: the owner's phone reseals the new one (after its key checks).
        SuccessionPackage.objects.filter(vault=vault).delete()
        vault.name_nonce, vault.name_ct = name_nonce, name_ct
        vault.key_version = new_version
        vault.rotation_due = False
        vault.save(update_fields=["name_nonce", "name_ct", "key_version", "rotation_due", "updated_at"])
    _event(request=request, account=account, vault=vault, action="key_rotated", source=VaultAccessEvent.Source.SERVER)
    _audit(account, "vault.key_rotated",
           f"Vault key changed (version {new_version}); {len(readers)} read-only copies kept, {dropped_count} removed", vault=vault)
    return vault


# ---- files and pictures ------------------------

FILE_CHUNK = 256 * 1024
FILE_CHUNK_OVERHEAD = 24 + TAG_BYTES  # each piece: its nonce, then ciphertext and tag
MAX_THUMB_BYTES = 64 * 1024
MB = 1024 * 1024
FILE_FIELDS = {"id", "key_version", "key_nonce", "key_ct", "meta_nonce", "meta_ct", "thumb_nonce", "thumb_ct"}
FILE_REQUIRED = FILE_FIELDS - {"thumb_nonce", "thumb_ct"}


def encrypted_size(plain: int) -> int:
    return plain + max(1, math.ceil(plain / FILE_CHUNK)) * FILE_CHUNK_OVERHEAD


def _used(qs) -> int:
    return qs.aggregate(total=Sum("size"))["total"] or 0


def storage_usage(vault) -> dict:
    """Encrypted bytes used in this vault and across all of its owner's vaults, with the limits."""
    return {
        "vault_bytes": _used(VaultFile.objects.filter(vault=vault)),
        "vault_limit": settings.VAULT_MAX_VAULT_MB * MB,
        "person_bytes": _used(VaultFile.objects.filter(vault__owner_id=vault.owner_id)),
        "person_limit": settings.VAULT_MAX_PERSON_MB * MB,
        "file_limit": settings.VAULT_MAX_FILE_MB * MB,
    }


def _may_open_files(request, secret) -> bool:
    if secret.risk not in WITHHELD:
        return True
    try:
        _require_reveal_rights(request, secret)
    except PermissionDeniedError:
        return False
    return True


def list_files(*, request, secret):
    """An item's files. For a high-risk item their keys come only after confirming it's you."""
    return list(secret.files.all()), _may_open_files(request, secret)


def add_file(*, request, account, vault, secret, data: dict, blob) -> VaultFile:
    strict(data, FILE_FIELDS, FILE_REQUIRED)
    if blob is None:
        raise ValidationPlatformError("Attach the encrypted file.")
    if secret.is_archived:
        raise ValidationPlatformError("Restore this item before adding files.")
    if secret.risk in WITHHELD:
        _require_reveal_rights(request, secret)
    if int(data["key_version"]) != vault.key_version:
        raise ValidationPlatformError("Encrypt with the vault's current key.")
    file_id = _uuid(data["id"], "id")
    size = int(blob.size or 0)
    limits = storage_usage(vault)
    if size < FILE_CHUNK_OVERHEAD:
        raise ValidationPlatformError("That isn't an encrypted vault file.")
    if size > encrypted_size(limits["file_limit"]):
        raise ValidationPlatformError(f"Files can be up to {settings.VAULT_MAX_FILE_MB} MB.")
    thumb_nonce = data.get("thumb_nonce") or ""
    thumb_ct = data.get("thumb_ct") or ""
    if bool(thumb_nonce) != bool(thumb_ct):
        raise ValidationPlatformError("A thumbnail needs both its nonce and ciphertext.")
    fields = {
        "key_nonce": _nonce(data["key_nonce"], "key_nonce"),
        "key_ct": _b64(data["key_ct"], "key_ct", exact=KEY_BYTES + TAG_BYTES),
        "meta_nonce": _nonce(data["meta_nonce"], "meta_nonce"),
        "meta_ct": _b64(data["meta_ct"], "meta_ct", min_len=TAG_BYTES + 1, max_len=MAX_META_BYTES),
        "thumb_nonce": _nonce(thumb_nonce, "thumb_nonce") if thumb_nonce else "",
        "thumb_ct": _b64(thumb_ct, "thumb_ct", min_len=TAG_BYTES + 1, max_len=MAX_THUMB_BYTES) if thumb_ct else "",
    }
    with transaction.atomic():
        # One upload at a time per owner, so two at once can't both slip under a limit.
        get_user_model().objects.select_for_update().filter(pk=vault.owner_id).first()
        if VaultFile.objects.filter(id=file_id).exists():
            raise ValidationPlatformError("That file id is already in use.")
        usage = storage_usage(vault)
        if usage["vault_bytes"] + size > usage["vault_limit"]:
            raise ValidationPlatformError("This vault is full. Remove files you no longer need, or use another vault.")
        if usage["person_bytes"] + size > usage["person_limit"]:
            raise ValidationPlatformError("Your vaults are full. Remove files you no longer need.")
        f = VaultFile(id=file_id, vault=vault, secret=secret, key_version=vault.key_version, size=size,
                      created_by=account, **fields)
        f.blob.save(f"{file_id}.bin", blob, save=False)
        f.save()
    _event(request=request, account=account, vault=vault, secret=secret, action="file_added", source=VaultAccessEvent.Source.SERVER)
    _audit(account, "vault.file_added", f"File added ({math.ceil(size / MB)} MB)", vault=vault, secret=secret)
    return f


def get_file(*, vault, file_id) -> VaultFile:
    try:
        return vault.files.select_related("secret").get(id=file_id)
    except (VaultFile.DoesNotExist, ValueError, ValidationPlatformError) as exc:
        raise PermissionDeniedError("File not found.") from exc


def open_file(*, request, account, vault, f: VaultFile) -> VaultFile:
    """The encrypted file, for the phone to decrypt. High-risk items need a recent check that it's you."""
    if f.secret.risk in WITHHELD:
        try:
            _require_reveal_rights(request, f.secret)
        except PermissionDeniedError:
            _event(request=request, account=account, vault=vault, secret=f.secret, action="file_opened",
                   source=VaultAccessEvent.Source.SERVER, result="refused")
            raise
    _event(request=request, account=account, vault=vault, secret=f.secret, action="file_opened", source=VaultAccessEvent.Source.SERVER)
    return f


def remove_file(*, request, account, vault, f: VaultFile) -> None:
    secret = f.secret
    f.delete()
    _event(request=request, account=account, vault=vault, secret=secret, action="file_removed", source=VaultAccessEvent.Source.SERVER)
    _audit(account, "vault.file_removed", "File removed", vault=vault, secret=secret)


def record_file_export(*, request, account, vault, f: VaultFile) -> None:
    """Saving or sharing a file out of the vault: confirm it's you first, and keep a record.
    The copy that leaves is no longer protected by the vault."""
    _require_vault_step_up(request, "save a file out of the vault")
    if f.secret.risk == Secret.Risk.DIGITAL_ASSET:
        _require_reveal_rights(request, f.secret)
    _event(request=request, account=account, vault=vault, secret=f.secret, action="file_exported", source=VaultAccessEvent.Source.SERVER)
    _audit(account, "vault.file_exported", "File saved out of the vault", vault=vault, secret=f.secret)


CLIENT_ACTIONS = {"unlocked", "unlock_failed", "locked", "revealed", "copied"}


def record_client_event(*, request, account, data: dict):
    """Events the app reports. Useful history, not proof (design §5.5)."""
    strict(data, {"action", "vault_id", "secret_id"}, {"action"})
    action = data["action"]
    if action not in CLIENT_ACTIONS:
        raise ValidationPlatformError("Unknown event.")
    vault = secret = None
    if data.get("vault_id"):
        vault = Vault.objects.filter(id=_uuid(data["vault_id"], "vault_id")).first()
        if vault is None or _member_copy(account, vault) is None:
            raise PermissionDeniedError("Vault not found.")
        if data.get("secret_id"):
            secret = vault.secrets.filter(id=_uuid(data["secret_id"], "secret_id")).first()
    _event(request=request, account=account, vault=vault, secret=secret, action=action, source=VaultAccessEvent.Source.CLIENT,
           result="failed" if action == "unlock_failed" else "ok")
