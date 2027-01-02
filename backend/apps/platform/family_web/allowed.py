"""What the web version may call (ADR 0007). Anything not listed is refused, whatever the page asks for."""

from __future__ import annotations

AREAS = frozenset({
    "activity", "analytics", "approvals", "assistant", "audit", "authz", "businesses", "calendar", "circle", "contacts",
    "dashboards", "deals", "directory", "documents", "education", "families", "family-web", "finance", "governance", "households", "messages",
    "navigation", "notifications", "places", "properties", "search", "social", "tasks", "welfare", "workflows",
})
# Signing in, passwords and authenticators work differently here, so only these from the sign-in area.
AUTH_PATHS = frozenset({
    "auth/session", "auth/logout", "auth/file-ticket", "auth/my-details", "auth/username/change",
})
# Answered even after today's time is up, so the page can say so and sign out.
AFTER_TIME_UP = frozenset({"auth/session", "auth/logout"})


def _path(path: str) -> str:
    return path.removeprefix("/api/v1/").strip("/") if path.startswith("/api/v1/") else ""


def may_call(path: str) -> bool:
    inner = _path(path)
    parts = inner.split("/")
    if ".." in parts or "" in parts:
        return False
    if parts[0] == "auth":
        return inner in AUTH_PATHS
    if inner == "undo":  # taking back a task, event or contact you made seconds ago (common/undo.py)
        return True
    # The console's own pages stay the console's, in every area.
    return parts[0] in AREAS and "console" not in parts


def works_after_time_up(path: str) -> bool:
    return _path(path) in AFTER_TIME_UP
