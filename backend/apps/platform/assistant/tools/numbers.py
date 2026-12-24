"""Family numbers: the D19 calculations, each run through analytics' own `run` (membership, the family's on/off
switch per calculation, small-group suppression, book access), as the person would see them in Reports."""

from __future__ import annotations

from apps.platform.common.exceptions import (
    PermissionDeniedError,
    ValidationPlatformError,
)

from . import Row, nothing, respond

AREA = "Reports"
# Never offered, whoever asks (the never-read list: welfare).
NEVER = frozenset({"d15.welfare.cases"})


def _codes():
    from apps.departments.analytics.sources import REGISTRY

    return {code: s for code, s in REGISTRY.items() if code not in NEVER}


def _books(account, family_group) -> list[tuple[str, str]]:
    """The finance books whose figures this person may see, through analytics' own book check."""
    from apps.departments.analytics.sources_departments import book_for
    from apps.departments.finance.services import visible_entities

    out = []
    for entity in visible_entities(account=account, family_group=family_group):
        try:
            book_for(account, family_group, str(entity.id))
        except (PermissionDeniedError, ValidationPlatformError):
            continue
        out.append((str(entity.id), entity.name))
    return out


def family_numbers(ctx, code: str = "", book: str = "") -> str:
    """Family figures calculated from the records this person may see: spending, balances, contributions, loans,
    money in and out, property costs, tasks, events, documents, households, education and more.

    Call with no code first to get the list of figures (and the finance books some of them need), then call again
    with one code (and a book id for figures marked "needs a book").

    Args:
        code: One figure's code from the list, e.g. "d07.spending.this_month". Leave empty to list them.
        book: A finance book's id, only for figures that need one.
    """
    from apps.departments.analytics import services as analytics

    deps = ctx.deps
    codes = _codes()
    if not code:
        rows = [Row(type="Figure", id="", title=s.title,
                    text=f"{c} | {s.title}{' | needs a book' if s.scope == 'book' else ''}")
                for c, s in codes.items()]
        books = _books(deps.account, deps.family_group) if any(s.scope == "book" for s in codes.values()) else []
        rows += [Row(type="Figure", id="", title=name, text=f"book id={bid} | {name}") for bid, name in books]
        return respond(ctx, tool="family_numbers", area=AREA, rows=rows, cite=False,
                       note="This is the list of figures, not the figures themselves: call again with one code.")
    if code not in codes:
        return nothing(ctx, tool="family_numbers", area=AREA, message="There is no figure with that code.")
    try:
        result = analytics.run(account=deps.account, family_group=deps.family_group, code=code,
                               book=book or None)
    except PermissionDeniedError:
        return nothing(ctx, tool="family_numbers", area=AREA, message="That figure isn't available to this person.")
    except ValidationPlatformError as exc:
        return nothing(ctx, tool="family_numbers", area=AREA, message=str(exc))
    if result.get("status") != "ok":
        return nothing(ctx, tool="family_numbers", area=AREA, message="That figure couldn't be calculated just now.")
    title = result["title"]
    prov = result.get("provenance") or {}
    lines = [f"{r['label']}: {r['value']}" for r in result.get("rows") or []]
    text = f"{title} ({result.get('unit')}). " + "; ".join(lines) if lines else f"{title}: no data."
    if result.get("total") is not None:
        text += f" Total: {result['total']}."
    if prov.get("kind") == "estimate":
        text += " This is an estimate. Assumptions: " + "; ".join(prov.get("assumptions") or []) + "."
    if prov.get("suppressed_groups"):
        text += f" {prov['suppressed_groups']} small group(s) hidden for privacy, so no total is given."
    text += f" Basis: {prov.get('basis', 'records this person may see')}. Method: {prov.get('method', '')}"
    return respond(ctx, tool="family_numbers", area=AREA, rows=[Row(type="Figure", id="", title=title, text=text)])
