from django.apps import AppConfig


class MessagingConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.departments.messaging"
    label = "messaging"
    verbose_name = "D10 Communications and Messaging"

    def ready(self):
        # Register this department's per-record visibility rule (ADR 0001).
        from . import visibility  # noqa: F401
