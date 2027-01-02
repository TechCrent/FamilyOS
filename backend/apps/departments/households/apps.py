from django.apps import AppConfig


class HouseholdsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.departments.households"
    label = "households"
    verbose_name = "D17 Household and Domestic Management"

    def ready(self):
        # Register this department's per-record visibility rule (ADR 0001).
        from . import visibility  # noqa: F401
        from apps.departments.properties import parts

        from . import home_asks

        parts.holds(home_asks.parts_hold)
