"""Talking to Google, and nothing else.

Only three fixed Google hosts, always over https, with a timeout and no redirects followed. Tokens are never logged or put
in an error: an error carries Google's short reason word (like "invalid_grant") and the status, nothing more. Tests replace
`_send` with a fake Google; no other code here touches the network.
"""

from __future__ import annotations

import base64
import hashlib
import json
import secrets
import urllib.error
import urllib.parse
import urllib.request

from django.conf import settings
from django.core.cache import cache

SCOPE = "https://www.googleapis.com/auth/calendar.app.created"
AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
REVOKE_URL = "https://oauth2.googleapis.com/revoke"
API = "https://www.googleapis.com/calendar/v3"
HOSTS = {"accounts.google.com", "oauth2.googleapis.com", "www.googleapis.com"}
TIMEOUT = 15
MAX_BODY = 8 * 1024 * 1024
CALLBACK_PATH = "/api/v1/calendar/google/callback/"


class GoogleError(Exception):
    def __init__(self, status: int = 0, reason: str = ""):
        super().__init__(f"Google answered {status} {reason}".strip())
        self.status, self.reason = status, reason


class InvalidGrant(GoogleError):
    """The person took the permission back, or it lapsed: they must connect again."""


class Transient(GoogleError):
    """Busy, rate limited, down or unreachable: try again later, slower."""


class NotFound(GoogleError):
    pass


class Gone(GoogleError):
    pass


class Conflict(GoogleError):
    pass


class PreconditionFailed(GoogleError):
    pass


def configured() -> bool:
    return bool(getattr(settings, "GOOGLE_CALENDAR_CLIENT_ID", "") and getattr(settings, "GOOGLE_CALENDAR_CLIENT_SECRET", ""))


def redirect_uri(request=None) -> str:
    base = (getattr(settings, "GOOGLE_CALENDAR_REDIRECT_BASE_URL", "") or getattr(settings, "CIRCLE_INVITE_BASE_URL", "") or "").rstrip("/")
    if not base and request is not None:
        base = request.build_absolute_uri("/").rstrip("/")
    return base + CALLBACK_PATH


# --- the one place that touches the network ---------------------------------------------------------------------------------


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


_opener = urllib.request.build_opener(_NoRedirect)


def _send(method: str, url: str, headers: dict, body: bytes | None) -> tuple[int, dict]:
    parts = urllib.parse.urlsplit(url)
    if parts.scheme != "https" or parts.hostname not in HOSTS:
        raise GoogleError(0, "blocked_host")
    request = urllib.request.Request(url, data=body, method=method, headers=headers)
    try:
        with _opener.open(request, timeout=TIMEOUT) as response:
            status, raw = response.status, response.read(MAX_BODY)
    except urllib.error.HTTPError as exc:
        status, raw = exc.code, exc.read(MAX_BODY)
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise Transient(0, "unreachable") from exc
    try:
        data = json.loads(raw) if raw else {}
    except ValueError:
        data = {}
    return status, data if isinstance(data, dict) else {}


def _reason(data: dict) -> str:
    error = data.get("error")
    if isinstance(error, str):
        return error[:40]
    if isinstance(error, dict):
        errors = error.get("errors") or [{}]
        return str((errors[0] or {}).get("reason", "") or error.get("status", ""))[:40]
    return ""


def _raise_for(status: int, data: dict):
    reason = _reason(data)
    if status in (429,) or status >= 500 or status == 403 and reason != "forbidden":
        raise Transient(status, reason)
    table = {404: NotFound, 410: Gone, 409: Conflict, 412: PreconditionFailed}
    raise table.get(status, GoogleError)(status, reason)


# --- the sign-in steps ------------------------------------------------------------------------------------------------------


def new_verifier() -> str:
    return secrets.token_urlsafe(48)


def _challenge(verifier: str) -> str:
    return base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")


def auth_url(*, state: str, verifier: str, redirect: str) -> str:
    query = urllib.parse.urlencode({
        "client_id": settings.GOOGLE_CALENDAR_CLIENT_ID, "redirect_uri": redirect, "response_type": "code", "scope": SCOPE,
        "access_type": "offline", "prompt": "consent", "state": state, "code_challenge": _challenge(verifier),
        "code_challenge_method": "S256"})
    return f"{AUTH_URL}?{query}"


def _form(url: str, fields: dict) -> tuple[int, dict]:
    body = urllib.parse.urlencode({**fields, "client_id": settings.GOOGLE_CALENDAR_CLIENT_ID,
                                   "client_secret": settings.GOOGLE_CALENDAR_CLIENT_SECRET}).encode()
    return _send("POST", url, {"Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"}, body)


def exchange_code(*, code: str, verifier: str, redirect: str) -> str:
    """The refresh token for a code Google sent back. Anything short of the one permission we ask for is a failure."""
    status, data = _form(TOKEN_URL, {"grant_type": "authorization_code", "code": code, "code_verifier": verifier,
                                     "redirect_uri": redirect})
    if status != 200:
        if status == 400:
            raise InvalidGrant(status, _reason(data))
        _raise_for(status, data)
    refresh = data.get("refresh_token")
    if not refresh or SCOPE not in str(data.get("scope", "")).split():
        raise InvalidGrant(status, "no_permission")
    return str(refresh)


def access_token(link_id, refresh_token: str) -> str:
    key = f"gcal-at-{link_id}"
    cached = cache.get(key)
    if cached:
        return cached
    status, data = _form(TOKEN_URL, {"grant_type": "refresh_token", "refresh_token": refresh_token})
    if status == 400 or status == 401:
        raise InvalidGrant(status, _reason(data) or "invalid_grant")
    if status != 200 or not data.get("access_token"):
        _raise_for(status, data)
    cache.set(key, data["access_token"], timeout=max(60, int(data.get("expires_in", 3600)) - 120))
    return data["access_token"]


def forget_access_token(link_id) -> None:
    cache.delete(f"gcal-at-{link_id}")


def revoke(refresh_token: str) -> None:
    """Best effort: the person's grant is withdrawn at Google. Failure is not an error for the caller."""
    try:
        _form(REVOKE_URL, {"token": refresh_token})
    except GoogleError:
        pass


# --- the calendar --------------------------------------------------------------------------------------------------------


def call(link, refresh_token: str, method: str, path: str, *, params: dict | None = None, body: dict | None = None,
         etag: str = "") -> dict:
    """One Calendar API request as the person. Returns the answer's JSON ({} for an empty one)."""
    url = API + path + ("?" + urllib.parse.urlencode(params) if params else "")
    for attempt in (1, 2):
        headers = {"Authorization": "Bearer " + access_token(link.id, refresh_token), "Accept": "application/json"}
        if body is not None:
            headers["Content-Type"] = "application/json"
        if etag:
            headers["If-Match"] = etag
        status, data = _send(method, url, headers, json.dumps(body).encode() if body is not None else None)
        if status == 401 and attempt == 1:
            forget_access_token(link.id)
            continue
        if status < 300:
            return data
        if status == 401:
            raise InvalidGrant(status, "unauthorized")
        _raise_for(status, data)
    return {}
