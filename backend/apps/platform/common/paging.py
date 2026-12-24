"""Page numbers for long lists.

A list endpoint that can grow without limit answers `?page=N` (and `page_size=`, at most 50)
with one page and the totals the app and console need for Previous, Next and page numbers:

    {"results": [...], "count": 84, "page": 3, "pages": 9, "page_size": 10}

A request without `page` gets the old answer (the whole list), so clients move over one by one.
Pass the rows the caller may see, already in a stable order: the count is what they may see.
"""

from math import ceil

from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

PAGE_SIZE = 10
MAX_PAGE_SIZE = 50


def wants_page(request) -> bool:
    return "page" in request.query_params


def _int(raw, name, default):
    if raw in (None, ""):
        return default
    try:
        value = int(raw)
    except (TypeError, ValueError):
        raise ValidationError({name: "Must be a whole number."}) from None
    if value < 1:
        raise ValidationError({name: "Must be 1 or more."})
    return value


def page_numbers(request, count: int):
    """(page, size, pages) for this request; a page past the end becomes the last page."""
    size = min(_int(request.query_params.get("page_size"), "page_size", PAGE_SIZE), MAX_PAGE_SIZE)
    pages = max(1, ceil(count / size))
    page = min(_int(request.query_params.get("page"), "page", 1), pages)
    return page, size, pages


def paged(request, rows, serialize=None):
    """A Response: one page when asked for, otherwise everything (the old answer).

    `rows` is a queryset or a list, in a stable order. `serialize` turns one row into data;
    without it rows are returned as they are.
    """
    out = serialize or (lambda row: row)
    if not wants_page(request):
        return Response([out(r) for r in rows])
    count = rows.count() if hasattr(rows, "count") and not isinstance(rows, list) else len(rows)
    page, size, pages = page_numbers(request, count)
    start = (page - 1) * size
    chunk = rows[start : start + size]
    return Response({"results": [out(r) for r in chunk], "count": count, "page": page, "pages": pages, "page_size": size})
