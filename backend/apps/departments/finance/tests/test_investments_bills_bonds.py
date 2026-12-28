"""Treasury bills, bonds, fixed deposits and roll-overs: the dates, the figures and the plan."""

import datetime
from decimal import Decimal
from types import SimpleNamespace

import pytest
from django.utils import timezone

from apps.departments.finance import investment_math as im
from apps.departments.finance import investments as inv_s
from apps.departments.finance import ledger
from apps.platform.common.exceptions import ValidationPlatformError

from .test_finance_phase2 import _assert_books_balance
from .test_finance_requests import fund  # noqa: F401

TODAY = timezone.localdate()
D = datetime.timedelta
d = datetime.date


def _make(p, e, bank, who="kofi", **kw):
    data = {"name": "182-day bill", "kind": "tbill", "platform": "Databank", "amount": "300000", "invested_on": str(TODAY),
            "paid_from_id": str(bank.id), "return_value": "7.5", "term_days": 182, "investors": [{"person_id": str(p["nana"].person_id)}]}
    data.update(kw)
    return inv_s.create_investment(actor=p[who], entity=e, data=data)


# --- the pure rules ---------------------------------------------------------------------------


def test_the_banks_own_figure_for_a_182_day_bill():
    # 300,000 at 7.5% a year for 182 days, actual days over 365: the bank's paper says 311,219.18.
    fig = im.bill_figures(principal=Decimal("300000"), rate=Decimal("7.5"), start=d(2026, 1, 1), maturity=d(2026, 1, 1) + D(days=182))
    assert fig == {"maturity_amount": Decimal("311219.18"), "interest": Decimal("11219.18")}


def test_interest_starts_from_the_start_date_and_is_unchanged_without_one():
    inv = SimpleNamespace(start_on=None, invested_on=d(2026, 1, 1))
    assert im.interest_start(inv) == d(2026, 1, 1)
    assert im.interest_start(SimpleNamespace(start_on=d(2026, 1, 8), invested_on=d(2026, 1, 1))) == d(2026, 1, 8)
    args = dict(amount=Decimal("1000"), return_kind="percent_year", return_value=Decimal("20"), end=d(2027, 1, 1))
    assert im.expected_total(start=d(2026, 1, 1), **args) == Decimal("1200.00")
    assert im.expected_total(start=d(2026, 7, 1), **args) < Decimal("1200.00")


def test_a_bond_pays_half_yearly_by_default_and_a_discount_is_a_gain():
    fig = im.bond_figures(face=Decimal("10000"), price=Decimal("9500"), rate=Decimal("20"), frequency="half_yearly", start=d(2026, 1, 1),
                          first=None, maturity=d(2028, 1, 1))
    assert fig["coupon"] == Decimal("1000.00") and fig["payments"] == 4
    assert fig["total_interest"] == Decimal("4000.00") and fig["maturity_amount"] == Decimal("10000.00")
    assert fig["total_back"] == Decimal("14000.00") and fig["gain"] == Decimal("4500.00")  # 500 below face adds to the gain
    dear = im.bond_figures(face=Decimal("10000"), price=Decimal("10400"), rate=Decimal("20"), frequency="half_yearly", start=d(2026, 1, 1),
                           first=None, maturity=d(2028, 1, 1))
    assert dear["gain"] == Decimal("3600.00")


def test_rollover_estimate_and_the_plan_that_carries_on():
    est = im.rollover_estimate(plan_kind="principal_interest", plan_for="times", times=2, until=None, principal=Decimal("1000"),
                               rate=Decimal("36.5"), first_total=Decimal("1100"), maturity=d(2026, 6, 1), term_days=100)
    assert est["rolls"] == 2 and est["ends_on"] == d(2026, 12, 18) and est["final_amount"] == Decimal("1100") * Decimal("1.1") ** 2
    only = im.rollover_estimate(plan_kind="principal", plan_for="times", times=1, until=None, principal=Decimal("1000"), rate=Decimal("36.5"),
                                first_total=Decimal("1100"), maturity=d(2026, 6, 1), term_days=100)
    assert only["final_amount"] == Decimal("1000.00") and only["interest_taken"] == Decimal("200.00")
    assert im.next_plan(plan_kind="principal", plan_for="times", times=2, until=None, new_maturity=None)["rollover_times"] == 1
    assert im.next_plan(plan_kind="principal", plan_for="times", times=1, until=None, new_maturity=None)["rollover_kind"] == "none"
    assert im.rolls_left(plan_for="until", times=None, until=d(2026, 12, 1), maturity=d(2026, 6, 1), term_days=91) == 3


# --- the server ----------------------------------------------------------------------------------


@pytest.mark.django_db
def test_a_bill_works_out_maturity_and_amount_and_is_paid_on_maturity(fund):
    p, e, bank, _ = fund
    inv = _make(p, e, bank)
    assert inv.return_kind == "percent_year" and inv.access == "maturity"
    assert inv.maturity_on == TODAY + D(days=182) and inv.term_days == 182
    assert inv.expected_total == Decimal("311219.18")


@pytest.mark.django_db
def test_a_later_start_date_moves_the_maturity_and_the_interest(fund):
    p, e, bank, _ = fund
    inv = _make(p, e, bank, start_on=str(TODAY + D(days=3)))
    assert inv.maturity_on == TODAY + D(days=185)
    assert inv.expected_total == Decimal("311219.18")  # still 182 days of interest
    with pytest.raises(ValidationPlatformError):
        _make(p, e, bank, start_on=str(TODAY + D(days=10)), term_days="", maturity_on=str(TODAY + D(days=5)))


@pytest.mark.django_db
def test_the_maturity_amount_can_be_corrected_to_the_banks_paper(fund):
    p, e, bank, _ = fund
    inv = _make(p, e, bank, expected_total="311200.00")
    assert inv.expected_total == Decimal("311200.00")
    inv = inv_s.update_investment(actor=p["kofi"], inv=inv, data={"expected_total": "311201.00"})
    assert inv.expected_total == Decimal("311201.00")


@pytest.mark.django_db
def test_an_old_phone_bill_with_no_start_date_gives_the_same_figures_as_before(fund):
    p, e, bank, _ = fund
    inv = _make(p, e, bank, term_days="", return_kind="percent_year", return_value="26", access="maturity", amount="1000",
                invested_on=str(TODAY - D(days=30)), maturity_on=str(TODAY + D(days=152)))
    assert inv.start_on is None and inv.term_days == 182
    assert inv.expected_total == im.expected_total(amount=Decimal("1000"), return_kind="percent_year", return_value=Decimal("26"),
                                                   start=TODAY - D(days=30), end=TODAY + D(days=152))
    assert inv_s.standing(inv)["expected_so_far"] == im.expected_by(
        amount=Decimal("1000"), return_kind="percent_year", return_value=Decimal("26"), start=TODAY - D(days=30), end=TODAY + D(days=152),
        today=TODAY, payouts_due=[])


@pytest.mark.django_db
def test_a_bond_works_out_its_coupons_and_pays_on_those_dates(fund):
    p, e, bank, _ = fund
    inv = _make(p, e, bank, kind="bond", name="2-year bond", term_days="", amount="9500", face_value="10000", return_value="20",
                maturity_on=str(TODAY + D(days=730)))
    assert inv.payout_frequency == "half_yearly" and inv.access == "payouts"
    assert inv.first_payout_on == im.add_months(TODAY, 6) and inv.payout_amount == Decimal("1000.00")
    assert inv.expected_total == Decimal("10000.00") and inv.amount_invested == Decimal("9500")
    fig = inv_s.figures(inv)
    assert Decimal(fig["gain"]) == Decimal(fig["total_interest"]) + Decimal("500")  # bought 500 below face value
    assert [x.what for x in im.due_dates(inv, until=TODAY + D(days=800))].count("payout") >= 3


@pytest.mark.django_db
def test_a_bill_can_be_changed_to_a_bond_by_editing(fund):
    p, e, bank, _ = fund
    inv = _make(p, e, bank, maturity_on=str(TODAY + D(days=730)), term_days="")
    inv = inv_s.update_investment(actor=p["kofi"], inv=inv, data={"kind": "bond"})
    assert inv.kind == "bond" and inv.payout_frequency == "half_yearly" and inv.first_payout_on and inv.payout_amount


@pytest.mark.django_db
def test_the_rollover_plan_is_checked_and_shown(fund):
    p, e, bank, _ = fund
    with pytest.raises(ValidationPlatformError):
        _make(p, e, bank, rollover_kind="principal")
    with pytest.raises(ValidationPlatformError):
        _make(p, e, bank, kind="other", term_days="", maturity_on=str(TODAY + D(days=730)), rollover_kind="principal", rollover_for="open")
    inv = _make(p, e, bank, rollover_kind="principal_interest", rollover_for="times", rollover_times=2)
    info = inv_s.rollover_info(inv)
    assert info["text"].startswith("Rolls over 2 more times, until about ") and info["estimate"]["note"].startswith("An estimate")
    assert inv_s.rollover_info(inv, hide=True)["estimate"] is None


@pytest.mark.django_db
def test_rolling_over_carries_the_plan_one_time_fewer_and_links_the_chain(fund):
    p, e, bank, _ = fund
    inv = _make(p, e, bank, rollover_kind="principal_interest", rollover_for="times", rollover_times=2)
    when = TODAY  # the record can't be in the future; the new investment starts on that day
    inv_s.record(actor=p["kofi"], inv=inv, kind="rolled_over", data={"amount": "311219.18", "date": str(when), "new": {"return_value": "8"}})
    inv.refresh_from_db()
    new = inv_s.Investment.objects.get(rolled_from=inv)
    assert inv.status == "closed" and new.capital == Decimal("311219.18") and new.return_value == Decimal("8")
    assert new.rollover_kind == "principal_interest" and new.rollover_times == 1
    assert new.term_days == 182 and new.maturity_on == when + D(days=182) and new.expected_total is not None
    assert [c["id"] for c in inv_s.chain(new)] == [str(inv.id), str(new.id)]
    _assert_books_balance(e)


@pytest.mark.django_db
def test_rolling_the_principal_only_takes_the_interest_out(fund):
    p, e, bank, _ = fund
    inv = _make(p, e, bank, rollover_kind="principal", rollover_for="open")
    before = ledger.native_balance(bank)
    inv_s.record(actor=p["kofi"], inv=inv, kind="rolled_over", data={"amount": "311219.18", "date": str(TODAY), "account_id": str(bank.id)})
    new = inv_s.Investment.objects.get(rolled_from=inv)
    assert new.capital == Decimal("300000.00") and new.rollover_kind == "principal" and new.rollover_for == "open"
    assert ledger.native_balance(bank) == before + Decimal("11219.18")
    _assert_books_balance(e)


@pytest.mark.django_db
def test_a_bill_saved_as_percent_in_total_is_offered_the_yearly_reading(fund):
    p, e, bank, _ = fund
    inv = _make(p, e, bank, return_kind="percent_total", return_value="7.5")
    assert inv.expected_total == Decimal("322500.00")  # as saved: not changed silently
    r = inv_s.rights(p["kofi"], inv)
    check = inv_s.rate_check(inv, r)
    assert check["question"] == "Is 7.5% the yearly rate?" and check["maturity_amount"] == "311219.18" and check["interest"] == "11219.18"
    assert inv_s.rate_check(inv, {**r, "manage": False}) is None
    fixed = inv_s.update_investment(actor=p["kofi"], inv=inv, data=check["fix"])
    assert fixed.return_kind == "percent_year" and fixed.expected_total == Decimal("311219.18")
    assert inv_s.rate_check(fixed, inv_s.rights(p["kofi"], fixed)) is None
    from apps.departments.finance.models import FinanceEvent
    assert FinanceEvent.objects.filter(object_id=str(inv.id), action="investment_changed", summary__contains="interest rate").exists()


@pytest.mark.django_db
def test_the_maturity_alert_says_it_is_due_to_roll_over(fund):
    p, e, bank, _ = fund
    inv = _make(p, e, bank, term_days=7, rollover_kind="principal", rollover_for="open")
    inv_s.send_alerts(TODAY)
    from apps.platform.notifications.models import Notification
    assert Notification.objects.filter(title__contains="due to roll over").exists()


# --- the progress bar --------------------------------------------------------------------------


def test_progress_days_at_the_edges():
    s, m = d(2026, 1, 1), d(2026, 7, 2)  # 182 days
    assert im.progress_days(s, m, d(2025, 12, 30))["state"] == "not_started"
    assert im.progress_days(s, m, d(2025, 12, 30))["days_to_start"] == 2
    first = im.progress_days(s, m, s)
    assert (first["state"], first["day"], first["percent"], first["days_left"]) == ("running", 0, 0, 182)
    mid = im.progress_days(s, m, s + D(days=61))
    assert (mid["day"], mid["total"], mid["days_left"], mid["percent"]) == (61, 182, 121, 34)
    last = im.progress_days(s, m, m)
    assert (last["state"], last["day"], last["percent"], last["days_left"]) == ("today", 182, 100, 0)
    after = im.progress_days(s, m, m + D(days=3))
    assert (after["state"], after["day"], after["days_over"]) == ("matured", 182, 3)
    assert im.progress_days(s, s, s) is None


@pytest.mark.django_db
def test_the_list_and_detail_carry_the_progress_in_words(fund):
    p, e, bank, _ = fund
    inv = _make(p, e, bank, invested_on=str(TODAY - D(days=61)))
    row = inv_s.summary(inv, inv_s.rights(p["kofi"], inv), TODAY)
    prog = row["progress"]
    assert prog["words"] == "Day 61 of 182" and prog["left"].startswith("121 days left, matures ")
    assert prog["maturity_amount"] == "311219.18" and prog["earned_so_far"] is not None
    hidden = inv_s.summary(inv, {**inv_s.rights(p["kofi"], inv), "amounts": False}, TODAY)["progress"]
    assert hidden["maturity_amount"] is None and hidden["earned_so_far"] is None
    inv.status = "closed"
    assert inv_s.summary(inv, inv_s.rights(p["kofi"], inv), TODAY)["progress"] is None  # no half-full bar on something that is over


@pytest.mark.django_db
def test_the_analysis_keeps_each_currency_apart(fund):
    p, e, bank, _ = fund
    a = _make(p, e, bank)
    b = _make(p, e, bank, paid_from_id="", amount="1000", name="Dollar bill")
    type(b).objects.filter(id=b.id).update(currency="USD")  # as if it were held in dollars
    b.refresh_from_db()
    out = inv_s.analysis(p["kofi"], None, [a, b])
    assert sorted(out["by_currency"]) == ["GHS", "USD"]
    assert out["by_currency"]["GHS"]["performance"]["money_in"] == "300000.00"
    assert out["by_currency"]["USD"]["performance"]["money_in"] == "1000.00"
    assert out["by_currency"]["USD"]["spread"]["kind"][0]["value"] == "1000.00"


# --- who invested, and each person's part ---------------------------------------------------------


def _both(p, **parts):
    return [{"person_id": str(p[n].person_id), **v} for n, v in parts.items()]


@pytest.mark.django_db
def test_parts_by_amount_must_add_up_and_become_percentages(fund):
    p, e, bank, _ = fund
    with pytest.raises(ValidationPlatformError, match="add up to 300000"):
        _make(p, e, bank, investors=_both(p, nana={"amount": "100000"}, esi={"amount": "100000"}))
    with pytest.raises(ValidationPlatformError):  # one left blank
        _make(p, e, bank, investors=_both(p, nana={"amount": "300000"}, esi={}))
    inv = _make(p, e, bank, investors=_both(p, nana={"amount": "200000"}, esi={"amount": "100000"}))
    shares = {i.person.username if hasattr(i.person, "username") else str(i.person_id): i.share for i in inv.investors.all()}
    assert sorted(shares.values()) == [Decimal("33.3333"), Decimal("66.6667")]
    fractions = inv_s.weights(inv)
    assert round(sum(fractions.values()), 3) == 1
    # a top-up keeps the percentages, so each person's part grows with it
    assert max(fractions.values()) > Decimal("0.66")


@pytest.mark.django_db
def test_an_old_record_with_amounts_and_no_percentages_keeps_each_persons_part(fund):
    p, e, bank, _ = fund
    inv = _make(p, e, bank, investors=_both(p, nana={"amount": "200000"}, esi={"amount": "100000"}))
    inv.investors.update(share=None)  # as saved before percentages existed
    fractions = inv_s.weights(inv)
    by_amount = {i.person_id: i.amount for i in inv.investors.all()}
    for pid, amount in by_amount.items():
        assert round(fractions[pid] * inv.amount_invested, 2) == amount
    inv_s.record(actor=p["kofi"], inv=inv, kind="top_up", data={"amount": "150000", "date": str(TODAY), "account_id": str(bank.id)})
    inv.refresh_from_db()
    fractions = inv_s.weights(inv)
    assert round(sum(fractions.values()), 6) == 1
    assert round(fractions[p["nana"].person_id], 4) == Decimal("0.6667") and round(fractions[p["esi"].person_id], 4) == Decimal("0.3333")


@pytest.mark.django_db
def test_parts_by_percentage_must_make_100_and_blank_means_equal(fund):
    p, e, bank, _ = fund
    with pytest.raises(ValidationPlatformError, match="add up to 100"):
        _make(p, e, bank, investors=_both(p, nana={"share": "60"}, esi={"share": "30"}))
    inv = _make(p, e, bank, investors=_both(p, nana={"share": "70"}, esi={"share": "30"}))
    assert sorted(inv_s.weights(inv).values()) == [Decimal("0.3"), Decimal("0.7")]
    equal = _make(p, e, bank, investors=_both(p, nana={}, esi={}))
    assert set(inv_s.weights(equal).values()) == {Decimal("0.5")}


@pytest.mark.django_db
def test_changing_parts_later_tells_those_whose_part_moved_and_names_only_keeps_them(fund):
    p, e, bank, _ = fund
    from apps.platform.notifications.models import Notification
    inv = _make(p, e, bank, investors=_both(p, nana={"share": "50"}, esi={"share": "50"}))
    inv_s.update_investment(actor=p["kofi"], inv=inv, data={"investors": _both(p, nana={"share": "80"}, esi={"share": "20"})})
    assert Notification.objects.filter(recipient=p["esi"], title__contains="your part changed").exists()
    assert not Notification.objects.filter(recipient=p["kofi"], title__contains="your part changed").exists()
    inv_s.update_investment(actor=p["kofi"], inv=inv, data={"notes": "x", "investors": [{"person_id": str(p["nana"].person_id)}, {"person_id": str(p["esi"].person_id)}]})
    assert sorted(inv.investors.values_list("share", flat=True)) == [Decimal("20"), Decimal("80")]
    # "Split equally" sends blanks, which clears them
    inv_s.update_investment(actor=p["kofi"], inv=inv, data={"investors": _both(p, nana={"amount": "", "share": ""}, esi={"amount": "", "share": ""})})
    assert set(inv_s.weights(inv).values()) == {Decimal("0.5")}


@pytest.mark.django_db
def test_the_detail_shows_each_persons_part_profit_and_maturity_amount(fund):
    p, e, bank, _ = fund
    inv = _make(p, e, bank, investors=_both(p, nana={"share": "75"}, esi={"share": "25"}))
    rows = inv_s.detail(inv, inv_s.rights(p["kofi"], inv), p["kofi"])["investors"]
    big = next(r for r in rows if r["percent"] == "75.00")
    assert big["part"] == "225000.00" and big["profit_part"] == "8414.39" and big["back_part"] == "233414.39"


# --- review findings: only what changed is saved, short periods, top-ups, chain rights ------------------------------------

import json  # noqa: E402
from pathlib import Path  # noqa: E402

CASES = json.loads((Path(__file__).parent / "investment_cases.json").read_text())


def test_the_shared_table_of_cases_gives_the_same_figures():
    for c in CASES["bills"]:
        f = im.bill_figures(principal=Decimal(c["principal"]), rate=Decimal(c["rate"]), start=d.fromisoformat(c["start"]), maturity=d.fromisoformat(c["maturity"]))
        assert (str(f["maturity_amount"]), str(f["interest"])) == (c["maturity_amount"], c["interest"])
    for c in CASES["bonds"]:
        events = [(d.fromisoformat(x), Decimal(y)) for x, y in c["events"]]
        f = im.bond_figures(face=Decimal(c["face"]), price=Decimal(c["price"]), rate=Decimal(c["rate"]), frequency=c["frequency"], events=events,
                            start=d.fromisoformat(c["start"]), first=d.fromisoformat(c["first"]) if c["first"] else None, maturity=d.fromisoformat(c["maturity"]))
        assert [[str(p.date), str(p.amount), p.full] for p in f["schedule"]] == c["schedule"], c["name"]
        assert (str(f["total_interest"]), str(f["maturity_amount"]), str(f["total_back"]), str(f["gain"])) == (
            c["total_interest"], c["maturity_amount"], c["total_back"], c["gain"]), c["name"]


def test_a_short_last_period_pays_by_the_days_not_a_full_coupon():
    f = im.bond_figures(face=Decimal("300000"), price=None, rate=Decimal("7.5"), frequency="yearly", start=d(2026, 1, 1), first=None, maturity=d(2026, 7, 2))
    assert f["total_interest"] == Decimal("11219.18") and f["payments"] == 1
    f = im.bond_figures(face=Decimal("12000"), price=None, rate=Decimal("10"), frequency="half_yearly", start=d(2026, 1, 1), first=None, maturity=d(2026, 10, 1))
    assert [x.amount for x in f["schedule"]] == [Decimal("600.00"), Decimal("302.47")]


def _old(inv, **fields):
    type(inv).objects.filter(pk=inv.pk).update(**fields)
    inv.refresh_from_db()
    return inv


@pytest.mark.django_db
def test_saving_a_note_on_an_old_bill_changes_nothing_else(fund):
    p, e, bank, _ = fund
    inv = _old(_make(p, e, bank, kind="tbill", term_days=365), term_days=None)
    before = (inv.maturity_on, inv.term_days, inv.expected_total)
    inv_s.update_investment(actor=p["kofi"], inv=inv, data={"notes": "hi", "return_value": "7.5", "start_on": "", "maturity_on": str(inv.maturity_on),
                                                            "term_days": "", "rollover_kind": "none", "rollover_for": "times", "rollover_times": "1"})
    inv.refresh_from_db()
    assert (inv.maturity_on, inv.term_days, inv.expected_total) == before and inv.rollover_for == ""


@pytest.mark.django_db
def test_an_old_bond_paying_at_maturity_keeps_that_and_its_blank_face_value(fund):
    p, e, bank, _ = fund
    inv = _make(p, e, bank, kind="bond", payout_frequency="", maturity_on=str(TODAY + D(days=730)), term_days="")
    inv = _old(inv, payout_frequency="", first_payout_on=None, payout_amount=None, face_value=None, expected_total=Decimal("1200.00"), access="maturity")
    inv_s.update_investment(actor=p["kofi"], inv=inv, data={"notes": "hi", "payout_frequency": "", "first_payout_on": "", "face_value": ""})
    inv.refresh_from_db()
    assert inv.payout_frequency == "" and inv.face_value is None and inv.expected_total == Decimal("1200.00")
    inv_s.update_investment(actor=p["kofi"], inv=inv, data={"name": "Renamed"})
    inv.refresh_from_db()
    assert inv.face_value is None


@pytest.mark.django_db
def test_changing_the_frequency_recalculates_the_first_date_even_when_the_old_one_is_resent(fund):
    p, e, bank, _ = fund
    bond = _make(p, e, bank, kind="bond", amount="10000", term_days="", maturity_on=str(im.add_months(TODAY, 24)))
    old_first = bond.first_payout_on
    inv_s.update_investment(actor=p["kofi"], inv=bond, data={"payout_frequency": "quarterly", "first_payout_on": str(old_first)})
    bond.refresh_from_db()
    assert bond.first_payout_on == im.add_months(TODAY, 3) and bond.payout_amount == Decimal("187.50")
    inv_s.update_investment(actor=p["kofi"], inv=bond, data={"payout_frequency": "monthly", "first_payout_on": ""})
    bond.refresh_from_db()
    assert bond.first_payout_on == im.add_months(TODAY, 1)


@pytest.mark.django_db
def test_a_top_up_and_a_withdrawal_move_what_is_expected_and_undoing_puts_it_back(fund):
    p, e, bank, _ = fund
    inv = _make(p, e, bank, kind="fixed_deposit", name="D", amount="1000", term_days=365, return_value="10")
    assert inv.expected_total == Decimal("1100.00")
    act = inv_s.record(actor=p["kofi"], inv=inv, kind="top_up", data={"amount": "1000", "account_id": str(bank.id), "date": str(TODAY)})
    inv.refresh_from_db()
    assert inv.expected_total == Decimal("2200.00")
    fig = inv_s.figures(inv)
    assert fig["total_interest"] == "200.00"  # never negative from a top-up
    inv_s.record(actor=p["kofi"], inv=inv, kind="withdrawal", data={"amount": "500", "account_id": str(bank.id), "date": str(TODAY)})
    inv.refresh_from_db()
    assert inv.expected_total == Decimal("1650.00") and inv_s.figures(inv)["total_interest"] == "150.00"
    w = inv.activity.filter(kind="withdrawal").first()
    inv_s.record(actor=p["kofi"], inv=inv, kind="reversal", data={"activity_id": str(w.id), "note": "wrong"})
    inv.refresh_from_db()
    assert inv.expected_total == Decimal("2200.00")


@pytest.mark.django_db
def test_a_top_up_on_a_bank_typed_figure_moves_it_not_replaces_it(fund):
    p, e, bank, _ = fund
    inv = _make(p, e, bank, kind="tbill", term_days=182, expected_total="311000")
    inv_s.record(actor=p["kofi"], inv=inv, kind="top_up", data={"amount": "1000", "account_id": str(bank.id), "date": str(TODAY)})
    inv.refresh_from_db()
    assert inv.expected_total == Decimal("312037.40")


@pytest.mark.django_db
def test_the_chain_hides_investments_the_viewer_may_not_open(fund):
    p, e, bank, _ = fund
    i = _make(p, e, bank, kind="tbill", rollover_kind="principal", rollover_for="open")
    act = inv_s.record(actor=p["kofi"], inv=i, kind="rolled_over", data={"amount": "311219.18", "account_id": str(bank.id), "date": str(TODAY)})
    new = inv_s.Investment.objects.get(rolled_from=i)
    inv_s.update_investment(actor=p["kofi"], inv=new, data={"investors": [{"person_id": str(p["esi"].person_id)}]})
    new.refresh_from_db()
    esi_sees = inv_s.rights(p["esi"], new)
    if esi_sees["see"] and not inv_s.rights(p["esi"], i)["see"]:
        assert [c["id"] for c in inv_s.chain(new, False, p["esi"])] == [str(new.id)] or inv_s.chain(new, False, p["esi"]) == []
    assert len(inv_s.chain(new, False, p["kofi"])) == 2


@pytest.mark.django_db
def test_rolling_over_with_a_new_maturity_does_not_keep_the_old_term(fund):
    p, e, bank, _ = fund
    i = _make(p, e, bank, kind="tbill", term_days=182, rollover_kind="principal", rollover_for="open")
    inv_s.record(actor=p["kofi"], inv=i, kind="rolled_over", data={"amount": "311219.18", "account_id": str(bank.id), "date": str(TODAY),
                                                                  "new": {"maturity_on": str(TODAY + D(days=91)), "start_on": ""}})
    new = inv_s.Investment.objects.get(rolled_from=i)
    assert new.maturity_on == TODAY + D(days=91) and new.term_days == 91


@pytest.mark.django_db
def test_the_rate_check_for_a_deposit_paying_monthly_uses_its_payments(fund):
    p, e, bank, _ = fund
    inv = _make(p, e, bank, kind="fixed_deposit", term_days=365, amount="12000", payout_frequency="monthly", return_kind="percent_total", return_value="10")
    chk = inv_s.rate_check(inv, inv_s.rights(p["kofi"], inv))
    assert chk["interest"] == "1200.00" and chk["maturity_amount"] == "13200.00"


def _deposit(p, e, bank, **kw):
    data = dict(kind="fixed_deposit", name="Deposit", amount="12000", term_days="", return_value="10", payout_frequency="monthly",
                invested_on=str(TODAY - D(days=75)), maturity_on=str(TODAY + D(days=290)))
    data.update(kw)
    return _make(p, e, bank, **data)


@pytest.mark.django_db
def test_every_reader_uses_the_one_schedule(fund):
    p, e, bank, _ = fund
    inv = _deposit(p, e, bank)
    sched = inv_s.payments_of(inv)
    total = sum((x.amount for x in sched), Decimal("0"))
    assert sched[-1].date == inv.maturity_on
    due = [x for x in inv_s._due(inv, until=TODAY + D(days=400)) if x.what == "payout"]
    assert [(x.date, x.amount) for x in due] == [(x.date, x.amount) for x in sched]
    assert inv_s.standing(inv, TODAY)["expected_so_far"] == sum((x.amount for x in sched if x.date <= TODAY), Decimal("0"))
    fig = inv_s.figures(inv)
    assert Decimal(fig["total_interest"]) == total and fig["maturity_amount"] == "12000.00" and Decimal(fig["total_back"]) == Decimal("12000") + total
    assert fig["last_payment"] == str(sched[-1].amount)
    assert inv.expected_total == Decimal("12000.00")  # paying regularly: the maturity amount is the principal only


@pytest.mark.django_db
def test_a_top_up_changes_only_the_payments_after_it_and_undoing_restores_them(fund):
    p, e, bank, _ = fund
    inv = _deposit(p, e, bank)
    before = [(x.date, x.amount) for x in inv_s.payments_of(inv)]
    day = TODAY - D(days=10)
    act = inv_s.record(actor=p["kofi"], inv=inv, kind="top_up", data={"amount": "6000", "account_id": str(bank.id), "date": str(day)})
    inv.refresh_from_db()
    after = [(x.date, x.amount) for x in inv_s.payments_of(inv)]
    assert [x for x in after if x[0] <= day - D(days=40)] == [x for x in before if x[0] <= day - D(days=40)]  # past payments never change
    assert sum(a for _, a in after) > sum(a for _, a in before)
    assert inv.expected_total == Decimal("18000.00")
    inv_s.record(actor=p["kofi"], inv=inv, kind="reversal", data={"activity_id": str(act.id), "note": "wrong"})
    inv.refresh_from_db()
    assert [(x.date, x.amount) for x in inv_s.payments_of(inv)] == before and inv.expected_total == Decimal("12000.00")


@pytest.mark.django_db
def test_a_typed_payment_and_a_typed_total_move_in_proportion_and_undo_to_the_cent(fund):
    p, e, bank, _ = fund
    inv = _deposit(p, e, bank, payout_amount="105.00")
    assert {x.amount for x in inv_s.payments_of(inv) if x.full} == {Decimal("105.00")}
    act = inv_s.record(actor=p["kofi"], inv=inv, kind="top_up", data={"amount": "12000", "account_id": str(bank.id), "date": str(TODAY)})
    inv.refresh_from_db()
    assert {x.amount for x in inv_s.payments_of(inv) if x.full and x.date > TODAY + D(days=31)} == {Decimal("210.00")}
    inv_s.record(actor=p["kofi"], inv=inv, kind="reversal", data={"activity_id": str(act.id), "note": "wrong"})
    inv.refresh_from_db()
    assert {x.amount for x in inv_s.payments_of(inv) if x.full} == {Decimal("105.00")}
    bill = _make(p, e, bank, kind="tbill", term_days=182, expected_total="311000")
    a2 = inv_s.record(actor=p["kofi"], inv=bill, kind="top_up", data={"amount": "1000", "account_id": str(bank.id), "date": str(TODAY)})
    bill.refresh_from_db()
    assert bill.expected_total == Decimal("312037.40")
    inv_s.record(actor=p["kofi"], inv=bill, kind="reversal", data={"activity_id": str(a2.id), "note": "wrong"})
    bill.refresh_from_db()
    assert bill.expected_total == Decimal("311000.00")


@pytest.mark.django_db
def test_after_a_full_withdrawal_nothing_is_expected_and_no_negative_interest_shows(fund):
    p, e, bank, _ = fund
    inv = _make(p, e, bank, kind="fixed_deposit", term_days=365, amount="1000", return_value="10")
    inv_s.record(actor=p["kofi"], inv=inv, kind="withdrawal", data={"amount": "1000", "account_id": str(bank.id), "date": str(TODAY)})
    inv.refresh_from_db()
    assert inv.expected_total in (None, Decimal("0.00"))
    fig = inv_s.figures(inv)
    assert Decimal(fig["total_interest"]) >= 0


@pytest.mark.django_db
def test_a_percent_in_total_top_up_earns_the_same_percent_in_proportion_to_the_days_left(fund):
    p, e, bank, _ = fund
    inv = _make(p, e, bank, kind="tbill", term_days=100, return_kind="percent_total", return_value="10", amount="1000")
    assert inv.expected_total == Decimal("1100.00")
    inv_s.record(actor=p["kofi"], inv=inv, kind="top_up", data={"amount": "1000", "account_id": str(bank.id), "date": str(TODAY)})
    inv.refresh_from_db()
    assert inv.expected_total == Decimal("2200.00")  # added on the first day: the whole 10% for the days left


@pytest.mark.django_db
def test_the_migration_fixes_only_old_deposits_that_still_hold_the_old_formula(fund):
    from importlib import import_module

    from django.apps import apps as live_apps
    mig = import_module("apps.departments.finance.migrations.0021_bills_and_bonds")
    p, e, bank, _ = fund
    old = _deposit(p, e, bank)
    type(old).objects.filter(pk=old.pk).update(expected_total=im.expected_total(amount=Decimal("12000"), return_kind="percent_year", return_value=Decimal("10"),
                                                                              start=old.invested_on, end=old.maturity_on))
    typed = _deposit(p, e, bank, name="Typed")
    type(typed).objects.filter(pk=typed.pk).update(expected_total=Decimal("12999.00"))
    mig.fix_old_figures(live_apps, None)
    old.refresh_from_db(); typed.refresh_from_db()
    assert old.expected_total == Decimal("12000.00") and typed.expected_total == Decimal("12999.00")


@pytest.mark.django_db
def test_a_note_only_save_never_fills_in_a_partly_set_list(fund):
    p, e, bank, _ = fund
    inv = _make(p, e, bank, investors=_both(p, nana={}, esi={}))
    inv.investors.filter(person_id=p["nana"].person_id).update(share=Decimal("50"))
    inv_s.update_investment(actor=p["kofi"], inv=inv, data={"notes": "hi", "investors": [{"person_id": str(p["nana"].person_id)}, {"person_id": str(p["esi"].person_id)}]})
    rows = {i.person_id: (i.share, i.amount) for i in inv.investors.all()}
    assert rows[p["nana"].person_id][0] == Decimal("50.0000") and rows[p["esi"].person_id] == (None, None)


# --- old records, typed figures and edges ---------------------------------------------------------------------------------


@pytest.mark.django_db
def test_paying_regularly_without_a_yearly_rate_keeps_its_regular_dates_and_typed_amount(fund):
    p, e, bank, _ = fund
    for amount in ("9.00", None):
        kw = {"payout_amount": amount} if amount else {}
        inv = _deposit(p, e, bank, return_kind="percent_total", return_value="10", **kw)
        assert inv_s.payments_of(inv) is None
        due = [x for x in inv_s._due(inv, until=TODAY + D(days=400)) if x.what == "payout"]
        assert len(due) >= 10 and {x.amount for x in due} == {Decimal(amount) if amount else None}


def _old_formula(inv, original):
    return im.expected_total(amount=original, return_kind=inv.return_kind, return_value=inv.return_value, start=im.interest_start(inv), end=inv.maturity_on)


def _as_3_0_0(inv, original, **fields):
    """The row as 3.0.0 saved it: the figure the old formula gave for the first amount, and nothing typed remembered."""
    type(inv).objects.filter(pk=inv.pk).update(expected_total=_old_formula(inv, original), typed_total=None, typed_total_at=None, typed_payout_base=None, **fields)
    inv.refresh_from_db()


def _migrate():
    from importlib import import_module

    from django.apps import apps as live_apps
    import_module("apps.departments.finance.migrations.0021_bills_and_bonds").fix_old_figures(live_apps, None)


@pytest.mark.django_db
def test_the_migration_moves_old_figures_with_their_top_ups_and_withdrawals_and_leaves_typed_ones(fund):
    p, e, bank, _ = fund
    pay = _deposit(p, e, bank, name="paying topped up")
    inv_s.record(actor=p["kofi"], inv=pay, kind="top_up", data={"amount": "6000", "account_id": str(bank.id), "date": str(TODAY - D(days=10))})
    pay.refresh_from_db(); _as_3_0_0(pay, Decimal("12000"), payout_amount=Decimal("105.00"))
    half = _deposit(p, e, bank, name="paying half withdrawn")
    inv_s.record(actor=p["kofi"], inv=half, kind="withdrawal", data={"amount": "6000", "account_id": str(bank.id), "date": str(TODAY - D(days=10))})
    half.refresh_from_db(); _as_3_0_0(half, Decimal("12000"), payout_amount=Decimal("105.00"))
    bills = {}
    for name, kw in (("bill", {}), ("total", {"return_kind": "percent_total"})):
        b = _make(p, e, bank, kind="tbill", name=name, term_days=182, amount="1000", **kw)
        inv_s.record(actor=p["kofi"], inv=b, kind="top_up", data={"amount": "1000", "account_id": str(bank.id), "date": str(TODAY)})
        b.refresh_from_db()
        live = b.expected_total
        _as_3_0_0(b, Decimal("1000"))
        bills[name] = (b, live)
    typed = _make(p, e, bank, kind="tbill", name="typed", term_days=182, amount="1000")
    inv_s.record(actor=p["kofi"], inv=typed, kind="top_up", data={"amount": "1000", "account_id": str(bank.id), "date": str(TODAY)})
    typed.refresh_from_db()
    type(typed).objects.filter(pk=typed.pk).update(expected_total=Decimal("2111.11"), typed_total=None)
    closed = _make(p, e, bank, kind="tbill", name="closed", term_days=182, amount="1000")
    _as_3_0_0(closed, Decimal("1000"))
    type(closed).objects.filter(pk=closed.pk).update(status="closed")
    closed.refresh_from_db(); closed_total = closed.expected_total
    _migrate()
    for x in (pay, half, typed, closed, *[b for b, _ in bills.values()]):
        x.refresh_from_db()
    assert pay.expected_total == Decimal("18000.00") and pay.typed_payout_base == Decimal("18000.00")
    assert half.expected_total == Decimal("6000.00") and half.typed_payout_base == Decimal("6000.00")
    for b, live in bills.values():
        assert b.expected_total == live and b.typed_total is None
    assert typed.expected_total == Decimal("2111.11")
    assert closed.expected_total == closed_total
    # a never-typed old figure is not pinned as typed by the next record
    b = bills["bill"][0]
    inv_s.record(actor=p["kofi"], inv=b, kind="top_up", data={"amount": "500", "account_id": str(bank.id), "date": str(TODAY)})
    b.refresh_from_db()
    assert b.typed_total is None


@pytest.mark.django_db
def test_after_maturity_money_moves_the_expected_amount_by_itself_and_fees_are_not_interest(fund):
    p, e, bank, _ = fund
    inv = _make(p, e, bank, kind="tbill", term_days=90, amount="1000", invested_on=str(TODAY - D(days=100)))
    first = inv.expected_total
    inv_s.record(actor=p["kofi"], inv=inv, kind="top_up", data={"amount": "1000", "account_id": str(bank.id), "date": str(TODAY)})
    inv.refresh_from_db()
    assert inv.expected_total == first + Decimal("1000.00")  # past maturity: no interest on it
    interest = Decimal(inv_s.figures(inv)["total_interest"])
    inv_s.record(actor=p["kofi"], inv=inv, kind="fee", data={"amount": "10", "date": str(TODAY)})
    inv.refresh_from_db()
    assert Decimal(inv_s.figures(inv)["total_interest"]) == interest  # a fee is not interest


@pytest.mark.django_db
def test_a_typed_total_on_a_paying_deposit_moves_by_the_amount_and_undo_restores_it(fund):
    p, e, bank, _ = fund
    inv = _deposit(p, e, bank, expected_total="12050")
    act = inv_s.record(actor=p["kofi"], inv=inv, kind="top_up", data={"amount": "1000", "account_id": str(bank.id), "date": str(TODAY)})
    inv.refresh_from_db()
    assert inv.expected_total == Decimal("13050.00")
    inv_s.record(actor=p["kofi"], inv=inv, kind="reversal", data={"activity_id": str(act.id), "note": "wrong"})
    inv.refresh_from_db()
    assert inv.expected_total == Decimal("12050.00")


@pytest.mark.django_db
def test_the_shown_payment_is_the_next_one_from_the_schedule_and_the_typed_one_is_kept_for_edit(fund):
    p, e, bank, _ = fund
    inv = _deposit(p, e, bank, payout_amount="105.00")
    inv_s.record(actor=p["kofi"], inv=inv, kind="top_up", data={"amount": "12000", "account_id": str(bank.id), "date": str(TODAY)})
    inv.refresh_from_db()
    nxt = next(x for x in inv_s.payments_of(inv) if x.date >= TODAY)
    det = inv_s.detail(inv, inv_s.rights(p["kofi"], inv), p["kofi"])
    assert det["payout_amount"] == str(nxt.amount) and det["typed_payout_amount"] == "105.00"


@pytest.mark.django_db
@pytest.mark.parametrize("typed", [None, "8.00"])
def test_an_older_app_saving_a_note_never_turns_the_shown_payment_into_a_typed_one(fund, typed):
    p, e, bank, cash = fund
    inv = _deposit(p, e, bank, **({"payout_amount": typed} if typed else {}))
    inv_s.record(actor=p["kofi"], inv=inv, kind="top_up", data={"amount": "6000", "date": str(TODAY), "account_id": str(bank.id)})
    inv.refresh_from_db()
    shown = inv_s._next_payment(inv)
    assert shown != inv.payout_amount  # what 3.0.0 is shown, and sends back
    before = [(x.date, x.amount) for x in inv_s.payments_of(inv)]
    saved = inv_s.update_investment(actor=p["kofi"], inv=inv, data={"notes": "Bank rang", "payout_amount": str(shown)})
    assert saved.notes == "Bank rang" and saved.payout_amount == inv.payout_amount and saved.typed_payout_base == inv.typed_payout_base
    assert [(x.date, x.amount) for x in inv_s.payments_of(saved)] == before
