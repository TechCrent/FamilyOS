"""Who may act on money: one person never approves their own thing from two accounts, investment money is undone at the investment, a
personal book's records are changed only by its owner or whoever looks after a child's money."""

import datetime

import pytest
from django.utils import timezone

from apps.departments.finance import investments as inv_s
from apps.departments.finance import services as fin
from apps.departments.finance.models import AccountingPeriod, FinancialAccessGrant, PaymentRequest, Transaction
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.platform.identity.models import ConsoleOffice, Person, UserAccount

from .test_children_own_money import kojo, named  # noqa: F401
from .test_finance_phase2 import _assert_books_balance, _cat, _client, _grant_perm, people  # noqa: F401
from .test_finance_requests import fund  # noqa: F401  (kofi keeps; yaw and ama are family approvers; nana linked)
from .test_investments import _tbill

G = FinancialAccessGrant.AccessLevel
TODAY = timezone.localdate()
R = PaymentRequest.Status


def _console_of(account):
    """The console account whose steward is this family member: the same real person."""
    person = Person.objects.create(legal_name="Console Office", date_of_birth=datetime.date(1980, 1, 1))
    console = UserAccount.objects.create_user(username="console", password="CorrectHorseBattery1!", person=person, is_staff=True,
                                              is_console_holder=True)
    ConsoleOffice.objects.create(holder=console, steward=account.person)
    return console


# --- one person, one voice --------------------------------------------------------------------------------------


@pytest.mark.django_db
def test_a_loan_the_console_recorded_is_not_approved_by_its_holders_own_account(fund):
    p, e, bank, _ = fund
    console = _console_of(p["yaw"])
    fin.grant_access(account=p["admin"], entity=e, grantee=console, level=G.MANAGE)
    loan = fin.create_loan(actor=console, entity=e, direction="lent", counterparty="Esi", counterparty_person=p["esi"].person,
                           principal="100", term_months=3, first_due_on=TODAY + datetime.timedelta(days=30))
    assert loan.status == "application"
    with pytest.raises(PermissionDeniedError):
        fin.change_loan(actor=p["yaw"], loan=loan, action="approve")
    assert fin.change_loan(actor=p["ama"], loan=loan, action="approve").status == "approved"


@pytest.mark.django_db
def test_nobody_prepares_a_payment_when_they_are_the_only_approver(family_group):
    p = {n: _member_(n, family_group) for n in ("admin", "kofi", "yaw")}
    _grant_perm(p["admin"], family_group, fin.PERM_CREATE_COLLECTIVE)
    e = fin.create_financial_entity(account=p["admin"], family_group=family_group, name="Shop fund", entity_type="family_fund")
    bank = fin.add_account(actor=p["admin"], entity=e, name="Bank", currency="GHS", opening_balance="500", keeper=p["kofi"])
    fin.grant_access(account=p["admin"], entity=e, grantee=p["kofi"], level=G.MANAGE)
    fin.grant_access(account=p["admin"], entity=e, grantee=p["yaw"], level=G.MANAGE)
    fin.grant_access(account=p["admin"], entity=e, grantee=p["yaw"], level=G.APPROVE)
    console = _console_of(p["yaw"])
    fin.grant_access(account=p["admin"], entity=e, grantee=console, level=G.MANAGE)
    ask = dict(entity=e, kind="vendor", amount="10", from_account_id=bank.id, payee="X", description="Y", category_id=_cat(e, "Transport").id)
    with pytest.raises(ValidationPlatformError, match="nobody else"):
        fin.prepare_payment(actor=p["yaw"], **ask)
    with pytest.raises(ValidationPlatformError, match="nobody else"):  # the console is yaw's own voice
        fin.prepare_payment(actor=console, **ask)
    assert fin.prepare_payment(actor=p["kofi"], **ask).status == "pending_approval"  # yaw is another person


def _member_(name, family_group):
    from .test_finance_phase2 import _member

    return _member(name, family_group)


# --- investment money -------------------------------------------------------------------------------------------


@pytest.mark.django_db
def test_the_ordinary_reverse_is_refused_for_money_an_investment_made_and_the_investment_undoes_it(fund):
    p, e, bank, _ = fund
    inv = _tbill(p, e, bank)
    tx = Transaction.objects.get(source_type="investment", source_id=str(inv.id))
    assert fin.tx_actions(p["kofi"], tx)["reverse"] is False
    with pytest.raises(ValidationPlatformError, match="investment"):
        fin.change_transaction(actor=p["kofi"], tx=tx, action="reverse", reason="Oops")
    inv.refresh_from_db()
    assert inv.capital == 1000 and Transaction.objects.get(pk=tx.pk).status == "settled"
    _assert_books_balance(e)
    # a top-up can be undone from the investment itself, and then capital and the books agree
    inv_s.record(actor=p["kofi"], inv=inv, kind="top_up", data={"amount": "200", "account_id": str(bank.id), "date": str(TODAY)})
    top = inv.activity.get(kind="top_up")
    inv_s.record(actor=p["kofi"], inv=inv, kind="reversal", data={"activity_id": str(top.id), "note": "Typed twice"})
    inv.refresh_from_db()
    assert inv.capital == 1000 and inv.amount_invested == 1000
    _assert_books_balance(e)


# --- a personal book ---------------------------------------------------------------------------------------------


@pytest.mark.django_db
def test_only_the_owner_changes_records_in_a_personal_book(family_group, people):  # noqa: F811
    owner, helper = people["ama"], people["kofi"]
    book = fin.create_financial_entity(account=owner, family_group=family_group, name="Mine", entity_type="person")
    bank = fin.add_account(actor=owner, entity=book, name="Bank", currency="GHS", opening_balance="100")
    fin.grant_access(account=owner, entity=book, grantee=helper, level=G.MANAGE)
    tx = fin.record_transaction(actor=helper, entity=book, kind="expense", amount="10", date=TODAY, description="Snacks",
                                account_id=bank.id, category_id=book.ledger_accounts.filter(kind="expense").first().id)
    assert fin.tx_actions(helper, tx)["reverse"] is False and fin.tx_actions(helper, tx)["dispute"] is False
    for action in ("dispute", "reverse"):
        with pytest.raises(PermissionDeniedError):
            fin.change_transaction(actor=helper, tx=tx, action=action, reason="No")
    assert fin.tx_actions(owner, tx)["reverse"] is True
    fin.change_transaction(actor=owner, tx=tx, action="reverse", reason="My mistake")
    _assert_books_balance(book)


@pytest.mark.django_db
def test_whoever_looks_after_a_childs_money_does_what_the_owner_could(family_group, people, kojo, named):  # noqa: F811
    esi = people["esi"]
    c = _client("esi", family_group)
    made = c.post("/api/v1/finance/entities/", {"name": "Kojo's money", "entity_type": "person", "for_person_id": str(kojo.person_id)}, format="json").json()
    book = fin.FinancialEntity.objects.get(id=made["id"])
    a = fin.access_of(esi, book)
    assert a.guardian and a.approve and not a.owner
    bank = fin.add_account(actor=esi, entity=book, name="Wallet", currency="GHS", opening_balance="50")
    cat = book.ledger_accounts.filter(kind="expense").first()
    budget = fin.create_budget(actor=esi, entity=book, name="Term", starts_on=TODAY, ends_on=TODAY + datetime.timedelta(days=60),
                               lines=[{"category_id": cat.id, "amount": "20"}])
    assert fin.change_budget(actor=esi, budget=budget, action="activate").status == "active"  # the guardian drafted it and approves it
    tx = fin.record_transaction(actor=esi, entity=book, kind="expense", amount="5", date=TODAY, description="Pens", account_id=bank.id,
                                category_id=cat.id)
    fin.change_transaction(actor=esi, tx=tx, action="reverse", reason="Wrong child")
    _assert_books_balance(book)
    # the child's book can't be shared by the guardian: that stays the child's own choice
    with pytest.raises(PermissionDeniedError):
        fin.grant_access(account=esi, entity=book, grantee=people["kofi"], level=G.VIEW)


@pytest.mark.django_db
def test_a_budget_and_a_closed_month_need_a_second_person_not_a_second_account(fund):
    p, e, _bank, _ = fund
    console = _console_of(p["yaw"])
    fin.grant_access(account=p["admin"], entity=e, grantee=console, level=G.MANAGE)
    cat = e.ledger_accounts.filter(kind="expense").first()
    budget = fin.create_budget(actor=console, entity=e, name="Year", starts_on=TODAY, ends_on=TODAY + datetime.timedelta(days=60),
                               lines=[{"category_id": cat.id, "amount": "20"}])
    with pytest.raises(PermissionDeniedError):
        fin.change_budget(actor=p["yaw"], budget=budget, action="activate")
    assert fin.change_budget(actor=p["ama"], budget=budget, action="activate").status == "active"
    month = AccountingPeriod.objects.create(entity=e, starts_on=datetime.date(2020, 1, 1), ends_on=datetime.date(2020, 1, 31), status="closed",
                                            closed_by=console)
    with pytest.raises(PermissionDeniedError):
        fin.reopen_period(actor=p["yaw"], entity=e, period=month, reason="A late receipt")
    assert fin.reopen_period(actor=p["ama"], entity=e, period=month, reason="A late receipt").status == "open"
