from django.apps import AppConfig


class FamiliesConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.departments.families"
    label = "families"

    def ready(self):
        # Registers what happens when a vote on a death or incapacity is decided.
        # And who may read family news.
        from . import life_status, news  # noqa: F401
