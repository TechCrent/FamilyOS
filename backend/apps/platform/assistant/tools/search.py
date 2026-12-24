"""Search records: today's keyword search (search's `visible_entries`, the same checks as the Search screen)."""

from __future__ import annotations

from . import Row, respond

AREA = "Search"


def search_records(ctx, words: str) -> str:
    """Find records by words in their title or text: documents, tasks, events, properties, people, businesses and
    more, as the Search screen would show them to this person.

    Args:
        words: A few words to look for, e.g. "beach house land title".
    """
    from apps.platform.search.services import visible_entries

    from ..services import terms_of

    deps = ctx.deps
    terms = terms_of(words or "")
    entries = visible_entries(account=deps.account, family_group=deps.family_group, terms=terms)

    def score(e):
        hay = f"{e.title}\n{e.indexed_text}".lower()
        return (sum(1 for t in terms if t in hay), sum(2 for t in terms if t in e.title.lower()))

    entries.sort(key=score, reverse=True)
    rows = [Row(type=e.object_type, id=str(e.object_id), title=e.title,
                text=f"{e.object_type}: {e.title}\n{(e.body or '')[:600]}".strip()) for e in entries]
    return respond(ctx, tool="search_records", area=AREA, rows=rows,
                   empty="No records this person can see match those words.")
