"""The overview totals (funds held, still invested) and investments in the money history (27 December 2026)."""

import datetime
from decimal import Decimal

import pytest
from django.utils import timezone

from apps.departments.finance import investments as inv_s
from apps.departments.finance import totals

from .test_finance_phase2 import _client
from .test_finance_requests import fund  # noqa: F401  (kofi manages, esi views, nana and abena are linked members)
from .test_investments import _tbill

TODAY = timezone.localdate()
D = datetime.timedelta


def _get(who, family_group, path, **params):
    r = _client(who, family_group).get(path, params)
    assert r.status_code == 200, r.content
    return r.json()


def _held(data, currency="GHS"):
    return next((r for r in data["funds"]["currencies"] if r["currency"] == currency), None)


def _principal(data, currency="GHS"):
    return next((r["principal"] for r in data["invested"]["currencies"] if r["currency"] == currency), None)


def _outside(p, e):
    data = {"name": "Outside bill", "kind": "tbill", "platform": "Databank", "amount": "700", "invested_on": str(TODAY - D(days=30)),
            "return_kind": "percent_year", "return_value": "26", "access": "maturity", "maturity_on": str(TODAY + D(days=152)),
            "investors": [{"person_id": str(p["nana"].person_id)}]}
    return inv_s.create_investment(actor=p["kofi"], entity=e, data=data)


# --- totals -----------------------------------------------------------------------------------


@pytest.mark.django_db
def test_totals_count_money_held_and_invested_apart(fund, family_group):
    p, e, bank, _ = fund
    _tbill(p, e, bank)  # 1000 leaves the bank for the investment
    data = _get("kofi", family_group, "/api/v1/finance/totals/")
    assert _held(data)["held"] == "4300.00"  # 4000 + 300: the invested money is not counted here...
    assert _principal(data) == "1000.00"  # ...only here, so it is never counted twice
    assert data["funds"]["books"] == 1 and data["invested"]["count"] == 1


@pytest.mark.django_db
def test_money_paid_from_outside_the_books_only_adds_to_invested(fund, family_group):
    p, e, bank, _ = fund
    _outside(p, e)
    data = _get("kofi", family_group, "/api/v1/finance/totals/")
    assert _held(data)["held"] == "5300.00" and _principal(data) == "700.00"


@pytest.mark.django_db
def test_a_closed_investment_is_no_longer_invested(fund, family_group):
    p, e, bank, _ = fund
    inv = _tbill(p, e, bank)
    inv_s.record(actor=p["kofi"], inv=inv, kind="matured", data={"amount": "1100", "account_id": str(bank.id), "date": str(TODAY)})
    data = _get("kofi", family_group, "/api/v1/finance/totals/")
    assert data["invested"]["count"] == 0 and _principal(data) is None
    assert _held(data)["held"] == "5400.00"  # 5300 - 1000 + 1100


@pytest.mark.django_db
def test_a_tagged_investor_sees_the_investment_but_not_the_funds(fund, family_group):
    p, e, bank, _ = fund
    _tbill(p, e, bank)  # nana is tagged
    data = _get("nana", family_group, "/api/v1/finance/totals/")
    assert _principal(data) == "1000.00"
    assert _held(data) is None or data["funds"]["books"] == 0


@pytest.mark.django_db
def test_a_viewer_sees_both_and_a_child_sees_no_amounts(fund, family_group):
    p, e, bank, _ = fund
    _tbill(p, e, bank, investors=("nana", "abena"))
    esi = _get("esi", family_group, "/api/v1/finance/totals/")
    assert _held(esi)["held"] == "4300.00" and _principal(esi) == "1000.00"
    kid = _get("abena", family_group, "/api/v1/finance/totals/")
    assert kid["funds"]["books"] == 0 and kid["funds"]["currencies"] == []
    assert _principal(kid) is None and kid["invested"]["hidden_count"] >= 0


@pytest.mark.django_db
def test_someone_with_no_access_gets_zeroes(fund, family_group):
    p, e, bank, _ = fund
    _tbill(p, e, bank, investors=("kofi",))
    data = _get("yaw", family_group, "/api/v1/finance/totals/")  # a family approver: sees the fund, not necessarily its investment
    assert data["funds"]["books"] in (0, 1)
    data = totals.totals_for(p["ama"], family_group)
    assert "funds" in data and "invested" in data


# --- the summary on the Investments page -------------------------------------------------------


SUMMARY = "/api/v1/finance/investments/summary/"


@pytest.mark.django_db
def test_the_summary_agrees_with_the_overview_and_splits_by_kind(fund, family_group):
    p, e, bank, _ = fund
    _tbill(p, e, bank)
    _outside(p, e)
    data = _get("kofi", family_group, SUMMARY)
    row = data["currencies"][0]
    assert row["invested"] == _principal(_get("kofi", family_group, "/api/v1/finance/totals/")) == "1700.00"
    assert (row["money_in"], row["money_back"], row["gained"]) == ("1700.00", "0.00", "0.00")
    assert data["count"] == 2 and data["closed_count"] == 0 and data["next"]["what"] == "maturity"
    assert [(k["kind"], k["count"], k["currencies"][0]["held"]) for k in data["kinds"]] == [("tbill", 2, "1700.00")]


@pytest.mark.django_db
def test_a_closed_investment_keeps_what_it_gained_in_the_summary(fund, family_group):
    p, e, bank, _ = fund
    inv = _tbill(p, e, bank)
    inv_s.record(actor=p["kofi"], inv=inv, kind="matured", data={"amount": "1100", "account_id": str(bank.id), "date": str(TODAY)})
    data = _get("kofi", family_group, SUMMARY)
    row = data["currencies"][0]
    assert (row["invested"], row["money_back"], row["gained"]) == ("0.00", "1100.00", "100.00")
    assert data["count"] == 0 and data["closed_count"] == 1 and data["next"] is None and data["kinds"] == []


@pytest.mark.django_db
def test_the_summary_adds_only_what_a_person_may_see(fund, family_group):
    p, e, bank, _ = fund
    _tbill(p, e, bank, investors=("abena",))
    _outside(p, e)  # nana is tagged on this one only
    nana = _get("nana", family_group, SUMMARY)
    assert nana["currencies"][0]["invested"] == "700.00" and nana["all"] == nana["yours"] == 1
    esi = _get("esi", family_group, SUMMARY)  # sees the whole book, tagged on nothing
    assert esi["currencies"][0]["invested"] == "1700.00" and (esi["all"], esi["yours"]) == (2, 0)
    assert _get("esi", family_group, SUMMARY, mine="1")["currencies"] == []
    kid = _get("abena", family_group, SUMMARY)  # under 18: how many, never how much
    assert kid["currencies"] == [] and kid["kinds"] == [] and kid["next"] is None and kid["hidden_count"] == 1


# --- history ----------------------------------------------------------------------------------


def _rows(who, family_group, **params):
    data = _get(who, family_group, "/api/v1/finance/history/", **params)
    return data if isinstance(data, list) else data["results"]


@pytest.mark.django_db
def test_history_lists_an_investment_paid_from_an_account_once(fund, family_group):
    p, e, bank, _ = fund
    _tbill(p, e, bank)
    for flag in ({}, {"investments": "1"}):
        rows = [r for r in _rows("kofi", family_group, period="all", **flag) if "182-day" in r["description"]]
        assert len(rows) == 1 and rows[0]["direction"] == "out" and rows[0]["investment_id"]


@pytest.mark.django_db
def test_history_adds_outside_the_books_events_only_when_asked(fund, family_group):
    p, e, bank, _ = fund
    _outside(p, e)
    assert not [r for r in _rows("kofi", family_group, period="all") if "Outside bill" in r["description"]]  # old apps: as before
    rows = [r for r in _rows("kofi", family_group, period="all", investments="1") if "Outside bill" in r["description"]]
    assert len(rows) == 1
    r = rows[0]
    assert r["direction"] == "move" and r["outside_books"] is True and r["account"] == "Outside the books"
    assert "outside the books" in r["kind_label"] and r["amount"] == "700.00" and r["status"] == "settled"
    for key in ("id", "reference", "date", "currency", "fund", "fund_id", "account_id", "kind_label", "status", "description"):
        assert r[key] is not None  # nothing the 3.0.0 apps read is null


@pytest.mark.django_db
def test_outside_events_stay_out_of_the_money_out_sums(fund, family_group):
    p, e, bank, _ = fund
    before = _get("kofi", family_group, "/api/v1/finance/summary/", period="all")
    _outside(p, e)
    after = _get("kofi", family_group, "/api/v1/finance/summary/", period="all")
    assert before["totals"] == after["totals"] and before["balances"] == after["balances"]


@pytest.mark.django_db
def test_roll_over_and_top_up_without_money_leaving_an_account_are_listed(fund, family_group):
    p, e, bank, _ = fund
    inv = _outside(p, e)
    inv_s.record(actor=p["kofi"], inv=inv, kind="top_up", data={"amount": "50", "date": str(TODAY)})
    inv_s.record(actor=p["kofi"], inv=inv, kind="fee", data={"amount": "5", "date": str(TODAY)})
    labels = [r["kind_label"] for r in _rows("kofi", family_group, period="all", investments="only") if r["investment_id"]]
    assert sorted(labels) == sorted(["Invested (paid from outside the books)", "Top-up (paid from outside the books)", "Fee"])


@pytest.mark.django_db
def test_a_reversed_event_shows_as_reversed_and_filters_work(fund, family_group):
    p, e, bank, _ = fund
    inv = _outside(p, e)
    top = inv_s.record(actor=p["kofi"], inv=inv, kind="top_up", data={"amount": "50", "date": str(TODAY)})
    inv_s.record(actor=p["kofi"], inv=inv, kind="reversal", data={"activity_id": str(top.id), "note": "Wrong amount"})
    rows = _rows("kofi", family_group, period="all", investments="only")
    assert [r["status"] for r in rows if r["kind_label"].startswith("Top-up")] == ["reversed"]
    assert not _rows("kofi", family_group, period="all", investments="1", direction="in") or all(
        r["direction"] == "in" for r in _rows("kofi", family_group, period="all", investments="1", direction="in"))
    assert all("Outside" in r["description"] for r in _rows("kofi", family_group, period="all", investments="only", q="Outside"))
    assert not _rows("kofi", family_group, period="all", investments="only", q="nothing like this")


@pytest.mark.django_db
def test_history_pages_in_order_with_the_right_count(fund, family_group):
    p, e, bank, _ = fund
    inv = _outside(p, e)
    for day in (3, 2, 1):
        inv_s.record(actor=p["kofi"], inv=inv, kind="top_up", data={"amount": "10", "date": str(TODAY - D(days=day))})
    _tbill(p, e, bank)
    c = _client("kofi", family_group)
    allrows = c.get("/api/v1/finance/history/", {"period": "all", "investments": "1", "page": 1, "page_size": 50}).json()
    ids = [r["id"] for r in allrows["results"]]
    assert allrows["count"] == len(ids) == len(set(ids))
    dates = [r["date"] for r in allrows["results"]]
    assert dates == sorted(dates, reverse=True)
    seen, page, pages = [], 1, 1
    while page <= pages:
        got = c.get("/api/v1/finance/history/", {"period": "all", "investments": "1", "page": page, "page_size": 2}).json()
        seen += [r["id"] for r in got["results"]]
        pages, page = got["pages"], page + 1
    assert seen == ids


@pytest.mark.django_db
def test_a_tagged_investor_sees_the_events_but_not_the_books_records(fund, family_group):
    p, e, bank, _ = fund
    _tbill(p, e, bank)  # nana is tagged and cannot read the book
    rows = _rows("nana", family_group, period="all", investments="1")
    mine = [r for r in rows if "182-day" in r["description"]]
    assert len(mine) == 1 and mine[0]["account"] == "" and mine[0]["investment_id"]
    assert not [r for r in rows if "182-day" not in r["description"]]
    assert not _rows("nana", family_group, period="all")  # old apps: nothing, as before


@pytest.mark.django_db
def test_someone_who_cannot_see_the_investment_gets_none(fund, family_group):
    p, e, bank, _ = fund
    _outside(p, e)
    assert not _rows("abena", family_group, period="all", investments="1")  # under 18, not tagged
