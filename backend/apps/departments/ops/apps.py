from django.apps import AppConfig


class OpsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.departments.ops"
    label = "ops"
    verbose_name = "D20 System Administration and Technical Operations"

    def ready(self) -> None:
        from .signals import connect

        connect()
