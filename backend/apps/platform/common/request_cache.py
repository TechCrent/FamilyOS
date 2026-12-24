"""Answers remembered for one request only.

The same checks ("is this person a member of the family?", "what may this account do here?")
run many times while one request is answered: once per record or per rule. They're remembered
for the rest of that request, and forgotten the moment anything is saved or deleted, so a
change made during the request is seen straight away. Outside a request (tests calling services
directly, management commands, background tasks) nothing is remembered.

Saves are watched on every model; deletes only on the apps in common/apps.py REMEMBERED_FROM_APPS.
QuerySet.update(), bulk_create() and bulk_update() send no signals, so a service that changes
permissions, memberships or finance access that way and then checks again in the same request
must call forget() itself.
"""

from __future__ import annotations

import contextvars
from typing import Any, Callable

_store: contextvars.ContextVar[dict | None] = contextvars.ContextVar("request_cache", default=None)


def remembered(key: tuple, compute: Callable[[], Any]) -> Any:
    store = _store.get()
    if store is None:
        return compute()
    if key not in store:
        store[key] = compute()
    return store[key]


def forget(*_args, **_kwargs) -> None:
    """Drop everything remembered: called on every save and delete (signal receivers pass arguments)."""
    store = _store.get()
    if store:
        store.clear()


class RequestCacheMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        token = _store.set({})
        try:
            return self.get_response(request)
        finally:
            _store.reset(token)
