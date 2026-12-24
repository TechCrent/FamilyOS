"""Shared list filters for the administrator view.

Every console tab filters by person: `?person=<id>,<id>` with person ids or
usernames. Filters only narrow what the caller may already see; they never
widen it.
"""

from __future__ import annotations

import datetime
import uuid

from apps.platform.common.exceptions import ValidationPlatformError


def _is_uuid(value: str) -> bool:
    try:
        uuid.UUID(value)
        return True
    except ValueError:
        return False


def person_ids(params) -> set[str] | None:
    """The person ids named by `?person=`, or None when there is no person filter.

    Usernames are turned into their account's person id; unknown names match nobody.
    """
    raw = [v.strip() for v in (params.get("person") or "").split(",") if v.strip()]
    if not raw:
        return None
    ids = {v for v in raw if _is_uuid(v)}
    names = [v for v in raw if not _is_uuid(v)]
    if names:
        from apps.platform.identity.models import UserAccount

        ids |= {str(pid) for pid in UserAccount.objects.filter(username__in=names).values_list("person_id", flat=True) if pid}
    return ids


def account_person(account) -> str | None:
    """An account's person id as a string, or None."""
    return str(account.person_id) if account is not None and getattr(account, "person_id", None) else None


def date_param(params, name: str) -> datetime.date | None:
    value = (params.get(name) or "").strip()
    if not value:
        return None
    try:
        return datetime.date.fromisoformat(value)
    except ValueError:
        raise ValidationPlatformError(f"{name} must be a date (year-month-day).")


def flag(params, name: str) -> bool:
    return (params.get(name) or "").strip().lower() in {"1", "true", "yes"}
