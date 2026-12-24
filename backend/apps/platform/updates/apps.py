from django.apps import AppConfig


class UpdatesConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.platform.updates"
    label = "updates"

    def ready(self):
        from . import visibility  # noqa: F401 - registers who may read update notices
