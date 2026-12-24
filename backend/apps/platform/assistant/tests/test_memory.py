"""Stage 5: personal memory. Memories hold only things about the person,
never copies of records or never-read material; one person never sees another's, and the console keeps only its own;
deleting removes them from the next question at once."""

from __future__ import annotations

import datetime

import pytest
from django.utils import timezone

from apps.platform.assistant import memory
from apps.platform.assistant import services as ai
from apps.platform.assistant.models import AssistantConversation, AssistantMemory, AssistantMemoryEvent
from apps.platform.assistant.providers.test import TestProvider
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError

from .test_actions import people  # noqa: F401 - the fixture

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def _clean():
    TestProvider.data = []
    yield
    TestProvider.data = []


def _on(account, family_group):
    return memory.set_enabled(account=account, family_group=family_group, on=True)


def _asked(account, family_group, question, minutes_ago=15):
    out = ai.ask(account=account, family_group=family_group, question=question)
    conv = AssistantConversation.objects.get(id=out["id"])
    then = timezone.now() - datetime.timedelta(minutes=minutes_ago)
    AssistantConversation.objects.filter(id=conv.id).update(updated_at=then)
    conv.messages.update(created_at=then)
    return conv


def test_memory_is_off_by_default_and_nothing_is_read_or_kept(family_group, people):
    ama = people["ama"]
    assert memory.overview(account=ama, family_group=family_group)["enabled"] is False
    _asked(ama, family_group, "I prefer morning appointments, what's due?")
    assert memory.sweep() == 0
    sent = len(TestProvider.sent)
    with pytest.raises(ValidationPlatformError):
        memory.add(account=ama, family_group=family_group, text="Prefers mornings")
    assert len(TestProvider.sent) == sent and not AssistantMemory.objects.exists()
    # The question went without any memory and without the remember tool.
    assert "What I've told you" not in TestProvider.sent[-1]["question"]
    assert "remember" not in TestProvider.sent[-1]["tools"]


def test_a_quiet_conversation_is_read_once_from_the_persons_questions_only(family_group, people):
    ama = people["ama"]
    _on(ama, family_group)
    conv = _asked(ama, family_group, "I prefer morning appointments. What's due this week?")
    TestProvider.data = [{"changes": [{"event": "add", "id": "", "text": "Prefers morning appointments",
                                       "kind": "preference"}]}]
    assert memory.sweep() == 1  # in tests the job runs straight away (eager)
    m = AssistantMemory.objects.get(account=ama)
    assert m.text == "Prefers morning appointments" and m.origin == "inferred"
    sent = TestProvider.sent[-1]
    assert sent["schema"] is memory.EXTRACT_SCHEMA and "morning appointments" in sent["question"]
    # Only the person's own words: the AI's answer (which carries record details) is never sent.
    answer = conv.messages.get(role="answer").text
    assert answer not in sent["question"]
    # Read once: nothing new, nothing sent again.
    assert memory.sweep() == 0
    # A conversation still going (not quiet for 10 minutes) waits.
    _asked(ama, family_group, "I usually work from Takoradi", minutes_ago=2)
    assert memory.sweep() == 0


def test_questions_from_before_memory_was_on_are_never_read(family_group, people):
    ama = people["ama"]
    _asked(ama, family_group, "I prefer morning appointments. What's due?")
    _on(ama, family_group)
    assert memory.sweep() == 0 and not TestProvider.data
    _asked(ama, family_group, "I usually work from Takoradi")
    assert memory.sweep() == 1


def test_never_read_material_codes_and_numbers_are_never_kept(family_group, people):
    ama = people["ama"]
    _on(ama, family_group)
    for text in ("Has diabetes and takes medication daily", "Is pregnant", "Bank PIN is 4455",
                 "Account number 0123456789", "Welfare case about her brother", "Password is sunshine"):
        with pytest.raises(ValidationPlatformError):
            memory.add(account=ama, family_group=family_group, text=text)
    # The same when the AI suggests them from a conversation.
    _asked(ama, family_group, "Remember my clinic visit on Monday")
    TestProvider.data = [{"changes": [{"event": "add", "id": "", "text": "Has a clinic visit for surgery",
                                       "kind": "fact"},
                                      {"event": "add", "id": "", "text": "Likes short answers", "kind": "preference"}]}]
    out = memory.read_conversation(AssistantConversation.objects.get(account=ama).id)
    assert out["added"] == 1 and out["refused"] == 1
    assert list(AssistantMemory.objects.values_list("text", flat=True)) == ["Likes short answers"]


def test_memories_go_with_questions_and_delete_takes_effect_at_once(family_group, people):
    ama = people["ama"]
    _on(ama, family_group)
    m = memory.add(account=ama, family_group=family_group, text="calls my mother Mum")
    ai.ask(account=ama, family_group=family_group, question="What's on this week?")
    sent = TestProvider.sent[-1]
    assert "Calls my mother Mum" in sent["question"] and "remember" in sent["tools"]
    assert "Using what you told me" in sent["instructions"]
    memory.forget(account=ama, family_group=family_group, memory_id=m.id)
    ai.ask(account=ama, family_group=family_group, question="What's on this week?")
    assert "Calls my mother Mum" not in TestProvider.sent[-1]["question"]
    # Switching memory off stops it at once too, and "delete all" removes memories and their history.
    memory.add(account=ama, family_group=family_group, text="Likes short answers")
    memory.set_enabled(account=ama, family_group=family_group, on=False, delete_all=True)
    assert not AssistantMemory.objects.filter(account=ama).exists()
    assert not AssistantMemoryEvent.objects.filter(account=ama).exists()
    ai.ask(account=ama, family_group=family_group, question="What's on this week?")
    assert "What I've told you" not in TestProvider.sent[-1]["question"]


def test_one_person_never_sees_or_changes_anothers_memories(family_group, people):
    ama, kofi = people["ama"], people["kofi"]
    _on(ama, family_group)
    _on(kofi, family_group)
    m = memory.add(account=ama, family_group=family_group, text="Prefers mornings")
    assert memory.overview(account=kofi, family_group=family_group)["memories"] == []
    for call in (lambda: memory.change(account=kofi, family_group=family_group, memory_id=m.id, text="Hacked"),
                 lambda: memory.forget(account=kofi, family_group=family_group, memory_id=m.id)):
        with pytest.raises(PermissionDeniedError):
            call()
    ai.ask(account=kofi, family_group=family_group, question="What's on this week?")
    assert "Prefers mornings" not in TestProvider.sent[-1]["question"]
    memory.forget_all(account=kofi, family_group=family_group)
    assert AssistantMemory.objects.filter(id=m.id).exists()


def test_remember_and_forget_in_a_question_and_the_history(family_group, people):
    ama = people["ama"]
    _on(ama, family_group)
    TestProvider.script = [("remember", {"fact": "Prefers WhatsApp to calls", "kind": "preference"})]
    ai.ask(account=ama, family_group=family_group, question="Remember that I prefer WhatsApp to calls")
    m = AssistantMemory.objects.get(account=ama)
    assert m.origin == "said"
    memory.change(account=ama, family_group=family_group, memory_id=m.id, text="Prefers WhatsApp messages")
    TestProvider.script = [("forget", {"words": "whatsapp"})]
    ai.ask(account=ama, family_group=family_group, question="Forget the WhatsApp thing")
    TestProvider.script = []
    assert not AssistantMemory.objects.filter(account=ama).exists()
    changes = [e["change"] for e in memory.history(account=ama, family_group=family_group)]
    assert changes == ["deleted", "changed", "added"]


def test_the_limit_and_turning_the_assistant_off(family_group, people):
    ama = people["ama"]
    _on(ama, family_group)
    AssistantMemory.objects.bulk_create([AssistantMemory(account=ama, family_group=family_group, text=f"Likes colour {c}",
                                                         origin="said") for c in range(memory.LIMIT)])
    with pytest.raises(ValidationPlatformError, match="full"):
        memory.add(account=ama, family_group=family_group, text="Likes tea")
    ai.set_personal(account=ama, family_group=family_group, enabled=False)
    assert memory.enabled(ama, family_group) is False
    # Kept until the person deletes them.
    assert AssistantMemory.objects.filter(account=ama).count() == memory.LIMIT


def test_the_question_says_who_is_asking(family_group, people):
    """Asking "what's my name?" must be answerable; each question carries the asker's own name only."""
    ama = people["ama"]
    ai.ask(account=ama, family_group=family_group, question="What's my name?")
    q = TestProvider.sent[-1]["question"]
    assert f"(I'm {ama.person.display_name}.)" in q
    for other in (p for k, p in people.items() if k != "ama" and getattr(p, "person", None)):
        assert other.person.display_name not in q


@pytest.mark.phones_already_approved
def test_the_memory_page_shows_only_your_own(family_group, people):
    from .test_assistant import _client

    ama = people["ama"]
    _on(ama, family_group)
    memory.add(account=ama, family_group=family_group, text="Prefers mornings")
    r = _client("kofi", family_group).get("/api/v1/assistant/memory/")
    assert r.status_code == 200 and r.json()["memories"] == []
    assert AssistantMemory.objects.filter(account=ama).count() == 1
