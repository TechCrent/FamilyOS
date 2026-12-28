from django.apps import AppConfig


class CalendarsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.departments.calendars"
    label = "calendars"
    verbose_name = "D08 Calendar and Events Management"

    def ready(self):
        # Register this department's per-record visibility rules (ADR 0001).
        from . import visibility  # noqa: F401

        from apps.platform.common.crypto import register_encrypted_field

        from .google_models import REFRESH_PURPOSE, VERIFIER_PURPOSE

        # The optional Google Calendar link: the refresh token and the one-time PKCE secret are kept encrypted.
        register_encrypted_field("calendars.GoogleCalendarLink", "refresh_token_encrypted", REFRESH_PURPOSE)
        register_encrypted_field("calendars.GoogleAuthState", "pending_refresh_encrypted", REFRESH_PURPOSE)
        register_encrypted_field("calendars.GoogleAuthState", "verifier_encrypted", VERIFIER_PURPOSE)
