from django.apps import AppConfig


class AuditConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.platform.audit"
    label = "audit"

    def ready(self):
        # Registers what happens when dispute and full-log votes are decided.
        from . import oversight  # noqa: F401
