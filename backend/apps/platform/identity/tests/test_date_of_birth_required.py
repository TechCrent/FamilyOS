"""Date of birth is compulsory at account creation."""

import datetime

import pytest

from apps.platform.identity.models import Person, UserAccount


@pytest.mark.django_db
def test_account_cannot_be_created_without_date_of_birth():
    person = Person.objects.create(legal_name="No Birthday")
    with pytest.raises(ValueError, match="date of birth"):
        UserAccount.objects.create_user(
            username="nobday", password="CorrectHorseBattery1!", person=person
        )
    assert not UserAccount.objects.filter(username="nobday").exists()


@pytest.mark.django_db
def test_account_created_with_date_of_birth():
    person = Person.objects.create(
        legal_name="Has Birthday", date_of_birth=datetime.date(2000, 5, 1)
    )
    account = UserAccount.objects.create_user(
        username="bday", password="CorrectHorseBattery1!", person=person
    )
    assert account.person.date_of_birth == datetime.date(2000, 5, 1)


@pytest.mark.django_db
def test_superuser_requires_date_of_birth():
    with pytest.raises(ValueError, match="date of birth"):
        UserAccount.objects.create_superuser(username="root", password="CorrectHorseBattery1!")
    root = UserAccount.objects.create_superuser(
        username="root",
        password="CorrectHorseBattery1!",
        date_of_birth=datetime.date(1985, 3, 3),
    )
    assert root.person.date_of_birth == datetime.date(1985, 3, 3)


@pytest.mark.django_db
def test_people_without_accounts_may_lack_date_of_birth():
    ancestor = Person.objects.create(legal_name="Great-grandparent")
    assert ancestor.date_of_birth is None
