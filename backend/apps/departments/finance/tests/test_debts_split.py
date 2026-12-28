"""Splitting one cost between several people."""

from decimal import Decimal

import pytest

from apps.departments.finance import debts as d
from apps.departments.finance import debts_split as sp
from apps.departments.finance.models_debts import CostSplit, PersonDebt
from apps.platform.common.exceptions import ValidationPlatformError
from apps.platform.notifications.models import Notification

from .debts_helpers import folks  # noqa: F401

S = PersonDebt.Status


def pid(p, who):
    return {"person_id": str(p[who].person_id)}


def test_equal_parts_round_down_and_add_up():
    assert sp.equal_parts(Decimal("100"), 3) == Decimal("33.33")
    assert sp.equal_parts(Decimal("0.10"), 3) == Decimal("0.03")


@pytest.mark.django_db
def test_an_equal_split_gives_the_left_over_cents_to_the_payer(folks, family_group):
    split = sp.split_cost(actor=folks["ama"], family_group=family_group, total="100", currency="GHS", reason="Trip", method="equal",
                          sharers=[pid(folks, "ama"), pid(folks, "kofi"), pid(folks, "esi")])
    parts = sorted(x.amount for x in split.debts.all())
    assert parts == [Decimal("33.33"), Decimal("33.33")] and split.payer_share == Decimal("33.34")
    assert sum(parts) + split.payer_share == Decimal("100.00")
    assert all(x.status == S.WAITING and x.lender == folks["ama"].person for x in split.debts.all())
    outside_payer = sp.split_cost(actor=folks["ama"], family_group=family_group, total="100", currency="GHS", reason="Lunch",
                                  sharers=[pid(folks, "kofi"), pid(folks, "esi"), pid(folks, "yaw")])
    assert outside_payer.payer_share == Decimal("0.01")  # not a sharer, so just the cent left over


@pytest.mark.django_db
def test_exact_amounts_must_add_up(folks, family_group):
    with pytest.raises(ValidationPlatformError):
        sp.split_cost(actor=folks["ama"], family_group=family_group, total="100", currency="GHS", reason="Gift", method="exact",
                      sharers=[{**pid(folks, "kofi"), "amount": "60"}, {**pid(folks, "esi"), "amount": "30"}])
    split = sp.split_cost(actor=folks["ama"], family_group=family_group, total="100", currency="GHS", reason="Gift", method="exact",
                          sharers=[{**pid(folks, "kofi"), "amount": "60"}, {**pid(folks, "esi"), "amount": "30"}, {**pid(folks, "ama"), "amount": "10"}])
    assert split.payer_share == Decimal("10.00") and split.debts.count() == 2
    assert not CostSplit.objects.filter(reason="nothing").exists()


@pytest.mark.django_db
def test_a_sharer_sees_only_the_total_their_part_and_the_payer(folks, family_group):
    split = sp.split_cost(actor=folks["ama"], family_group=family_group, total="90", currency="GHS", reason="Trip",
                          sharers=[pid(folks, "kofi"), pid(folks, "esi"), pid(folks, "yaw")])
    kofi_debt = split.debts.get(borrower=folks["kofi"].person)
    from apps.departments.finance import debts_view
    seen = debts_view.debt_dict(kofi_debt, folks["kofi"])
    assert seen["split"] == {"id": str(split.id), "total": "90.00", "currency": "GHS", "paid_by": "Ama"}
    assert seen["amount"] == "30.00" and "shares" not in seen["split"]
    d.answer(actor=folks["esi"], family_group=family_group, debt_id=split.debts.get(borrower=folks["esi"].person).id, accept=False, reason="no")
    assert seen["split"].keys() == {"id", "total", "currency", "paid_by"}  # nothing of the others' answers
    mine = debts_view.debt_dict(kofi_debt.__class__.objects.get(pk=kofi_debt.pk), folks["ama"])
    assert len(mine["split"]["shares"]) == 3 and {x["status"] for x in mine["split"]["shares"]} == {"waiting", "declined"}


@pytest.mark.django_db
def test_an_outside_sharer_makes_a_private_debt_for_the_payer_and_tells_no_one(folks, family_group):
    before = Notification.objects.count()
    split = sp.split_cost(actor=folks["ama"], family_group=family_group, total="50", currency="GHS", reason="Taxi",
                          sharers=[pid(folks, "ama"), {"outside_name": "Joe"}])
    debt = split.debts.get()
    assert debt.outside_name == "Joe" and debt.borrower is None and debt.status == S.AGREED and debt.added_by == folks["ama"]
    assert Notification.objects.count() == before
    assert d.can_see(folks["ama"], debt) and not d.can_see(folks["kofi"], debt)


@pytest.mark.django_db
def test_a_split_is_made_once_however_many_taps(folks, family_group):
    args = dict(actor=folks["ama"], family_group=family_group, total="60", currency="GHS", reason="Trip", client_key="s1",
                sharers=[pid(folks, "kofi"), pid(folks, "esi")])
    one, two = sp.split_cost(**args), sp.split_cost(**args)
    assert one.id == two.id and CostSplit.objects.count() == 1 and PersonDebt.objects.count() == 2
    with pytest.raises(ValidationPlatformError):  # only the payer is no split at all
        sp.split_cost(**{**args, "client_key": "s4", "sharers": [pid(folks, "ama")]})
    assert CostSplit.objects.count() == 1
    with pytest.raises(ValidationPlatformError):  # the same person twice, or a child
        sp.split_cost(**{**args, "client_key": "s2", "sharers": [pid(folks, "kofi"), pid(folks, "kofi")]})
    with pytest.raises(ValidationPlatformError):
        sp.split_cost(**{**args, "client_key": "s3", "sharers": [pid(folks, "abena")]})
