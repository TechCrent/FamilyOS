import datetime

import pytest

from apps.departments.deals import closing, daily, moves, money, services
from apps.departments.deals.models import Deal
from apps.departments.finance.totals import totals_for
from apps.departments.places import registry, requests as pr
from apps.departments.places.models import PlaceRequest

from .helpers import assert_books_balance, cash, family_book, member, new_deal, role_balance


def test_a_partner_holding_the_money_is_one_investment_counted_once(family_group):
    ama = member("ama", family_group)
    book, bank = family_book(family_group, ama)
    deal = new_deal(ama, family_group, entity_id=str(book.id), account_id=str(bank.id), holder="partner", partners=[{"name": "Mr Boateng"}])
    moves.record(actor=ama, family_group=family_group, deal_id=deal.id, d={"kind": "put_in", "amount": "12000"})
    deal.refresh_from_db()
    assert deal.investment.kind == "business_stake" and deal.investment.capital == 12000
    assert role_balance(book, "deals_in_progress") == 0  # the money is the investment, not "in deals"
    t = totals_for(ama, family_group)
    assert t["invested"]["currencies"][0]["principal"] == "12000.00" and t["in_deals"] == []
    moves.record(actor=ama, family_group=family_group, deal_id=deal.id, d={"kind": "put_in", "amount": "1000"})
    assert totals_for(ama, family_group)["invested"]["count"] == 1  # still one investment
    moves.undo(actor=ama, family_group=family_group, deal_id=deal.id)
    moves.record(actor=ama, family_group=family_group, deal_id=deal.id, d={"kind": "money_back", "amount": "15000"})
    assert_books_balance(book)
    closing.propose(actor=ama, family_group=family_group, deal_id=deal.id)
    deal.refresh_from_db()
    assert deal.status == "closed" and deal.investment.status == "closed"
    assert cash(bank) == 103000


def test_totals_gain_new_fields_and_keep_the_old_ones(family_group):
    ama = member("ama", family_group)
    book, bank = family_book(family_group, ama)
    deal = new_deal(ama, family_group, entity_id=str(book.id), account_id=str(bank.id), partners=[{"name": "Mr B"}])
    before = set(totals_for(ama, family_group))
    assert {"funds", "invested", "debts", "note"} <= before
    p = deal.partners.get(ours=False)
    moves.record(actor=ama, family_group=family_group, deal_id=deal.id, d={"kind": "put_in", "amount": "12000"})
    moves.record(actor=ama, family_group=family_group, deal_id=deal.id, d={"kind": "put_in", "amount": "6000", "partner_id": str(p.id)})
    t = totals_for(ama, family_group)
    assert t["in_deals"][0]["amount"] == "18000.00" and t["held_for_partners"][0]["amount"] == "6000.00"
    assert t["funds"]["currencies"][0]["held"] == "88000.00"


def test_agreed_percentages_and_by_money(family_group):
    ama = member("ama", family_group)
    book, bank = family_book(family_group, ama)
    deal = new_deal(ama, family_group, entity_id=str(book.id), account_id=str(bank.id), profit_split="agreed",
                    our_percent="70", partners=[{"name": "A", "percent": "30"}])
    p = deal.partners.get(ours=False)
    moves.record(actor=ama, family_group=family_group, deal_id=deal.id, d={"kind": "put_in", "amount": "12000"})
    moves.record(actor=ama, family_group=family_group, deal_id=deal.id, d={"kind": "put_in", "amount": "6000", "partner_id": str(p.id)})
    moves.record(actor=ama, family_group=family_group, deal_id=deal.id, d={"kind": "money_back", "amount": "24000"})
    f = money.figures(Deal.objects.get(pk=deal.pk))
    assert [r["share"] for r in f["sides"] if r["ours"]] == ["4200.00"] and [r["share"] for r in f["sides"] if not r["ours"]] == ["1800.00"]
    with pytest.raises(Exception, match="add up to 100"):
        services.update_deal(actor=ama, deal=deal, d={"our_percent": "60"})
        money.check_agreed(Deal.objects.get(pk=deal.pk), "agreed")
    services.update_deal(actor=ama, deal=deal, d={"profit_split": "money"})
    f = money.figures(Deal.objects.get(pk=deal.pk))
    assert [r["share"] for r in f["sides"] if r["ours"]] == ["4000.00"]


def test_uneven_pennies_add_up_exactly(family_group):
    ama = member("ama", family_group)
    book, bank = family_book(family_group, ama)
    deal = new_deal(ama, family_group, entity_id=str(book.id), account_id=str(bank.id), profit_split="equal",
                    partners=[{"name": "A"}, {"name": "B"}])
    a, b = deal.partners.filter(ours=False).order_by("created_at")
    for part, amt in ((None, "100"), (a, "100"), (b, "100")):
        moves.record(actor=ama, family_group=family_group, deal_id=deal.id, d={"kind": "put_in", "amount": amt, **({"partner_id": str(part.id)} if part else {})})
    moves.record(actor=ama, family_group=family_group, deal_id=deal.id, d={"kind": "money_back", "amount": "400.01"})
    f = money.figures(Deal.objects.get(pk=deal.pk))
    assert sum(float(r["share"]) for r in f["sides"]) == pytest.approx(100.01)
    assert sorted(r["share"] for r in f["sides"]) == ["33.33", "33.34", "33.34"] or sorted(r["share"] for r in f["sides"]) == ["33.33", "33.33", "33.35"]


def test_deal_kind_is_known_to_requests_and_registry(family_group):
    ama = member("ama", family_group)
    deal = new_deal(ama, family_group)
    registry.load()
    assert "deal" in registry.kinds()
    probe = PlaceRequest(family_group=family_group, kind="close_deal", target_type="deal", target_id=deal.id)
    assert pr._place_of(probe) == ("deal", deal)
    assert pr.on_hold(probe) == ""


def test_a_deal_with_money_cannot_be_deleted_and_an_empty_one_can(family_group):
    from apps.departments.places import asking

    ama = member("ama", family_group)
    book, bank = family_book(family_group, ama)
    deal = new_deal(ama, family_group, entity_id=str(book.id), account_id=str(bank.id))
    moves.record(actor=ama, family_group=family_group, deal_id=deal.id, d={"kind": "put_in", "amount": "100"})
    opts = asking.options(actor=ama, family_group=family_group, kind="delete", target_type="deal", target_id=str(deal.id))
    assert opts["allowed"] is False and any("Money is still" in b for b in opts["blockers"])
    moves.undo(actor=ama, family_group=family_group, deal_id=deal.id)
    opts = asking.options(actor=ama, family_group=family_group, kind="delete", target_type="deal", target_id=str(deal.id))
    assert opts["allowed"] is True


def test_reminders_seven_days_before_the_day_then_every_three_days(family_group):
    from apps.platform.notifications.models import Notification

    ama = member("ama", family_group)
    end = datetime.date(2027, 3, 20)
    deal = new_deal(ama, family_group, ends_on=str(end))
    def told(day):
        daily.remind(day)
        return Notification.objects.filter(recipient=ama, source_object_type="Deal").count()
    assert told(end - datetime.timedelta(days=8)) == 0
    assert told(end - datetime.timedelta(days=7)) == 1
    assert told(end - datetime.timedelta(days=7)) == 1  # not twice in a day
    assert told(end - datetime.timedelta(days=3)) == 1
    assert told(end) == 2
    assert told(end + datetime.timedelta(days=1)) == 2
    assert told(end + datetime.timedelta(days=3)) == 3
    assert told(end + datetime.timedelta(days=6)) == 4


def test_copy_and_turn_into_business(family_group):
    ama = member("ama", family_group)
    deal = new_deal(ama, family_group, partners=[{"name": "A"}])
    again = services.copy(actor=ama, deal_id=deal.id, family_group=family_group)
    assert again.partners.count() == 2 and again.moves.count() == 0 and again.copied_from == deal.id
    out = services.to_business(actor=ama, deal_id=deal.id, family_group=family_group)
    assert out["business_id"]
    with pytest.raises(Exception):
        services.to_business(actor=ama, deal_id=deal.id, family_group=family_group)
