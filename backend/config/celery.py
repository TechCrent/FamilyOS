import os

from celery import Celery

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

# Every task passes the emergency-shutdown gate (apps/departments/ops/celery_gate.py).
app = Celery("familyos", task_cls="apps.departments.ops.celery_gate:PausableTask")
app.config_from_object("django.conf:settings", namespace="CELERY")
app.autodiscover_tasks()
