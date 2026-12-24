"""Finance phase 5: all records, each record's history, and your money history."""

import datetime

import pytest
from django.utils import timezone

from apps.departments.finance import services as fin
from apps.departments.finance.models import FinancialAccessGrant, Transaction

from .test_finance_phase2 import _client
from .test_finance_requests import fund  # noqa: F401  (kofi keeps, esi second-keeps, yaw and ama approve, nana linked)

G = FinancialAccessGrant.AccessLevel
TODAY = timezone.localdate()


def _income_cat(e):
    return e.ledger_accounts.filter(kind="income").first()


def _lend(p, e, amount="300"):
    req = fin.request_money(actor=p["nana"], entity=e, amount=amount, description="School fees", is_loan=True)
    fin.decide_request(actor=p["yaw"], req=req, decision="approve")
    fin.release_request(actor=p["kofi"], req=req)
    req.refresh_from_db()
    return req


@pytest.mark.django_db
def test_all_records_filters_by_direction_month_person_and_pages(family_group, fund):
    p, e, bank, _ = fund
    last_month = (TODAY.replace(day=1) - datetime.timedelta(days=1))
    for i in range(3):
        fin.record_transaction(actor=p["kofi"], entity=e, kind="income", amount=f"{10 + i}", date=str(TODAY), description=f"Gift {i}",
                               account_id=bank.id, category_id=_income_cat(e).id, allow_duplicate=True)
    fin.record_transaction(actor=p["kofi"], entity=e, kind="income", amount="99", date=str(last_month), description="Old gift",
                           account_id=bank.id, category_id=_income_cat(e).id)
    req = _lend(p, e)
    c = _client("kofi", family_group)
    base = f"/api/v1/finance/entities/{e.id}/transactions/"

    ins = c.get(base, {"direction": "in", "month": TODAY.strftime("%Y-%m")}).json()
    assert {r["description"] for r in ins} >= {"Gift 0", "Gift 1", "Gift 2"} and all(r["direction"] == "in" for r in ins)
    assert "Old gift" not in {r["description"] for r in ins}
    outs = c.get(base, {"direction": "out"}).json()
    assert outs and all(r["direction"] == "out" for r in outs)
    assert req.transaction.reference in {r["reference"] for r in outs}

    # The borrower's own records: the loan paid to nana.
    nana = c.get(base, {"person": "nana"}).json()
    assert [r["reference"] for r in nana] == [req.transaction.reference]

    page1 = c.get(base, {"limit": 2}).json()
    page2 = c.get(base, {"limit": 2, "offset": 2}).json()
    assert len(page1) == 2 and page2 and not {r["id"] for r in page1} & {r["id"] for r in page2}
    assert c.get(base, {"month": "2026-13x"}).status_code == 400
    assert c.get(base, {"direction": "sideways"}).status_code == 400


@pytest.mark.django_db
def test_a_records_history_follows_it_from_the_request_to_the_repayment(family_group, fund):
    p, e, bank, _ = fund
    req = _lend(p, e)
    loan = req.loan
    rep = fin.report_repayment(actor=p["nana"], loan=loan, amount="50", date=str(TODAY), note="MoMo")
    fin.confirm_repayment(actor=p["kofi"], report=rep, account_id=bank.id)

    h = _client("kofi", family_group).get(f"/api/v1/finance/entities/{e.id}/transactions/{req.transaction.id}/history/").json()
    labels = [x["label"] for x in h]
    assert labels[:3] == ["Asked for", "Approved", "Released"]
    assert "Repayment reported" in labels
    assert all(x["summary"] for x in h) and h[0]["by"]

    # The request has the same history, for the person who asked.
    rh = _client("nana", family_group).get(f"/api/v1/finance/requests/{req.id}/").json()
    assert [x["label"] for x in rh][:3] == ["Asked for", "Approved", "Released"]


@pytest.mark.django_db
def test_under_18s_see_the_steps_but_no_details(family_group, fund):
    p, e, bank, _ = fund
    fin.grant_access(account=p["admin"], entity=e, grantee=p["abena"], level=G.VIEW)
    tx = fin.record_transaction(actor=p["kofi"], entity=e, kind="income", amount="40", date=str(TODAY), description="Gift",
                                account_id=bank.id, category_id=_income_cat(e).id)
    h = _client("abena", family_group).get(f"/api/v1/finance/entities/{e.id}/transactions/{tx.id}/history/").json()
    assert h and h[0]["label"] == "Recorded" and h[0]["summary"] is None
    rows = _client("abena", family_group).get(f"/api/v1/finance/entities/{e.id}/transactions/").json()
    assert rows and all(r["amount"] is None for r in rows)


@pytest.mark.django_db
def test_your_money_history_shows_money_to_you_and_from_you(family_group, fund):
    p, e, bank, _ = fund
    req = _lend(p, e)
    rep = fin.report_repayment(actor=p["nana"], loan=req.loan, amount="50", date=str(TODAY))
    fin.confirm_repayment(actor=p["kofi"], report=rep, account_id=bank.id)
    rows = _client("nana", family_group).get("/api/v1/finance/me/history/").json()
    by_kind = {r["kind_label"]: r for r in rows}
    assert by_kind["Loan paid out"]["direction"] == "in" and by_kind["Loan paid out"]["amount"] == "300.00"
    assert by_kind["Loan repayment"]["direction"] == "out" and by_kind["Loan repayment"]["amount"] == "50.00"
    assert all(r["fund"] == e.name for r in rows)
    # Other people's money isn't in it.
    assert _client("esi", family_group).get("/api/v1/finance/me/history/").json() == []
    assert Transaction.objects.filter(entity=e).count() > len(rows)


@pytest.mark.django_db
def test_other_peoples_request_history_needs_more_than_summary(family_group, fund):
    p, e, bank, _ = fund
    req = _lend(p, e)
    fin.grant_access(account=p["admin"], entity=e, grantee=p["abena"], level=G.VIEW)
    # esi keeps the fund (sees it); abena is under 18; a summary-only member can't see it either.
    assert _client("esi", family_group).get(f"/api/v1/finance/requests/{req.id}/").status_code == 200
    assert _client("abena", family_group).get(f"/api/v1/finance/requests/{req.id}/").status_code == 403


@pytest.mark.django_db
def test_person_filter_gives_no_hint_about_strangers(family_group, fund):
    p, e, bank, _ = fund
    c = _client("kofi", family_group)
    base = f"/api/v1/finance/entities/{e.id}/transactions/"
    assert c.get(base, {"person": "nobody-like-this"}).json() == []
    assert c.get(base, {"month": "2026-13"}).status_code == 400


@pytest.mark.django_db
def test_an_overdraft_opening_balance_counts_as_money_out(fund):
    p, e, bank, _ = fund
    od = fin.add_account(actor=p["admin"], entity=e, name="Overdrawn", currency="GHS", opening_balance="-50")
    from apps.departments.finance.views import tx_direction

    t = Transaction.objects.get(account=od, kind="opening_balance")
    assert tx_direction(t) == "out"
    assert Transaction.objects.filter(fin.direction_q("out", e), id=t.id).exists()
    assert not Transaction.objects.filter(fin.direction_q("in", e), id=t.id).exists()


@pytest.mark.django_db
def test_records_and_money_history_come_in_pages_of_ten(family_group, fund):
    """Page numbers: ten rows, the totals, a stable order."""
    p, e, bank, _ = fund
    for i in range(13):
        fin.record_transaction(actor=p["kofi"], entity=e, kind="income", amount=f"{10 + i}", date=str(TODAY), description=f"Gift {i}",
                               account_id=bank.id, category_id=_income_cat(e).id, allow_duplicate=True)
    c = _client("kofi", family_group)
    base = f"/api/v1/finance/entities/{e.id}/transactions/"
    total = Transaction.objects.filter(entity=e).count()
    one = c.get(base, {"page": 1}).json()
    two = c.get(base, {"page": 2}).json()
    assert one["count"] == total and one["pages"] == -(-total // 10) and len(one["results"]) == 10
    assert not {r["id"] for r in one["results"]} & {r["id"] for r in two["results"]}
    # Filters still apply, and the count is what matches.
    assert c.get(base, {"page": 1, "direction": "in", "q": "Gift"}).json()["count"] == 13
    # Without ?page= the old answer stays a plain list.
    assert isinstance(c.get(base).json(), list)

    # Under-18s get pages too, still with no amounts.
    fin.grant_access(account=p["admin"], entity=e, grantee=p["abena"], level=G.VIEW)
    minor = _client("abena", family_group).get(base, {"page": 1}).json()
    assert minor["results"] and all(r["amount"] is None for r in minor["results"])

    req = _lend(p, e)
    hist = _client("nana", family_group).get("/api/v1/finance/me/history/", {"page": 1}).json()
    assert hist["count"] == 1 and hist["results"][0]["reference"] == req.transaction.reference
