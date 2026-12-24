from django.apps import AppConfig


class GovernanceConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.departments.governance"
    label = "governance"
    verbose_name = "D14 Governance, Administration and Succession"

    def ready(self):
        # Register this department's per-record visibility rules (ADR 0001).
        from . import visibility  # noqa: F401
