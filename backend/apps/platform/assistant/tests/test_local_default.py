"""A local, OpenAI-compatible model (Ollama, llama.cpp, vLLM) can be the server's default provider."""

import pytest

from apps.platform.assistant.providers import get_provider


@pytest.mark.django_db
def test_local_model_is_ready_as_the_server_default(settings):
    settings.ASSISTANT_PROVIDER = "local"
    settings.ASSISTANT_LOCAL_URL = "http://localhost:11434/v1"
    settings.ASSISTANT_MODEL = "llama3.1:8b"

    provider = get_provider("chat")

    assert provider.model == "llama3.1:8b"
    assert provider.base_url == "http://localhost:11434/v1"
    assert provider.ready() == (True, "")


@pytest.mark.django_db
def test_local_default_without_a_model_says_so(settings):
    settings.ASSISTANT_PROVIDER = "local"
    settings.ASSISTANT_LOCAL_URL = "http://localhost:11434/v1"
    settings.ASSISTANT_MODEL = ""

    assert get_provider("chat").ready() == (False, "needs a model name")
