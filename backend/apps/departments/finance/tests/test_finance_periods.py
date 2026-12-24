"""Money over any period and any accounts, and history across every book you may read
(released money must show, and not just this month)."""

import pytest

from apps.departments.finance import services as fin

from .test_finance_phase2 import _client
from .test_finance_requests import fund  # noqa: F401


def _released(p, e):
    req = fin.request_money(actor=p["nana"], entity=e, amount="200", description="School fees")
    fin.decide_request(actor=p["yaw"], req=req, decision="approve")
    fin.release_request(actor=p["kofi"], req=req, reference="MoMo 1234")
    return req


@pytest.mark.django_db
def test_released_money_shows_in_history_for_the_keeper_and_in_the_summary(fund, family_group):
    p, e, bank, cash = fund
    _released(p, e)
    kofi = _client("kofi", family_group)
    rows = kofi.get("/api/v1/finance/history/?page=1").json()["results"]
    assert any(r["description"].startswith("School fees") and r["direction"] == "out" and r["fund"] == "Reunion fund" for r in rows)
    # Only to or from me: the keeper didn't receive it; Nana did.
    assert not any(r["description"].startswith("School fees") for r in kofi.get("/api/v1/finance/history/?page=1&mine=1").json()["results"])
    nana_rows = _client("nana", family_group).get("/api/v1/finance/me/history/?page=1").json()["results"]
    assert any(r["description"].startswith("School fees") for r in nana_rows)

    month = kofi.get(f"/api/v1/finance/entities/{e.id}/summary/").json()
    ghs = next(t for t in month["totals"] if t["currency"] == "GHS")
    assert ghs["out"] == "200.00" and month["period"]["label"].startswith("This month")
    # The bank paid it; the cash box didn't.
    assert next(t for t in kofi.get(f"/api/v1/finance/entities/{e.id}/summary/?accounts={bank.id}").json()["totals"])["out"] == "200.00"
    assert kofi.get(f"/api/v1/finance/entities/{e.id}/summary/?accounts={cash.id}").json()["totals"] == []
    # Last year: nothing. All time: the same 200 out (opening balances aren't money in).
    assert kofi.get(f"/api/v1/finance/entities/{e.id}/summary/?period=last_year").json()["totals"] == []
    assert next(t for t in kofi.get(f"/api/v1/finance/entities/{e.id}/summary/?period=all").json()["totals"])["in"] == "0"
    assert kofi.get(f"/api/v1/finance/entities/{e.id}/summary/?from=2026-12-31&to=2026-01-01").status_code == 400


@pytest.mark.django_db
def test_history_filters_and_children(fund, family_group):
    p, e, bank, _ = fund
    _released(p, e)
    kofi = _client("kofi", family_group)
    money_in = kofi.get("/api/v1/finance/history/?page=1&direction=in").json()["results"]
    assert money_in and not any(r["description"].startswith("School fees") for r in money_in)  # only the opening balances
    assert kofi.get(f"/api/v1/finance/history/?page=1&period=last_year").json()["results"] == []
    assert len(kofi.get(f"/api/v1/finance/history/?page=1&books={e.id}&accounts={bank.id}").json()["results"]) >= 1
    # A 12-year-old member sees that money moved, never how much; and can't ask for totals.
    abena = _client("abena", family_group)
    rows = abena.get("/api/v1/finance/history/?page=1").json()["results"]
    assert all(r["amount"] is None for r in rows)
    assert abena.get(f"/api/v1/finance/entities/{e.id}/summary/").status_code in (403, 404)
