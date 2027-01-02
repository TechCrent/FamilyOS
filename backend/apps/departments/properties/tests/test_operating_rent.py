"""Rent a business pays for a place it leases: two linked records, and neither side sees the other's book."""

import datetime
from decimal import Decimal

import pytest
from django.utils import timezone

from apps.departments.finance import area_money as am
from apps.departments.finance import area_money_records as rec
from apps.departments.finance import services as fin
from apps.departments.finance.models import Transaction
from apps.departments.properties import operating as op
from apps.departments.properties import operating_rent as rent
from apps.departments.properties import services as ps
from apps.departments.properties.models import RentPayment
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.platform.notifications.models import Notification

from .test_operating import TODAY, _client, _grant, _offer, w  # noqa: F401  (fixture)


@pytest.fixture
def lease(w):  # noqa: F811
    p, fg = w["p"], w["fg"]
    _grant(p["op"], fg, fin.PERM_CREATE_COLLECTIVE)
    _grant(p["admin"], fg, fin.PERM_CREATE_COLLECTIVE)
    ps.grant_access(account=p["admin"], prop=w["house"], grantee=p["esi"], actions=["finance", "view"], purpose="Rent")
    mine = am.set_book(actor=p["op"], family=fg, kind="business", area_id=w["shop"].id, create=True, name="Shop book")
    my_bank = fin.add_account(actor=p["op"], entity=mine, name="Shop bank", currency="GHS", opening_balance="5000", keeper=p["op"])
    theirs = am.set_book(actor=p["admin"], family=fg, kind="property", area_id=w["house"].id, create=True, name="House book")
    their_bank = fin.add_account(actor=p["admin"], entity=theirs, name="House bank", currency="GHS", opening_balance="100", keeper=p["admin"])
    a = _offer(w, component=w["cabin"], kind="lease", rent_amount="1200", rent_frequency="monthly", starts_on=TODAY - datetime.timedelta(days=40))
    op.accept(account=p["op"], agreement_id=a.id)
    a.refresh_from_db()
    return {**w, "a": a, "mine": mine, "my_bank": my_bank, "theirs": theirs, "their_bank": their_bank}


def _pay(L, who="op", amount="1200", **kw):
    return rent.pay(account=L["p"][who], agreement_id=L["a"].id, amount=amount, paid_on=kw.pop("paid_on", TODAY), account_id=kw.pop("account_id", L["my_bank"].id), **kw)


@pytest.mark.django_db
def test_the_business_pays_from_its_own_book_and_the_owner_verifies_then_records(lease):
    L, p = lease, lease["p"]
    pay = _pay(L)
    tx = Transaction.objects.get(id=pay.payer_transaction_id)
    assert (tx.entity_id, tx.kind, tx.source_type, tx.status, tx.category.name) == (L["mine"].id, "expense", "operator_rent", "settled", "Housing and rent")
    assert pay.status == "recorded" and pay.recorded_by_id == p["op"].id and not pay.finance_transaction_id
    assert "East Legon" in tx.description or "Rent" in tx.description
    assert Notification.objects.filter(recipient=p["esi"], title__icontains="Rent payment to verify").exists()
    with pytest.raises(PermissionDeniedError):
        ps.verify_payment(account=p["op"], payment=pay, accept=True)  # not for the business to say
    ps.verify_payment(account=p["esi"], payment=pay, accept=True)
    assert Notification.objects.filter(recipient=p["op"], title__icontains="was accepted").exists()
    owner_tx = rec.record_payment(actor=p["admin"], prop=L["house"], payment_id=pay.id, account_id=L["their_bank"].id)
    pay.refresh_from_db()
    assert owner_tx.entity_id == L["theirs"].id and pay.finance_transaction_id == owner_tx.id and pay.payer_transaction_id == tx.id
    assert owner_tx.id != tx.id and owner_tx.kind == "income"
    with pytest.raises(ValidationPlatformError, match="verified"):
        rent.undo(account=p["op"], agreement_id=L["a"].id, payment_id=pay.id, reason="Oops")  # too late
    tx.refresh_from_db()
    assert tx.status == "settled"


@pytest.mark.django_db
def test_neither_side_sees_the_others_book_account_or_record(lease):
    L, p, fg = lease, lease["p"], lease["fg"]
    pay = _pay(L)
    ps.verify_payment(account=p["esi"], payment=pay, accept=True)
    rec.record_payment(actor=p["admin"], prop=L["house"], payment_id=pay.id, account_id=L["their_bank"].id)
    pay.refresh_from_db()
    secrets = {"mine": [str(pay.payer_transaction_id), str(L["my_bank"].id), "Shop bank", "Shop book"],
               "theirs": [str(pay.finance_transaction_id), str(L["their_bank"].id), "House bank", "House book"]}
    base = f"/api/v1/properties/{L['house'].id}"
    owner_urls = [f"{base}/", f"{base}/operators/"]
    for who, hidden in (("esi", secrets["mine"]), ("admin", secrets["mine"])):
        c = _client(who, fg)
        for url in owner_urls:
            assert not any(h in c.get(url).content.decode() for h in hidden), (who, url)
    oc = _client("op", fg)
    for url in (f"{base}/", f"{base}/operators/", f"{base}/operators/{L['a'].id}/rent/", "/api/v1/properties/operated/"):
        text = oc.get(url).content.decode()
        assert not any(h in text for h in secrets["theirs"]), url
    d = oc.get(f"{base}/operators/{L['a'].id}/rent/").json()
    assert d["accounts"] == [{"id": str(L["my_bank"].id), "name": "Shop bank", "currency": "GHS"}]
    assert "balance" not in str(d) and all("in_finance" not in x for x in d["payments"])
    mine = oc.get(f"{base}/operators/{L['a'].id}/").content.decode() if False else oc.get(f"{base}/operators/").json()["agreements"][0]["rent"]
    assert mine["payments"][0]["my_record"] == "counted" and "in_finance" not in mine["payments"][0]
    owner_view = _client("admin", fg).get(f"{base}/operators/").json()["agreements"][0]["rent"]["payments"][0]
    assert owner_view["in_finance"] is True and "my_record" not in owner_view
    tenancy = oc.get(f"{base}/").json()["tenancies"][0]
    assert tenancy["payments"][0]["in_finance"] is False and tenancy["payments"][0]["verified_by"] == "the owner's side"
    assert all(c["payment_id"] is None for c in tenancy["charges"])
    admin_tenancy = _client("admin", fg).get(f"{base}/").json()["tenancies"][0]
    assert admin_tenancy["payments"][0]["recorded_by"] == "the operator" and admin_tenancy["payments"][0]["in_finance"] is True


@pytest.mark.django_db
def test_a_double_tap_pays_once(lease):
    L = lease
    _pay(L)
    with pytest.raises(ValidationPlatformError, match="just recorded"):
        _pay(L)
    assert RentPayment.objects.filter(tenancy=L["a"].tenancy).count() == 1
    assert Transaction.objects.filter(source_type="operator_rent").count() == 1
    charge = L["a"].tenancy.charges.first()
    _pay(L, amount="300", charge_id=str(charge.id))
    with pytest.raises(ValidationPlatformError, match="already recorded"):
        _pay(L, amount="301", charge_id=str(charge.id))


@pytest.mark.django_db
def test_who_may_pay_and_from_what(lease):
    L, p = lease, lease["p"]
    for who in ("staff", "esi", "stranger", "admin"):
        with pytest.raises(PermissionDeniedError):
            _pay(L, who=who)
    with pytest.raises(ValidationPlatformError, match="future"):
        _pay(L, paid_on=TODAY + datetime.timedelta(days=2))
    with pytest.raises(ValidationPlatformError, match="amount"):
        _pay(L, amount="0")
    with pytest.raises(ValidationPlatformError):
        _pay(L, account_id=L["their_bank"].id)  # the owner's account is not in the business's book
    assert Transaction.objects.filter(source_type="operator_rent").count() == 0
    assert op.operates_whole(p["op"], L["house"]) is False


@pytest.mark.django_db
def test_the_same_book_on_both_sides_is_refused(lease):
    L = lease
    L["house"].finance_entity_id = L["mine"].id
    L["house"].save(update_fields=["finance_entity_id"])
    with pytest.raises(ValidationPlatformError, match="same book, so there is nothing to pay"):
        _pay(L)
    assert rent.payable_accounts(L["p"]["op"], L["a"]) == []


@pytest.mark.django_db
def test_a_rejected_payment_can_be_taken_back_but_a_verified_one_cannot(lease):
    L, p = lease, lease["p"]
    pay = _pay(L)
    with pytest.raises(ValidationPlatformError, match="Say why"):
        rent.undo(account=p["op"], agreement_id=L["a"].id, payment_id=pay.id, reason="")
    with pytest.raises(PermissionDeniedError):
        rent.undo(account=p["staff"], agreement_id=L["a"].id, payment_id=pay.id, reason="x")
    ps.verify_payment(account=p["esi"], payment=pay, accept=False, note="Wrong amount")
    assert Notification.objects.filter(recipient=p["op"], title__icontains="not accepted: Wrong amount").exists()
    rent.undo(account=p["op"], agreement_id=L["a"].id, payment_id=pay.id, reason="Paid wrongly")
    tx = Transaction.objects.get(id=pay.payer_transaction_id)
    assert tx.status == "reversed"
    with pytest.raises(ValidationPlatformError, match="already taken back"):
        rent.undo(account=p["op"], agreement_id=L["a"].id, payment_id=pay.id, reason="again")
    again = _pay(L)  # a rejected one doesn't count as the double tap
    ps.verify_payment(account=p["esi"], payment=again, accept=True)
    with pytest.raises(ValidationPlatformError, match="already verified"):
        rent.undo(account=p["op"], agreement_id=L["a"].id, payment_id=again.id, reason="late")


@pytest.mark.django_db
def test_taking_the_record_back_before_the_owner_looks_stops_the_verification(lease):
    L, p = lease, lease["p"]
    pay = _pay(L)
    rent.undo(account=p["op"], agreement_id=L["a"].id, payment_id=pay.id, reason="Mistake")
    pay.refresh_from_db()
    assert pay.status == "rejected" and "Taken back" in pay.verify_note
    with pytest.raises(ValidationPlatformError, match="Already decided"):
        ps.verify_payment(account=p["esi"], payment=pay, accept=True)


@pytest.mark.django_db
def test_the_owner_undoing_in_its_book_never_touches_the_businesss(lease):
    L, p = lease, lease["p"]
    pay = _pay(L)
    ps.verify_payment(account=p["esi"], payment=pay, accept=True)
    owner_tx = rec.record_payment(actor=p["admin"], prop=L["house"], payment_id=pay.id, account_id=L["their_bank"].id)
    fin.change_transaction(actor=p["admin"], tx=owner_tx, action="reverse", reason="Wrong book")
    pay.refresh_from_db()
    assert Transaction.objects.get(id=pay.payer_transaction_id).status == "settled"
    assert pay.status == "verified"


@pytest.mark.django_db
def test_endpoints_for_rent(lease):
    L, fg = lease, lease["fg"]
    base = f"/api/v1/properties/{L['house'].id}/operators/{L['a'].id}/rent/"
    oc = _client("op", fg)
    assert _client("admin", fg).get(base).status_code == 403
    assert oc.post(base, {"amount": "1200", "paid_on": str(TODAY)}, format="json").status_code == 400  # which account?
    r = oc.post(base, {"amount": "1200", "paid_on": str(TODAY), "account_id": str(L["my_bank"].id)}, format="json")
    assert r.status_code == 201
    body = r.json()
    assert body["payment"]["status"] == "recorded" and body["payment"]["my_record"] == "counted" and body["payment"]["can_undo"] is True
    assert body["agreement"]["rent"]["statement"]["awaiting_verification"] == "1200.00"
    assert oc.post(base, {"amount": "1200", "paid_on": str(TODAY), "account_id": str(L["my_bank"].id)}, format="json").status_code == 400
    undo = oc.post(f"{base}{body['payment']['id']}/undo/", {"reason": "Mistake"}, format="json")
    assert undo.status_code == 200 and undo.json()["payment"]["status"] == "rejected"
    assert _client("staff", fg).post(f"{base}{body['payment']['id']}/undo/", {"reason": "x"}, format="json").status_code == 403


@pytest.mark.django_db
def test_a_deleted_business_cannot_pay_and_ending_keeps_the_payments(lease):
    L, p = lease, lease["p"]
    pay = _pay(L)
    L["shop"].is_archived = True
    L["shop"].save(update_fields=["is_archived"])
    with pytest.raises(PermissionDeniedError):
        _pay(L, amount="50")
    with pytest.raises(PermissionDeniedError):
        rent.undo(account=p["op"], agreement_id=L["a"].id, payment_id=pay.id, reason="x")
    op.end(account=p["admin"], agreement_id=L["a"].id, reason="Business closed")
    assert RentPayment.objects.filter(id=pay.id).exists() and L["a"].tenancy.payments.count() == 1
    assert Decimal(ps.statement(L["a"].tenancy)["awaiting_verification"]) == Decimal("1200")
