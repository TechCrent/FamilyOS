"""A private place's money never ends up with someone who takes over, looks after or is let into something else."""

import pytest

from apps.departments.businesses.models import Business
from apps.departments.finance import area_money as am
from apps.departments.finance import place_books, place_ownership
from apps.departments.finance import services as fin
from apps.departments.finance.models import FinancialAccessGrant, FinancialEntity
from apps.departments.finance.tests.shop_with_book import BODY, w  # noqa: F401
from apps.departments.places.tests.helpers import client
from apps.departments.properties.models import Property
from apps.platform.common.exceptions import ValidationPlatformError


def _private_house(w, name="Ada Hidden House", **extra):  # noqa: F811
    return Property.objects.create(family_group=w["family"], name=name, review_status="approved", status="active",
                                   **{"ownership": "individual", "owner_person": w["p"]["ada"].person, **extra})


def _use(w, house, book):  # noqa: F811
    return am.set_book(actor=w["p"]["ada"], family=w["family"], kind="property", area_id=house.id, entity_id=book.id)


@pytest.fixture
def mine(w):  # noqa: F811
    return fin.create_financial_entity(account=w["p"]["ada"], family_group=w["family"], name="Ada personal", entity_type="person")


@pytest.mark.django_db
def test_two_private_places_share_their_owners_personal_book_but_never_a_places_own_book(w, mine):  # noqa: F811
    """Each can be taken over, or looked after, by someone different: the one who gets the first must not get the second's money."""
    house = _private_house(w)
    with pytest.raises(ValidationPlatformError, match="Another private one"):
        _use(w, house, w["ada_book"])
    offered = {b["id"] for b in am.books_to_use(w["p"]["ada"], w["family"], "property", str(house.id))}
    assert str(mine.id) in offered and str(w["ada_book"].id) not in offered
    _use(w, house, mine)
    Business.objects.filter(pk=w["secret"].pk).update(is_archived=True, finance_entity_id=w["ada_book"].id)  # deleted, but it can come back
    with pytest.raises(ValidationPlatformError, match="Another private one"):
        am.set_book(actor=w["p"]["ada"], family=w["family"], kind="property", area_id=house.id, entity_id=w["ada_book"].id, reason="Tidy up")


@pytest.mark.django_db
def test_a_private_business_and_its_own_property_may_share_because_they_go_together(w):  # noqa: F811
    store = _private_house(w, "Store", ownership="business", owner_person=None, business_id=w["secret"].id)
    assert _use(w, store, w["ada_book"]).id == w["ada_book"].id


@pytest.mark.django_db
def test_someone_let_into_a_personal_book_never_learns_that_a_private_place_uses_it(w, mine):  # noqa: F811
    _use(w, _private_house(w), mine)
    FinancialAccessGrant.objects.create(entity=mine, account=w["p"]["lee"], access_level="view", granted_by=w["p"]["ada"])
    assert am.area_of_book(w["p"]["lee"], w["family"], mine.id) == {"linked": False}
    assert am.area_of_book(w["p"]["ada"], w["family"], mine.id)["linked"]
    assert am.group_of(mine) == "personal"


@pytest.mark.django_db
def test_a_business_is_not_made_a_family_one_while_its_property_uses_a_personal_book(w, mine):  # noqa: F811
    store = _private_house(w, "Store", ownership="business", owner_person=None, business_id=w["secret"].id)
    _use(w, store, mine)
    w["secret"].refresh_from_db()
    assert "One of its properties" in place_ownership.stops_family(w["secret"])[0]


@pytest.mark.django_db
def test_setting_up_a_book_never_makes_the_person_its_approver_and_odd_answers_are_refused_plainly(w):  # noqa: F811
    nana, family = w["p"]["nana"], w["family"]
    Business.objects.filter(pk=w["shop"].pk).update(finance_entity_id=None)
    with pytest.raises(ValidationPlatformError, match="someone else"):
        place_books.set_up(actor=nana, family=family, kind_name="business", place_id=w["shop"].id, d={**BODY, "approver_id": str(nana.id)})
    url = f"/api/v1/finance/places/business/{w['shop'].id}/set-up/"
    assert client("nana", family).post(url, {**BODY, "currency": 7, "account_type": 3}, format="json").status_code == 400
    assert client("nana", family).post(url, {**BODY, "name": 5}, format="json").status_code == 201


@pytest.mark.django_db
def test_a_property_gets_its_own_book_only_once_a_held_deposit_is_settled(w, monkeypatch):  # noqa: F811
    from apps.departments.finance import area_money_records as records

    store = _private_house(w, "Store", ownership="business", owner_person=None, business_id=w["secret"].id)
    monkeypatch.setattr(records, "refuse_while_held", lambda area, book: (_ for _ in ()).throw(ValidationPlatformError("A deposit is held.")))
    with pytest.raises(ValidationPlatformError, match="deposit"):
        place_books.set_up(actor=w["p"]["ada"], family=w["family"], kind_name="property", place_id=store.id, d=BODY)
    assert not FinancialEntity.objects.filter(entity_type="property").exists()
