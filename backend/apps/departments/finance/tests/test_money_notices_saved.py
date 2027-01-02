"""Nobody hears twice when things are really saved, as on the live server: there a notice waiting for the save goes out the moment a step ends,
which tests that run everything in one transaction can't show."""

import pytest
from django.utils import timezone

from apps.departments.finance import recurring
from apps.departments.finance import services as fin
from apps.departments.finance.models import FinancialAccessGrant, PaymentDue
from apps.platform.notifications.models import Notification

from .test_claim_release import _claim, _release
from .test_keepers import _record, kept  # noqa: F401

pytestmark = pytest.mark.django_db(transaction=True)
TODAY = timezone.localdate()


def _heard(fn) -> dict:
    Notification.objects.all().delete()
    fn()
    out: dict = {}
    for n in Notification.objects.select_related("recipient"):
        out.setdefault(n.recipient.username, []).append(n.title)
    return out


def _nobody_twice(got: dict, *who) -> None:
    assert not {k: v for k, v in got.items() if len(v) != 1}, got
    assert set(who) <= set(got), got


def test_money_confirmed_by_its_keeper(kept):  # noqa: F811
    p, e, bank, _ = kept
    tx = _record(p, "mary", e, bank, amount="75")
    _nobody_twice(_heard(lambda: fin.confirm_waiting(actor=p["kofi"], tx=tx)), "mary", "yaw", "nana")


def test_a_released_claim(kept):  # noqa: F811
    p, e, *_ = kept
    claim = _claim(p, e)
    _nobody_twice(_heard(lambda: _release(p, "esi", claim)), "nana", "kofi", "mary", "yaw")


def test_a_regular_payment(kept):  # noqa: F811
    p, e, bank, _ = kept
    recurring.create(actor=p["mary"], entity=e, name="Night guard", payee="Kojo", amount="100", frequency="monthly", starts_on=TODAY, account_id=bank.id)
    due = PaymentDue.objects.filter(plan__entity=e).first()
    _nobody_twice(_heard(lambda: recurring.mark_paid(actor=p["kofi"], due=due)), "mary", "yaw", "nana")


def test_a_released_money_request(kept):  # noqa: F811
    p, e, bank, _ = kept
    req = fin.request_money(actor=p["nana"], entity=e, amount="40", description="Books")
    fin.decide_request(actor=p["yaw"], req=req, decision="approve", reason="")
    req.refresh_from_db()
    _nobody_twice(_heard(lambda: fin.release_request(actor=p["kofi"], req=req)), "nana", "yaw", "mary")


def test_a_contribution(kept):  # noqa: F811
    p, e, bank, _ = kept
    plan = fin.create_plan(actor=p["mary"], entity=e, name="Dues", amount="20", frequency="monthly", starts_on=TODAY,
                           contributors=[p["nana"].person], authority="Family meeting")
    due = plan.dues.first()
    _nobody_twice(_heard(lambda: fin.pay_due(actor=p["kofi"], due=due, amount="20", account_id=str(bank.id))), "nana", "yaw", "mary")


def test_a_child_allowed_to_see_amounts_still_gets_the_general_one(kept, monkeypatch):  # noqa: F811
    p, e, bank, _ = kept
    monkeypatch.setattr(fin, "child_sees_amounts", lambda *_: True)
    FinancialAccessGrant.objects.create(entity=e, account=p["abena"], access_level=FinancialAccessGrant.AccessLevel.MANAGE)
    got = _heard(lambda: _record(p, "kofi", e, bank, amount="75"))
    assert got["abena"] == ["Money in was recorded in Reunion fund"]
