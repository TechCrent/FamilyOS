from django.apps import AppConfig


class TasksConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.departments.tasks"
    label = "tasks"
    verbose_name = "D09 Tasks and Responsibilities Management"

    def ready(self):
        # Register this department's per-record visibility rule (ADR 0001).
        from . import visibility  # noqa: F401
        from django.db.models.signals import post_delete

        from .models import Task
        from .work import drop_empty_series

        post_delete.connect(drop_empty_series, sender=Task, dispatch_uid="tasks-drop-empty-series")
