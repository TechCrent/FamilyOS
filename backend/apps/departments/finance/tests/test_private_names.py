"""Finance text that names a private business or property reads "a private business" to anyone who can't see it."""

import pytest
from django.utils import timezone

from apps.departments.businesses.models import Business
from apps.departments.finance import services as fin
from apps.departments.finance.private_names import scrub
from apps.departments.finance.views import tx_dict
from apps.departments.properties.models import Property

from .test_finance_requests import fund  # noqa: F401

TODAY = timezone.localdate()


@pytest.mark.django_db
def test_a_private_place_is_named_only_to_people_who_can_see_it(fund, family_group):
    p, e, bank, cash = fund
    Business.objects.create(family_group=family_group, name="Moonlight Bakery", ownership="private", owner_person=p["esi"].person,
                            review_status="approved", status="active")
    Property.objects.create(family_group=family_group, name="Hilltop House", ownership=Property.Ownership.INDIVIDUAL, owner_person=p["esi"].person,
                            review_status="approved", status="active")
    Business.objects.create(family_group=family_group, name="Family Farm", ownership="family", review_status="approved", status="active")
    text = "Paid for Moonlight Bakery flour, and the Hilltop House roof, and the family farm"
    assert scrub(text, p["kofi"], family_group) == "Paid for a private business flour, and the a private property roof, and the family farm"
    assert scrub(text, p["esi"], family_group) == text  # the owner reads it as it is
    assert scrub("moonlight bakery", p["kofi"], family_group) == "a private business"
    cat = e.ledger_accounts.filter(kind="expense").first()
    tx = fin.record_transaction(actor=p["kofi"], entity=e, kind="expense", amount="10", date=TODAY, description="Moonlight Bakery order",
                                account_id=bank.id, category_id=cat.id)
    assert tx_dict(tx, p["yaw"])["description"] == "a private business order"
    assert tx_dict(tx, p["esi"])["description"] == "Moonlight Bakery order"
    assert tx_dict(tx)["description"] == "Moonlight Bakery order"  # no viewer: the record itself is never changed
