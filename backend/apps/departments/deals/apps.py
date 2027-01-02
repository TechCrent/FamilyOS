from django.apps import AppConfig


class DealsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.departments.deals"
    label = "deals"
    verbose_name = "Deals"

    def ready(self):
        # Per-record visibility (ADR 0001), the documents a deal takes, and its answers to requests (places/).
        from . import documents_links  # noqa: F401
        from . import visibility  # noqa: F401
