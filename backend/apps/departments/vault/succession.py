"""Vault succession.

The owner chooses a 1st, 2nd and 3rd successor from the family's members, for all their
vaults or for one vault. Successors aren't told. The owner's phone seals each vault key
to each successor's keys: the quiet key of each of their phones (§3a), and their own vault
key if they have one. The server keeps these sealed packages and never hands one out
until a release reaches that successor.

A release starts when the owner is confirmed deceased or incapacitated (two people or a
vote, families/life_status.py), waits (the owner can cancel), then offers the vault to
one successor at a time. The successor accepts with their password, their phone opens
the package, and once they've set up their own vault keys it's resealed to them.
After a death they own it; after an incapacity they can read it, and own it after six
months unless the owner recovers first.

The server opens nothing. It decides only who may fetch which sealed package, and when.
"""

from __future__ import annotations

import datetime

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.platform.audit.services import record_audit
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError

from .models import (
    QuietKey,
    SuccessionEntry,
    SuccessionPackage,
    SuccessionPlan,
    SuccessionRelease,
    UserKeyset,
    Vault,
    VaultAccessEvent,
    VaultKeyCopy,
)
from .services import KEY_BYTES, SEAL_OVERHEAD, _b64, _current_device, _event, get_keyset, step_up_seconds, strict

R = SuccessionRelease.Status
LIVE = [R.WAITING, R.OFFERED, R.ACCEPTED, R.CLAIMED]
MAX_SUCCESSORS = 3
OFFER_DAYS = 14
MIN_WAIT_HOURS, MAX_WAIT_HOURS = 72, 30 * 24


def ownership_after() -> datetime.timedelta:
    """After an incapacity, read-only access becomes ownership after this long (owner decision: 6 months)."""
    return datetime.timedelta(days=int(getattr(settings, "VAULT_SUCCESSION_OWNERSHIP_DAYS", 182)))


# ---------------------------------------------------------------- small helpers

def _tell(account, title, body="", *, family_group=None):
    from apps.platform.notifications.models import Notification
    from apps.platform.notifications.services import create_notification

    create_notification(recipient=account, department="D12", family_group=family_group, tag=Notification.Tag.SECURITY,
                        priority="high", title=title[:255], body=body, locked_preview="Vault update",
                        source_object_type="SuccessionRelease")


def _log(actor, action, summary, vault, after=None):
    # Vault entries aren't readable by anyone but their author (not a registered record type), so
    # the log never reveals who the successors are.
    record_audit(department="D12", action=f"vault.succession.{action}", summary=summary, actor=actor,
                 family_group=vault.family_group, object_type="Vault", object_id=str(vault.id), after=after)


def _name(account) -> str:
    return account.person.display_name if getattr(account, "person_id", None) else account.username


def _require_step_up(request):
    session = getattr(request, "auth_session", None)
    if session is None or not session.has_recent_step_up(step_up_seconds()):
        raise PermissionDeniedError("Re-authenticate to change who inherits your vaults.")


def _available_person(account, family_group) -> bool:
    from apps.departments.families.life_status import is_unavailable
    from apps.platform.authz.authority import is_minor
    from apps.platform.authz.services import has_active_membership

    person = getattr(account, "person", None)
    return bool(
        account.is_active and account.realm == "family" and not account.is_console_holder and person is not None
        and not is_unavailable(person) and not is_minor(person)
        and has_active_membership(person=person, family_group=family_group)
    )


# ---------------------------------------------------------------- quiet keys

def register_quiet_key(*, request, account, public_key: str) -> QuietKey:
    """The phone's own key, sent silently at sign-in. Replacing it drops packages sealed to the old one."""
    device = _current_device(request, account)
    public_key = _b64(public_key, "public_key", exact=KEY_BYTES)
    existing = QuietKey.objects.filter(device=device).first()
    if existing and existing.public_key == public_key:
        return existing
    if existing:
        existing.packages.all().delete()
        existing.public_key = public_key
        existing.save(update_fields=["public_key", "updated_at"])
        return existing
    return QuietKey.objects.create(device=device, public_key=public_key)


def forget_quiet_key(device) -> None:
    QuietKey.objects.filter(device=device).delete()  # its packages go with it


def _targets(successor) -> list[dict]:
    """Every key a vault can be sealed to for this successor, right now."""
    from apps.platform.authn.models import RegisteredDevice

    out = [
        {"target": SuccessionPackage.Target.QUIET, "quiet_key_id": str(q.id), "public_key": q.public_key,
         "label": q.device.device_label}
        for q in QuietKey.objects.filter(device__account=successor, device__status=RegisteredDevice.Status.AUTHORISED)
        .select_related("device")
    ]
    keyset = UserKeyset.objects.filter(account=successor).first()
    if keyset is not None:
        out.append({"target": SuccessionPackage.Target.KEYSET, "quiet_key_id": None, "public_key": keyset.public_key,
                    "label": "their vault"})
    return out


def _package_is_current(pkg: SuccessionPackage, vault: Vault) -> bool:
    from apps.platform.authn.models import RegisteredDevice

    if pkg.key_version != vault.key_version:
        return False
    if pkg.target == SuccessionPackage.Target.QUIET:
        q = pkg.quiet_key
        return bool(q and q.public_key == pkg.sealed_to and q.device.status == RegisteredDevice.Status.AUTHORISED
                    and q.device.account_id == pkg.successor_id)
    keyset = UserKeyset.objects.filter(account_id=pkg.successor_id).first()
    return bool(keyset and keyset.public_key == pkg.sealed_to)


# ---------------------------------------------------------------- the successor line

def effective_plan(vault: Vault):
    own = SuccessionPlan.objects.filter(vault=vault).first()
    return own or SuccessionPlan.objects.filter(owner_id=vault.owner_id, vault__isnull=True).first()


def _owned_vaults(account, family_group=None):
    qs = Vault.objects.filter(owner=account, is_archived=False)
    return qs.filter(family_group=family_group) if family_group is not None else qs


def _check_successors(account, family_group, person_ids) -> list:
    from apps.platform.identity.models import UserAccount

    cleaned = []
    for raw in person_ids or []:
        value = str(raw or "").strip()
        if value and value not in cleaned:
            cleaned.append(value)
    if len(cleaned) > MAX_SUCCESSORS:
        raise ValidationPlatformError("Choose up to 3 successors: a 1st, 2nd and 3rd.")
    accounts = []
    for pid in cleaned:
        successor = UserAccount.objects.filter(person_id=pid).select_related("person").first() if _is_uuid(pid) else None
        if successor is None or not _available_person(successor, family_group):
            raise ValidationPlatformError("Choose successors from the family's living adult members with the family app.")
        if successor.id == account.id:
            raise ValidationPlatformError("You can't be your own successor.")
        accounts.append(successor)
    return accounts


def _is_uuid(value) -> bool:
    import uuid

    try:
        uuid.UUID(str(value))
        return True
    except ValueError:
        return False


@transaction.atomic
def set_plan(*, request, account, family_group, person_ids, vault_id=None, waiting_hours=None) -> SuccessionPlan:
    """Set the line for all your vaults (vault_id empty) or for one vault. Needs a recent step-up."""
    _require_step_up(request)
    vault = None
    if vault_id:
        vault = Vault.objects.filter(id=vault_id, owner=account, family_group=family_group).first()
        if vault is None:
            raise PermissionDeniedError("Vault not found.")
    successors = _check_successors(account, family_group, person_ids)
    default = SuccessionPlan.objects.filter(owner=account, vault__isnull=True).first()
    hours = int(waiting_hours) if waiting_hours not in (None, "") else (default.waiting_hours if default else 168)
    if not MIN_WAIT_HOURS <= hours <= MAX_WAIT_HOURS:
        raise ValidationPlatformError("The waiting period is between 72 hours and 30 days.")
    plan = SuccessionPlan.objects.filter(owner=account, vault=vault).first()
    if plan is None:
        plan = SuccessionPlan.objects.create(owner=account, vault=vault, waiting_hours=hours)
    else:
        plan.waiting_hours = hours
        plan.save(update_fields=["waiting_hours", "updated_at"])
    plan.entries.all().delete()
    for position, successor in enumerate(successors):
        SuccessionEntry.objects.create(plan=plan, successor=successor, position=position)
    _drop_packages_for_removed(account)
    for v in ([vault] if vault else _owned_vaults(account, family_group)):
        _log(account, "line_set", "Vault successor line set", v, after={"successors": len(successors), "waiting_hours": hours,
                                                                         "for": "this vault" if vault else "all vaults"})
    return plan


@transaction.atomic
def clear_vault_plan(*, request, account, vault_id) -> None:
    """Stop a vault having its own line; it follows the line for all vaults again."""
    _require_step_up(request)
    SuccessionPlan.objects.filter(owner=account, vault_id=vault_id).delete()
    _drop_packages_for_removed(account)


def _drop_packages_for_removed(account) -> None:
    for vault in _owned_vaults(account):
        plan = effective_plan(vault)
        keep = set(plan.entries.values_list("successor_id", flat=True)) if plan else set()
        SuccessionPackage.objects.filter(vault=vault).exclude(successor_id__in=keep).delete()


def plans_for(*, account, family_group) -> dict:
    """The owner's lines and how well each vault is covered, for the Succession screen."""
    default = SuccessionPlan.objects.filter(owner=account, vault__isnull=True).first()

    def entries(plan):
        return [{"position": e.position + 1, "person_id": str(e.successor.person_id), "name": _name(e.successor)}
                for e in plan.entries.select_related("successor__person")] if plan else []

    vaults = []
    for vault in _owned_vaults(account, family_group):
        plan = effective_plan(vault)
        cover = []
        for e in (plan.entries.select_related("successor__person") if plan else []):
            pkgs = SuccessionPackage.objects.filter(vault=vault, successor=e.successor).select_related("quiet_key__device")
            ready = any(_package_is_current(p, vault) for p in pkgs)
            missing = any(not _has_current(vault, e.successor, t) for t in _targets(e.successor))
            cover.append({"position": e.position + 1, "name": _name(e.successor),
                          "state": "ready" if ready and not missing else "needs_phone"})
        vaults.append({"vault_id": str(vault.id), "name_nonce": vault.name_nonce, "name_ct": vault.name_ct,
                       "own_line": bool(SuccessionPlan.objects.filter(vault=vault).exists()),
                       "successors": entries(SuccessionPlan.objects.filter(vault=vault).first()) if
                       SuccessionPlan.objects.filter(vault=vault).exists() else None,
                       "coverage": cover})
    releases = [serialize_release(r, account) for r in SuccessionRelease.objects.filter(owner=account, status__in=LIVE)]
    return {"line": entries(default), "waiting_hours": default.waiting_hours if default else 168,
            "vaults": vaults, "releases": releases, "candidates": candidates(account=account, family_group=family_group),
            "successors": _successor_keys(account, family_group)}


def _successor_keys(account, family_group) -> list[dict]:
    """Every successor in any of the owner's lines, with the keys a vault would be sealed to. The
    phone computes each key's check code itself (vault review H1); the server only lists them."""
    seen = {}
    for vault in _owned_vaults(account, family_group):
        plan = effective_plan(vault)
        for e in (plan.entries.select_related("successor__person") if plan else []):
            if e.successor_id not in seen:
                seen[e.successor_id] = {"successor_id": str(e.successor_id), "name": _name(e.successor),
                                        "keys": _targets(e.successor)}
    return list(seen.values())


def candidates(*, account, family_group) -> list[dict]:
    """Who may be chosen: the same rule set_plan enforces, so the picker never offers a refusal."""
    from apps.departments.families.models import FamilyMembership
    from apps.platform.identity.models import UserAccount

    people = FamilyMembership.objects.filter(family_group=family_group, status=FamilyMembership.MembershipStatus.ACTIVE,
                                             is_archived=False).values_list("person_id", flat=True)
    out = []
    for other in UserAccount.objects.filter(person_id__in=people).exclude(id=account.id).select_related("person"):
        if _available_person(other, family_group):
            out.append({"person_id": str(other.person_id), "name": _name(other)})
    return sorted(out, key=lambda c: c["name"].lower())


def _has_current(vault, successor, target: dict) -> bool:
    qs = SuccessionPackage.objects.filter(vault=vault, successor=successor, target=target["target"],
                                          key_version=vault.key_version, sealed_to=target["public_key"])
    if target["target"] == SuccessionPackage.Target.QUIET:
        qs = qs.filter(quiet_key_id=target["quiet_key_id"])
    return qs.exists()


# ---------------------------------------------------------------- sealing (the owner's phone)

def needed_seals(*, account, family_group) -> list[dict]:
    """What the owner's phone should seal now: every successor key without a current package."""
    out = []
    for vault in _owned_vaults(account, family_group):
        plan = effective_plan(vault)
        if plan is None:
            continue
        for e in plan.entries.select_related("successor"):
            for t in _targets(e.successor):
                if not _has_current(vault, e.successor, t):
                    out.append({"vault_id": str(vault.id), "key_version": vault.key_version,
                                "successor_id": str(e.successor_id), **t})
    return out


def upload_packages(*, request, account, family_group, items: list) -> int:
    if not isinstance(items, list) or len(items) > 200:
        raise ValidationPlatformError("Send a list of sealed packages.")
    saved = 0
    with transaction.atomic():
        for item in items:
            if not isinstance(item, dict):
                raise ValidationPlatformError("Each package must be an object.")
            strict(item, {"vault_id", "successor_id", "target", "quiet_key_id", "public_key", "key_version", "sealed_key"},
                   {"vault_id", "successor_id", "target", "public_key", "key_version", "sealed_key"})
            vault = Vault.objects.filter(id=item["vault_id"], owner=account, family_group=family_group).first() \
                if _is_uuid(item["vault_id"]) else None
            if vault is None:
                raise PermissionDeniedError("Vault not found.")
            plan = effective_plan(vault)
            entry = plan.entries.filter(successor_id=item["successor_id"]).select_related("successor").first() \
                if plan and _is_uuid(item["successor_id"]) else None
            if entry is None:
                raise ValidationPlatformError("That person isn't a successor for this vault.")
            if int(item["key_version"]) != vault.key_version:
                raise ValidationPlatformError("Seal the vault's current key.")
            target = next((t for t in _targets(entry.successor) if t["target"] == item["target"]
                           and t["public_key"] == item["public_key"]
                           and (t["quiet_key_id"] or None) == (item.get("quiet_key_id") or None)), None)
            if target is None:
                raise ValidationPlatformError("That key is out of date. Fetch the list again.")
            sealed = _b64(item["sealed_key"], "sealed_key", exact=KEY_BYTES + SEAL_OVERHEAD)
            lookup = {"vault": vault, "successor": entry.successor, "target": target["target"]}
            if target["target"] == SuccessionPackage.Target.QUIET:
                lookup["quiet_key_id"] = target["quiet_key_id"]
            SuccessionPackage.objects.update_or_create(
                **lookup, defaults={"sealed_to": target["public_key"], "key_version": vault.key_version, "sealed_key": sealed})
            saved += 1
    if saved:
        _event(request=request, account=account, action="succession_sealed", source=VaultAccessEvent.Source.SERVER)
    return saved


# ---------------------------------------------------------------- release

def on_life_status_confirmed(report) -> None:
    """Called when a death, incapacity or correction is confirmed (families/life_status.py)."""
    from apps.platform.identity.models import UserAccount

    owner = UserAccount.objects.filter(person_id=report.person_id).first()
    if owner is None:
        return
    if report.kind in ("deceased", "incapacitated"):
        started = 0
        for vault in _owned_vaults(owner, report.family_group):
            plan = effective_plan(vault)
            if plan is None or not plan.entries.exists():
                continue
            if SuccessionRelease.objects.filter(vault=vault, status__in=LIVE).exists():
                continue
            SuccessionRelease.objects.create(vault=vault, owner=owner, report=report, kind=report.kind,
                                             waiting_until=timezone.now() + datetime.timedelta(hours=plan.waiting_hours))
            _log(None, "release_started", "Vault succession waiting period started", vault, after={"kind": report.kind})
            started += 1
        if started:
            _tell(owner, "Your vaults will pass to your successors",
                  f"You were recorded as {report.kind}. If that's wrong, open the app and cancel within the waiting period.",
                  family_group=report.family_group)
        return
    # A correction: "alive" or "recovered".
    for release in SuccessionRelease.objects.filter(owner=owner, status__in=LIVE).select_related("vault", "successor"):
        _end(release, by_owner=True)


def _end(release: SuccessionRelease, *, by_owner: bool) -> None:
    vault, successor = release.vault, release.successor
    was = release.status
    if was == R.WAITING:
        release.status = R.CANCELLED
    else:
        release.status = R.ENDED
        if successor is not None:
            VaultKeyCopy.objects.filter(vault=vault, account=successor, role=VaultKeyCopy.Role.READER).delete()
        if was == R.CLAIMED:
            # They held the key: ask the owner to change it (vault review M1).
            vault.rotation_due = True
            vault.save(update_fields=["rotation_due", "updated_at"])
    release.save(update_fields=["status", "updated_at"])
    _log(None, "release_ended", "Vault succession stopped: the owner's record was corrected", vault, after={"was": was})
    if was == R.CLAIMED and successor is not None:
        _tell(release.owner, "Someone had opened one of your vaults while you were away",
              f"{_name(successor)} could read it from {release.accepted_at:%d %b %Y}. Their access has ended. "
              "Open the vault and change its key, and consider changing any passwords that were in it.",
              family_group=vault.family_group)
        _tell(successor, "A vault you were looking after has been returned", "Its owner has recovered.",
              family_group=vault.family_group)
    elif was in (R.OFFERED, R.ACCEPTED) and successor is not None:
        _tell(successor, "A vault offered to you has been withdrawn", "Its owner's record was corrected.",
              family_group=vault.family_group)


def my_releases(*, account) -> list[dict]:
    """Releases of this owner's vaults under way. Not family-scoped: someone wrongly recorded
    as deceased is no longer an active member, and must still be able to cancel."""
    return [serialize_release(r, account) for r in SuccessionRelease.objects.filter(owner=account, status__in=LIVE)]


@transaction.atomic
def cancel(*, request, account, release_id, password: str) -> None:
    """The owner says "I'm alive and well": this files the correction, which stops every release."""
    from apps.departments.families import life_status
    from apps.platform.authn.services import _require_password

    release = SuccessionRelease.objects.filter(id=release_id, owner=account, status__in=LIVE).first()
    if release is None:
        raise PermissionDeniedError("Not found.")
    _require_password(account, password, request)
    kind = "alive" if release.kind == "deceased" else "recovered"
    life_status.report(account=account, family_group=release.vault.family_group, person=account.person, kind=kind, details="")


def _has_usable_package(vault, successor) -> bool:
    pkgs = SuccessionPackage.objects.filter(vault=vault, successor=successor).select_related("quiet_key__device")
    return any(_package_is_current(p, vault) for p in pkgs)


def _offer_next(release: SuccessionRelease) -> None:
    vault = release.vault
    plan = effective_plan(vault)
    passed = set(release.passed_over or [])
    for e in (plan.entries.select_related("successor__person") if plan else []):
        candidate = e.successor
        if str(candidate.id) in passed:
            continue
        if not _available_person(candidate, vault.family_group) or not _has_usable_package(vault, candidate):
            passed.add(str(candidate.id))
            continue
        now = timezone.now()
        release.passed_over = sorted(passed)
        release.status, release.successor, release.offered_at = R.OFFERED, candidate, now
        release.offer_expires_at = now + datetime.timedelta(days=OFFER_DAYS)
        release.save()
        _log(None, "offered", "Vault offered to a successor", vault)
        _tell(candidate, f"A vault has been left to you by {_name(release.owner)}",
              f"Open Vault to accept it within {OFFER_DAYS} days. If you don't want it, decline and it passes on.",
              family_group=vault.family_group)
        return
    release.passed_over = sorted(passed)
    release.status, release.successor = R.EXHAUSTED, None
    release.save()
    _log(None, "exhausted", "No successor could take the vault", vault)


def advance(now=None) -> int:
    """Periodic: end waiting periods, expire offers, pass ownership after an incapacity."""
    from apps.departments.families.life_status import is_recorded_incapacitated

    now = now or timezone.now()
    moved = 0
    for release in SuccessionRelease.objects.filter(status=R.WAITING, waiting_until__lte=now).select_related("vault"):
        _offer_next(release)
        moved += 1
    for release in SuccessionRelease.objects.filter(status=R.OFFERED, offer_expires_at__lte=now).select_related("vault"):
        release.passed_over = sorted(set(release.passed_over or []) | {str(release.successor_id)})
        _offer_next(release)
        moved += 1
    for release in SuccessionRelease.objects.filter(status=R.CLAIMED, kind="incapacitated", ownership_at__lte=now) \
            .select_related("vault", "owner__person", "successor"):
        if is_recorded_incapacitated(release.owner.person):
            _pass_ownership(release)
            moved += 1
    return moved


def _previous_owner_reads_only(release: SuccessionRelease) -> None:
    """Ownership has passed: the previous owner keeps a read-only copy, never a second owner's
    (they may have been recorded wrongly, and lose nothing they could read)."""
    VaultKeyCopy.objects.filter(vault=release.vault, account=release.owner).update(role=VaultKeyCopy.Role.READER)


def _pass_ownership(release: SuccessionRelease) -> None:
    vault, successor = release.vault, release.successor
    VaultKeyCopy.objects.filter(vault=vault, account=successor).update(role=VaultKeyCopy.Role.OWNER)
    _previous_owner_reads_only(release)
    vault.owner = successor
    vault.save(update_fields=["owner", "updated_at"])
    SuccessionPlan.objects.filter(vault=vault).delete()
    SuccessionPackage.objects.filter(vault=vault).delete()
    release.status = R.OWNED
    release.save(update_fields=["status", "updated_at"])
    _log(None, "ownership_passed", "Vault ownership passed to the successor", vault)
    _tell(successor, "You now own an inherited vault", "You can change it and choose who inherits it after you.",
          family_group=vault.family_group)


# ---------------------------------------------------------------- the successor

def offers_for(*, account) -> list[dict]:
    rows = SuccessionRelease.objects.filter(successor=account, status__in=[R.OFFERED, R.ACCEPTED]).select_related("owner__person")
    return [serialize_release(r, account) for r in rows]


def _my_release(account, release_id, statuses) -> SuccessionRelease:
    release = SuccessionRelease.objects.filter(id=release_id, successor=account, status__in=statuses) \
        .select_related("vault", "owner__person").first() if _is_uuid(release_id) else None
    if release is None:
        raise PermissionDeniedError("Not found.")
    return release


@transaction.atomic
def accept(*, request, account, release_id, password: str) -> SuccessionRelease:
    from apps.platform.authn.services import _require_password

    release = _my_release(account, release_id, [R.OFFERED])
    if release.offer_expires_at and release.offer_expires_at <= timezone.now():
        raise ValidationPlatformError("This offer has expired.")
    _require_password(account, password, request)
    release.status, release.accepted_at = R.ACCEPTED, timezone.now()
    release.save(update_fields=["status", "accepted_at", "updated_at"])
    _event(request=request, account=account, vault=release.vault, action="succession_accepted", source=VaultAccessEvent.Source.SERVER)
    _log(account, "accepted", "Successor accepted the vault", release.vault)
    return release


def decline(*, account, release_id) -> None:
    release = _my_release(account, release_id, [R.OFFERED, R.ACCEPTED])
    release.passed_over = sorted(set(release.passed_over or []) | {str(account.id)})
    release.save(update_fields=["passed_over", "updated_at"])
    _log(account, "declined", "Successor declined the vault", release.vault)
    _offer_next(release)


def package_for(*, request, account, release_id) -> dict:
    """The sealed packages this phone (or this person's vault key) can open. Only after accepting."""
    release = _my_release(account, release_id, [R.ACCEPTED])
    vault = release.vault
    device = _current_device(request, account)
    quiet = QuietKey.objects.filter(device=device).first()
    keyset = UserKeyset.objects.filter(account=account).first()
    packages = []
    for p in SuccessionPackage.objects.filter(vault=vault, successor=account).select_related("quiet_key__device"):
        if not _package_is_current(p, vault):
            continue
        if p.target == SuccessionPackage.Target.QUIET and quiet and p.quiet_key_id == quiet.id:
            packages.append({"target": "quiet", "sealed_key": p.sealed_key})
        elif p.target == SuccessionPackage.Target.KEYSET and keyset:
            packages.append({"target": "keyset", "sealed_key": p.sealed_key})
    if not packages:
        raise ValidationPlatformError("This phone can't open it. Try a phone you used before, or decline so it passes on.")
    _event(request=request, account=account, vault=vault, action="succession_package_fetched", source=VaultAccessEvent.Source.SERVER)
    return {"release_id": str(release.id), "vault_id": str(vault.id), "key_version": vault.key_version,
            "name_nonce": vault.name_nonce, "name_ct": vault.name_ct, "packages": packages}


@transaction.atomic
def claim(*, request, account, release_id, sealed_key: str) -> VaultKeyCopy:
    """After opening the package, the successor's phone reseals the vault key to their own vault key."""
    release = _my_release(account, release_id, [R.ACCEPTED])
    vault = release.vault
    keyset = get_keyset(account)
    if keyset.recovery_confirmed_at is None:
        raise ValidationPlatformError("Confirm your recovery kit first, so you can't lose this vault.")
    role = VaultKeyCopy.Role.OWNER if release.kind == "deceased" else VaultKeyCopy.Role.READER
    copy, _ = VaultKeyCopy.objects.update_or_create(
        vault=vault, account=account, key_version=vault.key_version,
        defaults={"role": role, "sealed_key": _b64(sealed_key, "sealed_key", exact=KEY_BYTES + SEAL_OVERHEAD)},
    )
    if release.kind == "deceased":
        vault.owner = account
        vault.save(update_fields=["owner", "updated_at"])
        _previous_owner_reads_only(release)
        SuccessionPlan.objects.filter(vault=vault).delete()
        SuccessionPackage.objects.filter(vault=vault).delete()
        release.status = R.OWNED
    else:
        release.status = R.CLAIMED
        release.ownership_at = timezone.now() + ownership_after()
    release.save()
    _event(request=request, account=account, vault=vault, action="succession_claimed", source=VaultAccessEvent.Source.SERVER)
    _log(account, "claimed", "Successor opened the inherited vault", vault, after={"role": role})
    return copy


# ---------------------------------------------------------------- review (D13 rule)

def _may_review(account, family_group) -> bool:
    from apps.platform.authz.authority import PERM_REVIEW_EMERGENCY
    from apps.platform.authz.services import has_permission

    # The console never sees anything vault-related.
    return not account.is_console_holder and has_permission(account=account, family_group=family_group, permission_code=PERM_REVIEW_EMERGENCY)


def reviews_for(*, account, family_group) -> list[dict]:
    if not _may_review(account, family_group):
        return []
    rows = SuccessionRelease.objects.filter(vault__family_group=family_group, reviewed_at__isnull=True,
                                            status__in=[R.CLAIMED, R.OWNED, R.EXHAUSTED]) \
        .exclude(owner=account).exclude(successor=account).select_related("owner__person", "successor__person")
    return [serialize_release(r, account) for r in rows]


def review(*, account, family_group, release_id, note: str) -> None:
    if not _may_review(account, family_group):
        raise PermissionDeniedError("Not found.")
    release = SuccessionRelease.objects.filter(id=release_id, vault__family_group=family_group, reviewed_at__isnull=True) \
        .exclude(owner=account).exclude(successor=account).first() if _is_uuid(release_id) else None
    if release is None:
        raise PermissionDeniedError("Not found.")
    release.reviewed_by, release.reviewed_at, release.review_note = account, timezone.now(), (note or "").strip()
    release.save(update_fields=["reviewed_by", "reviewed_at", "review_note", "updated_at"])
    _log(account, "reviewed", "Vault succession reviewed", release.vault)


def serialize_release(r: SuccessionRelease, account) -> dict:
    mine = r.successor_id == account.id
    return {
        "id": str(r.id), "status": r.status, "status_label": r.get_status_display(), "kind": r.kind,
        "owner": _name(r.owner), "waiting_until": r.waiting_until, "offered_at": r.offered_at,
        "offer_expires_at": r.offer_expires_at, "accepted_at": r.accepted_at, "ownership_at": r.ownership_at,
        "successor": _name(r.successor) if r.successor_id and (mine or r.owner_id == account.id or r.status != R.WAITING) else None,
        "can_accept": mine and r.status == R.OFFERED,
        "can_decline": mine and r.status in (R.OFFERED, R.ACCEPTED),
        "can_open": mine and r.status == R.ACCEPTED,
        "can_cancel": r.owner_id == account.id and r.status in LIVE,
    }
