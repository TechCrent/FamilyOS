"""FamilyAI opens any page of the app as the person asking (ADR 0005, C61): their permissions are the only limiter,
apart from the never-read list, which holds for everyone."""

from types import SimpleNamespace

import pytest
from django.urls import resolve

from apps.departments.circle.tests.test_circle import _client, _member, _types, setup  # noqa: F401
from apps.departments.documents.tests.test_documents import _upload, private_media  # noqa: F401
from apps.platform.assistant import services as ai
from apps.platform.assistant.providers.test import TestProvider
from apps.platform.assistant.tools import Ctx, pages
from apps.platform.authn.models import AuthSession

pytestmark = pytest.mark.django_db


def _session(account, family_group, surface):
    return SimpleNamespace(id=None, surface=surface, is_locked=False, family_group_id=family_group.id,
                           family_group=family_group, account=account, account_id=account.pk, device=None,
                           device_id=None, parent_id=None)


def _ctx(account, family_group, surface="family"):
    return SimpleNamespace(deps=Ctx(account=account, family_group=family_group,
                                    session=_session(account, family_group, surface)))


@pytest.fixture
def circle(setup, family_group):  # noqa: F811
    """The console, a family member, and one person in the Circle."""
    console, ama = setup
    res = _client(console, family_group).post("/api/v1/circle/invite/", {
        "username": "yaw_friend", "legal_name": "Yaw Boateng", "date_of_birth": "1988-02-02",
        "types": _types(family_group, "Friend of the family"), "connected_through": [str(ama.person_id)],
        "phone": "0240000001"}, format="json")
    assert res.status_code == 201, res.content
    return console, ama


def test_every_page_is_a_real_read_address_and_none_is_closed():
    some_id = "11111111-1111-1111-1111-111111111111"
    for name, page in {**pages.PAGES, **pages.CONSOLE_PAGES}.items():
        assert page.path or page.one, name
        for path in filter(None, (page.path, page.one.format(id=some_id))):
            view = resolve(f"/api/v1/{path}").func
            assert "get" in (getattr(view, "actions", None) or {}) or hasattr(view.cls, "get"), name
            for closed in ("vault", "welfare", "export", "download", "csv", "ics", "photo", "live"):
                assert closed not in path.split("/"), name


def test_the_console_can_ask_about_circle_people(circle, family_group):
    console, _ = circle
    ctx = _ctx(console, family_group, "console")
    listed = pages.open_office_page(ctx, "circle_people")
    assert "Yaw Boateng" in listed and "Friend of the family" in listed
    assert ctx.deps.checked == ["Family Circle"]
    account = console.__class__.objects.get(username="yaw_friend")
    assert "0240000001" in pages.open_office_page(ctx, "circle_people", id=str(account.id))
    assert "matches those words" in pages.open_office_page(ctx, "circle_people", words="nobody-like-this")


def test_a_member_is_refused_the_consoles_pages_even_when_asked_for_by_name(circle, family_group):
    _, ama = circle
    for surface in ("family", "familyai", "console"):  # even a session claiming to be the console
        for name in pages.CONSOLE_PAGES:
            if name in ("activity_log", "disputed_changes", "private_access", "money_permissions", "reported_messages"):
                continue  # also open to members, each showing only their own
            out = pages.open_office_page(_ctx(ama, family_group, surface), name)
            assert "<row" not in out, (surface, name)
    assert "Yaw" not in pages.open_page(_ctx(ama, family_group), "circle_people")


def test_a_locked_session_opens_nothing(circle, family_group):
    console, _ = circle
    ctx = _ctx(console, family_group, "console")
    ctx.deps.session.is_locked = True
    assert "<row" not in pages.open_office_page(ctx, "circle_people")


def test_someone_outside_the_family_sees_nothing(circle, family_group):
    stranger = _member(family_group, "stranger", "Kojo Stranger")
    from apps.departments.families.models import FamilyMembership

    FamilyMembership.objects.filter(person=stranger.person).delete()
    for name in ("family_people", "contacts", "funds", "documents"):
        assert "<row" not in pages.open_page(_ctx(stranger, family_group), name), name


def test_secrets_and_closed_records_are_taken_out():
    cleaned = pages._clean({
        "name": "Ama", "setup_code": "123456", "access_token": "x", "photo_url": "http://x", "blood_group": "O",
        "currency_code": "GHS", "rows": [
            {"title": "Emergency", "source_object_type": "Incident"}, {"title": "Ama says you owe them GHS 500", "source_object_type": "PersonDebt"},
             {"title": "Case", "department": "D12"},
            {"title": "Vault item", "department": "D15"}, {"title": "Report", "classification": "highly_confidential"},
            {"title": "Scan", "category": {"code": "health-welfare"}}, {"title": "Rift", "sensitivity": "restricted"},
            {"title": "Lunch", "department": "D08"}]})
    assert cleaned == {"name": "Ama", "currency_code": "GHS", "rows": [{"title": "Lunch", "department": "D08"}]}


def test_a_health_document_stays_closed_wherever_it_is_mentioned(circle, family_group):
    console, _ = circle
    doc = _upload(console, family_group, title="Scan results", classification="highly_confidential")
    assert pages._clean([{"title": "Uploaded: Scan results", "source_object_type": "Document",
                          "source_object_id": str(doc.id)}]) == []
    for name in ("documents", "document_shares"):
        assert "<row" not in pages.open_page(_ctx(console, family_group, "console"), name, id=str(doc.id))


def test_a_page_that_breaks_is_just_not_readable(circle, family_group, monkeypatch):
    console, _ = circle

    def broken(*a, **k):
        raise RuntimeError("boom")

    monkeypatch.setattr(pages, "resolve", lambda path: SimpleNamespace(func=broken, args=(), kwargs={}, view_name="x", route="x"))
    assert "<row" not in pages.open_page(_ctx(console, family_group, "console"), "contacts")


def test_asking_in_the_console_end_to_end(circle, family_group, settings):
    console, ama = circle
    settings.ASSISTANT_PROVIDER = "test"
    TestProvider.sent, TestProvider.script = [], [("open_office_page", {"page": "circle_people"})]
    s = ai.family_setting(family_group)
    s.enabled = True
    s.save()
    ai.set_personal(account=console, family_group=family_group, enabled=True)
    client = _client(console, family_group)
    try:
        res = client.post("/api/v1/assistant/ask/", {"question": "Who is in the Circle?"}, format="json")
        assert res.status_code in (200, 201), res.content
        assert res.json()["messages"][-1]["checked"] == ["Family Circle"]
        assert "Yaw Boateng" in TestProvider.sent[-1]["tool_outputs"][0][1]
        # A member is never offered the console's pages.
        ai.set_personal(account=ama, family_group=family_group, enabled=True)
        TestProvider.script = []
        ai.ask(account=ama, family_group=family_group, question="Who is in the Circle?",
               session=_session(ama, family_group, "family"))
        assert "open_page" in TestProvider.sent[-1]["tools"]
        assert "open_office_page" not in TestProvider.sent[-1]["tools"]
    finally:
        TestProvider.script = []
    assert AuthSession.objects.filter(account=console).exists()


def test_an_answer_is_hidden_once_the_page_behind_it_closes(circle, family_group):
    from apps.departments.families.models import FamilyMembership
    from apps.platform.authz.record_visibility import can_view_record

    _, ama = circle
    ask = dict(account=ama, family_group=family_group, object_type="AssistantPage")
    assert can_view_record(**ask, object_id="family_people/")
    assert not can_view_record(**ask, object_id="circle_people/")
    assert not can_view_record(**ask, object_id="nonsense/")
    FamilyMembership.objects.filter(person=ama.person).update(status="inactive")
    assert not can_view_record(**ask, object_id="family_people/")


def test_words_narrow_the_lists_inside_a_record():
    page = {"people": [{"name": "Ama", "devices": [{"label": "Old phone", "status": "authorised"},
                                                   {"label": "New phone", "status": "pending"}]},
                       {"name": "Kofi", "devices": [{"label": "Laptop", "status": "authorised"}]}]}
    rows, _ = pages._rows(pages.Page("Security"), page, words=["pending"], one=False, keep_ids=True)
    text = " ".join(r.text for r in rows)
    assert "New phone" in text and "Old phone" not in text and "Kofi" not in text
