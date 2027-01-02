"""Set up the book of a business, property or deal in one step (finance/place_books.py)."""

import pytest

from apps.departments.businesses import services as bs
from apps.departments.deals.tests.helpers import new_deal
from apps.departments.finance import place_books
from apps.departments.finance import services as fin
from apps.departments.finance.models import FinancialAccessGrant, FinancialEntity
from apps.departments.places.tests.helpers import client, console, member
from apps.departments.properties import services as ps
from apps.departments.properties.tests.test_property_stage1 import _grant
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError

BODY = {"name": "Shop money", "currency": "GHS", "account_name": "Shop till", "account_type": "cash"}


@pytest.fixture
def w(family_group):
    p = {n: member(n, family_group) for n in ("admin", "nana", "kofi", "ada", "yaw")}
    _grant(p["admin"], family_group, ps.PERM_ADMIN, bs.PERM_ADMIN, bs.PERM_VERIFY)  # no create-funds permission on purpose
    shop = bs.propose_business(account=p["nana"], family_group=family_group, name="Corner Shop", structure="llc")
    bs.review_registration(account=p["admin"], business=shop, decision="approve")
    house = ps.propose_property(account=p["nana"], family_group=family_group, name="East Legon House", city="Accra")
    ps.review_registration(account=p["admin"], prop=house, decision="approve")
    secret = bs.propose_business(account=p["ada"], family_group=family_group, name="Ada Secret Shop", ownership_choice="private")
    return {"p": p, "shop": shop, "house": house, "secret": secret, "family": family_group}


def _up(w, who, kind, place, **extra):
    return place_books.set_up(actor=w["p"][who], family=w["family"], kind_name=kind, place_id=place.id, d={**BODY, **extra})


@pytest.mark.django_db
def test_whoever_runs_a_family_business_sets_up_its_book_with_no_create_funds_permission(w):
    out = _up(w, "nana", "business", w["shop"], approver_id=str(w["p"]["yaw"].id), keeper_id=str(w["p"]["kofi"].id))
    book = FinancialEntity.objects.get(id=out["book"]["id"])
    w["shop"].refresh_from_db()
    assert w["shop"].finance_entity_id == book.id and book.owner_person_id is None and not book.is_personal
    acct = book.accounts.get()
    assert acct.keeper_id == w["p"]["kofi"].id and acct.name == "Shop till" and acct.currency == "GHS"
    grants = {(g.account.username, g.access_level) for g in FinancialAccessGrant.objects.filter(entity=book)}
    assert ("nana", "manage") in grants and ("yaw", "approve") in grants
    assert fin.access_of(w["p"]["nana"], book).manage and fin.access_of(w["p"]["yaw"], book).approve


@pytest.mark.django_db
def test_the_keeper_is_the_person_setting_it_up_when_nobody_else_is_named(w):
    out = _up(w, "admin", "property", w["house"])
    assert out["account"]["keeper"] == str(w["p"]["admin"].id)


@pytest.mark.django_db
def test_a_second_set_up_is_refused_with_a_plain_sentence_and_makes_nothing(w):
    _up(w, "nana", "business", w["shop"])
    before = FinancialEntity.objects.count()
    with pytest.raises(ValidationPlatformError, match="already has a book"):
        _up(w, "nana", "business", w["shop"])
    assert FinancialEntity.objects.count() == before


@pytest.mark.django_db
def test_someone_who_does_not_run_it_gets_nothing_and_a_member_with_no_roles_cannot_know_it(w):
    before = FinancialEntity.objects.count()
    with pytest.raises(PermissionDeniedError):
        _up(w, "kofi", "business", w["shop"])
    with pytest.raises(PermissionDeniedError):
        _up(w, "kofi", "business", w["secret"])  # a private one reads as not there
    assert FinancialEntity.objects.count() == before


@pytest.mark.django_db
def test_nothing_is_left_behind_when_a_later_step_is_refused(w):
    before = FinancialEntity.objects.count()
    with pytest.raises(ValidationPlatformError):
        _up(w, "nana", "business", w["shop"], account_name="")
    with pytest.raises(ValidationPlatformError):
        _up(w, "nana", "business", w["shop"], keeper_id="not-an-id")
    with pytest.raises(ValidationPlatformError):
        _up(w, "nana", "business", w["shop"], account_type="other")  # says nothing of where the money is kept
    w["shop"].refresh_from_db()
    assert FinancialEntity.objects.count() == before and w["shop"].finance_entity_id is None


@pytest.mark.django_db
def test_the_console_and_children_never_keep_or_approve(w, family_group):
    c = console(w["p"]["admin"])
    with pytest.raises(ValidationPlatformError, match="console"):
        _up(w, "nana", "business", w["shop"], keeper_id=str(c.id))
    with pytest.raises(ValidationPlatformError, match="console"):
        _up(w, "nana", "business", w["shop"], approver_id=str(c.id))
    child = member("kid", family_group, born=2015)
    with pytest.raises(ValidationPlatformError, match="under 18"):
        _up(w, "nana", "business", w["shop"], approver_id=str(child.id))


@pytest.mark.django_db
def test_a_private_place_gets_a_private_book_made_only_by_its_owner(w, family_group):
    c = console(w["p"]["admin"])
    bs.add_member(account=w["p"]["ada"], business=w["secret"], member=w["p"]["admin"], role="administrator")
    for who in ("admin", "kofi"):  # an administrator the owner added is not the owner
        with pytest.raises(PermissionDeniedError):
            _up(w, who, "business", w["secret"])
    with pytest.raises(PermissionDeniedError):
        place_books.set_up(actor=c, family=family_group, kind_name="business", place_id=w["secret"].id, d=BODY)
    with pytest.raises(ValidationPlatformError, match="no keeper and no approver"):
        _up(w, "ada", "business", w["secret"], approver_id=str(w["p"]["yaw"].id))
    out = _up(w, "ada", "business", w["secret"])
    book = FinancialEntity.objects.get(id=out["book"]["id"])
    assert book.owner_person_id == w["p"]["ada"].person_id and book.is_personal and out["approver_id"] is None
    assert book.accounts.get().keeper_id is None
    assert not FinancialAccessGrant.objects.filter(entity=book).exists()  # alone: nobody else was given anything


@pytest.mark.django_db
def test_a_place_on_hold_is_refused(w, monkeypatch):
    from apps.departments.places import handover

    monkeypatch.setattr(handover, "blocks", lambda kind, record, action: "This business is on hold while things are settled. Nothing can be changed for now.")
    with pytest.raises(ValidationPlatformError, match="on hold"):
        _up(w, "nana", "business", w["shop"])


@pytest.mark.django_db
def test_a_deal_gets_its_book_and_account_through_the_deals_services(w, family_group):
    deal = new_deal(w["p"]["nana"], family_group, name="Cement", currency="GHS", run_by_person_id=str(w["p"]["nana"].person_id))
    with pytest.raises(ValidationPlatformError, match="in GHS"):
        place_books.set_up(actor=w["p"]["nana"], family=family_group, kind_name="deal", place_id=deal.id, d={**BODY, "currency": "USD"})
    out = place_books.set_up(actor=w["p"]["nana"], family=family_group, kind_name="deal", place_id=deal.id, d=BODY)
    deal.refresh_from_db()
    assert str(deal.entity_id) == out["book"]["id"] and str(deal.account_id) == out["account"]["id"]
    with pytest.raises(ValidationPlatformError, match="already has a book"):
        place_books.set_up(actor=w["p"]["nana"], family=family_group, kind_name="deal", place_id=deal.id, d=BODY)


@pytest.mark.django_db
def test_the_endpoint_answers_with_the_book_and_refuses_in_plain_words(w):
    c = client("nana", w["family"])
    r = c.post(f"/api/v1/finance/places/business/{w['shop'].id}/set-up/", BODY, format="json")
    assert r.status_code == 201 and r.json()["book"]["name"] == "Shop money" and r.json()["account"]["name"] == "Shop till"
    again = c.post(f"/api/v1/finance/places/business/{w['shop'].id}/set-up/", BODY, format="json")
    assert again.status_code == 400
    assert client("kofi", w["family"]).post(f"/api/v1/finance/places/business/{w['shop'].id}/set-up/", BODY, format="json").status_code == 403
    assert c.post(f"/api/v1/finance/places/nothing/{w['shop'].id}/set-up/", BODY, format="json").status_code == 403


@pytest.mark.django_db
def test_who_can_be_chosen_is_told_only_to_whoever_may_set_it_up(w):
    def ask(who, kind, place):
        return client(who, w["family"]).get(f"/api/v1/finance/places/{kind}/{place.id}/set-up/")

    names = {p["id"] for p in ask("nana", "business", w["shop"]).json()["people"]}
    assert str(w["p"]["kofi"].id) in names
    assert ask("ada", "business", w["secret"]).json() == {"people": []}
    assert ask("kofi", "business", w["secret"]).status_code == ask("kofi", "business", w["shop"]).status_code == 403


@pytest.mark.django_db
def test_a_private_place_is_offered_only_its_owners_books(w):
    fin.create_financial_entity(account=w["p"]["ada"], family_group=w["family"], name="Ada own", entity_type="person")
    url = f"/api/v1/finance/area-money/books-to-use/?kind=business&area_id={w['secret'].id}"
    assert [b["name"] for b in client("ada", w["family"]).get(url).json()["books"]] == ["Ada own"]
