"""While the family app is locked, FamilyAI asks for the phone's lock before money, documents, texts, calls or
notifications (ADR 0005 C79). Proving it once lasts until the family app locks again."""

from __future__ import annotations

import datetime

import pytest
from django.utils import timezone

from apps.platform.assistant.providers.test import TestProvider
from apps.platform.authn import familyai
from apps.platform.authn.models import AuthSession
from apps.platform.authn.tests.test_familyai_link import _family_app, _link, _proof_on  # noqa: F401

ASK = "/api/v1/assistant/ask/"


@pytest.fixture
def phones(family_group, settings):
    from apps.platform.assistant import services as ai_services

    settings.ASSISTANT_PROVIDER = "test"
    TestProvider.sent, TestProvider.script, TestProvider.scripts = [], [], []
    family = _family_app("ama", family_group)
    _, ai = _link(family)
    account = AuthSession.objects.get(id=family.session_id).account
    s = ai_services.family_setting(family_group)
    s.enabled = True
    s.save()
    ai_services.set_personal(account=account, family_group=family_group, enabled=True)
    yield family, ai
    TestProvider.script = []


def _lock_family(family, when=None):
    AuthSession.objects.filter(id=family.session_id).update(is_locked=True, locked_at=when or timezone.now())


def _unlock_with_fingerprint(ai):
    value = ai.call("POST", "/api/v1/auth/familyai/challenge/").json()["challenge"]
    sig = ai.finger.sign(familyai.challenge_message(ai.session_id, value))
    assert ai.call("POST", "/api/v1/auth/familyai/unlock/", {"signature": sig}).status_code == 200


def _session(app):
    return AuthSession.objects.select_related("parent").get(id=app.session_id)


@pytest.mark.django_db
def test_private_only_while_the_family_app_is_locked_and_until_proven(phones):
    family, ai = phones
    assert familyai.private_locked(_session(ai)) is False
    _lock_family(family)
    assert familyai.private_locked(_session(ai)) is True
    _unlock_with_fingerprint(ai)
    assert familyai.private_locked(_session(ai)) is False
    # The family app is used again, then locks again later: the old proof no longer counts.
    AuthSession.objects.filter(id=family.session_id).update(is_locked=False, locked_at=None)
    _lock_family(family, timezone.now() + datetime.timedelta(minutes=5))
    assert familyai.private_locked(_session(ai)) is True


@pytest.mark.django_db
def test_a_family_session_is_never_private_locked(phones):
    family, _ai = phones
    _lock_family(family)
    assert familyai.private_locked(_session(family)) is False


@pytest.mark.django_db
def test_money_asks_for_the_phone_lock_first_and_nothing_is_read(phones):
    family, ai = phones
    _lock_family(family)
    TestProvider.script = [("payments_due", {})]
    r = ai.call("POST", ASK, {"question": "What payments are due?"})
    assert r.status_code in (200, 201), r.content
    assert r.json() == {"needs_unlock": True}
    out = TestProvider.sent[-1]["tool_outputs"][0]
    assert "<row" not in out
    # After the fingerprint the same question is answered.
    _unlock_with_fingerprint(ai)
    r = ai.call("POST", ASK, {"question": "What payments are due?"})
    assert r.status_code in (200, 201) and "needs_unlock" not in r.json()


@pytest.mark.django_db
def test_other_areas_still_answer_while_the_family_app_is_locked(phones):
    family, ai = phones
    _lock_family(family)
    TestProvider.script = [("tasks", {"which": "overdue"})]
    r = ai.call("POST", ASK, {"question": "Any overdue tasks?"})
    assert r.status_code in (200, 201) and "needs_unlock" not in r.json()


@pytest.mark.django_db
def test_documents_found_by_search_are_held_back(phones, family_group):
    from apps.platform.assistant.tools import Ctx, Row, respond

    family, ai = phones
    _lock_family(family)
    deps = Ctx(account=_session(ai).account, family_group=family_group, private_locked=True)
    ctx = type("C", (), {"deps": deps})()
    out = respond(ctx, tool="search_records", area="Search",
                  rows=[Row(type="Document", id="", title="Land title", text="Document: Land title"),
                        Row(type="Task", id="", title="Fix gate", text="Task: Fix gate")])
    assert "Land title" not in out and "Fix gate" in out and deps.need_unlock is True


@pytest.mark.django_db
def test_texts_sent_while_locked_are_not_used(phones):
    family, ai = phones
    _lock_family(family)
    today = timezone.localdate().isoformat()
    r = ai.call("POST", ASK, {"question": "What did MoMo send me?", "texts_allowed": True,
                              "texts": [{"from": "MobileMoney", "text": "You received GHS 50",
                                         "at": int(timezone.now().timestamp() * 1000)}],
                              "texts_range": {"from": today, "to": today}})
    assert r.status_code in (200, 201) and r.json() == {"needs_unlock": True}
    assert not TestProvider.sent  # the AI was never asked


@pytest.mark.django_db
def test_asking_for_texts_or_calls_while_locked_asks_for_the_lock_instead(phones):
    family, ai = phones
    _lock_family(family)
    today = timezone.localdate().isoformat()
    TestProvider.script = [("my_texts", {"from_date": today, "to_date": today})]
    r = ai.call("POST", ASK, {"question": "Any texts today?", "texts_allowed": True})
    assert r.json() == {"needs_unlock": True}
    TestProvider.script = [("my_calls", {"from_date": today, "to_date": today})]
    r = ai.call("POST", ASK, {"question": "Who called today?", "calls_allowed": True})
    assert r.json() == {"needs_unlock": True}


@pytest.mark.django_db
def test_the_password_also_proves_it(phones):
    family, ai = phones
    from apps.departments.documents.tests.test_documents import PASSWORD

    _lock_family(family)
    assert ai.call("POST", "/api/v1/auth/reauthenticate/", {"password": PASSWORD}).status_code == 200
    assert familyai.private_locked(_session(ai)) is False
