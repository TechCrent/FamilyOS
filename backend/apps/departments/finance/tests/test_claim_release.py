"""Any keeper of the fund releases an approved claim, from an account they keep. An approver releases money only if they are a keeper too
."""


import pytest
from django.db import connection
from django.utils import timezone

from apps.departments.finance import keepers, ledger
from apps.departments.finance import services as fin
from apps.departments.finance.models import ExpenseClaim, FinancialAccessGrant, FinancialAccount, Transaction
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.platform.notifications.models import Notification

from .test_finance_phase2 import _assert_books_balance, _client
from .test_keepers import _bal, _category, kept  # noqa: F401  (kofi keeps the bank, esi the cash; mary manages; yaw approves; nana views)

pytestmark = pytest.mark.django_db
C = ExpenseClaim.Status
G = FinancialAccessGrant.AccessLevel
TODAY = timezone.localdate()


def _claim(p, e, who="nana", by="yaw", amount="60", **kw):
    c = fin.submit_claim(actor=p[who], entity=e, category_id=_category(e, "expense").id, amount=amount, spent_on=TODAY, description="Taxi")
    return fin.review_claim(actor=p[by], claim=c, decision="approve", **kw)


def _release(p, who, claim, account=None, action="settle", **kw):
    return fin.change_payment(actor=p[who], payment=claim.payment, action=action, account_id=str(account.id) if account else None, **kw)


def _may(p, claim):
    claim.payment.refresh_from_db()
    return {n for n in p if fin.payment_rules.may(p[n], claim.payment, "settle")}


def _owed(e):
    return ledger.balances(e).get(ledger.system_account(e, "reimbursements_payable").id) or 0


def test_every_keeper_sees_it_and_the_first_to_release_pays_from_their_own(kept, family_group):  # noqa: F811
    p, e, bank, cash = kept
    claim = _claim(p, e)
    assert claim.status == C.AWAITING_PAYMENT and _owed(e) == 60
    assert _may(p, claim) == {"kofi", "esi"}
    for who, own in (("kofi", bank), ("esi", cash)):
        row = fin.my_finance(account=p[who], family_group=family_group)["payments_to_send"][0]
        assert row["waits_for_keeper"] and [a["id"] for a in row["release_from"]] == [str(own.id)] and row["payee"] == str(p["nana"].person)
        assert Notification.objects.filter(recipient=p[who], title__startswith="Ready to release: GHS 60").count() == 1
    _release(p, "esi", claim)  # the usual account is the bank; hers is the only one she can use
    claim.refresh_from_db()
    assert claim.status == C.REIMBURSED and _bal(cash) == 240 and _bal(bank) == 5000 and _owed(e) == 0
    assert claim.payment.transaction.account == cash
    assert not fin.my_finance(account=p["kofi"], family_group=family_group)["payments_to_send"]
    with pytest.raises(ValidationPlatformError, match="already released"):
        _release(p, "kofi", claim)
    assert _bal(bank) == 5000
    _assert_books_balance(e)


@pytest.mark.parametrize("who", ["yaw", "mary", "nana", "admin", "abena"])
def test_nobody_but_a_keeper_releases(kept, who):  # noqa: F811
    p, e, bank, cash = kept
    claim = _claim(p, e)
    for account in (None, bank, cash):
        with pytest.raises(PermissionDeniedError):
            _release(p, who, claim, account)
    with pytest.raises(PermissionDeniedError):
        _release(p, who, claim, action="initiate")
    assert Transaction.objects.filter(source_type="payment").count() == 0


def test_an_approver_who_keeps_an_account_releases_what_they_approved(kept):  # noqa: F811
    p, e, bank, cash = kept
    FinancialAccount.objects.filter(pk=bank.pk).update(keeper=p["yaw"])
    claim = _claim(p, e, pay_from_account_id=bank.id)  # as the 3.2.0 app sends it
    assert _may(p, claim) == {"yaw", "esi"}
    with pytest.raises(PermissionDeniedError):
        _release(p, "yaw", claim, cash)  # someone else keeps that one
    _release(p, "yaw", claim, bank)
    assert _bal(bank) == 4940 and _bal(cash) == 300


def test_a_keeper_releases_their_own_claim_once_someone_else_approved_it(kept):  # noqa: F811
    p, e, bank, _ = kept
    claim = _claim(p, e, who="kofi")
    assert not Notification.objects.filter(recipient=p["kofi"], title__startswith="Ready to release").exists()  # told it was approved
    pay = _release(p, "kofi", claim)
    assert pay.self_requested
    assert e.events.filter(summary__contains="paid to themselves").exists()
    other = _claim(p, e, who="kofi", amount="10")
    assert not _release(p, "esi", other).self_requested
    FinancialAccount.objects.filter(pk=bank.pk).update(keeper=p["yaw"])
    mine = fin.submit_claim(actor=p["mary"], entity=e, category_id=_category(e, "expense").id, amount="5", spent_on=TODAY, description="Pens")
    with pytest.raises(PermissionDeniedError):
        fin.review_claim(actor=p["mary"], claim=mine, decision="approve")


def test_with_two_accounts_the_keeper_chooses(kept):  # noqa: F811
    p, e, bank, cash = kept
    FinancialAccount.objects.filter(pk=cash.pk).update(keeper=p["kofi"])
    fin.set_default_account(actor=p["mary"], entity=e, account_id=str(cash.id))
    e.refresh_from_db()
    claim = _claim(p, e)
    _release(p, "kofi", claim, bank)
    assert _bal(bank) == 4940 and _bal(cash) == 300
    third = fin.add_account(actor=p["admin"], entity=e, name="mobile money", currency="GHS", opening_balance="100", keeper=p["esi"])
    fourth = fin.add_account(actor=p["admin"], entity=e, name="Tin", currency="GHS", opening_balance="100", keeper=p["esi"])
    claim = _claim(p, e, amount="20")
    with pytest.raises(ValidationPlatformError, match="Choose which"):
        _release(p, "esi", claim)
    _release(p, "esi", claim, fourth)
    assert _bal(third) == 100 and _bal(fourth) == 80


def test_a_place_in_a_multi_account_can_pay(kept):  # noqa: F811
    p, e, _, _ = kept
    keep = fin.add_account(actor=p["admin"], entity=e, name="Mary's Keep", account_type="multi", currency="GHS", keeper=p["mary"],
                           places=[{"name": "GCB", "account_type": "bank", "institution_name": "GCB", "opening_balance": "500"}, {"name": "Petra", "account_type": "other", "institution_name": "Petra", "opening_balance": "500"}])
    gcb = keep.places.get(name="GCB")
    claim = _claim(p, e)
    names = {a["name"] for a in fin.payment_rules.release_facts(p["mary"], claim.payment)["release_from"]}
    assert names == {"Mary's Keep, GCB", "Mary's Keep, Petra"}
    with pytest.raises(PermissionDeniedError):
        _release(p, "mary", claim, keep)
    _release(p, "mary", claim, gcb)
    assert _bal(gcb) == 440


def test_once_sent_only_that_keeper_finishes_it(kept):  # noqa: F811
    p, e, _, cash = kept
    claim = _claim(p, e)
    _release(p, "esi", claim, cash, action="initiate")
    assert _may(p, claim) == {"esi"}
    with pytest.raises(PermissionDeniedError):
        _release(p, "kofi", claim)
    fin.change_payment(actor=p["esi"], payment=claim.payment, action="fail", reason="Wrong number")
    assert _may(p, claim) == {"kofi", "esi"}
    _release(p, "kofi", claim)


def test_closed_frozen_and_other_currency_accounts_do_not_count(kept):  # noqa: F811
    p, e, bank, cash = kept
    FinancialAccount.objects.filter(pk=cash.pk).update(status="frozen")
    usd = fin.add_account(actor=p["admin"], entity=e, name="Dollars", currency="USD", keeper=p["esi"])
    claim = _claim(p, e)
    assert _may(p, claim) == {"kofi"}
    for account in (None, cash, usd):
        with pytest.raises(PermissionDeniedError):
            _release(p, "esi", claim, account)
    FinancialAccount.objects.filter(pk=bank.pk).update(is_archived=True)
    assert _may(p, claim) == set()


def test_a_fund_nobody_keeps_says_so(kept):  # noqa: F811
    p, e, _, _ = kept
    e.accounts.update(keeper=None)
    claim = _claim(p, e)
    assert Notification.objects.filter(recipient=p["mary"], title__startswith="Nobody can release").exists()
    with pytest.raises(PermissionDeniedError, match="Choose a keeper first"):
        _release(p, "mary", claim)


def test_a_recorder_for_a_relative_releases_from_that_account(kept):  # noqa: F811
    p, e, _, cash = kept
    keepers.set_held(actor=p["admin"], fa=cash, person=p["nana"].person, recorders=[p["admin"]], reason="Nana holds it")
    claim = _claim(p, e, who="mary")
    assert "admin" in _may(p, claim) and "nana" not in _may(p, claim)


def test_an_approved_claim_does_not_keep_an_account_open(kept):  # noqa: F811
    from apps.departments.finance import changes_checks

    p, e, bank, _ = kept
    fin.set_default_account(actor=p["mary"], entity=e, account_id=str(bank.id))
    _claim(p, e, pay_from_account_id=bank.id)
    assert not [w for w in changes_checks.blockers("account", bank) if "payment from it" in w]


def test_over_the_api_with_a_charge(kept, family_group):  # noqa: F811
    p, e, bank, _ = kept
    claim = _claim(p, e)
    url = f"/api/v1/finance/entities/{e.id}/payments/"
    row = next(r for r in _client("kofi", family_group).get(url).json() if r["id"] == str(claim.payment_id))
    assert row["waits_for_keeper"] and row["release_from"] == [{"id": str(bank.id), "name": "Bank"}]
    seen = next(r for r in _client("yaw", family_group).get(url).json() if r["id"] == str(claim.payment_id))
    assert seen["waits_for_keeper"] and seen["release_from"] == [] and "settle" not in seen["actions"]
    assert _client("yaw", family_group).post(f"{url}{claim.payment_id}/", {"action": "settle", "account_id": str(bank.id)}, format="json").status_code == 403
    done = _client("kofi", family_group).post(f"{url}{claim.payment_id}/", {"action": "settle", "account_id": str(bank.id), "charge": "1", "date": str(TODAY)}, format="json")
    assert done.status_code == 200, done.content
    assert _bal(bank) == 4939


# --- an approver and an account nobody keeps ---------------------------------------------------------------


@pytest.mark.parametrize("kind", ["expense", "transfer"])
def test_nobody_takes_money_from_an_account_nobody_keeps(kept, kind):  # noqa: F811
    p, e, bank, cash = kept
    e.accounts.update(keeper=None)
    fin.grant_access(account=p["admin"], entity=e, grantee=p["yaw"], level=G.MANAGE)
    kw = {"to_account_id": cash.id} if kind == "transfer" else {"category_id": _category(e, "expense").id}
    args = {"entity": e, "kind": kind, "amount": "10", "date": TODAY, "description": "x", "account_id": bank.id, **kw}
    with pytest.raises(PermissionDeniedError, match="Nobody keeps"):
        fin.record_transaction(actor=p["yaw"], **args)
    assert _bal(bank) == 5000 and _bal(cash) == 300 and not e.transactions.filter(kind=kind).exists()
    with pytest.raises(PermissionDeniedError, match="Nobody keeps"):  # nor a manager who approves nothing
        fin.record_transaction(actor=p["mary"], **args)
    with pytest.raises(PermissionDeniedError, match="Nobody keeps"):  # nor the console
        fin.record_transaction(actor=p["admin"], **args)
    assert _bal(bank) == 5000 and not e.transactions.filter(kind=kind).exists()
    fin.record_transaction(actor=p["yaw"], entity=e, kind="income", amount="10", date=TODAY, description="Gift", account_id=cash.id,
                           category_id=_category(e, "income").id)  # money coming in is not a release
    pay = fin.prepare_payment(actor=p["mary"], entity=e, kind="vendor", amount="9", from_account_id=bank.id, payee="ECG", description="Light",
                              category_id=_category(e, "expense").id)
    fin.decide_payment(actor=p["yaw"], payment=pay, decision="approved")
    pay.refresh_from_db()
    assert not fin.payment_rules.may(p["yaw"], pay, "settle")




def test_a_claimant_never_gives_one_of_the_approvals_on_their_own_claim(kept):  # noqa: F811
    p, e, bank, _ = kept
    FinancialAccessGrant.objects.create(entity=e, account=p["kofi"], access_level=G.APPROVE)
    claim = _claim(p, e, who="kofi")
    type(claim.payment).objects.filter(pk=claim.payment_id).update(status="pending_approval", required_approvals=2)
    claim.payment.refresh_from_db()
    assert not fin.payment_rules.may(p["kofi"], claim.payment, "approve")
    with pytest.raises(PermissionDeniedError, match="your own claim"):
        fin.decide_payment(actor=p["kofi"], payment=claim.payment, decision="approved")


def test_a_child_who_may_see_amounts_still_cannot_release(kept, monkeypatch):  # noqa: F811
    p, e, bank, _ = kept
    monkeypatch.setattr(fin, "child_sees_amounts", lambda *_: True)
    FinancialAccount.objects.filter(pk=bank.pk).update(keeper=p["abena"])
    claim = _claim(p, e)
    assert _may(p, claim) == {"esi"}
    assert not Notification.objects.filter(recipient=p["abena"], title__startswith="Ready to release").exists()


def test_keepers_without_an_account_in_its_currency_are_not_asked_and_the_managers_hear(kept):  # noqa: F811
    p, e, bank, cash = kept
    claim = _claim(p, e)
    Notification.objects.all().delete()
    e.accounts.update(status="frozen")
    fin.payment_rules.tell_keeper_to_send(claim.payment, p["yaw"])
    assert set(Notification.objects.values_list("recipient__username", "title").distinct()) and not Notification.objects.filter(title__startswith="Ready to release").exists()
    assert Notification.objects.filter(recipient=p["mary"], title__startswith="Nobody can release").exists()


def test_after_a_failed_send_the_one_who_releases_it_is_named(kept):  # noqa: F811
    p, e, _, cash = kept
    claim = _claim(p, e)
    _release(p, "esi", claim, cash, action="initiate")
    fin.change_payment(actor=p["esi"], payment=claim.payment, action="fail", reason="Wrong number")
    assert _release(p, "kofi", claim).executed_by == p["kofi"]


def test_nobody_adds_a_charge_to_an_account_nobody_keeps(kept):  # noqa: F811
    from apps.departments.finance import charges

    p, e, bank, _ = kept
    tx = fin.record_transaction(actor=p["kofi"], entity=e, kind="expense", amount="50", date=TODAY, description="Fuel", account_id=bank.id,
                                category_id=_category(e, "expense").id)
    FinancialAccount.objects.filter(pk=bank.pk).update(keeper=None)
    FinancialAccessGrant.objects.create(entity=e, account=p["yaw"], access_level=G.MANAGE)
    before = _bal(bank)
    for name in ("yaw", "mary"):  # an approver, then a manager
        with pytest.raises(PermissionDeniedError, match="Nobody keeps"):
            charges.change(actor=p[name], tx=tx, amount="5")
    assert _bal(bank) == before
    FinancialAccount.objects.filter(pk=bank.pk).update(keeper=p["mary"])
    charges.change(actor=p["mary"], tx=tx, amount="5")
    assert _bal(bank) == before - 5


@pytest.mark.skipif(connection.vendor != "postgresql", reason="Row locks only exist on Postgres.")
@pytest.mark.django_db(transaction=True)
def test_two_keepers_at_once_release_it_once(kept):  # noqa: F811
    import threading

    p, e, bank, cash = kept
    claim, results = _claim(p, e), []

    def release(who, account):
        try:
            _release(p, who, claim, account)
            results.append("ok")
        except ValidationPlatformError as err:
            results.append("told" if "already released" in str(err) else str(err))
        finally:
            connection.close()

    threads = [threading.Thread(target=release, args=a) for a in (("esi", cash), ("kofi", bank))]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert sorted(results) == ["ok", "told"] and Transaction.objects.filter(source_type="payment").count() == 1
    assert _bal(bank) + _bal(cash) == 5240
