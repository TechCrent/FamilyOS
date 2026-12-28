"""Search records: today's keyword search (search's `visible_entries`, the same checks as the Search screen)."""

from __future__ import annotations

from . import Row, respond

AREA = "Search"
LOOK_AT = 500  # how many index entries one search reads before the checks


def search_records(ctx, words: str, offset: int = 0) -> str:
    """Find records by words in their title or text: documents, tasks, events, properties, people, businesses and
    more, as the Search screen would show them to this person. Nicknames and other spellings of a name are tried too.

    Args:
        words: A few words to look for, e.g. "beach house land title".
        offset: Where the list continues, when an earlier answer said it was cut.
    """
    from apps.platform.search.services import visible_entries

    from ..matching import spellings
    from ..services import terms_of

    deps = ctx.deps
    terms = terms_of(words or "")
    wanted = set()
    for t in terms:
        wanted |= spellings(t)
    entries = visible_entries(account=deps.account, family_group=deps.family_group, terms=sorted(wanted), limit=LOOK_AT)

    def score(e):
        hay = f"{e.title}\n{e.indexed_text}".lower()
        return (sum(1 for t in terms if any(w in hay for w in spellings(t))),
                sum(2 for t in terms if any(w in e.title.lower() for w in spellings(t))))

    entries.sort(key=score, reverse=True)
    rows = [Row(type=e.object_type, id=str(e.object_id), title=e.title,
                text=f"{e.object_type}: {e.title}\n{(e.body or '')[:600]}".strip()) for e in entries]
    return respond(ctx, tool="search_records", area=AREA, rows=rows, offset=offset,
                   note=f"The search read the first {LOOK_AT} matches only: more may exist." if len(entries) >= LOOK_AT else "",
                   empty="No records this person can see match those words.")
