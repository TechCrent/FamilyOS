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
        # Deleting and correcting with approval: answers on those requests come back here.
        from . import changes  # noqa: F401
        # A family vote on a disputed decision comes back here.
        from . import disputes  # noqa: F401
