"""The one interface an AI provider implements. Everything else (what it may read, the instructions, source
marking, storage and the spending cap) is ours, in apps.platform.assistant. The family's own AI later is a new
adapter in this folder and an entry in PROVIDERS; nothing else changes."""

from __future__ import annotations

import datetime
from dataclasses import dataclass, field
from decimal import Decimal


@dataclass(frozen=True)
class Source:
    ref: str  # "S1", "S2", ...: how the answer points at it
    type: str  # our record type, e.g. "Document"
    id: str
    title: str
    text: str  # what the provider may read: title and the indexed summary, nothing more
    # A text on the person's phone: {"at": ms, "from": sender}, so a tap can open it there. Kept with the answer.
    place: dict | None = None


@dataclass(frozen=True)
class Limits:
    max_units_out: int  # the longest answer allowed
    max_cost_usd: Decimal  # what's left of this month's cap
    # Background mode (stage 9): more rounds and lookups than a normal question, ended early at the cost or time.
    rounds: int = 0  # 0: the usual
    lookups: int = 0
    until: datetime.datetime | None = None


@dataclass
class Answer:
    # [{"kind": "fact"|"summary"|"guess", "text": str, "sources": ["S1", ...]}]
    parts: list[dict]
    suggestions: list[dict] = field(default_factory=list)  # [{"label": str, "area": str}]
    offer: str = ""  # a short question offering the detailed breakdown, when there is more to say
    units_in: int = 0
    units_out: int = 0
    cost_usd: Decimal = Decimal("0")
    declined: bool = False  # the provider would not answer
    over_limit: bool = False  # stopped at the per-question limit on lookups (stage 1)
    data: dict | None = None  # with `schema`: the result in that shape, or None if it couldn't be read (stage 5)
    provider: str = ""  # who actually answered, which may be the fallback (stage 8); set by providers.ask


@dataclass
class WebFound:
    """What one look-up on the internet found (stage 10). Its cost is counted like an answer's."""

    text: str  # a short answer in the searcher's own words, with [1], [2] for its pages
    pages: list[dict]  # [{"url", "title", "age"}], the ones it used first
    units_in: int = 0
    units_out: int = 0
    cost_usd: Decimal = Decimal("0")


class ProviderUnavailable(Exception):
    """The provider can't be used: not set up, or it failed. The message is safe to show."""


class Provider:
    name = "base"
    searches = False  # can look things up on the internet

    def ready(self) -> tuple[bool, str]:
        """(usable, why not). Checked before anything leaves the server."""
        raise NotImplementedError

    def reachable(self) -> tuple[bool, str]:
        """(answers now, why not), without asking a question or paying. True when it can't be told for free."""
        return True, ""

    def answer(self, *, instructions: str, question: str, sources: list[Source], history: list[tuple[str, str]],
               limits: Limits, tools: list | None = None, deps=None, schema: dict | None = None) -> Answer:
        """`tools` (stage 1): read-only tool functions the provider may call, each `fn(ctx, **inputs)` with
        `ctx.deps` set to `deps`. Without tools it answers from `sources` alone, in one call.
        `schema` (stage 5): a JSON schema; the result comes back in `Answer.data` in that shape, with no parts."""
        raise NotImplementedError

    def look_up(self, words: str, *, max_cost: Decimal, where: str = "") -> WebFound:
        """Search the internet for `words` and nothing else (stage 10). `where`: a time zone, for local results."""
        raise ProviderUnavailable("Looking things up online isn't available.")
