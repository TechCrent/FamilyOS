"""Actions on the web that need the passkey again."""

from __future__ import annotations

from apps.platform.common.exceptions import StepUpRequiredError

FRESH_SECONDS = 300


def require_fresh(session) -> None:
    if not session.has_recent_step_up(FRESH_SECONDS):
        raise StepUpRequiredError("Use your passkey to do this.")
