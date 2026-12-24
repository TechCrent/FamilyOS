"""What every real provider shares (FamilyAI stage 8): how a question is laid out, how much answer the month's cap
can still pay for, counting the cost, and what to say when an answer can't be used. An adapter adds only its
connection, its settings and its prices."""

from __future__ import annotations

import dataclasses
import logging
from decimal import Decimal
from xml.sax.saxutils import escape

from django.utils import timezone

from .base import Answer, Provider, ProviderUnavailable

log = logging.getLogger(__name__)


class EngineProvider(Provider):
    model = ""
    price_in = Decimal("0")  # US dollars per million units
    price_out = Decimal("0")
    # How cached input is billed, as a share of the input price. Full price unless the adapter knows better, so
    # spending is never counted too low.
    cache_write = Decimal("1")
    cache_read = Decimal("1")
    output_tool = False  # the answer comes back through a tool call, not the service's own answer format

    def _sdk(self):
        """The service's client package; its error classes have the same names in each."""
        raise NotImplementedError

    def _model(self):
        """(the Pydantic AI model, how to close its connection)."""
        raise NotImplementedError

    def _settings(self, *, max_tokens: int, tools) -> dict:
        raise NotImplementedError

    def _cost(self, units_in, units_out, cache_read, cache_write) -> Decimal:
        # units_in includes cached input, which some services bill at other rates.
        plain_in = max(0, units_in - cache_read - cache_write)
        units = Decimal(plain_in) + Decimal(cache_write) * self.cache_write + Decimal(cache_read) * self.cache_read
        return (units * self.price_in + Decimal(units_out) * self.price_out) / Decimal(1_000_000)

    def _enough(self, limits):
        """Whether a long piece of work should stop looking and answer: most of its cost or all its time is used."""
        most = limits.max_cost_usd * Decimal("0.75")  # the rest pays for the answer itself

        def enough(usage) -> bool:
            if limits.until and timezone.now() > limits.until:
                return True
            return self._cost(usage.input_tokens or 0, usage.output_tokens or 0, usage.cache_read_tokens or 0,
                              usage.cache_write_tokens or 0) >= most

        return enough

    def answer(self, *, instructions, question, sources, history, limits, tools=None, deps=None, schema=None):
        from pydantic_ai import exceptions as pai

        from .. import agent

        sdk = self._sdk()
        most = limits.max_units_out + 8000  # room for thinking, which shares this budget
        if self.price_out:  # never allow more output than what's left of the month's cap could pay for
            most = min(most, int(limits.max_cost_usd / self.price_out * 1_000_000))
        max_tokens = max(1024, most)
        material = "\n".join(
            f'<source ref="{s.ref}" type="{escape(s.type)}">\n{escape(s.text)}\n</source>' for s in sources
        ) or "<no_sources/>"
        prompt = f"<sources>\n{material}\n</sources>\n\n<question>\n{question}\n</question>"
        try:
            model, close = self._model()
            reply = agent.run(model=model, settings=self._settings(max_tokens=max_tokens, tools=tools),
                              instructions=instructions, prompt=prompt, history=list(history), close=close,
                              tools=tools, deps=deps, schema=schema, rounds=limits.rounds, lookups=limits.lookups,
                              enough=self._enough(limits) if limits.rounds else None,
                              **({"output_tool": True} if self.output_tool else {}))
        except (pai.ModelAuthenticationError, sdk.AuthenticationError) as e:
            raise ProviderUnavailable("The assistant's API key was refused.") from e
        except (pai.ModelRateLimitError, pai.ModelQuotaExceededError, sdk.RateLimitError) as e:
            raise ProviderUnavailable("The assistant is busy. Try again in a minute.") from e
        except (pai.ModelConnectionError, sdk.APIConnectionError) as e:
            raise ProviderUnavailable("Couldn't reach the assistant. Try again.") from e
        except (pai.ModelAPIError, sdk.APIStatusError) as e:
            log.warning("assistant provider error: %s", type(e).__name__)
            raise ProviderUnavailable("The assistant couldn't answer. Try again.") from e

        cost = self._cost(reply.units_in, reply.units_out, reply.cache_read, reply.cache_write)
        spent = {"units_in": reply.units_in, "units_out": reply.units_out, "cost_usd": cost.quantize(Decimal("0.0001"))}

        if schema is not None:
            ok = reply.finish not in ("content_filter", "length") and reply.output is not None
            return Answer(parts=[], data=reply.output if ok else None, declined=reply.finish == "content_filter",
                          **spent)
        if reply.over_limit and deps is not None and deps.refs and limits.max_cost_usd > cost:
            # Reached the lookup limit: answer once more, without tools, from what was already found, rather than
            # throwing it away. Both calls are counted.
            last = self.answer(instructions=instructions + "\n\nThe lookups are finished: answer from the sources "
                               "given, and say plainly if something couldn't be checked.", question=question,
                               sources=list(sources) + list(deps.refs), history=history,
                               limits=dataclasses.replace(limits, max_cost_usd=limits.max_cost_usd - cost, rounds=0))
            return dataclasses.replace(last, units_in=last.units_in + reply.units_in,
                                       units_out=last.units_out + reply.units_out,
                                       cost_usd=(Decimal(str(last.cost_usd)) + cost).quantize(Decimal("0.0001")))
        if reply.over_limit:
            return Answer(parts=[{"kind": "guess", "text": "That question needed too many lookups. Try a narrower one.",
                                  "sources": []}], over_limit=True, **spent)
        if reply.finish == "content_filter":
            return Answer(parts=[], declined=True, **spent)
        if reply.finish == "length":
            return Answer(parts=[{"kind": "guess", "text": "That answer ran too long. Try a narrower question.",
                                  "sources": []}], **spent)
        if reply.output is None:
            log.warning("assistant provider returned unreadable output")
            # Still billed, so it's returned (and counted against the cap) rather than raised.
            return Answer(parts=[{"kind": "guess", "text": "The answer couldn't be read. Try again.", "sources": []}],
                          **spent)
        return Answer(parts=list(reply.output.get("parts") or []),
                      suggestions=list(reply.output.get("suggestions") or []),
                      offer=str(reply.output.get("offer") or ""), **spent)
