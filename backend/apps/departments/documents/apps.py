from django.apps import AppConfig


class DocumentsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.departments.documents"
    label = "documents"
    verbose_name = "D11 Documents and Records Management"

    def ready(self):
        # Register this department's per-record visibility rule (ADR 0001).
        from . import visibility  # noqa: F401
        # People, households, welfare, calendar, tasks and contacts take documents too (Part B).
        from . import area_links  # noqa: F401
