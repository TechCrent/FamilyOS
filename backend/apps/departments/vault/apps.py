from django.apps import AppConfig


class VaultConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.departments.vault"
    label = "vault"
    verbose_name = "D12 Vault and Secrets Management"

    def ready(self):
        from . import audience  # noqa: F401  (registers who can open a vault)
        from apps.platform.authn.signals import device_revoked

        from .services import forget_device

        def _on_device_revoked(sender, account, device, **kwargs):
            forget_device(account=account, device=device)

        # Strong reference so the receiver lives as long as the app.
        self._on_device_revoked = _on_device_revoked
        device_revoked.connect(_on_device_revoked, dispatch_uid="vault.forget_device")
