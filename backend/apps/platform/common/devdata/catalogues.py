"""Put back the lookup rows that data migrations insert and a flush removes."""

import importlib

from django.apps import apps

_SEEDS = (
    "apps.departments.documents.migrations.0002_seed_system_categories",
    "apps.departments.tasks.migrations.0002_seed_system_categories",
    "apps.departments.welfare.migrations.0002_seed_categories",
    "apps.departments.directory.migrations.0002_seed_categories",
    "apps.departments.analytics.migrations.0002_dashboard_widgets",
)


def restore_system_catalogues() -> None:
    """Replay catalogue seeds against the live models.

    Django flush keeps the migration history, so those RunPython operations
    do not run again. get_model on the live app registry returns the current
    model, which is what the seed functions write.
    """
    for path in _SEEDS:
        module = importlib.import_module(path)
        module.seed(apps, None)
