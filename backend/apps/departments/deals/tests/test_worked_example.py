"""The worked example, to the penny: ours 12,000 + partner 6,000, 24,000 back, equal split -> we get 15,000, they get 9,000,
income 3,000. The book balances after every step and every undo."""

from decimal import Decimal as D

import pytest

from apps.departments.deals import closing, moves, money, services
from apps.departments.deals.models import Deal
from apps.departments.finance import ledger

from .helpers import assert_books_balance, cash, family_book, member, new_deal, role_balance


@pytest.fixture
def setup(family_group):
    ama, kofi, esi, yaw = (member(n, family_group) for n in ("ama", "kofi", "esi", "yaw"))
    book, bank = family_book(family_group, ama)
    deal = new_deal(ama, family_group, entity_id=str(book.id), account_id=str(bank.id), profit_split="equal", loss_split="equal",
                    partners=[{"person_id": str(kofi.person_id)}])
    partner = deal.partners.get(person=kofi.person)
    services.answer_naming(actor=kofi, deal_id=deal.id, family_group=family_group, yes=True)
    return dict(ama=ama, kofi=kofi, esi=esi, yaw=yaw, book=book, bank=bank, deal=deal, partner=partner, fg=family_group)


def _rec(s, actor, kind, amount, partner=None):
    d = {"kind": kind, "amount": amount}
    if partner is not None:
        d["partner_id"] = str(partner.id)
    return moves.record(actor=actor, family_group=s["fg"], deal_id=s["deal"].id, d=d)


def _step(s):
    assert_books_balance(s["book"])


def test_the_worked_example(setup):
    s = setup
    ama, book, bank, deal = s["ama"], s["book"], s["bank"], s["deal"]
    _rec(s, ama, "put_in", "12000"); _step(s)
    _rec(s, ama, "put_in", "6000", s["partner"]); _step(s)
    assert cash(bank) == D("88000")
    assert role_balance(book, "deals_in_progress") == D("18000")
    assert role_balance(book, "held_for_partners") == D("6000")
    _rec(s, ama, "money_back", "24000"); _step(s)
    assert cash(bank) == D("112000")
    f = money.figures(Deal.objects.get(pk=deal.pk))
    ours = next(r for r in f["sides"] if r["ours"]); theirs = next(r for r in f["sides"] if not r["ours"])
    assert (ours["gets"], theirs["gets"], f["income"]) == ("15000.00", "9000.00", "3000.00")
    closing.propose(actor=ama, family_group=s["fg"], deal_id=deal.id)
    closing.confirm(actor=s["kofi"], family_group=s["fg"], deal_id=deal.id, d={})
    from apps.departments.places.models import PlaceRequest
    from apps.platform.approvals.services import record_decision
    req = PlaceRequest.objects.get(target_id=deal.id, kind="close_deal")
    assert s["ama"].id not in {a.id for a in __import__("apps.departments.places.requests", fromlist=["x"])._assignees(req.approval)}
    record_decision(request=req.approval, actor=s["esi"], decision="approve")
    deal.refresh_from_db()
    req.refresh_from_db()
    assert (req.status, req.note) == ("done", "")
    assert deal.status == "closing"
    _step(s)
    assert role_balance(book, "deals_in_progress") == 0
    assert role_balance(book, "held_for_partners") == D("9000")
    income = ledger.system_account(book, "investment_income") if False else book.ledger_accounts.get(code="4100")
    assert ledger.balances(book)[income.id] == D("3000")
    _rec(s, ama, "share_paid", "9000", s["partner"]); _step(s)
    deal.refresh_from_db()
    assert deal.status == "closed" and role_balance(book, "held_for_partners") == 0
    assert cash(bank) == D("103000")


def test_every_undo_balances_newest_first(setup):
    s = setup
    _rec(s, s["ama"], "put_in", "12000")
    _rec(s, s["ama"], "put_in", "6000", s["partner"])
    first = s["deal"].moves.order_by("seq").first()
    with pytest.raises(Exception, match="newest"):
        moves.undo(actor=s["ama"], family_group=s["fg"], deal_id=s["deal"].id, move_id=first.id)
    for _ in range(2):
        moves.undo(actor=s["ama"], family_group=s["fg"], deal_id=s["deal"].id); _step(s)
    assert role_balance(s["book"], "deals_in_progress") == 0 and cash(s["bank"]) == D("100000")
    assert role_balance(s["book"], "held_for_partners") == 0
    hist = [m.seq for m in moves.history(s["deal"])]
    assert hist == sorted(hist, reverse=True)


def test_a_loss_is_an_expense_and_partner_loss_leaves_held(setup):
    s = setup
    _rec(s, s["ama"], "put_in", "12000"); _rec(s, s["ama"], "put_in", "6000", s["partner"]); _rec(s, s["ama"], "money_back", "12000")
    f = money.figures(Deal.objects.get(pk=s["deal"].id))
    assert f["profit"] == "-6000.00" and f["income"] == "-3000.00"
    assert [r["gets"] for r in f["sides"]] == ["3000.00", "9000.00"] or sorted(r["gets"] for r in f["sides"]) == ["3000.00", "9000.00"]


def test_splits_by_money_and_agreed_and_pennies():
    assert money.split_amount(D("10.00"), [D(1), D(1), D(1)]) == [D("3.34"), D("3.33"), D("3.33")]
    assert sum(money.split_amount(D("0.01"), [D(1), D(1)]), D(0)) == D("0.01")
    assert money.split_amount(D("6000"), [D(12000), D(6000)]) == [D("4000.00"), D("2000.00")]
    assert money.split_amount(D("100"), [D(70), D(30)]) == [D("70.00"), D("30.00")]
    # a loss never takes more than a side put in
    assert money.split_amount(D("100"), [D(1), D(1)], caps=[D(10), None]) == [D("10.00"), D("90.00")]
