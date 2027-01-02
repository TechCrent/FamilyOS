from django.apps import AppConfig


class PropertiesConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.departments.properties"
    label = "properties"
    verbose_name = "D05 Estate and Property Management"

    def ready(self):
        # Register this department's per-record visibility rules (ADR 0001).
        from . import visibility  # noqa: F401
        # The documents a property takes.
        from . import documents_links  # noqa: F401
        # Building work and furniture: what holds a part, and how requests are answered.
        from . import building, items  # noqa: F401
        # The photos and papers building work takes.
        from . import building_papers  # noqa: F401
