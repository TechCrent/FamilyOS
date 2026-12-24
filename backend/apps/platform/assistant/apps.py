from django.apps import AppConfig


class AssistantConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.platform.assistant"
    label = "assistant"
    verbose_name = "D01 Assistant (help only, provider-neutral)"

    def ready(self):
        from apps.platform.common.crypto import register_encrypted_field

        from . import visibility  # noqa: F401 (registers its rule)
        from .jobs import TEXTS_PURPOSE

        register_encrypted_field("assistant.AssistantJob", "texts_encrypted", TEXTS_PURPOSE)
