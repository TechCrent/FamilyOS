from django.apps import AppConfig


class AuthnConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.platform.authn"
    label = "authn"

    def ready(self):
        # Let `manage.py rotate_platform_keys` find encrypted authenticator seeds.
        from apps.platform.common.crypto import register_encrypted_field

        from .services import ENROLMENT_PURPOSE, TOTP_PURPOSE

        register_encrypted_field("authn.TotpAuthenticator", "secret_encrypted", TOTP_PURPOSE)
        register_encrypted_field("authn.EnrolmentReveal", "password_encrypted", ENROLMENT_PURPOSE)
