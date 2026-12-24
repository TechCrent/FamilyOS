"""Short answers that offer the breakdown, instructions it keeps to, help that fits what the
person has been asking, and usage per person in the console (ADR 0005 C54 to C57)."""

from __future__ import annotations

import datetime
from decimal import Decimal

import pytest

from apps.platform.assistant import memory
from apps.platform.assistant import services as ai
from apps.platform.assistant.models import AssistantConversation, AssistantMemberUsage, AssistantMemory, AssistantUsage
from apps.platform.assistant.providers.test import TestProvider
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError

from .test_actions import people  # noqa: F401 - the fixture

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def _clean():
    TestProvider.offer, TestProvider.script, TestProvider.data = "", [], []
    yield
    TestProvider.offer, TestProvider.script, TestProvider.data = "", [], []


def _ask(who, family_group, q="What's due this week?", **more):
    return ai.ask(account=who, family_group=family_group, question=q, **more)


def test_an_offer_comes_back_apart_from_the_answer_and_a_short_yes_follows_it(family_group, people):
    ama = people["ama"]
    TestProvider.offer = "Want the full breakdown?"
    first = _ask(ama, family_group)
    answer = first["messages"][-1]
    assert answer["offer"] == "Want the full breakdown?" and "breakdown" not in answer["text"]
    TestProvider.offer = ""
    then = _ask(ama, family_group, "ok", conversation_id=first["id"])
    assert then["messages"][-1]["offer"] == ""
    # The AI sees what it offered, so "ok" means something.
    assert TestProvider.sent[-1]["history"][-1][1].endswith("Want the full breakdown?")
    with pytest.raises(ValidationPlatformError):
        _ask(ama, family_group, "ok")  # nothing to say ok to


def test_an_instruction_is_kept_at_once_and_goes_with_every_question(family_group, people):
    ama = people["ama"]
    memory.set_enabled(account=ama, family_group=family_group, on=True)
    TestProvider.script = [("remember", {"fact": "Don't comment on my spending", "kind": "rule"})]
    _ask(ama, family_group, "Stop commenting on my spending")
    TestProvider.script = []
    assert AssistantMemory.objects.get(account=ama).kind == "rule"
    memory.add(account=ama, family_group=family_group, text="Prefers mornings")
    _ask(ama, family_group)
    q = TestProvider.sent[-1]["question"]
    rules, facts = q.split("What I've told you about myself")
    assert "Don't comment on my spending" in rules and "Prefers mornings" in facts and "spending" not in facts
    assert "Don't comment on my spending" in memory.standing(ama, family_group)
    assert "Prefers mornings" not in memory.standing(ama, family_group)
    assert memory.standing(people["kofi"], family_group) == ""


@pytest.mark.parametrize("text,kind,kept", [
    ("Don't comment on my health", "rule", True),
    ("Never bring up welfare", "rule", True),
    ("Don't comment on my health", "preference", False),
    ("My health is poor", "rule", False),
    ("Don't mention my diabetes medication", "rule", False),
    ("Never ask for my pin 4821", "rule", False),
    ("Don't talk about my health because I was told last week that it is bad", "rule", False),
])
def test_an_instruction_may_name_a_topic_to_leave_alone_but_no_detail(text, kind, kept):
    assert (memory.allowed(text, kind) is not None) is kept


def test_with_memory_off_it_is_told_so_and_nothing_recent_goes_along(family_group, people):
    ama = people["ama"]
    _ask(ama, family_group, "Who looks after the house?")
    _ask(ama, family_group)
    sent = TestProvider.sent[-1]
    assert "memory is off" in sent["instructions"] and "asked you lately" not in sent["question"]


def test_recent_questions_and_usual_ones_are_the_persons_own(family_group, people):
    ama, kofi = people["ama"], people["kofi"]
    for who in (ama, kofi):
        memory.set_enabled(account=who, family_group=family_group, on=True)
    _ask(kofi, family_group, "Where is Kofi's land title?")
    _ask(ama, family_group, "Who still owes dues?")
    out = _ask(ama, family_group, "who still owes dues")
    q = TestProvider.sent[-1]["question"]
    assert "Who still owes dues?" in q and "land title" not in q
    _ask(ama, family_group, "And last month?", conversation_id=out["id"])
    first = ai.suggested_questions("", account=ama, family_group=family_group)
    assert first[0].lower().startswith("who still owes dues") and len(first) == 3
    assert ai.suggested_questions("", account=kofi, family_group=family_group) == ai.SUGGESTED["home"]
    AssistantConversation.objects.filter(account=ama).delete()
    _ask(ama, family_group)
    assert "owes dues" not in TestProvider.sent[-1]["question"]


def test_usage_is_counted_per_person_as_numbers_only(family_group, people):
    from apps.platform.identity.models import ConsoleOffice, Person, UserAccount

    ama, kofi = people["ama"], people["kofi"]
    AssistantUsage.objects.create(family_group=family_group, month=ai._month(), cost_usd=Decimal("1"), units_in=50)
    _ask(ama, family_group, "Where is the secret plan?")
    _ask(ama, family_group)
    _ask(kofi, family_group)
    mine = AssistantMemberUsage.objects.get(account=ama)
    assert (mine.questions, mine.calls, mine.cost_usd) == (2, 2, Decimal("0.02")) and mine.units_in > 0
    with pytest.raises(PermissionDeniedError):
        ai.usage(account=ama, family_group=family_group)
    person = Person.objects.create(legal_name="Console Admin", date_of_birth=datetime.date(1980, 1, 1))
    admin = UserAccount.objects.create_user(username="admin", password="x-Long-Passw0rd!", person=person, is_staff=True,
                                            is_console_holder=True)
    ConsoleOffice.objects.create(holder=admin, steward=ama.person)
    _ask(admin, family_group)
    told = TestProvider.sent[-1]["instructions"]
    assert "affairs manager" in told and "memory is off" in told and "remember" not in TestProvider.sent[-1]["tools"]
    out = ai.usage(account=admin, family_group=family_group)
    assert [m["questions"] for m in out["members"]][0] == 2 and {m["name"] for m in out["members"]} >= {"The console"}
    assert out["questions"] == 4 and out["cost_usd"] == "1.0400" and out["unsplit"] == {"units": 50, "cost_usd": "1.0000"}
    assert out["months"][0]["questions"] == 4
    assert "secret plan" not in str(out)
    assert ai.usage(account=admin, family_group=family_group, month="2020-01")["members"] == []
    with pytest.raises(ValidationPlatformError):
        ai.usage(account=admin, family_group=family_group, month="nonsense")


def test_background_work_is_a_cost_but_not_a_question(family_group, people):
    ama = people["ama"]
    ai._structured(family_group=family_group, account=ama, instructions="x", prompt="y", schema={}, job="memory")
    mine = AssistantMemberUsage.objects.get(account=ama)
    assert (mine.questions, mine.calls) == (0, 1) and mine.cost_usd > 0
