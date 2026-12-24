from django.apps import AppConfig


class EducationConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.departments.education"
    label = "education"
    verbose_name = "D16 Education and Personal Development"

    def ready(self):
        # Register this department's per-record visibility rule (ADR 0001).
        from . import visibility  # noqa: F401
        # The documents an enrolment takes.
        from . import documents_links  # noqa: F401