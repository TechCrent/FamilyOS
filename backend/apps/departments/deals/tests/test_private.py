"""A private deal is known only to its owner and to partners in the family (that deal only, never the book). The console, a
member with every role, a member with no roles and someone under 18 learn nothing of it: lists, notices, audit, search, approvals."""

import datetime

import pytest

from apps.departments.deals import closing, moves, services
from apps.departments.finance import services as fin
from apps.departments.places.models import PlaceRequest
from apps.platform.audit.models import AuditRecord as AuditLog
from apps.platform.audit.sealing import readable
from apps.platform.authz.record_visibility import can_view_record
from apps.platform.notifications.models import Notification
from apps.platform.identity.models import Person, UserAccount

from .helpers import console, member, new_deal, personal_book, role_balance, assert_books_balance

SECRET = "Quiet Land Deal"


def client(account, family_group):
    from rest_framework.test import APIClient

    c = APIClient()
    c.force_authenticate(account)
    c.defaults["HTTP_X_FAMILY_GROUP_ID"] = str(family_group.id)
    return c


@pytest.fixture
def world(family_group):
    from apps.departments.finance.tests.test_finance_phase2 import _grant_perm
    from apps.platform.authz.models import Permission

    kofi, ama, yaw, esi, steward = (member(n, family_group) for n in ("kofi", "ama", "yaw", "esi", "steward"))
    c = console(steward)
    codes = list(Permission.objects.values_list("code", flat=True)) or ["d06.business.administer"]
    _grant_perm(yaw, family_group, *codes)  # every role
    kid_person = Person.objects.create(legal_name="Kid Mensah", date_of_birth=datetime.date.today() - datetime.timedelta(days=365 * 10))
    from apps.departments.families.models import FamilyMembership
    kid = UserAccount.objects.create_user(username="kid", password="CorrectHorseBattery1!", person=kid_person)
    FamilyMembership.objects.create(family_group=family_group, person=kid_person, status="active")
    book, bank = personal_book(kofi, family_group)
    deal = new_deal(kofi, family_group, ownership="private", name=SECRET, entity_id=str(book.id), account_id=str(bank.id),
                    partners=[{"person_id": str(ama.person_id)}])
    services.answer_naming(actor=ama, deal_id=deal.id, family_group=family_group, yes=True)
    moves.record(actor=kofi, family_group=family_group, deal_id=deal.id, d={"kind": "put_in", "amount": "1000"})
    return dict(kofi=kofi, ama=ama, yaw=yaw, esi=esi, c=c, kid=kid, deal=deal, fg=family_group, book=book)


OUTSIDERS = ("c", "yaw", "esi", "kid")


def test_owner_and_family_partner_know_it_and_nobody_else(world):
    w = world
    for who in ("kofi", "ama"):
        assert can_view_record(account=w[who], family_group=w["fg"], object_type="Deal", object_id=w["deal"].id)
    for who in OUTSIDERS:
        assert not can_view_record(account=w[who], family_group=w["fg"], object_type="Deal", object_id=w["deal"].id), who


def test_lists_and_details_say_nothing(world):
    w = world
    for who in OUTSIDERS:
        cl = client(w[who], w["fg"])
        assert SECRET not in cl.get("/api/v1/deals/").content.decode(), who
        r = cl.get(f"/api/v1/deals/{w['deal'].id}/")
        assert r.status_code in (403, 404) and SECRET not in r.content.decode()
    assert SECRET in client(w["ama"], w["fg"]).get("/api/v1/deals/").content.decode()


def test_a_partner_never_sees_the_book(world):
    w = world
    assert fin.access_of(w["ama"], w["book"]).summary is False
    d = client(w["ama"], w["fg"]).get(f"/api/v1/deals/{w['deal'].id}/").json()
    assert "book" not in d and "run" not in d["my_access"] and "partner" in d["my_access"]


def test_notices_audit_and_search_hide_it(world):
    w = world
    for who in OUTSIDERS:
        assert not Notification.objects.filter(recipient=w[who], source_object_type="Deal").exists(), who
        assert SECRET not in "".join(Notification.objects.filter(recipient=w[who]).values_list("title", flat=True)), who
    rows = AuditLog.objects.filter(object_type="Deal", object_id=str(w["deal"].id))
    assert rows.exists()
    for who in OUTSIDERS:
        shown = readable(rows, account=w[who], family_group=w["fg"])
        assert all(SECRET not in (r.summary or "") for r in shown), who
        assert not shown, who
    from apps.platform.search.services import visible_entries
    for who in OUTSIDERS:
        assert str(w["deal"].id) not in [e.object_id for e in visible_entries(account=w[who], family_group=w["fg"], terms=["Quiet"])], who
    assert str(w["deal"].id) in [e.object_id for e in visible_entries(account=w["ama"], family_group=w["fg"], terms=["Quiet"])]


def test_closing_a_private_deal_asks_nobody_else(world):
    w = world
    moves.record(actor=w["kofi"], family_group=w["fg"], deal_id=w["deal"].id, d={"kind": "money_back", "amount": "1500"})
    closing.propose(actor=w["kofi"], family_group=w["fg"], deal_id=w["deal"].id)
    closing.confirm(actor=w["ama"], family_group=w["fg"], deal_id=w["deal"].id, d={})
    assert not PlaceRequest.objects.filter(target_id=w["deal"].id).exists()
    assert w["deal"].__class__.objects.get(pk=w["deal"].pk).status in ("closing", "closed")
    assert_books_balance(w["book"])


def test_the_console_cannot_make_a_private_deal(world):
    with pytest.raises(Exception):
        services.create_deal(actor=world["c"], family_group=world["fg"], d={"ownership": "private", "name": "x", "currency": "GHS"})


def test_the_console_sees_a_family_deal_and_records_but_never_approves(family_group):
    ama, steward = member("ama", family_group), member("steward", family_group)
    c = console(steward)
    from .helpers import family_book
    book, bank = family_book(family_group, ama)
    deal = new_deal(ama, family_group, entity_id=str(book.id), account_id=str(bank.id))
    from apps.departments.deals import access
    acts = access.acts_of(c, deal)
    assert {"basic", "see", "amounts", "record"} <= acts and "run" not in acts
    assert can_view_record(account=c, family_group=family_group, object_type="Deal", object_id=deal.id)
