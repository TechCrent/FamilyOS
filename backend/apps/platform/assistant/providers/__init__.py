"""Which provider answers. Keys come only from the server's settings file, one per provider; they never reach the
apps or the database. The console's routes (AIRoute) choose provider and model per job; without a route, the
settings file decides, as before.

Trust (ADR 0005, stage 8): every job but one carries family data and may only go to a trusted provider, its fallback
included. The exception is "phone", short phone requests sent with nothing from the family's records."""

from __future__ import annotations

import contextlib
import contextvars
import logging

from django.conf import settings
from django.core.cache import cache

from .base import Answer, Limits, Provider, ProviderUnavailable, Source  # noqa: F401
from .catalog import SERVICES
from .unavailable import UnavailableProvider

log = logging.getLogger(__name__)

NO_FAMILY_DATA = frozenset({"phone"})
LAST_ERROR_KEY = "assistant:last-error"
LAST_ERROR_SECONDS = 24 * 60 * 60


def provider_key(code: str) -> str:
    """The provider's key from the settings file. The first one, ASSISTANT_API_KEY, is the Anthropic key. For the
    family's own model it's the address."""
    service = SERVICES.get(code)
    return (getattr(settings, service.key_setting, "") or "") if service else ""


def _anthropic(model="", price_in=None, price_out=None):
    from .anthropic import AnthropicProvider

    return AnthropicProvider(api_key=provider_key("anthropic"),
                             model=model or getattr(settings, "ASSISTANT_MODEL", "") or "",
                             price_in=price_in if price_in is not None else getattr(settings, "ASSISTANT_PRICE_IN_PER_MILLION", None),
                             price_out=price_out if price_out is not None else getattr(settings, "ASSISTANT_PRICE_OUT_PER_MILLION", None))


def _compatible(code):
    def build(model="", price_in=None, price_out=None):
        from .compatible import CompatibleProvider

        service = SERVICES[code]
        url = (getattr(settings, service.url_setting, "") or "") if service.url_setting else ""
        return CompatibleProvider(service, model=model, price_in=price_in, price_out=price_out,
                                  api_key="" if code == "local" else provider_key(code), base_url=url)

    return build


def _test(**_):
    from .test import TestProvider

    return TestProvider()


PROVIDERS = {code: _anthropic if code == "anthropic" else _compatible(code) for code in SERVICES} | {"test": _test}
NAMES = {code: s.name for code, s in SERVICES.items()} | {"test": "Test (no AI)"}

# The question set tries a provider without moving any job to it.
_trying: contextvars.ContextVar = contextvars.ContextVar("assistant_provider_on_trial", default=None)


@contextlib.contextmanager
def trying(provider: Provider):
    token = _trying.set(provider)
    try:
        yield
    finally:
        _trying.reset(token)


def build(row, model: str = "") -> Provider:
    """The provider in an AIProvider row, with its prices from the console."""
    return PROVIDERS[row.code](model=model, price_in=row.price_in_per_million, price_out=row.price_out_per_million)


def _usable(row, model: str, job: str) -> Provider:
    if not row.enabled or row.code not in PROVIDERS:
        return UnavailableProvider("the chosen AI provider is turned off")
    if not row.trusted and job not in NO_FAMILY_DATA:
        return UnavailableProvider("the chosen AI provider isn't trusted with family data")
    return build(row, model)


def _on_the_server() -> str:
    return (getattr(settings, "ASSISTANT_PROVIDER", "") or "").strip().lower()


def get_provider(job: str = "chat") -> Provider:
    if _trying.get() is not None:
        return _trying.get()
    name = _on_the_server()
    if name not in PROVIDERS:
        return UnavailableProvider("needs an AI provider" if name else "needs an API key")
    if name == "test":
        return _test()
    route = routed(job)
    if route is None:  # the server's own provider, with the model named on the server (a local model included)
        return PROVIDERS[name](model=getattr(settings, "ASSISTANT_MODEL", "") or "",
                               price_in=getattr(settings, "ASSISTANT_PRICE_IN_PER_MILLION", None),
                               price_out=getattr(settings, "ASSISTANT_PRICE_OUT_PER_MILLION", None))
    return _usable(route.provider, route.model, job)


def another_model(job: str, model: str) -> Provider | None:
    """The provider that does this job, with another of its models. None when there is no such provider to ask."""
    if _trying.get() is not None or _on_the_server() not in PROVIDERS or _on_the_server() == "test":
        return None
    route = routed(job)
    if route is None:  # counted at the prices set on the server: never less than it costs
        provider = PROVIDERS[_on_the_server()](model=model, price_in=getattr(settings, "ASSISTANT_PRICE_IN_PER_MILLION", None),
                                               price_out=getattr(settings, "ASSISTANT_PRICE_OUT_PER_MILLION", None))
    else:
        provider = _usable(route.provider, model, job)
    return provider if provider.ready()[0] else None


def routed(job: str):
    from ..models import AIRoute

    return AIRoute.objects.filter(job=job).select_related("provider", "fallback").first()


def get_fallback(job: str) -> Provider | None:
    """Who answers if the job's provider fails: only one the console chose, that is ready, and never one trusted less
    than the job needs or than the provider it stands in for."""
    if _trying.get() is not None or _on_the_server() not in PROVIDERS:
        return None
    route = routed(job)
    if route is None or route.fallback is None or (route.provider.trusted and not route.fallback.trusted):
        return None
    back = _usable(route.fallback, route.fallback_model, job)
    return back if back.ready()[0] else None


def _remember(error: str) -> None:
    """Why the newest question got no answer, or nothing once one is answered. For the Operations page."""
    if _trying.get() is not None:
        return
    try:
        if error:
            cache.set(LAST_ERROR_KEY, error, LAST_ERROR_SECONDS)
        else:
            cache.delete(LAST_ERROR_KEY)
    except Exception:  # noqa: BLE001 - only a note; the answer, or its own error, is what matters
        log.warning("assistant: the last result couldn't be noted")


def last_error() -> str:
    return cache.get(LAST_ERROR_KEY) or ""


def ask(job: str, *, nothing_made=lambda: True, **kw) -> Answer:
    """Ask the job's provider and, if it fails, its fallback. `nothing_made`: whether a second try is safe; false
    once the first has made a card or a plan, or changed a memory, which trying again would repeat."""
    from apps.departments.ops.pause import refuse_assistant

    refuse_assistant()  # no AI is asked while the service is paused (emergency shutdown)
    provider = get_provider(job)
    try:
        answer = provider.answer(**kw)
    except ProviderUnavailable as failure:
        back = get_fallback(job) if nothing_made() else None
        if back is None:
            _remember(str(failure))
            raise
        log.warning("assistant: %s failed for %s; %s answers", provider.name, job, back.name)
        provider = back
        try:
            answer = back.answer(**kw)
        except ProviderUnavailable as failed_too:
            _remember(str(failed_too))
            raise
    _remember("")
    answer.provider = provider.name
    return answer
