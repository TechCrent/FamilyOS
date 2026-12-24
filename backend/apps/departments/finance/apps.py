from django.apps import AppConfig


class FinanceConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.departments.finance"
    label = "finance"
    verbose_name = "D07 Family Finance and Accounting"

    def ready(self):
        # Register this department's per-record visibility rules (ADR 0001).
        from . import visibility  # noqa: F401
        # The documents finance records take.
        from . import documents_links  # noqa: F401
