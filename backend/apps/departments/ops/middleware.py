"""Request context and request logging (D20 §10-11)."""

from __future__ import annotations

import logging
import re
import time
import uuid

from django.http import JsonResponse

from .logging import request_id_var

logger = logging.getLogger("apps.departments.ops.requests")
_VALID_ID = re.compile(r"^[A-Za-z0-9._-]{8,64}$")


class RequestContextMiddleware:
    """First in the chain: gives each request one id, used by logs, audit
    records and the X-Request-ID response header, and logs one line per
    request. The query string is never logged (it can carry tokens)."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        incoming = request.headers.get("X-Request-ID", "")
        # Accept a caller's id only if it is safe to put in logs.
        request.request_id = incoming if _VALID_ID.match(incoming) else str(uuid.uuid4())
        token = request_id_var.set(request.request_id)
        started = time.monotonic()
        try:
            response = self.get_response(request)
            response["X-Request-ID"] = request.request_id
            duration = round((time.monotonic() - started) * 1000, 1)
            level = logging.WARNING if response.status_code >= 500 else logging.INFO
            logger.log(
                level,
                "%s %s %s %sms",
                request.method,
                request.path,
                response.status_code,
                duration,
                extra={
                    "method": request.method,
                    "path": request.path,
                    "status": response.status_code,
                    "duration_ms": duration,
                },
            )
            return response
        finally:
            request_id_var.reset(token)


class PauseMiddleware:
    """Emergency shutdown (ops/pause.py): while paused, every request except the short allowlist gets 503 with
    `Retry-After`, before sessions, the database or any view are touched. Matching is exact on the path the
    router will use, so trailing slashes, case, doubled slashes, dots and encoded characters can't slip past.
    This project has no websocket or streaming routes; were one added, it would be refused the same way."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        from .pause import PAUSED_BODY, RETRY_AFTER_SECONDS, allowed, is_paused

        if is_paused():
            preflight = request.method == "OPTIONS" and "HTTP_ACCESS_CONTROL_REQUEST_METHOD" in request.META
            if not allowed(request.method, request.path_info, preflight=preflight):
                response = JsonResponse(PAUSED_BODY, status=503)
                response["Retry-After"] = str(RETRY_AFTER_SECONDS)
                response["Cache-Control"] = "no-store"
                return response
        return self.get_response(request)
