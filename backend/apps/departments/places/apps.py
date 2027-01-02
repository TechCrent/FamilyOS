from django.apps import AppConfig


class PlacesConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.departments.places"
    label = "places"

    def ready(self):
        from . import registry

        registry.load()
        # Per-record visibility (ADR 0001), the answers to requests, and deleting for every kind.
        from . import lifecycle, requests, visibility  # noqa: F401
