from django.apps import AppConfig


class WelfareConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.departments.welfare"
    label = "welfare"
    verbose_name = "D15 Family Welfare and Emergency"

    def ready(self):
        # Register this department's per-record visibility rule (ADR 0001).
        from . import visibility  # noqa: F401