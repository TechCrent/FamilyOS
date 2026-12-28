import pytest
from django.core.cache import cache

from apps.departments.ops import service_checks
from apps.platform.assistant.providers.anthropic import AnthropicProvider


@pytest.fixture(autouse=True)
def _console_answers(monkeypatch):
    """The Console check never really calls WEB_APP_URL in tests: by default the console answers 200."""
    calls = []

    def fake(url, timeout):
        calls.append(url)
        return 200

    monkeypatch.setattr(service_checks, "_fetch_status", fake)
    return calls


@pytest.fixture(autouse=True)
def _outside_services_answer(monkeypatch):
    """The AI provider is never really asked in tests: by default it accepts us. Nothing is kept between tests."""
    cache.clear()
    monkeypatch.setattr(AnthropicProvider, "reachable", lambda self: (True, ""))
    yield
    cache.clear()
