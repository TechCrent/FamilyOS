"""The assistant's AI engine: one Pydantic AI agent per question (FamilyAI stage 0).

Only how the question reaches the model lives here. Every rule that matters (what it may read, the never-read list,
caps, conversations) stays in rules.py and services.py, and applies whatever engine or provider answers.

Stage 0 keeps today's behaviour exactly: one model call per question, no tools, and the fixed answer format
(fact / summary / guess with sources). Later stages add tools and confirmable actions here."""

from __future__ import annotations

import asyncio
import copy
import os
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field

# Nothing leaves the server except the question to the provider. Pydantic AI otherwise prints a banner on a first run
# and, from the next run, checks its own website daily for newer versions (sending version and platform details).
# Both are off: set before any agent runs, read by Pydantic AI at run time.
os.environ.setdefault("PYDANTIC_AI_NO_VERSION_CHECK", "1")

import pydantic_ai

pydantic_ai.BANNER_ENABLED = False

from pydantic_ai import Agent, NativeOutput, StructuredDict, Tool, ToolOutput, capture_run_messages
from pydantic_ai.exceptions import UnexpectedModelBehavior, UsageLimitExceeded
from pydantic_ai.messages import ModelRequest, ModelResponse, TextPart, UserPromptPart
from pydantic_ai.models import Model
from pydantic_ai.settings import ModelSettings
from pydantic_ai.usage import UsageLimits

from .progress import Stopped

ANSWER_SCHEMA = {
    "type": "object",
    "properties": {
        # Chosen first, so the parts are written to that length; nothing else reads it.
        "length": {"type": "string", "enum": ["short", "full"],
                   "description": "full only when the person asked for details, a list or everything, or said yes to "
                                  "your offer of them. Otherwise short."},
        "parts": {
            "type": "array",
            "description": "When length is short: ONE part of at most 35 words on what you found, then at most one "
                           "guess part of at most 20 words. Give counts, and name only the one or two that matter "
                           "most; everything else goes in the offer. When length is full: everything, laid "
                           "out with headings, lists and tables, in as few parts as you can.",
            "items": {
                "type": "object",
                "properties": {
                    "kind": {"type": "string", "enum": ["fact", "summary", "guess"]},
                    "text": {"type": "string"},
                    "sources": {"type": "array", "items": {"type": "string"}},
                    # How a person would say the part's table, filled in row by row by the app.
                    "read": {
                        "type": "object",
                        "description": "Only for a part with a table: how to say it aloud.",
                        "properties": {"about": {"type": "string"}, "rows": {"type": "array", "items": {"type": "string"}},
                                       "total": {"type": "string"}},
                        "required": ["about", "rows", "total"],
                        "additionalProperties": False,
                    },
                },
                "required": ["kind", "text", "sources"],
                "additionalProperties": False,
            },
        },
        "suggestions": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"label": {"type": "string"}, "area": {"type": "string"}},
                "required": ["label", "area"],
                "additionalProperties": False,
            },
        },
        "offer": {"type": "string", "description": "At most 20 words, or empty."},
    },
    "required": ["length", "parts", "suggestions", "offer"],
    "additionalProperties": False,
}

# The same JSON-schema answer mode as before (Claude's structured output), not a tool call. Pydantic AI annotates the
# schema it's given, so it gets a copy and ANSWER_SCHEMA stays as written.
ANSWER = NativeOutput(StructuredDict(copy.deepcopy(ANSWER_SCHEMA), name="answer"))


@dataclass
class Reply:
    """What came back from one question, whatever happened. `finish` is Pydantic AI's provider-neutral stop reason:
    "stop", "length", "content_filter", ... `output` is the answer when it could be read, else None."""

    output: dict | None
    finish: str | None
    units_in: int = 0
    units_out: int = 0
    responses: list[ModelResponse] = field(default_factory=list)
    over_limit: bool = False  # stopped at the per-question limit on model or tool calls
    # Of units_in, how many were read from or written to the prompt cache (billed at other rates).
    cache_read: int = 0
    cache_write: int = 0


async def _progress(ctx, events) -> None:
    """Notes each lookup as it starts, for the "what it's doing" line in FamilyAI (progress.py)."""
    from pydantic_ai.messages import FunctionToolCallEvent

    from . import progress

    async for event in events:
        if isinstance(event, FunctionToolCallEvent):
            args = event.part.args_as_dict() if hasattr(event.part, "args_as_dict") else {}
            ctx.deps.progress(progress.note_for(event.part.tool_name, args))


def history_messages(history: list[tuple[str, str]]) -> list:
    """Earlier turns, as the person sees them now, in Pydantic AI's provider-neutral form."""
    messages: list = []
    for question, answer in history:
        messages.append(ModelRequest(parts=[UserPromptPart(content=question)]))
        messages.append(ModelResponse(parts=[TextPart(content=answer)]))
    return messages


# Per question (stage 1.5): with tools, at most 6 model calls and 10 tool calls; without, one call as before.
TOOL_LIMITS = UsageLimits(request_limit=6, tool_calls_limit=10)
PLAIN_LIMITS = UsageLimits(request_limit=1)


def run(*, model: Model, settings: ModelSettings, instructions: str, prompt: str,
        history: list[tuple[str, str]], close: Callable[[], Awaitable[None]] | None = None,
        tools: list | None = None, deps=None, schema: dict | None = None, output_tool: bool = False,
        rounds: int = 0, lookups: int = 0, enough: Callable[[object], bool] | None = None) -> Reply:
    """Ask once. Never retries on its own: a refused, cut-off or unreadable answer comes back as a Reply, with what
    it used, so the caller can count it against the cap and say so plainly. Provider errors are raised.

    Called from ordinary (sync) Django and Celery code: each question runs in its own short-lived event loop, and
    `close` (the provider's connection) is awaited on that loop when the question ends, however it ends.
    `output_tool`: the answer comes back through a tool call, for services whose own answer format doesn't work
    together with tools (stage 8). `rounds`, `lookups`: a background job's own limits, and `enough` is asked before
    each round whether to stop looking (its cost or time is nearly used; stage 9)."""
    # Tools: each gets one retry when the AI sends inputs that don't validate; the answer itself is never retried.
    toolset = [Tool(fn, takes_ctx=True, max_retries=1, docstring_format="google") for fn in (tools or [])]
    if output_tool:
        output_type = ToolOutput(StructuredDict(copy.deepcopy(schema or ANSWER_SCHEMA), name="final_answer"),
                                 name="final_answer", description="Give the finished answer. Call this once, last.")
    else:
        output_type = NativeOutput(StructuredDict(copy.deepcopy(schema), name="result")) if schema else ANSWER
    agent = Agent(model, output_type=output_type, instructions=instructions, retries=0, deps_type=type(deps),
                  tools=toolset)
    limits = TOOL_LIMITS if toolset else PLAIN_LIMITS
    if rounds and toolset:
        limits = UsageLimits(request_limit=rounds, tool_calls_limit=lookups)

    async def watch(ctx, events):
        from apps.departments.ops.pause import is_paused_async

        if await is_paused_async():  # emergency shutdown: a question under way stops at its next step
            raise Stopped
        if enough is not None and enough(ctx.usage):
            raise UsageLimitExceeded("enough")
        if getattr(deps, "progress", None):
            await _progress(ctx, events)

    past = history_messages(history)

    async def ask() -> tuple[object, list, bool]:
        output, over = None, False
        try:
            with capture_run_messages() as messages:
                try:
                    result = await agent.run(prompt, message_history=past, model_settings=settings,
                                             usage_limits=limits, deps=deps,
                                             event_stream_handler=watch if enough or toolset or getattr(deps, "progress", None) else None)
                    output = result.output if isinstance(result.output, dict) else None
                except Stopped:
                    output = None  # what was used is still counted; services.ask throws the rest away
                except UsageLimitExceeded:
                    over = True  # too many lookups for one question: counted, and said plainly
                except UnexpectedModelBehavior:
                    output = None  # refusal, cut off, or not valid JSON: decided from the response below
            return output, messages, over
        finally:
            if close is not None:
                await close()

    output, messages, over = asyncio.run(ask())
    responses = [m for m in messages[len(past):] if isinstance(m, ModelResponse)]
    units_in = sum(r.usage.input_tokens for r in responses)
    units_out = sum(r.usage.output_tokens for r in responses)
    finish = responses[-1].finish_reason if responses else None
    cache_read = sum(r.usage.cache_read_tokens or 0 for r in responses)
    cache_write = sum(r.usage.cache_write_tokens or 0 for r in responses)
    return Reply(output=output, finish=finish, units_in=units_in, units_out=units_out, responses=responses,
                 over_limit=over, cache_read=cache_read, cache_write=cache_write)
