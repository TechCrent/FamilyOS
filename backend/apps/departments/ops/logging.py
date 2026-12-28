"""D20 §11 technical logging.

- Every log line carries the current request id (set by RequestContextMiddleware),
  so a request can be followed through logs, audit records and the response.
- RedactSecretsFilter scrubs passwords, tokens, keys and long encoded blobs
  from log text before it is written anywhere (rule 9: logs must not expose
  secrets). It is a safety net; code should not log such values at all.
- JsonFormatter writes one JSON object per line (LOG_FORMAT=json) for log
  collection tools.

Loaded by config/settings.py LOGGING at start-up, so it imports nothing from
Django's app registry.
"""

from __future__ import annotations

import contextvars
import json
import logging
import re

request_id_var: contextvars.ContextVar[str] = contextvars.ContextVar("request_id", default="-")

REDACTED = "[redacted]"
_PATTERNS = [
    # A private calendar link carries its secret in the path (calendars/feed_views.py).
    (re.compile(r"(/calendar/feed/)[A-Za-z0-9_-]+"), r"\1" + REDACTED),
    # So does a download link for the phone apps (updates/links.py).
    (re.compile(r"((?:/apps)?/get/)[^/\s\"']+"), r"\1" + REDACTED),
    # Google's answer to the optional Google Calendar connection comes back in the query (calendars/google_views.py).
    (re.compile(r"(/calendar/google/callback/\?)[^\s\"']*"), r"\1" + REDACTED),
    # Authorization: Bearer <token>
    (re.compile(r"(?i)\b(bearer)\s+[A-Za-z0-9._~+/=-]+"), r"\1 " + REDACTED),
    # name=value / "name": "value" for sensitive names
    (
        re.compile(
            r"""(?ix)
            (["']?\b(?:password|passphrase|passwd|secret|token|api[_-]?key|private[_-]?key|
                     otp_code|recovery[_-]?key|authorization|cookie|sessionid|csrftoken|ticket|x-session-proof|x-csrf-token)\b["']?
             \s*[:=]\s*["']?)
            ([^"'\s,;&}]+)
            """
        ),
        r"\1" + REDACTED,
    ),
]
# Long base64/hex-like blobs (keys, ciphertext, tokens). UUIDs (36 chars) are
# kept, and so are URL paths: a path like /api/v1/x/<uuid>/y/ is a long run of
# the same characters, but request logs need it.
_BLOB = re.compile(r"[A-Za-z0-9+/_=-]{48,}")


def _blob(match: re.Match) -> str:
    text = match.group(0)
    return text if text.startswith("/") else REDACTED


def redact(text: str) -> str:
    for pattern, replacement in _PATTERNS:
        text = pattern.sub(replacement, text)
    return _BLOB.sub(_blob, text)


class RequestIdFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        if not getattr(record, "request_id", None) or record.request_id == "-":
            record.request_id = request_id_var.get()
        return True


class RedactSecretsFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        try:
            message = record.getMessage()
        except Exception:  # a broken format string must not lose the log line
            message = str(record.msg)
        cleaned = redact(message)
        if cleaned != message:
            record.msg, record.args = cleaned, None
        return True


class JsonFormatter(logging.Formatter):
    def __init__(self, *args, environment: str = "", **kwargs):
        super().__init__(*args, **kwargs)
        self.environment = environment

    def format(self, record: logging.LogRecord) -> str:
        data = {
            "ts": self.formatTime(record, "%Y-%m-%dT%H:%M:%S%z"),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "request_id": getattr(record, "request_id", "-"),
        }
        if self.environment:
            data["environment"] = self.environment
        for key in ("method", "path", "status", "duration_ms"):
            if hasattr(record, key):
                data[key] = redact(getattr(record, key)) if key == "path" else getattr(record, key)
        if record.exc_info:
            data["exception"] = redact(self.formatException(record.exc_info))
        return json.dumps(data, default=str)
