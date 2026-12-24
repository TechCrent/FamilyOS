from types import SimpleNamespace

from django.urls import reverse

from apps.platform.assistant import progress


def test_notes_are_plain_and_never_hold_results():
    assert progress.note_for("upcoming_events") == "Checking the calendar"
    assert progress.note_for("search_records", {"query": "rent receipt"}) == "Searching your records for \u201crent receipt\u201d"
    assert progress.note_for("prepare_payment_record") == "Preparing a card for you"
    assert progress.note_for("something_new") == "Working it out"
    assert not progress.valid("../etc") and not progress.valid("") and progress.valid("a1b2c3d4-e5f6")


def test_only_the_asker_reads_their_notes():
    a, b = SimpleNamespace(pk=901), SimpleNamespace(pk=902)
    progress.add(a, "abcd1234", "Checking the calendar")
    progress.add(a, "abcd1234", "Checking the calendar")  # repeats are kept once
    progress.add(a, "abcd1234", "Checking tasks")
    assert progress.read(a, "abcd1234") == ["Checking the calendar", "Checking tasks"]
    assert progress.read(b, "abcd1234") == []
    assert reverse("assistant-progress", args=["abcd1234"]).endswith("/progress/abcd1234/")
