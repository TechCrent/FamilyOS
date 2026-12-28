"""Every notice leads somewhere: the record it is about, or its area. The apps hold the addresses,
so this reads them there: a new kind of notice fails here until the phone and the console both know where it goes."""

import ast
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[5]
APPS = ROOT / "backend" / "apps"
PHONE, PHONE_RECORDS = (ROOT / "apps/family/lib" / f for f in ("noticePlace.ts", "recordRoutes.ts"))
CONSOLE = ROOT / "apps/console/src/lib/noticeHref.ts"
CONSOLE_RECORDS = ROOT / "apps/console/src/lib/recordPages.ts"
CONSOLE_AREAS = ROOT / "apps/console/src/components/shell/navigation.ts"

pytestmark = pytest.mark.skipif(not (PHONE.exists() and CONSOLE.exists()), reason="the apps aren't beside the server here")


def _keys(path: Path, name: str) -> set[str]:
    """The keys of `const <name>... = { ... };` in a TypeScript file."""
    body = re.search(rf"const {name}\b[^=]*=\s*\{{(.*?)\n\}};", path.read_text(encoding="utf-8"), re.S).group(1)
    return set(re.findall(r"(?:^|[,{\s])(\w+):\s*[\"`]", body))


def _notices():
    """(where, kind or "", department or "", names a record to open) for each notice the server sends. A kind worked
    out as it runs counts as "": its area has to do."""
    for path in APPS.rglob("*.py"):
        if {"tests", "migrations", "devdata"} & set(path.parts):
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not isinstance(node, ast.Call):
                continue
            # Oversight's helper passes the kind on, always for D01, which has no area: the kinds its callers give.
            for passed in (k.value for k in node.keywords if k.arg == "source_type" and path.name == "oversight.py"):
                if isinstance(passed, ast.Constant) and passed.value:
                    yield f"{path.relative_to(APPS)}:{node.lineno}", passed.value, "D01", False
            if getattr(node.func, "id", getattr(node.func, "attr", "")) != "create_notification":
                continue
            given = {k.arg: k.value for k in node.keywords}
            department = given.get("department")
            areas = [c.value for c in ast.walk(department) if isinstance(c, ast.Constant)] if department is not None else []
            kind = given.get("source_object_type")
            if isinstance(kind, ast.Name) and kind.id == "source_type":
                continue
            kinds = [kind.value] if isinstance(kind, ast.Constant) else (
                [b.value if isinstance(b, ast.Constant) else "" for b in (kind.body, kind.orelse)] if isinstance(kind, ast.IfExp) else [""])
            for each in kinds:
                yield f"{path.relative_to(APPS)}:{node.lineno}", each, areas[0] if areas else "", "opens" in given


def _lost(kinds: set[str], areas: set[str]) -> list[str]:
    return [f"{where} {kind or '(no kind)'} {area}" for where, kind, area, opens in _notices()
            if area and kind not in kinds and area not in areas and not opens]


def test_every_notice_has_a_place_on_the_phone():
    # AppUpdate is handled by name in placeOfNotice; the approval records check and hosting plans are
    # sent to the console only.
    special = {"AppUpdate", "DecisionChainHead", "HostingPlan"}
    console_only = {"D14", "D18"}  # governance and services have no screens on the phone yet
    assert _lost(_keys(PHONE, "BY_SOURCE") | _keys(PHONE_RECORDS, "RECORD_ROUTES") | special, _keys(PHONE, "PLACE") | console_only) == []


def test_every_notice_has_a_place_in_the_console():
    areas = _keys(CONSOLE_AREAS, "DEPARTMENT_ROUTES") - {"D01"}
    special = {"AssistantJob"}
    assert _lost(_keys(CONSOLE, "BY_SOURCE") | _keys(CONSOLE, "OPENS") | _keys(CONSOLE_RECORDS, "RECORD_PAGES") | special, areas) == []


def test_the_scan_finds_the_notices():
    found = list(_notices())
    assert len(found) > 50 and any(kind == "Task" for _, kind, _, _ in found)
