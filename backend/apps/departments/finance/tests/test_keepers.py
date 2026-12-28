"""Each account has its own keeper: the table in §3, money waiting for a
keeper's yes, handovers, multi-accounts, and that nothing reaches an account without the keeper rule."""

import ast
import datetime
from decimal import Decimal
from pathlib import Path

import pytest
from django.utils import timezone

from apps.departments.finance import keepers, ledger
from apps.departments.finance import services as fin
from apps.departments.finance.models import DuePaymentNotice, FinancialAccessGrant, FinancialAccount, PaymentRequest, Transaction
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.platform.notifications.models import Notification

from .test_finance_phase2 import _assert_books_balance, _client, _grant_perm, _member
from .test_finance_roles import _child

G = FinancialAccessGrant.AccessLevel
S = Transaction.Status
TODAY = timezone.localdate()


@pytest.fixture
def kept(family_group):
    """admin assigns keepers; mary manages; kofi keeps the bank and esi the cash; yaw approves; nana only sees."""
    p = {n: _member(n, family_group) for n in ("admin", "mary", "kofi", "esi", "yaw", "nana")}
    p["abena"] = _child("abena", family_group)
    _grant_perm(p["admin"], family_group, fin.PERM_CREATE_COLLECTIVE)
    e = fin.create_financial_entity(account=p["admin"], family_group=family_group, name="Reunion fund", entity_type="family_fund")
    bank = fin.add_account(actor=p["admin"], entity=e, name="Bank", currency="GHS", opening_balance="5000", keeper=p["kofi"])
    cash = fin.add_account(actor=p["admin"], entity=e, name="Cash box", account_type="cash", currency="GHS", opening_balance="300", keeper=p["esi"])
    for who, level in (("mary", G.MANAGE), ("yaw", G.APPROVE), ("nana", G.VIEW)):
        fin.grant_access(account=p["admin"], entity=e, grantee=p[who], level=level)
    fin.set_default_account(actor=p["mary"], entity=e, account_id=str(bank.id))
    e.refresh_from_db()
    return p, e, bank, cash


def _category(e, kind):
    return e.ledger_accounts.filter(kind=kind, system_role="").order_by("code").first() or e.ledger_accounts.filter(kind=kind).first()


def _record(p, who, e, fa, kind="income", amount="100", **kw):
    if kind != "transfer":
        kw["category_id"] = _category(e, kind).id
    return fin.record_transaction(actor=p[who], entity=e, kind=kind, amount=amount, date=TODAY, description="Test money",
                                  account_id=fa.id, **kw)


def _bal(fa):
    return keepers.balance(FinancialAccount.objects.get(pk=fa.pk))


def _refused(fn, *a, **kw):
    with pytest.raises(PermissionDeniedError):
        fn(*a, **kw)


# --- who can do what (§3) ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_everyone_with_a_part_in_the_fund_sees_it_and_keeping_no_longer_manages(kept, family_group):
    p, e, _, _ = kept
    for who in ("mary", "kofi", "esi", "yaw", "nana"):
        assert fin.access_of(p[who], e).view, who
        assert e in fin.visible_entities(account=p[who], family_group=family_group), who
    assert [n for n in p if fin.access_of(p[n], e).manage] == ["admin", "mary"]
    assert [n for n in p if fin.access_of(p[n], e).keeper] == ["kofi", "esi"]


@pytest.mark.django_db
def test_only_managers_add_accounts_and_a_keeper_is_an_adult_of_the_family(kept):
    p, e, _, _ = kept
    fin.add_account(actor=p["mary"], entity=e, name="Susu", currency="GHS", keeper=p["esi"])
    for who in ("kofi", "yaw", "nana"):
        _refused(fin.add_account, actor=p[who], entity=e, name="Mine", currency="GHS", keeper=p[who])
    with pytest.raises(ValidationPlatformError):
        fin.add_account(actor=p["mary"], entity=e, name="Pocket", currency="GHS", keeper=p["abena"])


@pytest.mark.django_db
@pytest.mark.parametrize("kind", ["income", "expense"])
def test_recording_is_the_keepers_and_a_managers_waits(kept, kind):
    p, e, bank, _ = kept
    sign = 1 if kind == "income" else -1
    assert _record(p, "kofi", e, bank, kind).status == S.SETTLED
    assert _bal(bank) == 5000 + sign * 100
    tx = _record(p, "mary", e, bank, kind, amount="40")
    assert tx.status == S.AWAITING and tx.journal_id is None and _bal(bank) == 5000 + sign * 100
    assert Notification.objects.filter(recipient=p["kofi"], title__contains="recorded GHS 40").exists()
    for who in ("esi", "yaw", "nana"):
        _refused(_record, p, who, e, bank, kind)
    for who in ("mary", "esi", "yaw", "nana"):
        _refused(fin.change_transaction, actor=p[who], tx=tx, action="confirm")
    fin.change_transaction(actor=p["kofi"], tx=tx, action="confirm")
    assert _bal(bank) == 5000 + sign * 140
    with pytest.raises(ValidationPlatformError):
        fin.change_transaction(actor=p["kofi"], tx=tx, action="confirm")  # once only
    _assert_books_balance(e)


@pytest.mark.django_db
def test_moving_money_out_is_the_keepers_and_it_arrives_when_the_other_keeper_says_so(kept):
    p, e, bank, cash = kept
    for who in ("mary", "esi", "yaw", "nana"):
        _refused(_record, p, who, e, bank, "transfer", to_account_id=cash.id)
    tx = _record(p, "kofi", e, bank, "transfer", to_account_id=cash.id)
    assert tx.status == S.AWAITING and (_bal(bank), _bal(cash)) == (5000, 300)
    _refused(fin.change_transaction, actor=p["kofi"], tx=tx, action="confirm")  # the sender doesn't confirm it arrived
    fin.change_transaction(actor=p["esi"], tx=tx, action="confirm")
    assert (_bal(bank), _bal(cash)) == (4900, 400)
    tx.refresh_from_db()
    with pytest.raises((PermissionDeniedError, ValidationPlatformError)):
        fin.change_transaction(actor=p["kofi"], tx=tx, action="reverse", reason="Changed my mind")  # esi has it now
    _assert_books_balance(e)


@pytest.mark.django_db
def test_saying_no_needs_a_reason_and_whoever_recorded_it_can_take_it_back(kept):
    p, e, bank, _ = kept
    tx = _record(p, "mary", e, bank)
    with pytest.raises(ValidationPlatformError):
        fin.change_transaction(actor=p["kofi"], tx=tx, action="decline")
    fin.change_transaction(actor=p["kofi"], tx=tx, action="decline", reason="Nothing came")
    tx.refresh_from_db()
    assert tx.status == S.CANCELLED and _bal(bank) == 5000
    assert Notification.objects.filter(recipient=p["mary"], title__contains="didn't confirm").exists()
    again = _record(p, "mary", e, bank)
    _refused(fin.change_transaction, actor=p["esi"], tx=again, action="cancel", reason="x")
    fin.change_transaction(actor=p["mary"], tx=again, action="cancel", reason="Wrong amount")
    again.refresh_from_db()
    assert again.status == S.CANCELLED


@pytest.mark.django_db
def test_waiting_money_is_in_no_total(kept, family_group):
    p, e, bank, _ = kept
    c, base = _client("mary", family_group), f"/api/v1/finance/entities/{e.id}/"
    was = c.get(base).json()
    r = c.post(base + "transactions/", {"kind": "income", "account_id": str(bank.id), "amount": "70", "date": str(TODAY),
                                        "description": "Gift", "category_id": str(_category(e, "income").id)}, format="json")
    assert r.status_code == 201 and r.json()["status"] == "awaiting" and r.json()["waiting_for"]
    now = c.get(base).json()
    assert now["month"] == was["month"] and now["holders"] == was["holders"]
    assert now["counts"]["waiting_for_keepers"] == was["counts"]["waiting_for_keepers"] + 1
    mine = _client("kofi", family_group).get("/api/v1/finance/me/").json()
    assert [x["id"] for x in mine["to_confirm"]] == [r.json()["id"]] and mine["to_confirm"][0]["actions"]["confirm"]


@pytest.mark.django_db
def test_managers_choose_which_account_pays_and_only_its_keeper_releases(kept):
    p, e, bank, cash = kept
    req = fin.request_money(actor=p["nana"], entity=e, amount="50", description="Fees")
    fin.decide_request(actor=p["yaw"], req=req, decision="approve")
    _refused(fin.change_request_account, actor=p["kofi"], req=req, account_id=cash.id, reason="esi has more")  # not kofi's
    fin.change_request_account(actor=p["mary"], req=req, account_id=cash.id, reason="Cash is easier")
    for who in ("mary", "kofi", "yaw", "nana"):
        _refused(fin.release_request, actor=p[who], req=req)
    fin.release_request(actor=p["esi"], req=req)
    req.refresh_from_db()
    assert req.status == PaymentRequest.Status.RELEASED and _bal(cash) == 250 and _bal(bank) == 5000


@pytest.mark.django_db
def test_the_accounts_keeper_sends_a_payment(kept):
    p, e, bank, _ = kept
    pay = fin.prepare_payment(actor=p["mary"], entity=e, kind="vendor", amount="60", from_account_id=bank.id, payee="Caterer",
                              description="Lunch", category_id=_category(e, "expense").id)
    if pay.status == PaymentRequest.Status.PENDING_APPROVAL:
        fin.decide_payment(actor=p["yaw"], payment=pay, decision="approved")
    for who in ("mary", "esi", "yaw"):
        _refused(fin.change_payment, actor=p[who], payment=pay, action="settle")
    fin.change_payment(actor=p["kofi"], payment=pay, action="settle")
    assert _bal(bank) == 4940


@pytest.mark.django_db
def test_checking_against_a_statement_is_the_keepers(kept):
    p, _, bank, _ = kept
    for who in ("mary", "esi", "yaw"):
        _refused(fin.reconcile, actor=p[who], fin_account=bank, statement_date=TODAY, statement_balance="5000")
    fin.reconcile(actor=p["kofi"], fin_account=bank, statement_date=TODAY, statement_balance="5000")


@pytest.mark.django_db
def test_an_account_nobody_keeps_is_the_managers_but_releases_nothing(kept):
    p, e, _, _ = kept
    old = fin.add_account(actor=p["mary"], entity=e, name="Old account", currency="GHS", opening_balance="90")
    assert _record(p, "mary", e, old).status == S.SETTLED
    req = fin.request_money(actor=p["nana"], entity=e, amount="50", description="Fees")
    fin.change_request_account(actor=p["mary"], req=req, account_id=old.id, reason="Try the old one")
    fin.decide_request(actor=p["yaw"], req=req, decision="approve")
    _refused(fin.release_request, actor=p["mary"], req=req)


@pytest.mark.django_db
def test_a_keeper_records_investment_money_in_their_own_account_only(kept):
    from apps.departments.finance import investments as inv_s

    p, e, bank, cash = kept
    data = {"name": "T-bill", "kind": "tbill", "platform": "GCB", "amount": "500", "currency": "GHS", "invested_on": str(TODAY),
            "paid_from_id": str(bank.id), "investors": [{"person_id": str(p["nana"].person_id)}]}
    for who in ("mary", "esi", "yaw"):
        _refused(inv_s.create_investment, actor=p[who], entity=e, data=data)
    inv = inv_s.create_investment(actor=p["kofi"], entity=e, data=data)
    assert _bal(bank) == 4500
    payout = {"amount": "20", "date": str(TODAY), "account_id": str(cash.id)}
    _refused(inv_s.record, actor=p["kofi"], inv=inv, kind="payout", data=payout)
    act = inv_s.record(actor=p["esi"], inv=inv, kind="payout", data=payout)
    assert _bal(cash) == 320
    _refused(inv_s.record, actor=p["esi"], inv=inv, kind="valuation", data={"amount": "600", "date": str(TODAY)})  # a manager's
    for who in ("mary", "kofi"):
        _refused(inv_s.record, actor=p[who], inv=inv, kind="reversal", data={"activity_id": str(act.id), "note": "Wrong"})
    inv_s.record(actor=p["esi"], inv=inv, kind="reversal", data={"activity_id": str(act.id), "note": "Wrong"})
    assert _bal(cash) == 300


@pytest.mark.django_db
def test_a_keeper_cannot_take_money_back_out_of_an_account_nobody_keeps(kept):
    p, e, bank, _ = kept
    tin = fin.add_account(actor=p["admin"], entity=e, name="Old tin", currency="GHS")
    tx = _record(p, "kofi", e, bank, "transfer", to_account_id=tin.id)
    assert tx.status == S.SETTLED and _bal(tin) == 100
    with pytest.raises(ValidationPlatformError, match="Ask a manager"):
        fin.change_transaction(actor=p["kofi"], tx=tx, action="reverse", reason="Wrong tin")
    assert _bal(tin) == 100


# --- contributions ----------------------------------------------------------------------------------


@pytest.mark.django_db
def test_ive_paid_asks_the_keeper_of_the_account_it_went_to(kept):
    p, e, bank, cash = kept
    plan = fin.create_plan(actor=p["mary"], entity=e, name="Dues", amount="50", frequency="one_time", starts_on=TODAY,
                           contributors=[p["nana"].person, p["esi"].person], authority="Family meeting")
    due = plan.dues.get(contributor=p["nana"].person)
    notice = fin.notify_due_paid(actor=p["nana"], due=due, amount="20", account_id=cash.id)
    assert fin.due_notice_deciders(notice) == [p["esi"]]
    _refused(fin.decide_due_notice, actor=p["kofi"], notice=notice, decision="confirm")
    _refused(fin.decide_due_notice, actor=p["mary"], notice=notice, decision="confirm")
    fin.decide_due_notice(actor=p["esi"], notice=notice, decision="confirm")
    assert _bal(cash) == 320
    # A manager recording into someone else's account asks its keeper too.
    asked = fin.pay_due(actor=p["mary"], due=due, amount="10", account_id=bank.id)
    assert isinstance(asked, DuePaymentNotice) and _bal(bank) == 5000
    fin.decide_due_notice(actor=p["kofi"], notice=asked, decision="confirm")
    assert _bal(bank) == 5010
    # The keeper's own contribution, into their own account: an approver confirms it.
    own = fin.notify_due_paid(actor=p["esi"], due=plan.dues.get(contributor=p["esi"].person), amount="50", account_id=cash.id)
    _refused(fin.decide_due_notice, actor=p["esi"], notice=own, decision="confirm")
    fin.decide_due_notice(actor=p["yaw"], notice=own, decision="confirm")
    assert _bal(cash) == 370


# --- changing the keeper ----------------------------------------------------------------------------


@pytest.mark.django_db
def test_handing_over_happens_when_the_new_keeper_confirms(kept, family_group):
    p, e, bank, _ = kept
    first = bank.handovers.get()  # chosen when the account was added, so kofi was asked what's in it
    keepers.confirm_handover(actor=p["kofi"], row=first)
    _refused(keepers.hand_over, actor=p["mary"], fa=bank, to=p["nana"], reason="x")
    with pytest.raises(ValidationPlatformError):
        keepers.hand_over(actor=p["kofi"], fa=bank, to=p["nana"], reason="")
    with pytest.raises(ValidationPlatformError):
        keepers.hand_over(actor=p["kofi"], fa=bank, to=p["abena"], reason="Travelling")
    row = keepers.hand_over(actor=p["kofi"], fa=bank, to=p["nana"], reason="Travelling")
    bank.refresh_from_db()
    assert bank.keeper == p["kofi"]  # until nana says yes
    _refused(keepers.confirm_handover, actor=p["kofi"], row=row)
    with pytest.raises(ValidationPlatformError):
        keepers.confirm_handover(actor=p["nana"], row=row, counted={str(bank.id): "4900"})  # says nothing about what's different
    c = _client("nana", family_group)
    r = c.post(f"/api/v1/finance/handovers/{row.id}/", {"action": "confirm", "counted": {str(bank.id): "4900"}, "note": "100 short"}, format="json")
    assert r.status_code == 200 and r.json()["differs"]
    bank.refresh_from_db()
    assert bank.keeper == p["nana"] and _bal(bank) == 5000  # both figures kept, nothing corrected
    assert Notification.objects.filter(recipient=p["mary"], title__contains="different amount").exists()
    assert not fin.access_of(p["kofi"], e).view


@pytest.mark.django_db
def test_a_handover_can_be_refused_or_stopped(kept):
    p, _, bank, _ = kept
    keepers.confirm_handover(actor=p["kofi"], row=bank.handovers.get())
    row = keepers.hand_over(actor=p["kofi"], fa=bank, to=p["nana"], reason="Travelling")
    with pytest.raises(ValidationPlatformError):
        keepers.end_handover(actor=p["nana"], row=row)
    keepers.end_handover(actor=p["nana"], row=row, reason="I'm away too")
    keepers.end_handover(actor=p["kofi"], row=keepers.hand_over(actor=p["kofi"], fa=bank, to=p["esi"], reason="Travelling"))
    bank.refresh_from_db()
    assert bank.keeper == p["kofi"]


@pytest.mark.django_db
def test_changing_a_keeper_is_at_once_and_only_for_who_assigns_roles(kept, family_group):
    p, _, bank, _ = kept
    for who in ("mary", "kofi", "esi", "yaw"):
        _refused(keepers.change_keeper, actor=p[who], fa=bank, to=p["nana"], reason="x")
    waiting = _record(p, "mary", bank.entity, bank)
    row = keepers.change_keeper(actor=p["admin"], fa=bank, to=p["nana"], reason="Kofi moved away")
    bank.refresh_from_db()
    assert bank.keeper == p["nana"] and row.status == "waiting" and row.immediate
    _refused(fin.change_transaction, actor=p["kofi"], tx=waiting, action="confirm")
    fin.change_transaction(actor=p["nana"], tx=waiting, action="confirm")  # what waited goes to the new keeper


@pytest.mark.django_db
def test_someone_outside_cannot_reach_an_account_by_its_id(kept, family_group):
    p, _, bank, _ = kept
    _member("stranger", family_group)
    c = _client("stranger", family_group)
    for path, body in (("keeper/", {"to_id": str(p["nana"].id), "reason": "x"}), ("hand-over/", {"to_id": str(p["nana"].id), "reason": "x"}),
                       ("places/", {"account_type": "cash"}), ("make-multi/", {})):
        assert c.post(f"/api/v1/finance/accounts/{bank.id}/{path}", body, format="json").status_code in (403, 404), path
    assert c.get(f"/api/v1/finance/accounts/{bank.id}/hand-over/").status_code in (403, 404)
    row = bank.handovers.get()
    assert c.post(f"/api/v1/finance/handovers/{row.id}/", {"action": "confirm"}, format="json").status_code in (403, 404)


# --- multi-accounts ---------------------------------------------------------------------------------


@pytest.fixture
def multi(kept):
    p, e, bank, _ = kept
    fa = fin.add_account(actor=p["mary"], entity=e, name="Esi's account", account_type="multi", currency="GHS", keeper=p["esi"], places=[
        {"account_type": "cash", "opening_balance": "100"}, {"account_type": "bank", "name": "GCB", "opening_balance": "200"},
        {"account_type": "other", "institution_name": "Pocket App"}])
    return p, e, bank, fa


@pytest.mark.django_db
def test_a_multi_account_is_one_line_and_its_places_total(multi, family_group):
    p, e, bank, fa = multi
    assert _bal(fa) == 300 and fa.ledger_account_id is None and {x.name for x in keepers.places_of(fa)} == {"Cash", "GCB", "Pocket App"}
    book = _client("mary", family_group).get(f"/api/v1/finance/entities/{e.id}/").json()
    line = next(a for a in book["accounts"] if a["id"] == str(fa.id))
    assert len(book["accounts"]) == 3 and line["balance"] == "300.00" and len(line["places"]) == 3
    held = {h["name"]: h["totals"] for h in book["holders"]}
    assert sorted(t[0]["amount"] for t in held.values()) == ["5000.00", "600.00"]  # esi: 300 in cash and 300 here
    _assert_books_balance(e)


@pytest.mark.django_db
def test_money_goes_to_a_place_never_the_multi_account(multi):
    p, e, _, fa = multi
    with pytest.raises(ValidationPlatformError, match="Choose where"):
        _record(p, "esi", e, fa)
    cash, gcb = (next(x for x in keepers.places_of(fa) if x.name == n) for n in ("Cash", "GCB"))
    assert _record(p, "esi", e, gcb, "transfer", amount="50", to_account_id=cash.id).status == S.SETTLED  # between your own places
    assert (_bal(cash), _bal(gcb), _bal(fa)) == (150, 150, 300)
    req = fin.request_money(actor=p["nana"], entity=e, amount="30", description="Fees")
    fin.change_request_account(actor=p["mary"], req=req, account_id=fa.id, reason="Esi pays")
    fin.decide_request(actor=p["yaw"], req=req, decision="approve")
    with pytest.raises(ValidationPlatformError):
        fin.release_request(actor=p["esi"], req=req)
    fin.release_request(actor=p["esi"], req=req, account_id=cash.id)
    assert _bal(cash) == 120
    _assert_books_balance(e)


@pytest.mark.django_db
def test_places_are_the_keepers_and_move_with_the_account(multi):
    p, e, _, fa = multi
    _refused(keepers.add_place, actor=p["mary"], fa=fa, data={"account_type": "mobile_money"})
    with pytest.raises(ValidationPlatformError):
        keepers.add_place(actor=p["esi"], fa=fa, data={"account_type": "other"})  # other needs a name
    with pytest.raises(ValidationPlatformError):
        keepers.add_place(actor=p["esi"], fa=fa, data={"account_type": "multi"})  # one level only
    place = keepers.add_place(actor=p["esi"], fa=fa, data={"account_type": "mobile_money"})
    _refused(fin.update_account, actor=p["mary"], fin_account=place, changes={"name": "x"})
    fin.update_account(actor=p["esi"], fin_account=place, changes={"status": "closed"})
    with pytest.raises(ValidationPlatformError):
        fin.update_account(actor=p["esi"], fin_account=next(x for x in keepers.places_of(fa) if x.name == "Cash"), changes={"status": "closed"})
    with pytest.raises(ValidationPlatformError):
        keepers.change_keeper(actor=p["admin"], fa=place, to=p["kofi"], reason="x")  # the whole account moves, not a place
    keepers.change_keeper(actor=p["admin"], fa=fa, to=p["kofi"], reason="Esi is away")
    assert set(FinancialAccount.objects.filter(parent=fa).values_list("keeper", flat=True)) == {p["kofi"].id}


@pytest.mark.django_db
def test_an_ordinary_account_becomes_the_first_place(kept):
    p, e, bank, _ = kept
    keepers.confirm_handover(actor=p["kofi"], row=bank.handovers.get())
    _record(p, "kofi", e, bank)
    _refused(keepers.make_multi, actor=p["mary"], fa=bank)
    parent = keepers.make_multi(actor=p["kofi"], fa=bank, place_name="GCB")
    bank.refresh_from_db()
    e.refresh_from_db()
    assert bank.parent == parent and (parent.name, bank.name) == ("Bank", "GCB") and e.default_account == parent
    assert _bal(parent) == _bal(bank) == 5100 and bank.transactions.count() == Transaction.objects.filter(account=bank).count()
    assert [h.to_keeper for h in parent.handovers.all()] == [p["kofi"]] and not bank.handovers.exists()  # who has kept it stays with the account
    _assert_books_balance(e)


@pytest.mark.django_db
def test_a_personal_book_can_use_a_multi_account(kept, family_group):
    p, *_ = kept
    mine = fin.create_financial_entity(account=p["nana"], family_group=family_group, name="Nana's money", entity_type="person")
    fa = fin.add_account(actor=p["nana"], entity=mine, name="All of it", account_type="multi", currency="GHS",
                         places=[{"account_type": "cash", "opening_balance": "20"}, {"account_type": "mobile_money"}])
    assert _bal(fa) == Decimal(20) and fa.keeper is None
    assert _record(p, "nana", mine, keepers.places_of(fa)[0]).status == S.SETTLED
    with pytest.raises(ValidationPlatformError):
        fin.add_account(actor=p["nana"], entity=mine, name="x", currency="GHS", keeper=p["kofi"])


@pytest.mark.django_db
def test_a_new_accounts_first_keeper_took_it_from_nobody(kept):
    p, e, bank, _ = kept
    first = bank.handovers.get()
    assert first.from_keeper is None and first.to_keeper == p["kofi"] and first.immediate


# --- reminders and moving existing funds over ---------------------------------------------------------


@pytest.mark.django_db
def test_a_keeper_is_reminded_once_a_week(kept):
    p, e, bank, cash = kept
    for fa, who in ((bank, "kofi"), (cash, "esi")):
        keepers.confirm_handover(actor=p[who], row=fa.handovers.get())
    tx = _record(p, "mary", e, bank)
    assert keepers.remind() == 0
    Transaction.objects.filter(pk=tx.pk).update(created_at=timezone.now() - datetime.timedelta(days=8))
    assert (keepers.remind(), keepers.remind()) == (1, 0)


@pytest.mark.django_db
def test_existing_funds_move_over_without_changing_a_balance(kept):
    from importlib import import_module

    from django.apps import apps

    p, e, bank, cash = kept
    before = {fa.id: _bal(fa) for fa in (bank, cash)}
    FinancialAccount.objects.filter(entity=e).update(keeper=None)
    FinancialAccessGrant.objects.filter(entity=e, account=p["mary"]).delete()
    e.keeper, e.second_keeper = p["mary"], p["esi"]
    e.save()
    bare = fin.create_financial_entity(account=p["admin"], family_group=e.family_group, name="Old fund", entity_type="purpose_fund")
    lone = fin.add_account(actor=p["admin"], entity=bare, name="Tin", currency="GHS")
    import_module("apps.departments.finance.migrations.0019_move_keepers").move_keepers(apps, None)
    from apps.platform.common.request_cache import forget

    forget()
    for fa in (bank, cash, lone):
        fa.refresh_from_db()
    assert bank.keeper == cash.keeper == p["mary"] and lone.keeper is None
    assert fin.access_of(p["mary"], e).manage and fin.access_of(p["esi"], e).view and not fin.access_of(p["esi"], e).keeper
    assert {fa.id: _bal(fa) for fa in (bank, cash)} == before
    from apps.platform.notifications.models import Notification

    assert Notification.objects.filter(recipient=p["mary"], title="You now keep each account in " + e.name).count() == 1
    assert Notification.objects.filter(recipient=p["esi"], title=e.name + " has no second keeper now").count() == 1


# --- nothing gets round the rule ----------------------------------------------------------------------

GUARDS = {"require_move", "may_move", "holds", "_executor_check", "_due_notice_account", "_check_reversal"}
POSTS = {"ledger_for", "_post_tx", "_settle_payment_tx", "_cash_tx", "_record_due_payment"}
# Not money moving between people: what an account starts with, and a new account's first link to the books.
ALLOWED = {"add_account", "make_place", "set_opening_balance", "update_account",
           "convert_pending"}  # migration 0007 only


def test_every_posting_to_an_account_asks_whose_it_is():
    folder = Path(keepers.__file__).parent
    calls: dict[str, set] = {}
    for file in ("services.py", "investments.py", "recurring.py", "keepers.py"):
        for fn in ast.parse((folder / file).read_text(encoding="utf8")).body:
            if isinstance(fn, ast.FunctionDef):
                calls[fn.name] = {getattr(c.func, "attr", getattr(c.func, "id", "")) for c in ast.walk(fn) if isinstance(c, ast.Call)}
    unguarded, seen = [], set()

    def check(name, path):
        if name in seen or name in ALLOWED or calls[name] & GUARDS:
            return
        seen.add(name)
        above = [f for f, used in calls.items() if name in used and f != name]
        if not above:
            unguarded.append(" < ".join([*path, name]))
        for f in above:
            check(f, [*path, name])

    for name, used in calls.items():
        if used & POSTS:
            check(name, [])
    assert unguarded == []
    assert ledger.ledger_for  # the one door to an account's side of the books
