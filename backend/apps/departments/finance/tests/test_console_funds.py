"""The console sees and manages family funds, nothing else."""

import datetime

import pytest

from apps.departments.finance.models import FinancialEntity
from apps.departments.finance.services import access_of, visible_entities
from apps.platform.identity.models import ConsoleOffice, Person, UserAccount


@pytest.fixture
def console(db, account):
    person = Person.objects.create(legal_name="Console Admin", date_of_birth=datetime.date(1980, 1, 1))
    holder = UserAccount.objects.create_user(
        username="admin", password="CorrectHorseBattery1!", person=person, is_staff=True, is_console_holder=True
    )
    ConsoleOffice.objects.create(holder=holder, steward=account.person)
    return holder


def _entity(family_group, entity_type, owner=None):
    return FinancialEntity.objects.create(
        family_group=family_group, name=f"{entity_type} books", entity_type=entity_type, owner_person=owner
    )


@pytest.mark.django_db
def test_console_sees_and_manages_family_funds_but_cannot_approve(console, account, family_group, membership):
    fund = _entity(family_group, FinancialEntity.EntityType.FAMILY_FUND)
    purpose = _entity(family_group, FinancialEntity.EntityType.PURPOSE_FUND)
    for e in (fund, purpose):
        access = access_of(console, e)
        assert access.summary and access.view and access.manage
        assert not access.approve
    assert {e.id for e in visible_entities(account=console, family_group=family_group)} == {fund.id, purpose.id}


@pytest.mark.django_db
def test_console_never_sees_personal_household_branch_or_trust_books(console, account, family_group, membership):
    hidden = [
        _entity(family_group, FinancialEntity.EntityType.PERSON, owner=account.person),
        _entity(family_group, FinancialEntity.EntityType.HOUSEHOLD),
        _entity(family_group, FinancialEntity.EntityType.BRANCH),
        _entity(family_group, FinancialEntity.EntityType.TRUST),
    ]
    for e in hidden:
        assert not access_of(console, e).summary
    assert visible_entities(account=console, family_group=family_group) == []
    # The member still sees their own books.
    assert access_of(account, hidden[0]).owner


@pytest.mark.django_db
@pytest.mark.parametrize("ownership,open_to_console", [("family", True), ("private", False), ("", False)])
def test_console_sees_and_records_in_a_family_business_book_only(console, account, family_group, membership, ownership, open_to_console):
    """All family businesses, properties and deals; never a private one, nor one nobody has chosen for."""
    from apps.departments.businesses.models import Business

    book = _entity(family_group, FinancialEntity.EntityType.BUSINESS)
    Business.objects.create(family_group=family_group, name="Shop", ownership=ownership, finance_entity_id=book.id,
                            owner_person=account.person if ownership == "private" else None)
    access = access_of(console, book)
    assert (access.view, access.manage) == (open_to_console, open_to_console)
    assert not access.approve
    assert (book in visible_entities(account=console, family_group=family_group)) is open_to_console


@pytest.mark.django_db
def test_a_private_place_in_a_shared_book_keeps_it_closed_and_an_unused_book_is_never_opened(console, account, family_group, membership):
    from apps.departments.businesses.models import Business

    unused = _entity(family_group, FinancialEntity.EntityType.PROPERTY)
    book = _entity(family_group, FinancialEntity.EntityType.BUSINESS)
    Business.objects.create(family_group=family_group, name="Shop", ownership="family", finance_entity_id=book.id)
    Business.objects.create(family_group=family_group, name="Mine", ownership="private", owner_person=account.person, finance_entity_id=book.id)
    assert not access_of(console, book).summary and not access_of(console, unused).summary


@pytest.mark.django_db
def test_a_property_of_a_business_nobody_has_chosen_for_stays_closed(console, account, family_group, membership):
    from apps.departments.businesses.models import Business
    from apps.departments.properties.models import Property

    shop = Business.objects.create(family_group=family_group, name="Shop", ownership="")
    book = _entity(family_group, FinancialEntity.EntityType.PROPERTY)
    Property.objects.create(family_group=family_group, name="Store", ownership=Property.Ownership.BUSINESS, business_id=shop.id, finance_entity_id=book.id)
    assert not access_of(console, book).summary
    Business.objects.filter(pk=shop.pk).update(ownership="family")
    assert access_of(console, book).manage


@pytest.mark.django_db
def test_the_console_answers_money_sent_only_when_nobody_else_can(console, account, family_group, membership):
    from apps.departments.businesses.models import Business
    from apps.departments.finance import submissions
    from apps.departments.finance.models import FinancialAccessGrant
    from apps.departments.places.tests.helpers import member

    ama, kofi = member("ama", family_group), member("kofi", family_group)
    book = _entity(family_group, FinancialEntity.EntityType.BUSINESS)
    Business.objects.create(family_group=family_group, name="Shop", ownership="family", finance_entity_id=book.id)
    assert submissions.answerers(book, ama) == [console]
    FinancialAccessGrant.objects.create(entity=book, account=kofi, access_level="manage", granted_by=kofi, reason="runs it")
    assert submissions.answerers(book, ama) == [kofi]
