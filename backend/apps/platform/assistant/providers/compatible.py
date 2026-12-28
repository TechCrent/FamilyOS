"""Every service with an OpenAI-compatible interface, through one adapter (FamilyAI stage 8): OpenAI, Gemini,
Mistral, Groq, xAI (Grok), OpenRouter, DeepSeek, any other OpenAI-compatible service, and the family's own model behind llama.cpp or Ollama. What each one is called and where it
is sits in catalog.py. Not usable without a key, a model and prices, all set on purpose."""

from __future__ import annotations

from decimal import Decimal

from .catalog import Service
from .engine import EngineProvider

REACHABLE_TIMEOUT_SECONDS = 5


class CompatibleProvider(EngineProvider):
    def __init__(self, service: Service, *, api_key: str, model: str = "", price_in=None, price_out=None,
                 base_url: str = "", transport=None):
        self.service = service
        self.name = service.code
        self.api_key = api_key
        self.model = model
        self.base_url = base_url or service.base_url
        self.transport = transport  # tests only: no request leaves the machine
        self.output_tool = not service.native_answers
        self.local = service.code == "local"
        self.priced = self.local or (price_in is not None and price_out is not None)
        self.price_in = Decimal(str(price_in or 0))
        self.price_out = Decimal(str(price_out or 0))

    def ready(self):
        if (self.local or self.service.url_setting) and not self.base_url:
            return False, "needs its address on the server"
        if not self.local and not self.service.url_setting and not self.api_key:
            return False, "needs an API key"
        if not self.model:
            return False, "needs a model name"
        if not self.priced:
            return False, "needs its prices"
        try:
            import openai  # noqa: F401
            import pydantic_ai  # noqa: F401
        except ImportError:
            return False, "the AI packages aren't installed on the server"
        return True, ""

    def reachable(self):
        """Asks for the list of models, which is free: it shows the service answers and takes our key."""
        import openai

        extra = {}
        if self.transport is not None:
            import httpx2

            extra["http_client"] = httpx2.Client(transport=self.transport)
        try:
            with openai.OpenAI(api_key=self.api_key or "none", base_url=self.base_url, max_retries=1,
                               timeout=REACHABLE_TIMEOUT_SECONDS, **extra) as client:
                client.models.list()
        except (openai.AuthenticationError, openai.PermissionDeniedError):
            return False, "its API key was refused"
        except openai.NotFoundError:
            return True, ""  # it answers, but keeps no list to look at
        except openai.APIError:
            return False, f"{self.service.name} isn't answering"
        return True, ""

    def _sdk(self):
        import openai

        return openai

    def _model(self):
        import openai
        from pydantic_ai.models.openai import OpenAIChatModel
        from pydantic_ai.providers.openai import OpenAIProvider
        from pydantic_ai.providers.openai_compatible import OpenAICompatibleProvider

        extra = {}
        if self.transport is not None:
            import httpx2

            extra["http_client"] = httpx2.AsyncClient(transport=self.transport)
        # The address and key are always given, so the package never falls back to OpenAI or to a key of its own.
        client = openai.AsyncOpenAI(api_key=self.api_key or "none", base_url=self.base_url, max_retries=2,
                                    timeout=300 if self.local else 90, **extra)
        if self.service.code == "openai":
            return OpenAIChatModel(self.model, provider=OpenAIProvider(openai_client=client)), client.close
        # Only OpenAI itself is sure to take its newer name for the answer limit.
        return OpenAIChatModel(self.model, provider=OpenAICompatibleProvider(self.service.code, openai_client=client),
                               profile={"openai_chat_supports_max_completion_tokens": False}), client.close

    def _settings(self, *, max_tokens, tools):
        from pydantic_ai.models.openai import OpenAIChatModelSettings

        # OpenAI can keep answers for its own dashboard: asked not to.
        return OpenAIChatModelSettings(max_tokens=max_tokens,
                                       **({"openai_store": False} if self.service.code == "openai" else {}))
