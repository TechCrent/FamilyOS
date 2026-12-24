"""D01 Batch 11, the assistant: "coming soon" sends nothing out; it only reads
what the person may see, and never excluded areas; source marking; the cap; 30-day conversations; switching
provider needs no other change."""

import datetime
from decimal import Decimal

import pytest
from django.utils import timezone

from apps.departments.documents.models import DocumentCategory, DocumentLink
from apps.departments.documents.tests.test_documents import _client, _member, _upload, private_media  # noqa: F401
from apps.platform.assistant import services as ai
from apps.platform.assistant.models import AssistantConversation, AssistantUsage, PersonalAssistantSetting
from apps.platform.assistant.providers import Answer, get_provider
from apps.platform.assistant.providers.test import TestProvider
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError


@pytest.fixture
def people(family_group):
    return {n: _member(n, family_group) for n in ("ama", "kofi")}


@pytest.fixture
def on(settings, family_group, people):
    """A provider is set up, the family has it on, and both people have turned it on for themselves."""
    settings.ASSISTANT_PROVIDER = "test"
    TestProvider.sent = []
    s = ai.family_setting(family_group)
    s.enabled = True
    s.save()
    for a in people.values():
        ai.set_personal(account=a, family_group=family_group, enabled=True)
    return people


def _ask(account, family_group, q="kumasi land"):
    return ai.ask(account=account, family_group=family_group, question=q)


@pytest.mark.django_db
def test_coming_soon_until_a_provider_is_set_and_nothing_goes_out(settings, family_group, people):
    settings.ASSISTANT_PROVIDER = ""
    TestProvider.sent = []
    st = ai.status(account=people["ama"], family_group=family_group)
    assert st.code == "coming_soon" and st.detail == "needs an API key"
    with pytest.raises(ValidationPlatformError, match="coming soon"):
        _ask(people["ama"], family_group)
    assert TestProvider.sent == [] and not AssistantUsage.objects.exists()
    settings.ASSISTANT_PROVIDER = "anthropic"
    settings.ASSISTANT_API_KEY = ""
    assert ai.status(account=people["ama"], family_group=family_group).code == "coming_soon"


@pytest.mark.django_db
def test_off_by_default_for_the_family_and_for_each_person(settings, family_group, people):
    settings.ASSISTANT_PROVIDER = "test"
    ama = people["ama"]
    assert ai.status(account=ama, family_group=family_group).code == "off_for_family"
    s = ai.family_setting(family_group)
    s.enabled = True
    s.save()
    assert ai.status(account=ama, family_group=family_group).code == "off_for_you"
    ai.set_personal(account=ama, family_group=family_group, enabled=True)
    assert ai.status(account=ama, family_group=family_group).code == "available"


@pytest.mark.django_db
def test_it_reads_only_what_the_person_may_see(on, family_group):
    ama, kofi = on["ama"], on["kofi"]
    doc = _upload(ama, family_group, title="Kumasi land title", owner_type="personal")
    _ask(kofi, family_group)
    assert TestProvider.sent[-1]["sources"] == []  # Ama's personal document isn't Kofi's to read
    res = _ask(ama, family_group)
    assert [s.id for s in TestProvider.sent[-1]["sources"]] == [str(doc.id)]
    answer = res["messages"][-1]
    assert answer["parts"][0] == {"kind": "fact", "text": "Kumasi land title.", "sources": ["T1"]}
    assert answer["sources"][0]["title"] == "Kumasi land title" and answer["sources"][0]["available"]
    assert answer["suggestions"] == [{"label": "Open Documents", "area": "documents"}]


@pytest.mark.django_db
def test_it_never_reads_excluded_areas_even_for_someone_who_can_see_them(on, family_group):
    ama = on["ama"]
    health = DocumentCategory.objects.get(code="health-welfare", family_group=None)
    _upload(ama, family_group, title="Kumasi clinic report", owner_type="personal", category_id=health.id)
    _upload(ama, family_group, title="Kumasi will", owner_type="personal", classification="legally_restricted")
    linked = _upload(ama, family_group, title="Kumasi hardship letter", owner_type="personal")
    DocumentLink.objects.create(family_group=family_group, document=linked, record_type="WelfareCase",
                                record_id="00000000-0000-0000-0000-000000000001", kind="official_letter")
    plain = _upload(ama, family_group, title="Kumasi land title", owner_type="personal")
    _ask(ama, family_group, "kumasi")
    assert [s.id for s in TestProvider.sent[-1]["sources"]] == [str(plain.id)]


@pytest.mark.django_db
def test_unbacked_facts_become_guesses_and_only_known_areas_are_suggested(on, family_group, monkeypatch):
    ama = on["ama"]
    _upload(ama, family_group, title="Kumasi land title", owner_type="personal")

    def fake(self, **kw):
        from types import SimpleNamespace

        search = {fn.__name__: fn for fn in kw["tools"]}["search_records"]
        search(SimpleNamespace(deps=kw["deps"]), words="kumasi land")  # what a model would look up first
        return Answer(parts=[{"kind": "fact", "text": "It's worth a lot.", "sources": ["T9"]},
                             {"kind": "summary", "text": "One land title.", "sources": ["T1"]},
                             {"kind": "weird", "text": "Hmm.", "sources": ["T1"]}],
                      suggestions=[{"label": "Delete it", "area": "delete_everything"}, {"label": "x", "area": "documents"}])

    monkeypatch.setattr(TestProvider, "answer", fake)
    parts = _ask(ama, family_group)["messages"][-1]
    assert [(p["kind"], p["sources"]) for p in parts["parts"]] == [("guess", []), ("summary", ["T1"]), ("guess", [])]
    assert parts["suggestions"] == [{"label": "Open Documents", "area": "documents"}]


@pytest.mark.django_db
def test_the_monthly_cap_pauses_it_until_next_month(on, family_group):
    ama = on["ama"]
    s = ai.family_setting(family_group)
    s.monthly_cap_usd = Decimal("0.02")
    s.save()
    # All of it may go to one person here; sharing it out is tested in test_allowance.py.
    PersonalAssistantSetting.objects.filter(account=ama).update(monthly_limit_usd=Decimal("0.02"))
    _ask(ama, family_group)
    _ask(ama, family_group)
    assert AssistantUsage.objects.get(family_group=family_group).cost_usd == Decimal("0.02")
    st = ai.status(account=ama, family_group=family_group)
    assert st.code == "paused_cap" and "starts again on 1 " in st.detail
    sent = len(TestProvider.sent)
    with pytest.raises(ValidationPlatformError):
        _ask(ama, family_group)
    assert len(TestProvider.sent) == sent


@pytest.mark.django_db
def test_conversations_are_private_deletable_and_expire_after_30_days(on, family_group):
    ama, kofi = on["ama"], on["kofi"]
    first = _ask(ama, family_group)
    follow = ai.ask(account=ama, family_group=family_group, question="and the deed?", conversation_id=first["id"])
    assert follow["id"] == first["id"] and len(follow["messages"]) == 4
    assert TestProvider.sent[-1]["history"] == [("kumasi land", first["messages"][1]["text"])]
    with pytest.raises(PermissionDeniedError):
        ai.get_conversation(account=kofi, family_group=family_group, conversation_id=first["id"])
    AssistantConversation.objects.filter(id=first["id"]).update(updated_at=timezone.now() - datetime.timedelta(days=31))
    assert ai.list_conversations(account=ama, family_group=family_group) == []
    assert ai.purge_expired() == 1
    second = _ask(ama, family_group)
    ai.delete_conversation(account=ama, family_group=family_group, conversation_id=second["id"])
    assert not AssistantConversation.objects.exists()


@pytest.mark.django_db
def test_turning_it_off_for_yourself_removes_your_questions(on, family_group):
    ama = on["ama"]
    _ask(ama, family_group)
    ai.set_personal(account=ama, family_group=family_group, enabled=False)
    assert not AssistantConversation.objects.exists()


@pytest.mark.django_db
def test_a_source_you_lose_access_to_shows_as_no_longer_available(on, family_group):
    ama = on["ama"]
    doc = _upload(ama, family_group, title="Kumasi land title", owner_type="personal")
    res = _ask(ama, family_group)
    doc.delete()
    again = ai.get_conversation(account=ama, family_group=family_group, conversation_id=res["id"])
    assert again["messages"][1]["sources"][0] == {"ref": "T1", "type": "Document", "id": None,
                                                 "title": "No longer available", "available": False}


@pytest.mark.django_db
def test_switching_provider_needs_no_other_change(settings):
    settings.ASSISTANT_PROVIDER = "test"
    assert get_provider().name == "test"
    settings.ASSISTANT_PROVIDER = "anthropic"
    settings.ASSISTANT_API_KEY = "sk-test"
    p = get_provider()
    assert p.name == "anthropic" and p.ready() == (True, "") and p.model == "claude-opus-5-5"
    settings.ASSISTANT_PROVIDER = "someone-else"
    assert get_provider().ready() == (False, "needs an AI provider")


@pytest.mark.django_db
def test_the_api_status_switch_and_ask(settings, family_group, people):
    settings.ASSISTANT_PROVIDER = ""
    app = _client("ama", family_group)
    st = app.get("/api/v1/assistant/status/").json()
    assert st["status"] == "coming_soon"
    from apps.platform.identity.models import UserAccount

    ama = UserAccount.objects.get(username="ama").person
    assert st["first_name"] == ama.display_name.split()[0]  # for the greeting
    assert app.post("/api/v1/assistant/ask/", {"question": "kumasi"}, format="json").status_code == 400
    settings.ASSISTANT_PROVIDER = "test"
    s = ai.family_setting(family_group)
    s.enabled = True
    s.save()
    r = app.put("/api/v1/assistant/me/", {"enabled": True}, format="json")
    assert r.json()["status"] == "available" and r.json()["personal_enabled"]
    r = app.post("/api/v1/assistant/ask/", {"question": "kumasi land"}, format="json")
    assert r.status_code == 201, r.content
    cid = r.json()["id"]
    assert [c["id"] for c in app.get("/api/v1/assistant/conversations/").json()] == [cid]
    assert _client("kofi", family_group).get(f"/api/v1/assistant/conversations/{cid}/").status_code in (403, 404)
    assert app.delete("/api/v1/assistant/conversations/").status_code == 204
    # The console's settings page is the console's alone.
    assert app.get("/api/v1/assistant/settings/").status_code == 403


@pytest.mark.django_db
def test_the_console_sets_the_family_switch_and_cap_and_sees_usage(settings, family_group, people):
    from apps.platform.identity.models import ConsoleOffice, Person, UserAccount

    settings.ASSISTANT_PROVIDER = ""
    person = Person.objects.create(legal_name="Console Admin", date_of_birth=datetime.date(1980, 1, 1))
    admin = UserAccount.objects.create_user(username="admin", password="x-Long-Passw0rd!", person=person,
                                            is_staff=True, is_console_holder=True)
    ConsoleOffice.objects.create(holder=admin, steward=people["ama"].person)
    page = ai.console_settings(account=admin, family_group=family_group)
    assert page["provider"] == {"name": None, "ready": False, "label": "Coming soon: needs an API key"}
    assert page["enabled"] is False and page["usage"]["cost_usd"] == "0.00"
    page = ai.update_console_settings(account=admin, family_group=family_group, enabled=True, monthly_cap_usd="25")
    assert page["enabled"] and page["monthly_cap_usd"] == "25.00"
    with pytest.raises(ValidationPlatformError):
        ai.update_console_settings(account=admin, family_group=family_group, monthly_cap_usd="-1")
    with pytest.raises(PermissionDeniedError):
        ai.update_console_settings(account=people["ama"], family_group=family_group, enabled=False)


@pytest.mark.django_db
def test_tasks_raised_from_welfare_emergencies_are_never_read(on, family_group):
    from apps.departments.tasks import services as tasks
    from apps.departments.tasks.models import Task

    ama = on["ama"]
    t = tasks.create_task(account=ama, family_group=family_group, title="Kumasi responder", owner_person=ama.person)
    plain = tasks.create_task(account=ama, family_group=family_group, title="Kumasi roof repair", owner_person=ama.person)
    Task.objects.filter(id=t.id).update(source_object_type="Incident", source_object_id="x")
    _ask(ama, family_group, "kumasi")
    assert [s.id for s in TestProvider.sent[-1]["sources"]] == [str(plain.id)]


@pytest.mark.django_db
def test_an_old_answer_hides_what_came_from_a_record_you_lost(on, family_group):
    ama = on["ama"]
    doc = _upload(ama, family_group, title="Kumasi land title", owner_type="personal")
    res = _ask(ama, family_group)
    doc.delete()
    answer = ai.get_conversation(account=ama, family_group=family_group, conversation_id=res["id"])["messages"][1]
    assert "Kumasi land title" not in answer["text"]
    assert answer["parts"][0] == {"kind": "guess", "text": "Hidden: this came from a record you can no longer see.",
                                  "sources": []}
    ai.ask(account=ama, family_group=family_group, question="and the deed?", conversation_id=res["id"])
    assert "Kumasi land title" not in TestProvider.sent[-1]["history"][0][1]


@pytest.mark.django_db
def test_a_failed_provider_call_releases_its_hold_on_the_cap(on, family_group, monkeypatch):
    from apps.platform.assistant.providers import ProviderUnavailable

    def broken(self, **kw):
        raise ProviderUnavailable("Couldn't reach the assistant. Try again.")

    monkeypatch.setattr(TestProvider, "answer", broken)
    with pytest.raises(ValidationPlatformError, match="Couldn't reach"):
        _ask(on["ama"], family_group)
    row = AssistantUsage.objects.get(family_group=family_group)
    assert row.cost_usd == 0 and row.questions == 0


@pytest.mark.django_db
def test_a_monthly_limit_that_isnt_a_number_is_refused(settings, family_group, people):
    from apps.platform.identity.models import ConsoleOffice, Person, UserAccount

    person = Person.objects.create(legal_name="Console Admin", date_of_birth=datetime.date(1980, 1, 1))
    admin = UserAccount.objects.create_user(username="admin", password="x-Long-Passw0rd!", person=person,
                                            is_staff=True, is_console_holder=True)
    ConsoleOffice.objects.create(holder=admin, steward=people["ama"].person)
    for bad in ("NaN", "inf", "lots"):
        with pytest.raises(ValidationPlatformError):
            ai.update_console_settings(account=admin, family_group=family_group, monthly_cap_usd=bad)


@pytest.mark.django_db
def test_explain_this_report_uses_only_your_own_run_and_counts_as_a_question(on, family_group, settings, monkeypatch):
    """D19 review G1: help-only, your own run only, counted in the daily limit, nothing out while coming soon."""
    from rest_framework.exceptions import NotFound

    from apps.departments.analytics import reports as rep

    ama, kofi = on["ama"], on["kofi"]
    d = rep.create_definition(account=ama, family_group=family_group, title="Tasks", source_codes=["d09.tasks.by_status"])
    run = rep.run_report(account=ama, family_group=family_group, definition_id=d.id)
    with pytest.raises(NotFound):  # Kofi can't have Ama's figures explained to him
        ai.explain_report(account=kofi, family_group=family_group, run_id=run["id"])
    assert TestProvider.sent == []
    res = ai.explain_report(account=ama, family_group=family_group, run_id=run["id"])
    sent = TestProvider.sent[-1]
    assert [s.type for s in sent["sources"]] == ["ReportRun"] and sent["sources"][0].id == str(run["id"])
    assert res["title"] == "Tasks" and res["parts"]
    # Counted like a question: at the daily limit, explaining is refused too.
    monkeypatch.setattr(ai, "QUESTIONS_PER_DAY", 1)
    with pytest.raises(ValidationPlatformError, match="a lot today"):
        ai.explain_report(account=ama, family_group=family_group, run_id=run["id"])
    # Coming soon: nothing goes out.
    settings.ASSISTANT_PROVIDER = ""
    TestProvider.sent = []
    with pytest.raises(ValidationPlatformError, match="coming soon"):
        ai.explain_report(account=ama, family_group=family_group, run_id=run["id"])
    assert TestProvider.sent == []
