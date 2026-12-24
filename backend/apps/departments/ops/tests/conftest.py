import pytest

from apps.departments.ops import service_checks


@pytest.fixture(autouse=True)
def _console_answers(monkeypatch):
    """The Console check never really calls WEB_APP_URL in tests: by default the console answers 200."""
    calls = []

    def fake(url, timeout):
        calls.append(url)
        return 200

    monkeypatch.setattr(service_checks, "_fetch_status", fake)
    return calls
