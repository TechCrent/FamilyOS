"""Batch 12, privacy and permission presentation:
"who can see this" on documents, finance books and vaults; asking to see a document you were shown but
can't open; and lock-screen details off by default."""

import datetime
import uuid

import pytest
from django.utils import timezone

from apps.departments.documents import services as docs
from apps.departments.documents.tests.test_documents import _client, _member, _upload, private_media  # noqa: F401
from apps.departments.finance import services as fin
from apps.departments.finance.models import FinancialAccessGrant

G = FinancialAccessGrant.AccessLevel
from apps.departments.finance.tests.test_finance_phase2 import _grant_perm
from apps.departments.messaging import features
from apps.departments.messaging import services as msg
from apps.platform.notifications.models import Notification


@pytest.fixture
def people(family_group):
    return {n: _member(n, family_group) for n in ("ama", "kofi", "esi")}


def _audience(client, kind, oid):
    return client.get(f"/api/v1/authz/audience/{kind}/{oid}/")


@pytest.mark.django_db
def test_a_document_owner_sees_exactly_who_can_see_it_and_why(family_group, people):
    ama, kofi = people["ama"], people["kofi"]
    doc = _upload(ama, family_group)
    until = timezone.now() + datetime.timedelta(days=10)
    docs.share_document(account=ama, document=doc, recipient=kofi, access="view", expires_at=until)
    r = _audience(_client("ama", family_group), "Document", doc.id)
    assert r.status_code == 200, r.content
    rows = {x["username"]: x for x in r.json()}
    assert set(rows) == {"ama", "kofi"}  # esi can't see it, so she isn't listed
    assert rows["ama"]["you"] and rows["ama"]["reason"] == "Owner"
    assert rows["kofi"]["reason"] == f"Shared with them until {timezone.localtime(until):%d/%m/%Y}"
    assert r.json()[0]["you"]  # you first
    # Someone it's shared with, or someone who can't see it at all, can't ask.
    assert _audience(_client("kofi", family_group), "Document", doc.id).status_code in (403, 404)
    assert _audience(_client("esi", family_group), "Document", doc.id).status_code in (403, 404)
    assert _audience(_client("ama", family_group), "Nonsense", doc.id).status_code in (403, 404)


@pytest.mark.django_db
def test_a_finance_book_lists_roles_and_only_managers_may_ask(family_group, people):
    ama, esi = people["ama"], people["esi"]
    _grant_perm(ama, family_group, fin.PERM_CREATE_COLLECTIVE)
    book = fin.create_financial_entity(account=ama, family_group=family_group, name="Fund", entity_type="family_fund")
    fin.grant_access(account=ama, entity=book, grantee=esi, level=G.APPROVE)
    r = _audience(_client("ama", family_group), "FinancialEntity", book.id)
    assert r.status_code == 200, r.content
    rows = {x["username"]: x["reason"] for x in r.json()}
    assert rows["esi"] == "Approves releases" and "kofi" not in rows
    assert _audience(_client("esi", family_group), "FinancialEntity", book.id).status_code in (403, 404)


@pytest.mark.django_db
def test_a_vault_lists_its_key_holders_to_its_owner_only(family_group, people):
    from apps.departments.vault.models import Vault, VaultKeyCopy

    ama, kofi = people["ama"], people["kofi"]
    v = Vault.objects.create(id=uuid.uuid4(), family_group=family_group, owner=ama, name_nonce="n", name_ct="c", key_version=1)
    VaultKeyCopy.objects.create(vault=v, account=ama, role=VaultKeyCopy.Role.OWNER, key_version=1, sealed_key="k")
    VaultKeyCopy.objects.create(vault=v, account=kofi, role=VaultKeyCopy.Role.READER, key_version=1, sealed_key="k")
    r = _audience(_client("ama", family_group), "Vault", v.id)
    assert r.status_code == 200, r.content
    assert {x["username"]: x["reason"] for x in r.json()} == {
        "ama": "Owner", "kofi": "Can open it, can't change it (inherited)"}
    assert _audience(_client("kofi", family_group), "Vault", v.id).status_code in (403, 404)
    assert _audience(_client("esi", family_group), "Vault", v.id).status_code in (403, 404)


def _chat_with_private_file(family_group, people):
    ama, kofi = people["ama"], people["kofi"]
    doc = _upload(ama, family_group, title="Ama's will")
    conv = msg.create_group(account=ama, family_group=family_group, title="Siblings", members=[kofi])
    features.post_message(account=ama, conversation=conv, member=msg.membership(account=ama, conversation=conv),
                          body="", document_ids=[str(doc.id)])
    return doc, conv


@pytest.mark.django_db
def test_asking_to_see_a_file_in_a_chat_tells_its_owner_once_a_day(family_group, people):
    doc, conv = _chat_with_private_file(family_group, people)
    kofi_app = _client("kofi", family_group)
    rows = kofi_app.get(f"/api/v1/messages/conversations/{conv.id}/messages/").json()
    rows = rows["results"] if isinstance(rows, dict) else rows
    att = next(m for m in rows if m.get("attachments"))["attachments"][0]
    # He sees that a file is there, never its name or id.
    assert att["accessible"] is False and att["title"] is None and att["document_id"] is None and att["id"]
    url = f"/api/v1/messages/conversations/{conv.id}/attachments/{att['id']}/ask/"
    r = kofi_app.post(url, {"reason": "For the family records"}, format="json")
    assert r.status_code == 201, r.content
    note = Notification.objects.get(recipient=people["ama"], metadata__kind="doc-ask")
    assert "Kofi" in note.title and "Ama's will" in note.body and note.locked_preview == "Documents request"
    assert kofi_app.post(url, {}, format="json").status_code == 400  # once a day
    # A made-up attachment, or a chat he isn't in, gives nothing away.
    assert kofi_app.post(f"/api/v1/messages/conversations/{conv.id}/attachments/{uuid.uuid4()}/ask/", {}, format="json").status_code in (403, 404)
    assert _client("esi", family_group).post(url, {}, format="json").status_code in (403, 404)


@pytest.mark.django_db
def test_nobody_can_fish_for_documents_by_id(family_group, people):
    doc = _upload(people["ama"], family_group)  # attached to nothing esi can see
    r = _client("esi", family_group).post(f"/api/v1/documents/{doc.id}/ask/", {}, format="json")
    assert r.status_code in (403, 404)
    assert not Notification.objects.filter(metadata__kind="doc-ask").exists()


@pytest.mark.django_db
def test_lock_screen_shows_details_only_when_switched_on(family_group, people):
    from apps.platform.notifications import channels
    from apps.platform.notifications.services import create_notification

    n = create_notification(recipient=people["ama"], department="D09", title="Task due: pay school fees",
                            body="Due tomorrow", family_group=family_group, locked_preview="Task update")
    assert channels.push_content(n) == ("FamilyOS", "One of your tasks changed")  # its safe line, never the title
    app = _client("ama", family_group)
    assert app.get("/api/v1/notifications/preferences/").json()["lock_screen_details"] is False
    assert app.patch("/api/v1/notifications/preferences/", {"lock_screen_details": True}, format="json").status_code == 200
    assert channels.push_content(n) == ("Task due: pay school fees", "Due tomorrow")


@pytest.mark.django_db
def test_family_news_says_what_happened_but_never_describes_a_hidden_record(family_group, people):
    from apps.departments.families.news import tell_family
    from apps.platform.notifications import channels
    from apps.platform.notifications.models import Notification, NotificationPreference
    from apps.platform.notifications.services import create_notification

    tell_family(family_group, None, "New family branch: Cape Coast", "By the family office.", source_type="FamilyNews", source_id=family_group.id)
    news = Notification.objects.get(recipient=people["ama"], title__contains="Cape Coast")
    assert channels.push_content(news) == ("New family branch: Cape Coast", "By the family office.")
    # A record she can't open: with details switched on, the phone still says no more than the app's own list.
    NotificationPreference.objects.update_or_create(account=people["ama"], defaults={"lock_screen_details": True})
    n = create_notification(recipient=people["ama"], department="D15", title="Kofi's surgery", body="On Monday", family_group=family_group,
                            locked_preview="Welfare update", source_object_type="WelfareCase", source_object_id=str(uuid.uuid4()))
    assert channels.push_content(n) == ("Welfare update", "")


@pytest.mark.django_db
def test_asking_is_capped_per_day_and_never_uses_the_inbox_tag(family_group, people, monkeypatch):
    monkeypatch.setattr(docs, "ASKS_PER_DAY", 2)
    ama, kofi = people["ama"], people["kofi"]
    conv = msg.create_group(account=ama, family_group=family_group, title="Siblings", members=[kofi])
    member = msg.membership(account=ama, conversation=conv)
    for i in range(3):
        d = _upload(ama, family_group, title=f"Private {i}")
        features.post_message(account=ama, conversation=conv, member=member, body="", document_ids=[str(d.id)])
    kofi_app = _client("kofi", family_group)
    rows = kofi_app.get(f"/api/v1/messages/conversations/{conv.id}/messages/").json()
    rows = rows["results"] if isinstance(rows, dict) else rows
    ids = [m["attachments"][0]["id"] for m in rows if m.get("attachments")]
    codes = [kofi_app.post(f"/api/v1/messages/conversations/{conv.id}/attachments/{a}/ask/", {}, format="json").status_code for a in ids]
    assert codes == [201, 201, 400]
    assert all(n.tag == Notification.Tag.PRIVATE for n in Notification.objects.filter(metadata__kind="doc-ask"))


@pytest.mark.django_db
def test_audience_refusals_all_read_the_same(family_group, people):
    doc = _upload(people["ama"], family_group)
    esi = _client("esi", family_group)
    a = esi.get(f"/api/v1/authz/audience/Document/{doc.id}/").json()
    b = esi.get(f"/api/v1/authz/audience/Document/{uuid.uuid4()}/").json()
    c = esi.get(f"/api/v1/authz/audience/FinancialEntity/{uuid.uuid4()}/").json()
    assert a == b == c


@pytest.mark.django_db
def test_the_lock_screen_switch_takes_only_true_or_false(family_group, people):
    app = _client("ama", family_group)
    assert app.patch("/api/v1/notifications/preferences/", {"lock_screen_details": "false"}, format="json").status_code == 400
    assert app.get("/api/v1/notifications/preferences/").json()["lock_screen_details"] is False


@pytest.mark.django_db
def test_the_console_and_the_member_who_holds_it_count_as_one_person(family_group, people):
    from apps.platform.authz.audience import who_can_see
    from apps.platform.identity.models import ConsoleOffice, Person, UserAccount

    ama = people["ama"]
    _grant_perm(ama, family_group, fin.PERM_CREATE_COLLECTIVE)
    book = fin.create_financial_entity(account=ama, family_group=family_group, name="Fund", entity_type="family_fund")
    holder = UserAccount.objects.create_user(
        username="admin", password="x-Long-Passw0rd!", is_staff=True, is_console_holder=True,
        person=Person.objects.create(legal_name="Console Admin", date_of_birth=datetime.date(1980, 1, 1)))
    ConsoleOffice.objects.create(holder=holder, steward=ama.person)  # Ama holds the console office
    rows = who_can_see(account=ama, family_group=family_group, object_type="FinancialEntity", object_id=book.id)
    mine = [r for r in rows if r["you"]]
    assert len(mine) == 1 and mine[0]["username"] == "ama" and mine[0]["accounts"] == 2
    assert "also as family affairs manager" in mine[0]["reason"]
    assert len({r["username"] for r in rows}) == len(rows)  # nobody listed twice
