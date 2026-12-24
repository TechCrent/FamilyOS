from django.apps import AppConfig


class AnalyticsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.departments.analytics"
    label = "analytics"
    verbose_name = "D19 Analytics and Reporting"

    def ready(self):
        # D01 dashboards present D19 datasets as widgets (ADR 0001: D01
        # presents, D19 owns analytics).
        from . import widgets  # noqa: F401