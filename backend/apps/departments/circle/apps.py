from django.apps import AppConfig


class CircleConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.departments.circle"
    label = "circle"
    verbose_name = "Family Circle: the wider family"

    def ready(self):
        from apps.platform.common.crypto import register_encrypted_field

        from .requests import CRYPTO_PURPOSE

        register_encrypted_field("circle.CircleRequest", "handoff_encrypted", CRYPTO_PURPOSE)
