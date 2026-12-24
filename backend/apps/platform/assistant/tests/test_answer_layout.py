"""How an answer is laid out, and how its tables are said aloud."""

from apps.platform.assistant import services
from apps.platform.assistant.providers.base import Answer, Source

TABLE = "| Week | Spent |\n|---|---|\n| 2 to 8 Nov | GHS 20 |\n| Total | GHS 20 |"
READ = {"about": "What you spent  each week.", "rows": ["In {Week} you spent {Spent}.", "", 5, "left out"], "total": "{Spent} in all."}


def _source(n):
    return Source(ref=f"T{n}", type="Task", id=str(n), title=f"Task {n}", text="")


def _clean(*parts, sources=()):
    return services._clean_answer(Answer(parts=list(parts)), list(sources))[0]


def test_a_table_keeps_its_lines_its_reading_and_every_source():
    sources = [_source(n) for n in range(12)]
    part = _clean({"kind": "fact", "text": TABLE, "sources": [s.ref for s in sources], "read": READ}, sources=sources)[0]
    assert part["text"] == TABLE
    assert len(part["sources"]) == 12  # losing any of them hides the part
    assert part["read"] == {"about": "What you spent each week.", "rows": ["In {Week} you spent {Spent}."], "total": "{Spent} in all."}


def test_a_reading_without_a_table_or_of_the_wrong_kind_is_dropped():
    plain, odd, empty = _clean({"kind": "guess", "text": "Nothing due.", "sources": [], "read": READ},
                               {"kind": "guess", "text": TABLE, "sources": [], "read": "say it"},
                               {"kind": "guess", "text": TABLE, "sources": [], "read": {"about": "", "rows": "x", "total": ""}})
    assert "read" not in plain and "read" not in odd and "read" not in empty


def test_the_whole_text_keeps_parts_apart():
    assert services.whole_text([{"text": "You spent **GHS 20**."}, {"text": TABLE}]) == f"You spent **GHS 20**.\n\n{TABLE}"
