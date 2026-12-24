from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.platform.authn.services import step_up
from apps.platform.common.api.family_context import resolve_family_group

from . import services
from .models import Secret


def _data(request) -> dict:
    return request.data.dict() if hasattr(request.data, "dict") else dict(request.data)


def _keyset(keyset, device_wrap) -> dict:
    return {
        "public_key": keyset.public_key,
        "kdf": keyset.kdf,
        "passphrase_wrap_nonce": keyset.passphrase_wrap_nonce,
        "passphrase_wrap": keyset.passphrase_wrap,
        "recovery_wrap_nonce": keyset.recovery_wrap_nonce,
        "recovery_wrap": keyset.recovery_wrap,
        "recovery_confirmed": keyset.recovery_confirmed_at is not None,
        "key_version": keyset.key_version,
        # Only this device's own wrap, never other devices'.
        "device_wrap": {"nonce": device_wrap.nonce, "wrapped": device_wrap.wrapped} if device_wrap else None,
        "test_data_only": services.test_data_only(),
    }


def _name(vault, copy):
    """Whose vault this was, if this person inherited it."""
    release = vault.succession_releases.filter(successor_id=copy.account_id, status__in=["claimed", "owned"])         .select_related("owner__person").first()
    return release.owner.person.display_name if release and release.owner.person_id else None


def _vault(vault, copy) -> dict:
    return {
        "id": str(vault.id),
        "kind": vault.kind,
        "name_nonce": vault.name_nonce,
        "name_ct": vault.name_ct,
        "key_version": vault.key_version,
        "sealed_key": copy.sealed_key,
        "role": copy.role,
        # Inherited vaults say whose they were.
        "inherited_from": _name(vault, copy),
        "is_archived": vault.is_archived,
        # Only the owner is asked to change the key (vault review M1).
        "rotation_due": vault.rotation_due and copy.role == "owner",
        "test_data_only": services.test_data_only(),
    }


def _secret(secret: Secret, *, include_withheld=False) -> dict:
    data = {
        "id": str(secret.id),
        "category": secret.category,
        "risk": secret.risk,
        "key_version": secret.key_version,
        "revision": secret.revision,
        "meta_nonce": secret.meta_nonce,
        "meta_ct": secret.meta_ct,
        "is_archived": secret.is_archived,
        "updated_at": secret.updated_at,
    }
    if secret.risk not in services.WITHHELD or include_withheld:
        data.update(
            item_key_nonce=secret.item_key_nonce,
            item_key_ct=secret.item_key_ct,
            payload_nonce=secret.payload_nonce,
            payload_ct=secret.payload_ct,
        )
    else:
        data["withheld"] = True
    return data


class KeysetView(APIView):
    def get(self, request):
        keyset = services.UserKeyset.objects.filter(account=request.user).first()
        if keyset is None:
            return Response({"exists": False, "test_data_only": services.test_data_only()})
        return Response({"exists": True, **_keyset(keyset, services.device_wrap_for(request, request.user))})

    def post(self, request):
        keyset = services.create_keyset(request=request, account=request.user, data=_data(request))
        return Response({"exists": True, **_keyset(keyset, None)}, status=status.HTTP_201_CREATED)


class RecoveryConfirmView(APIView):
    def post(self, request):
        services.strict(_data(request), set())
        keyset = services.confirm_recovery_kit(request=request, account=request.user)
        return Response({"recovery_confirmed": keyset.recovery_confirmed_at is not None})


class PassphraseView(APIView):
    def put(self, request):
        keyset = services.change_passphrase(request=request, account=request.user, data=_data(request))
        return Response({"exists": True, **_keyset(keyset, services.device_wrap_for(request, request.user))})


class RecoveryKeyView(APIView):
    def put(self, request):
        keyset = services.replace_recovery_key(request=request, account=request.user, data=_data(request))
        return Response({"exists": True, **_keyset(keyset, services.device_wrap_for(request, request.user))})


class DeviceWrapView(APIView):
    def put(self, request):
        services.save_device_wrap(request=request, account=request.user, data=_data(request))
        return Response({"device_unlock": True})


class StepUpView(APIView):
    def post(self, request):
        session = step_up(
            request=request, password=request.data.get("password") or "", code=request.data.get("code") or ""
        )
        return Response({"valid_for_seconds": services.step_up_seconds(), "at": session.step_up_at})


class VaultListCreateView(APIView):
    def get(self, request):
        family = resolve_family_group(request)
        if request.query_params.get("archived") == "true":
            # Your own archived vaults, to restore one.
            rows = [(v, c) for v, c in services.my_vaults(account=request.user, family_group=family, include_archived=True)
                    if v.is_archived and c.role == "owner"]
            return Response([_vault(v, c) for v, c in rows])
        return Response([_vault(v, c) for v, c in services.my_vaults(account=request.user, family_group=family)])

    def post(self, request):
        family = resolve_family_group(request)
        vault, copy = services.create_personal_vault(
            request=request, account=request.user, family_group=family, data=_data(request)
        )
        return Response(_vault(vault, copy), status=status.HTTP_201_CREATED)


class VaultDetailView(APIView):
    """Rename a vault (owner, after a step-up): the new name arrives encrypted."""

    def patch(self, request, vault_id):
        family = resolve_family_group(request)
        vault, copy = services.get_vault(account=request.user, vault_id=vault_id, family_group=family)
        vault = services.rename_vault(request=request, account=request.user, vault=vault, copy=copy, data=_data(request))
        return Response(_vault(vault, copy))


class VaultArchiveView(APIView):
    archived = True

    def post(self, request, vault_id):
        family = resolve_family_group(request)
        vault, copy = services.get_vault(account=request.user, vault_id=vault_id, family_group=family)
        vault = services.set_vault_archived(request=request, account=request.user, vault=vault, copy=copy, archived=self.archived)
        return Response(_vault(vault, copy))


class VaultRestoreView(VaultArchiveView):
    archived = False


class SecretListCreateView(APIView):
    def get(self, request, vault_id):
        family = resolve_family_group(request)
        vault, _ = services.get_vault(account=request.user, vault_id=vault_id, family_group=family)
        archived = str(request.query_params.get("archived", "")).lower() in {"1", "true", "yes"}
        return Response([_secret(s) for s in services.list_secrets(vault=vault, include_archived=archived)])

    def post(self, request, vault_id):
        family = resolve_family_group(request)
        vault, copy = services.get_vault(account=request.user, vault_id=vault_id, family_group=family)
        services.require_owner_copy(copy)
        secret = services.create_secret(request=request, account=request.user, vault=vault, data=_data(request))
        return Response(_secret(secret), status=status.HTTP_201_CREATED)


class SecretDetailView(APIView):
    def put(self, request, vault_id, secret_id):
        family = resolve_family_group(request)
        vault, copy = services.get_vault(account=request.user, vault_id=vault_id, family_group=family)
        services.require_owner_copy(copy)
        secret = services.get_secret(vault=vault, secret_id=secret_id)
        secret = services.update_secret(request=request, account=request.user, vault=vault, secret=secret, data=_data(request))
        return Response(_secret(secret))


class SecretArchiveView(APIView):
    archived = True

    def post(self, request, vault_id, secret_id):
        family = resolve_family_group(request)
        vault, copy = services.get_vault(account=request.user, vault_id=vault_id, family_group=family)
        services.require_owner_copy(copy)
        secret = services.get_secret(vault=vault, secret_id=secret_id)
        secret = services.set_secret_archived(
            request=request, account=request.user, vault=vault, secret=secret, archived=self.archived
        )
        return Response(_secret(secret))


class SecretRestoreView(SecretArchiveView):
    archived = False


class SecretRevealView(APIView):
    def post(self, request, vault_id, secret_id):
        family = resolve_family_group(request)
        vault, _ = services.get_vault(account=request.user, vault_id=vault_id, family_group=family)
        secret = services.get_secret(vault=vault, secret_id=secret_id)
        secret = services.reveal_high_risk(request=request, account=request.user, vault=vault, secret=secret)
        return Response(_secret(secret, include_withheld=True))


class VaultRotateView(APIView):
    """Change a vault's key (vault review M1). GET: the material to re-encrypt; POST: the result."""

    def get(self, request, vault_id):
        family = resolve_family_group(request)
        vault, copy = services.get_vault(account=request.user, vault_id=vault_id, family_group=family)
        m = services.rotation_material(request=request, account=request.user, vault=vault, copy=copy)
        return Response({"key_version": m["key_version"], "readers": m["readers"],
                         "secrets": [_secret(s, include_withheld=True) for s in m["secrets"]],
                         "files": [_file(f) for f in m["files"]]})

    def post(self, request, vault_id):
        family = resolve_family_group(request)
        vault, copy = services.get_vault(account=request.user, vault_id=vault_id, family_group=family)
        vault = services.rotate_vault(request=request, account=request.user, vault=vault, copy=copy, data=_data(request))
        return Response({"key_version": vault.key_version})


def _file(f, *, with_key=True) -> dict:
    data = {
        "id": str(f.id),
        "secret_id": str(f.secret_id),
        "key_version": f.key_version,
        "size": f.size,
        "created_at": f.created_at,
    }
    if with_key:
        data.update(key_nonce=f.key_nonce, key_ct=f.key_ct, meta_nonce=f.meta_nonce, meta_ct=f.meta_ct,
                    thumb_nonce=f.thumb_nonce or None, thumb_ct=f.thumb_ct or None)
    else:
        data["withheld"] = True
    return data


class SecretFilesView(APIView):
    """An item's files: list them, or add one (multipart: the encrypted file as `blob`, plus its wrapped key)."""

    def get(self, request, vault_id, secret_id):
        family = resolve_family_group(request)
        vault, _ = services.get_vault(account=request.user, vault_id=vault_id, family_group=family)
        secret = services.get_secret(vault=vault, secret_id=secret_id)
        files, open_ = services.list_files(request=request, secret=secret)
        return Response([_file(f, with_key=open_) for f in files])

    def post(self, request, vault_id, secret_id):
        family = resolve_family_group(request)
        vault, copy = services.get_vault(account=request.user, vault_id=vault_id, family_group=family)
        services.require_owner_copy(copy)
        secret = services.get_secret(vault=vault, secret_id=secret_id)
        data = {k: request.POST.get(k) for k in request.POST.keys()}
        f = services.add_file(request=request, account=request.user, vault=vault, secret=secret, data=data,
                              blob=request.FILES.get("blob"))
        return Response(_file(f), status=status.HTTP_201_CREATED)


class VaultFileView(APIView):
    """GET: the encrypted file itself. DELETE: remove it (owner only)."""

    def get(self, request, vault_id, file_id):
        from django.http import FileResponse

        family = resolve_family_group(request)
        vault, _ = services.get_vault(account=request.user, vault_id=vault_id, family_group=family)
        f = services.open_file(request=request, account=request.user, vault=vault,
                               f=services.get_file(vault=vault, file_id=file_id))
        response = FileResponse(f.blob.open("rb"), content_type="application/octet-stream")
        response["Cache-Control"] = "no-store"
        return response

    def delete(self, request, vault_id, file_id):
        family = resolve_family_group(request)
        vault, copy = services.get_vault(account=request.user, vault_id=vault_id, family_group=family)
        services.require_owner_copy(copy)
        services.remove_file(request=request, account=request.user, vault=vault,
                             f=services.get_file(vault=vault, file_id=file_id))
        return Response(status=status.HTTP_204_NO_CONTENT)


class VaultFileExportView(APIView):
    def post(self, request, vault_id, file_id):
        family = resolve_family_group(request)
        vault, _ = services.get_vault(account=request.user, vault_id=vault_id, family_group=family)
        services.record_file_export(request=request, account=request.user, vault=vault,
                                    f=services.get_file(vault=vault, file_id=file_id))
        return Response(status=status.HTTP_204_NO_CONTENT)


class VaultUsageView(APIView):
    def get(self, request, vault_id):
        family = resolve_family_group(request)
        vault, _ = services.get_vault(account=request.user, vault_id=vault_id, family_group=family)
        return Response(services.storage_usage(vault))


class ClientEventView(APIView):
    def post(self, request):
        services.record_client_event(request=request, account=request.user, data=_data(request))
        return Response(status=status.HTTP_204_NO_CONTENT)


class AccessHistoryView(APIView):
    def get(self, request, vault_id):
        family = resolve_family_group(request)
        vault, _ = services.get_vault(account=request.user, vault_id=vault_id, family_group=family)
        return Response(
            [
                {
                    "action": e.action,
                    "secret_id": str(e.secret_id) if e.secret_id else None,
                    "account": e.account.username,
                    "device": e.device.device_label if e.device_id else None,
                    "source": e.source,
                    "result": e.result,
                    "at": e.created_at,
                }
                for e in vault.events.select_related("account", "device")[:200]
            ]
        )


# ---- succession --------------------------------------------

from . import succession  # noqa: E402


class QuietKeyView(APIView):
    """This phone's quiet key, sent silently at sign-in (§3a)."""

    def post(self, request):
        succession.register_quiet_key(request=request, account=request.user, public_key=request.data.get("public_key"))
        return Response(status=status.HTTP_204_NO_CONTENT)


class SuccessionView(APIView):
    """The owner's successor lines, coverage and any release under way."""

    def get(self, request):
        family = resolve_family_group(request)
        return Response(succession.plans_for(account=request.user, family_group=family))

    def put(self, request):
        family = resolve_family_group(request)
        succession.set_plan(request=request, account=request.user, family_group=family,
                            person_ids=request.data.get("successors") or [], vault_id=request.data.get("vault_id") or None,
                            waiting_hours=request.data.get("waiting_hours"))
        return Response(succession.plans_for(account=request.user, family_group=family))


class SuccessionVaultLineView(APIView):
    def delete(self, request, vault_id):
        family = resolve_family_group(request)
        succession.clear_vault_plan(request=request, account=request.user, vault_id=vault_id)
        return Response(succession.plans_for(account=request.user, family_group=family))


class SuccessionSealView(APIView):
    """GET: what this owner's phone should seal now. POST: the sealed packages."""

    def get(self, request):
        family = resolve_family_group(request)
        return Response(succession.needed_seals(account=request.user, family_group=family))

    def post(self, request):
        family = resolve_family_group(request)
        n = succession.upload_packages(request=request, account=request.user, family_group=family,
                                       items=request.data.get("packages"))
        return Response({"saved": n})


class SuccessionMineView(APIView):
    """My vaults' releases under way, for the owner's cancel banner (works even if recorded deceased)."""

    def get(self, request):
        return Response(succession.my_releases(account=request.user))


class SuccessionCancelView(APIView):
    def post(self, request, release_id):
        succession.cancel(request=request, account=request.user, release_id=release_id,
                          password=request.data.get("password") or "")
        return Response({"cancelled": True})


class InheritanceListView(APIView):
    """Vaults offered to me (shown in my Vault tab)."""

    def get(self, request):
        return Response(succession.offers_for(account=request.user))


class InheritanceAcceptView(APIView):
    def post(self, request, release_id):
        release = succession.accept(request=request, account=request.user, release_id=release_id,
                                    password=request.data.get("password") or "")
        return Response(succession.serialize_release(release, request.user))


class InheritanceDeclineView(APIView):
    def post(self, request, release_id):
        succession.decline(account=request.user, release_id=release_id)
        return Response({"declined": True})


class InheritancePackageView(APIView):
    def get(self, request, release_id):
        return Response(succession.package_for(request=request, account=request.user, release_id=release_id))


class InheritanceClaimView(APIView):
    def post(self, request, release_id):
        family = resolve_family_group(request)
        copy = succession.claim(request=request, account=request.user, release_id=release_id,
                                sealed_key=request.data.get("sealed_key"))
        return Response(_vault(copy.vault, copy), status=status.HTTP_201_CREATED)


class SuccessionReviewView(APIView):
    def get(self, request):
        family = resolve_family_group(request)
        return Response(succession.reviews_for(account=request.user, family_group=family))

    def post(self, request):
        family = resolve_family_group(request)
        succession.review(account=request.user, family_group=family, release_id=request.data.get("release_id"),
                          note=request.data.get("note") or "")
        return Response({"reviewed": True})
