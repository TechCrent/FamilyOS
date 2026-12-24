from django.apps import AppConfig


class BusinessesConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.departments.businesses"
    label = "businesses"
    verbose_name = "D06 Business Management"

    def ready(self):
        # Register this department's per-record visibility rules (ADR 0001).
        from . import visibility  # noqa: F401
        # The documents a business takes.
        from . import documents_links  # noqa: F401
