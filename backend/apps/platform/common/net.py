"""The address a request really came from (R6).

`X-Forwarded-For` is just a header: anyone can send one. It is believed only for the proxies we run
ourselves, counted from the right: each trusted proxy appends the address it received the request from.
With TRUSTED_PROXY_COUNT = 0 (development, tests, no proxy) it is ignored and the connection's own
address is used. Behind the production Caddy proxy it is 1.
"""

from __future__ import annotations

import ipaddress

from django.conf import settings


def _valid(value: str) -> str | None:
    value = (value or "").strip()
    try:
        return str(ipaddress.ip_address(value))
    except ValueError:
        return None


def client_ip(request) -> str | None:
    """The client's address, or None when there's no request or no usable address."""
    if request is None:
        return None
    remote = _valid(request.META.get("REMOTE_ADDR", ""))
    trusted = int(getattr(settings, "TRUSTED_PROXY_COUNT", 0) or 0)
    if trusted <= 0:
        return remote
    hops = [h.strip() for h in (request.META.get("HTTP_X_FORWARDED_FOR") or "").split(",") if h.strip()]
    # The last `trusted` entries were added by our proxies; the one they received it from is the
    # entry just before that, which for a single proxy is the last entry.
    if len(hops) < trusted:
        return remote
    return _valid(hops[-trusted]) or remote
