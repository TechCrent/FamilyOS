"""Who can open a vault (Batch 12.3): exactly the people holding its current key. Nothing else opens a
vault, so this list is complete by construction. Only an owner may ask."""

from apps.platform.authz.audience import register_audience
from apps.platform.common.exceptions import PermissionDeniedError

from .models import VaultKeyCopy


@register_audience("Vault")
def vault_audience(*, account, family_group, object_id):
    from .services import get_vault

    vault, copy = get_vault(account=account, vault_id=object_id, family_group=family_group)
    if copy.role != VaultKeyCopy.Role.OWNER:
        raise PermissionDeniedError("Not found.")
    copies = VaultKeyCopy.objects.filter(vault=vault, key_version=vault.key_version).select_related("account__person")
    return [(c.account, "Owner" if c.role == VaultKeyCopy.Role.OWNER else "Can open it, can't change it (inherited)")
            for c in copies if c.account.is_active]
