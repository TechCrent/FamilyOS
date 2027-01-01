"""Postgres refuses to lock a row together with a joined one that may be missing. SQLite, used for quick local tests, says
nothing, so 88 tests failed only on the server. A lock that also joins must lock its own row alone."""

import ast
from pathlib import Path

from django.conf import settings

# Joins that are always there, and were checked on Postgres.
ALWAYS_THERE = {("area_money_records.py", "tenancy"), ("family_debt.py", "entity"), ("memory.py", "account"), ("memory.py", "family_group")}


def _calls(node) -> dict:
    """The methods chained in one expression: name -> its call."""
    out = {}
    while isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
        out[node.func.attr] = node
        node = node.func.value
    return out


def test_a_lock_that_joins_other_tables_locks_only_its_own_row():
    wrong = []
    for path in Path(settings.BASE_DIR, "apps").rglob("*.py"):
        if "tests" in path.parts or "migrations" in path.parts:
            continue
        text = path.read_text(encoding="utf-8")
        if "select_for_update" not in text:
            continue
        for node in ast.walk(ast.parse(text)):
            calls = _calls(node)
            lock, join = calls.get("select_for_update"), calls.get("select_related")
            if lock is None or join is None or any(k.arg == "of" for k in lock.keywords):
                continue
            joined = [getattr(a, "value", "?") for a in join.args]
            if not joined or any((path.name, j) not in ALWAYS_THERE for j in joined):
                wrong.append(f"{path.name}:{node.lineno} joins {', '.join(map(str, joined)) or 'everything'}")
    assert not wrong, 'use select_for_update(of=("self",)): ' + "; ".join(sorted(set(wrong)))
