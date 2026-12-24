import pytest
from django.db import IntegrityError

from apps.platform.identity.models import Person, UserAccount


@pytest.mark.django_db
def test_person_can_exist_without_account():
    person = Person.objects.create(legal_name="Kwame Mensah")
    assert person.public_id.startswith("P-")
    assert not hasattr(person, "account") or not UserAccount.objects.filter(person=person).exists()


@pytest.mark.django_db
def test_account_requires_password_and_person(person):
    with pytest.raises(ValueError, match="password"):
        UserAccount.objects.create_user(username="nopass", password=None, person=person)

    account = UserAccount.objects.create_user(
        username="withpass", password="CorrectHorseBattery1!", person=person
    )
    assert account.check_password("CorrectHorseBattery1!")
    assert account.person_id == person.id


@pytest.mark.django_db
def test_person_public_id_unique():
    a = Person.objects.create(legal_name="A")
    b = Person.objects.create(legal_name="B")
    assert a.public_id != b.public_id
