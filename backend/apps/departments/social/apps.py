from django.apps import AppConfig


class SocialConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.departments.social"
    label = "social"
    verbose_name = "D03 Relationships and Social Connections"

    def ready(self):
        # Register this department's per-record visibility rules (ADR 0001).
        from . import visibility  # noqa: F401
