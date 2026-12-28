from decimal import Decimal

from .base import Answer, Provider


class TestProvider(Provider):
    """For tests and local trials without any key: answers from the sources it's given, in a fixed shape, and
    remembers what it was sent so tests can check nothing else went out."""

    name = "test"
    searches = True
    __test__ = False  # not a pytest class
    sent: list[dict] = []
    # Stage 1: the tool calls to make, in order, when tools are offered: [("tasks", {"which": "overdue"}), ...].
    # Each runs the real tool function; its output is kept in `sent` so tests can see exactly what the AI would read.
    script: list[tuple[str, dict]] = []
    # One script per call, used in turn before `script` (stage 4: each step of a task is its own call).
    scripts: list[list[tuple[str, dict]]] = []
    during = None  # called while answering, to test what happens meanwhile (e.g. the person cancels a task)
    cost_per_question = Decimal("0.01")
    # Stage 5: what a call with a `schema` returns, in turn (each a dict, or None for unreadable).
    data: list = []
    offer = ""  # the breakdown it offers with each answer

    def ready(self):
        return True, ""

    def answer(self, *, instructions, question, sources, history, limits, tools=None, deps=None, schema=None):
        if schema is not None:
            TestProvider.sent.append({"question": question, "sources": list(sources), "history": list(history),
                                      "instructions": instructions, "tools": [], "tool_outputs": [],
                                      "schema": schema})
            return Answer(parts=[], data=TestProvider.data.pop(0) if TestProvider.data else None,
                          units_in=len(question.split()), cost_usd=self.cost_per_question)
        outputs = []
        if tools:
            from types import SimpleNamespace

            offered = {fn.__name__: fn for fn in tools}
            # With no script, it searches for the question, as the assistant did before tools.
            script = TestProvider.scripts.pop(0) if TestProvider.scripts else TestProvider.script
            for name, inputs in (script or [("search_records", {"words": question})]):
                outputs.append((name, offered[name](SimpleNamespace(deps=deps), **inputs)))
            # Texts from the phone (stage 7a) come as given sources, not tool results: kept, cited first.
            sources = [s for s in sources if s.type in {"PhoneText", "PhoneCall", "PhoneNotification", "ChatMessage"}] + list(deps.refs)
        if TestProvider.during is not None:
            TestProvider.during()
        TestProvider.sent.append({"question": question, "sources": list(sources), "history": list(history),
                                  "instructions": instructions, "tools": [fn.__name__ for fn in tools or []],
                                  "tool_outputs": outputs})
        parts = [{"kind": "fact", "text": f"{s.title}.", "sources": [s.ref]} for s in sources[:3]]
        if not parts:
            parts = [{"kind": "guess", "text": "I couldn't find anything you can see about that.", "sources": []}]
        else:
            parts.append({"kind": "summary", "text": f"{len(sources)} records matched.", "sources": []})
        return Answer(parts=parts, suggestions=[{"label": "Open Documents", "area": "documents"}],
                      offer=TestProvider.offer,
                      units_in=len(question.split()) + sum(len(s.text.split()) for s in sources),
                      units_out=sum(len(p["text"].split()) for p in parts), cost_usd=self.cost_per_question)
