"""Where the family lives, from the server's settings (docs/setup/region.md)."""

from django.conf import settings


def home_currency() -> str:
    """The currency a new record starts with when nobody chose one."""
    return settings.HOME_CURRENCY
