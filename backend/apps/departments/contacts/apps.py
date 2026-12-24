from django.apps import AppConfig


class ContactsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.departments.contacts"
    label = "contacts"
    verbose_name = "D04 Contacts Directory"

    def ready(self):
        # Register this department's per-record visibility rules (ADR 0001).
        from . import visibility  # noqa: F401
