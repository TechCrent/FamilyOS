"""What happens after a decision, by the kind of record the request is about.

A feature that puts its records to a vote registers a handler for its source type.
Every decision on such a request, wherever it was made, is handed to the handler.
"""

from __future__ import annotations

_HANDLERS: dict[str, list] = {}


def register(source_type: str, handler) -> None:
    _HANDLERS.setdefault(source_type, []).append(handler)


def run(request) -> None:
    for handler in _HANDLERS.get(request.source_object_type or "", []):
        handler(request)
