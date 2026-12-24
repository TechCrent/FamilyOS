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
