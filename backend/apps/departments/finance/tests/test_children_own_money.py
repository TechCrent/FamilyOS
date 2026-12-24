"""Under-18s run their own money, never the family's; whoever looks after a child's money can be any adult in the
family."""

import datetime

import pytest
from django.utils import timezone

from apps.departments.finance import investments as inv_s
from apps.departments.finance import services as fin
from apps.departments.finance.models import FinancialAccessGrant
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError

from .test_finance_children import _child
from .test_finance_phase2 import _client, _grant_perm, fund, people  # noqa: F401  (fixtures)

G = FinancialAccessGrant.AccessLevel
TODAY = timezone.localdate()
TBILL = {"name": "91-day bill", "kind": "tbill", "platform": "Databank", "amount": "100", "invested_on": str(TODAY)}


@pytest.fixture
def kojo(family_group):
    return _child(family_group)


@pytest.fixture
def named(family_group, people, kojo):
    _grant_perm(people["ama"], family_group, fin.PERM_CREATE_COLLECTIVE)
    return fin.name_money_guardian(actor=people["ama"], family_group=family_group, child=kojo.person, account=people["esi"],
                                   reason="His big sister")


def _invest(client, book, **extra):
    return client.post(f"/api/v1/finance/entities/{book}/investments/", {**TBILL, **extra}, format="json")


@pytest.mark.django_db
def test_a_child_keeps_their_own_investments(family_group, kojo):
    c = _client("kojo", family_group)
    book = c.post("/api/v1/finance/entities/", {"name": "My money", "entity_type": "person"}, format="json").json()
    made = _invest(c, book["id"])
    assert made.status_code == 201, made.content
    d = c.get(f"/api/v1/finance/investments/{made.json()['id']}/").json()
    assert d["amount_invested"] == "100.00" and d["can"]["record"] and d["can"]["manage"]


@pytest.mark.django_db
def test_family_investments_stay_closed_to_a_child(family_group, people, fund, kojo):
    entity, _ = fund
    fin.grant_access(account=people["ama"], entity=entity, grantee=kojo, level=G.VIEW)
    inv = inv_s.create_investment(actor=people["ama"], entity=entity, data={**TBILL, "investors": [{"person_id": str(people["ama"].person_id)}]})
    c = _client("kojo", family_group)
    assert c.get(f"/api/v1/finance/investments/{inv.id}/").status_code == 403
    assert str(inv.id) not in c.get("/api/v1/finance/investments/").content.decode()
    assert str(inv.id) not in c.get(f"/api/v1/finance/entities/{entity.id}/investments/").content.decode()
    assert _invest(c, entity.id).status_code == 403


@pytest.mark.django_db
def test_a_sister_invests_for_a_child(family_group, people, kojo, named):
    esi, kofi = _client("esi", family_group), _client("kofi", family_group)
    asked = {"name": "Kojo's money", "entity_type": "person", "for_person_id": str(kojo.person_id)}
    assert kofi.post("/api/v1/finance/entities/", asked, format="json").status_code == 403
    book = esi.post("/api/v1/finance/entities/", asked, format="json").json()
    assert book["owner_id"] == str(kojo.person_id) and book["access"]["guardian"] and not book["access"]["owner"]
    made = _invest(esi, book["id"])
    assert made.status_code == 201, made.content
    # The child sees it, with its amount; nobody else does.
    seen = _client("kojo", family_group).get(f"/api/v1/finance/investments/{made.json()['id']}/").json()
    assert seen["amount_invested"] == "100.00"
    assert kofi.get(f"/api/v1/finance/investments/{made.json()['id']}/").status_code == 403


@pytest.mark.django_db
def test_looking_after_money_ends_when_taken_back_or_at_18(family_group, people, kojo, named):
    mine = fin.create_financial_entity(account=kojo, family_group=family_group, name="Mine", entity_type="person")
    assert fin._access_of(people["esi"], mine).manage
    with pytest.raises(PermissionDeniedError):  # sharing it stays Kojo's choice
        fin.grant_access(account=people["esi"], entity=mine, grantee=people["kofi"], level=G.VIEW)
    kojo.person.date_of_birth = TODAY.replace(year=TODAY.year - 18) - datetime.timedelta(days=2)
    kojo.person.save()
    assert not fin._access_of(people["esi"], mine).summary
    fin.end_child_money_at_18()
    named.refresh_from_db()
    assert named.ended_at


@pytest.mark.django_db
def test_only_the_manager_names_an_adult_member(family_group, people, kojo, named):
    ask = dict(family_group=family_group, child=kojo.person, reason="x")
    with pytest.raises(PermissionDeniedError):
        fin.name_money_guardian(actor=people["esi"], account=people["kofi"], **ask)
    with pytest.raises(ValidationPlatformError):
        fin.name_money_guardian(actor=people["ama"], account=_child(family_group, "abla", 15), **ask)
    fin.end_money_guardian(actor=people["ama"], row=named, reason="Moved away")
    assert not fin.wards(people["esi"], family_group)


@pytest.mark.django_db
def test_looking_after_money_opens_nothing_of_the_familys(family_group, people, kojo, named):
    entity = fin.create_financial_entity(account=people["ama"], family_group=family_group, name="Family fund", entity_type="family_fund")
    fin.grant_access(account=people["ama"], entity=entity, grantee=kojo, level=G.MEMBER)
    esi = _client("esi", family_group)
    mine = next(r for r in esi.get("/api/v1/finance/children/").json() if r["child"]["id"] == str(kojo.person_id))
    assert mine["looks_after"] and not mine["can_manage"] and mine["funds"] == [] and mine["grants"] == []
    assert esi.post(f"/api/v1/finance/children/{kojo.person_id}/access/", {"reason": "x"}, format="json").status_code == 403


@pytest.mark.django_db
def test_who_looks_after_the_money_may_add_its_papers(family_group, people, kojo, named):
    from apps.departments.finance.documents_links import _owner_for, _personal_owner

    book = fin.create_financial_entity(account=people["esi"], family_group=family_group, name="Kojo's", entity_type="person", owner_person=kojo.person)
    assert _personal_owner(people["esi"], book) and _owner_for(book, people["esi"])[1] == kojo.person
    assert not _personal_owner(people["kofi"], book)
    assert {a.username for a in fin.owner_side(book)} == {"kojo", "esi"}


@pytest.mark.django_db
def test_nobody_chooses_themselves_and_the_parents_hear(family_group, people, kojo, monkeypatch):
    from apps.platform.notifications.models import Notification

    _grant_perm(people["ama"], family_group, fin.PERM_CREATE_COLLECTIVE)
    ask = {"actor": people["ama"], "family_group": family_group, "child": kojo.person, "reason": "x"}
    with pytest.raises(PermissionDeniedError):
        fin.name_money_guardian(account=people["ama"], **ask)
    monkeypatch.setattr(fin, "_child_people_to_tell", lambda child, fg, actor: [kojo, people["kofi"]])
    fin.name_money_guardian(account=people["esi"], **ask)
    told = Notification.objects.filter(title__contains="now looks after").values_list("recipient__username", flat=True)
    assert set(told) == {"esi", "kojo", "kofi"}


@pytest.mark.django_db
def test_papers_added_for_a_child_close_when_they_stop_looking_after_it(family_group, people, kojo, named):
    from django.core.files.base import ContentFile

    from apps.departments.documents import services as docs
    from apps.departments.documents.models import Document
    from apps.platform.files.models import FileAsset

    esi = people["esi"]
    asset = FileAsset.objects.create(family_group=family_group, uploaded_by=esi, department="D11", original_filename="a.pdf",
                                     content_type="application/pdf", size_bytes=1, checksum_sha256="0" * 64,
                                     file=ContentFile(b"x", name="a.pdf"), storage_backend="local")
    paper = Document.objects.create(family_group=family_group, title="Receipt", owner_type="personal", owner_person=kojo.person,
                                    uploaded_by=esi, file=asset)
    assert docs.can_view(account=esi, document=paper)
    fin.end_money_guardian(actor=people["ama"], row=named, reason="Moved away")
    assert not docs.can_view(account=esi, document=paper)
    assert docs.can_view(account=kojo, document=paper)
    asset.file.delete(save=False)
