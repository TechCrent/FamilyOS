"""'Add to my book': a debt between two people as a loan in each one's own book."""

from decimal import Decimal

import pytest

from apps.departments.finance import debts as d
from apps.departments.finance import debts_book as book
from apps.departments.finance import debts_money as money
from apps.departments.finance import ledger
from apps.departments.finance import services as fin
from apps.departments.finance.models import JournalLine, Transaction
from apps.departments.finance.models_debts import PersonDebt
from apps.platform.common.exceptions import ValidationPlatformError

from .debts_helpers import folks, personal_book  # noqa: F401
from .test_finance_phase2 import _assert_books_balance

S = PersonDebt.Status


def agreed_debt(p, fg, amount="100", direction="lent"):
    debt = d.add_debt(actor=p["ama"], family_group=fg, direction=direction, person_id=str(p["kofi"].person_id), amount=amount,
                      currency="GHS", reason="Fees")
    return d.answer(actor=p["kofi"], family_group=fg, debt_id=debt.id, accept=True)


@pytest.mark.django_db
def test_add_to_my_book_posts_a_loan_not_income_once_per_side(folks, family_group):
    debt = agreed_debt(folks, family_group)
    ama_book, ama_wallet = personal_book(folks["ama"], family_group)
    kofi_book, kofi_wallet = personal_book(folks["kofi"], family_group)
    tx = book.add_to_my_book(actor=folks["ama"], family_group=family_group, debt_id=debt.id, account_id=ama_wallet.id)
    assert tx.kind == Transaction.Kind.LOAN_DISBURSEMENT and tx.entity == ama_book and tx.source_type == "debt"
    assert ledger.native_balance(ama_wallet) == Decimal("400.00")
    assert JournalLine.objects.get(ledger_account__system_role="loans_receivable", entry__entity=ama_book).debit == Decimal("100.00")
    with pytest.raises(ValidationPlatformError):
        book.add_to_my_book(actor=folks["ama"], family_group=family_group, debt_id=debt.id, account_id=ama_wallet.id)  # once
    tx2 = book.add_to_my_book(actor=folks["kofi"], family_group=family_group, debt_id=debt.id, account_id=kofi_wallet.id)
    assert tx2.kind == Transaction.Kind.LOAN_RECEIVED and ledger.native_balance(kofi_wallet) == Decimal("600.00")
    r = money.repay(actor=folks["ama"], family_group=family_group, debt_id=debt.id, amount="40")
    book.add_to_my_book(actor=folks["kofi"], family_group=family_group, debt_id=debt.id, account_id=kofi_wallet.id, repayment_id=r.id)
    book.add_to_my_book(actor=folks["ama"], family_group=family_group, debt_id=debt.id, account_id=ama_wallet.id, repayment_id=r.id)
    assert ledger.native_balance(kofi_wallet) == Decimal("560.00") and ledger.native_balance(ama_wallet) == Decimal("440.00")
    for b in (ama_book, kofi_book):
        _assert_books_balance(b)
        assert not b.transactions.filter(kind__in=[Transaction.Kind.INCOME, Transaction.Kind.EXPENSE]).exists()


@pytest.mark.django_db
def test_a_reversed_entry_may_be_added_again_and_only_the_owner_of_a_book_adds(folks, family_group):
    debt = agreed_debt(folks, family_group)
    _, wallet = personal_book(folks["ama"], family_group)
    _, other_wallet = personal_book(folks["esi"], family_group)
    tx = book.add_to_my_book(actor=folks["ama"], family_group=family_group, debt_id=debt.id, account_id=wallet.id)
    with pytest.raises(ValidationPlatformError):  # someone else's account is not theirs to use
        book.add_to_my_book(actor=folks["kofi"], family_group=family_group, debt_id=debt.id, account_id=wallet.id)
    fin.change_transaction(actor=folks["ama"], tx=tx, action="reverse", reason="Added by mistake")
    again = book.add_to_my_book(actor=folks["ama"], family_group=family_group, debt_id=debt.id, account_id=wallet.id)
    assert again.id != tx.id and ledger.native_balance(wallet) == Decimal("400.00")
    with pytest.raises(Exception):  # a stranger can't add a debt they aren't on
        book.add_to_my_book(actor=folks["esi"], family_group=family_group, debt_id=debt.id, account_id=other_wallet.id)


@pytest.mark.django_db
def test_forgiven_parts_and_waiting_ones_are_not_added(folks, family_group):
    debt = agreed_debt(folks, family_group)
    _, wallet = personal_book(folks["ama"], family_group)
    forgiven = money.forgive(actor=folks["ama"], family_group=family_group, debt_id=debt.id, amount="10")
    waiting = money.repay(actor=folks["kofi"], family_group=family_group, debt_id=debt.id, amount="10")
    for row in (forgiven, waiting):
        with pytest.raises(ValidationPlatformError):
            book.add_to_my_book(actor=folks["ama"], family_group=family_group, debt_id=debt.id, account_id=wallet.id, repayment_id=row.id)
    waiting_debt = d.add_debt(actor=folks["ama"], family_group=family_group, direction="lent", person_id=str(folks["esi"].person_id),
                              amount="5", currency="GHS", reason="x")
    with pytest.raises(ValidationPlatformError):
        book.add_to_my_book(actor=folks["ama"], family_group=family_group, debt_id=waiting_debt.id, account_id=wallet.id)


@pytest.mark.django_db
def test_the_screen_is_told_when_the_book_is_shared(folks, family_group):
    from apps.departments.finance import debts_view
    from apps.departments.finance.models import FinancialAccessGrant

    debt = agreed_debt(folks, family_group)
    ama_book, _ = personal_book(folks["ama"], family_group)
    assert debts_view.detail(debt, folks["ama"], family_group)["book_shared"] is False
    fin.grant_access(account=folks["ama"], entity=ama_book, grantee=folks["esi"], level=FinancialAccessGrant.AccessLevel.VIEW)
    assert debts_view.detail(debt, folks["ama"], family_group)["book_shared"] is True
    assert debts_view.detail(debt, folks["kofi"], family_group)["book_shared"] is False  # no book of their own
