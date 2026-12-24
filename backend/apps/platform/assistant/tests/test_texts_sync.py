"""Money texts, texts in the background, and the person's other phones (ADR 0005 C71, C72)."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from apps.platform.assistant import jobs, phone_texts
from apps.platform.assistant import services as ai
from apps.platform.assistant.models import AssistantJob, AssistantMessage
from apps.platform.assistant.providers.test import TestProvider
from apps.platform.assistant.tools import Ctx
from apps.platform.assistant.tools.chats import my_past_chats
from apps.platform.common.exceptions import ValidationPlatformError

from .test_actions import people  # noqa: F401 - the fixture
from .test_phone_texts import MOMO, OTP, _range

pytestmark = pytest.mark.django_db
S = AssistantJob.Status
SPENT = "How much did I spend on MoMo?"


@pytest.fixture(autouse=True)
def held(monkeypatch):
    queued = []
    monkeypatch.setattr(jobs, "enqueue", lambda job_id: queued.append(job_id))
    return queued


def _ask(who, family_group, question=SPENT, **kw):
    return ai.ask(account=who, family_group=family_group, question=question, phone=True, texts_allowed=True, **kw)


def _many(n):
    return [{**MOMO, "text": f"You have paid GHS {i}.00 to a shop"} for i in range(1, n + 1)]


def test_a_money_question_asks_the_phone_for_money_texts_only(family_group, people):  # noqa: F811
    TestProvider.script = [("my_texts", {"from_date": _range()["from"], "to_date": _range()["to"], "money_only": True})]
    out = _ask(people["ama"], family_group)
    TestProvider.script = []
    assert out["needs_texts"] == {**_range(), "money": True}


def test_the_ai_hears_what_did_not_fit_and_the_place_of_each_text_is_kept(family_group, people):  # noqa: F811
    more = {**_range(), "money": True, "left_out": 40, "codes": 2, "oldest": _range()["from"]}
    out = _ask(people["ama"], family_group, texts=[MOMO, OTP], texts_range=more, phone_name="Ama's test phone")
    asked = TestProvider.sent[-1]
    assert "40 older ones didn't fit" in asked["question"] and "Ama's test phone" in asked["question"]
    assert "482913" not in str(asked)
    answer = out["messages"][-1]
    assert answer["phone"] == "Ama's test phone"
    assert answer["sources"][0]["at"] == MOMO["at"] and answer["sources"][0]["from"] == "MobileMoney"
    assert "KOFI" not in str(AssistantMessage.objects.get(role="answer").sources)


def test_another_phones_answer_is_told_as_another_phones(family_group, people):  # noqa: F811
    ama, kofi = people["ama"], people["kofi"]
    _ask(ama, family_group, texts=[MOMO], texts_range=_range(), phone_name="Ama's test phone")
    AssistantMessage.objects.filter(role="answer").update(phone={"id": "a16", "name": "Ama's test phone"})
    said = phone_texts.elsewhere(ama, family_group, {"id": "phone-1", "name": "Ama's test phone"})
    assert "only the ones on Ama's test phone" in said and "on Ama's test phone: MobileMoney" in said
    assert "MobileMoney" not in phone_texts.elsewhere(ama, family_group, {"id": "a16", "name": "Ama's test phone"})
    assert "MobileMoney" not in phone_texts.elsewhere(kofi, family_group, {"id": "phone-1", "name": "Kofi's test phone"})


def test_past_chats_are_only_the_persons_own(family_group, people):  # noqa: F811
    ama, kofi = people["ama"], people["kofi"]
    first = _ask(ama, family_group, "Where did I park at Makola?")

    def look(who, words, conversation=None):
        deps = Ctx(account=who, family_group=family_group, phone=True, conversation=conversation)
        return my_past_chats(SimpleNamespace(deps=deps), words=words)

    assert "Makola" in look(ama, "makola parking")
    assert "Makola" not in look(kofi, "makola parking")
    assert "Makola" not in look(ama, "makola", conversation=first["id"])  # the open chat is already there
    assert "my_past_chats" in TestProvider.sent[-1]["tools"]
    ai.ask(account=ama, family_group=family_group, question="hello there")
    assert "my_past_chats" not in TestProvider.sent[-1]["tools"]  # FamilyAI only


def _offered(who, family_group):
    out = _ask(who, family_group, texts=_many(phone_texts.MANY), texts_range={**_range(), "money": True})
    return out, out["messages"][-1]["job"]


def test_many_money_texts_go_to_the_background_and_are_held_only_until_taken(
        family_group, people, django_capture_on_commit_callbacks):  # noqa: F811
    ama = people["ama"]
    out, job = _offered(ama, family_group)
    assert job["status"] == "offered" and job["needs_texts"]["money"] is True
    assert not AssistantJob.objects.get().texts_encrypted  # nothing is held while it's only offered
    with pytest.raises(ValidationPlatformError, match="texts"):
        jobs.start(account=ama, family_group=family_group, job_id=job["id"])

    with django_capture_on_commit_callbacks(execute=True):
        jobs.start(account=ama, family_group=family_group, job_id=job["id"], texts=[*_many(3), OTP],
                   texts_range={**_range(), "money": True}, phone_name="Ama's test phone")
    row = AssistantJob.objects.get()
    assert row.texts_encrypted and "GHS" not in row.texts_encrypted

    during = []
    TestProvider.during = lambda: during.append(AssistantJob.objects.get().texts_encrypted)
    try:
        jobs.run(job["id"])
    finally:
        TestProvider.during = None
    assert during == [""]  # emptied before the AI was even asked
    asked = TestProvider.sent[-1]
    assert len([s for s in asked["sources"] if s.type == "PhoneText"]) == 3 and "482913" not in str(asked)
    row.refresh_from_db()
    assert row.status == S.DONE and row.texts_encrypted == ""
    done = ai.get_conversation(account=ama, family_group=family_group, conversation_id=out["id"])["messages"]
    assert done[-1]["phone"] == "Ama's test phone"


def test_cancelling_empties_the_held_texts(family_group, people):  # noqa: F811
    ama = people["ama"]
    _, job = _offered(ama, family_group)
    jobs.start(account=ama, family_group=family_group, job_id=job["id"], texts=_many(3),
               texts_range={**_range(), "money": True})
    assert AssistantJob.objects.get().texts_encrypted
    jobs.cancel(account=ama, family_group=family_group, job_id=job["id"])
    assert AssistantJob.objects.get().texts_encrypted == ""


def test_yes_in_words_has_the_phone_read_the_texts_first(family_group, people):  # noqa: F811
    ama = people["ama"]
    out, job = _offered(ama, family_group)
    again = _ask(ama, family_group, "yes", conversation_id=out["id"])
    assert again["needs_texts"]["money"] is True and AssistantJob.objects.get().status == S.OFFERED
    _ask(ama, family_group, "yes", conversation_id=out["id"], texts=_many(3), texts_range=again["needs_texts"])
    row = AssistantJob.objects.get()
    assert row.status == S.RUNNING and row.texts_encrypted

    other, _ = _offered(people["kofi"], family_group)
    refused = ai.ask(account=people["kofi"], family_group=family_group, question="yes", phone=True,
                     conversation_id=other["id"])
    assert "can't read your texts" in refused["messages"][-1]["text"]
