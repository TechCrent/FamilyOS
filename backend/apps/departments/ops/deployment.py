"""Where this server runs, in the family's own words (docs/setup/operations.md). Any host: nothing is guessed."""

from __future__ import annotations

from django.conf import settings
from django.utils import timezone

STARTED_AT = timezone.now()
COMMIT_LENGTH = 7


def deployment_info() -> dict:
    name = settings.HOSTING_NAME
    local = settings.APP_ENVIRONMENT in {"development", "testing"}
    return {
        "label": f"Running on {name}" if name else "On this computer" if local else "On your server",
        "environment": settings.APP_ENVIRONMENT,
        "region": settings.HOSTING_REGION or None,
        "version": settings.RELEASE[:COMMIT_LENGTH] or None,
        "started_at": STARTED_AT.isoformat(),
    }
