"""Which parts of a property are inside which."""

from __future__ import annotations


def children_of(prop) -> dict:
    """{parent id or None: [component]} of the parts still in use."""
    out: dict = {}
    for c in prop.components.filter(is_archived=False):
        out.setdefault(c.parent_id, []).append(c)
    return out


def with_inside(children: dict, ids) -> set[str]:
    """These parts and everything inside them, as text ids."""
    seen, todo = set(), [str(i) for i in ids]
    by_text = {str(k): v for k, v in children.items() if k is not None}
    while todo:
        i = todo.pop()
        if i not in seen:
            seen.add(i)
            todo += [str(c.id) for c in by_text.get(i, [])]
    return seen
