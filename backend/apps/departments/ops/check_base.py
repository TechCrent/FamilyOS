"""What every health check shares: its result shape, its timeout and a few safe helpers."""

from __future__ import annotations

import time
from dataclasses import asdict, dataclass, field
from urllib.parse import urlparse

from django.conf import settings

TIMEOUT_SECONDS = 2.0


@dataclass
class CheckResult:
    key: str
    name: str
    kind: str
    status: str
    latency_ms: float | None = None
    version: str = ""
    location: str = ""
    detail: dict = field(default_factory=dict)

    def as_dict(self) -> dict:
        return asdict(self)


def environment_name() -> str:
    return getattr(settings, "APP_ENVIRONMENT", "development")


def safe_location(url: str) -> str:
    """host:port/path of a URL, with any username and password removed."""
    if not url:
        return ""
    parsed = urlparse(url)
    host = parsed.hostname or ""
    port = f":{parsed.port}" if parsed.port else ""
    path = parsed.path if parsed.path not in ("", "/") else ""
    return f"{parsed.scheme}://{host}{port}{path}" if parsed.scheme else url.split("@")[-1]


def timed(fn):
    start = time.monotonic()
    value = fn()
    return value, round((time.monotonic() - start) * 1000, 1)
