"""FamilyOS works with any AI service: the named ones (Grok and OpenRouter among them), any other service with an
OpenAI-compatible address, and each of them as the server's default with no console route. No request leaves the
machine: the adapters talk to a fake connection."""

import pytest

from apps.platform.assistant.providers import get_provider
from apps.platform.assistant.providers.catalog import SERVICES

from .test_more_providers import GOOD, KEYS, Fake, _ask, _provider, _tool


@pytest.fixture(autouse=True)
def _no_real_keys(settings):
    for name in KEYS:
        setattr(settings, name, "")
    settings.ASSISTANT_CUSTOM_URL = ""
    settings.ASSISTANT_PRICE_IN_PER_MILLION = None
    settings.ASSISTANT_PRICE_OUT_PER_MILLION = None


@pytest.mark.parametrize("code, address", [("xai", "https://api.x.ai/v1"), ("openrouter", "https://openrouter.ai/api/v1")])
def test_grok_and_openrouter_answer_at_their_own_address(code, address):
    from pydantic_ai.models import override_allow_model_requests

    fake = Fake(_tool("final_answer", GOOD))
    with override_allow_model_requests(True):
        a = _ask(_provider(code, fake))
    assert fake.requests[0][0].startswith(address)
    assert a.parts == GOOD["parts"]


def test_grok_is_named_as_grok_and_groq_stays_a_separate_service():
    assert SERVICES["xai"].name == "xAI (Grok)"
    assert SERVICES["groq"].base_url != SERVICES["xai"].base_url


@pytest.mark.django_db
def test_any_other_compatible_service_works_from_its_address(settings):
    settings.ASSISTANT_PROVIDER = "custom"
    settings.ASSISTANT_CUSTOM_URL = "https://api.together.xyz/v1"
    settings.ASSISTANT_KEY_CUSTOM = "k"
    settings.ASSISTANT_MODEL = "some-model"
    settings.ASSISTANT_PRICE_IN_PER_MILLION = "1"
    settings.ASSISTANT_PRICE_OUT_PER_MILLION = "2"

    provider = get_provider("chat")

    assert provider.base_url == "https://api.together.xyz/v1"
    assert provider.ready() == (True, "")


@pytest.mark.django_db
def test_the_other_service_without_its_address_says_so(settings):
    settings.ASSISTANT_PROVIDER = "custom"
    settings.ASSISTANT_KEY_CUSTOM = "k"
    settings.ASSISTANT_MODEL = "some-model"

    assert get_provider("chat").ready() == (False, "needs its address on the server")


@pytest.mark.django_db
@pytest.mark.parametrize("code", ["openai", "xai", "google", "openrouter"])
def test_each_service_can_be_the_server_default_with_the_settings_prices(settings, code):
    settings.ASSISTANT_PROVIDER = code
    setattr(settings, SERVICES[code].key_setting, "k")
    settings.ASSISTANT_MODEL = "some-model"
    settings.ASSISTANT_PRICE_IN_PER_MILLION = "1"
    settings.ASSISTANT_PRICE_OUT_PER_MILLION = "2"

    assert get_provider("chat").ready() == (True, "")
