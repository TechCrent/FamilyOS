"""Two requests at the same moment never pay, forgive or answer a debt twice. Row locks only exist on Postgres."""

import threading
from decimal import Decimal

import pytest
from django.db import connection

from apps.departments.finance import debts as d
from apps.departments.finance import debts_book as book
from apps.departments.finance import debts_money as money
from apps.departments.finance import debts_split as splits
from apps.departments.finance import family_debt as fd
from apps.departments.finance.models import Transaction
from apps.departments.finance.models_debts import CostSplit, DebtRepayment, PersonDebt
from apps.platform.common.exceptions import ValidationPlatformError

from .debts_helpers import folks, personal_book  # noqa: F401
from .test_changes_delete import _confirmed
from .test_finance_requests import fund  # noqa: F401

pytestmark = [pytest.mark.skipif(connection.vendor != "postgresql", reason="Row locks only exist on Postgres."),
              pytest.mark.django_db(transaction=True)]


def _together(*calls) -> list[str]:
    """Runs the calls at the same moment. "ok", "refused", or the error for anything else."""
    ready, out = threading.Barrier(len(calls)), []

    def run(call):
        try:
            ready.wait(timeout=20)
            call()
            out.append("ok")
        except ValidationPlatformError:
            out.append("refused")
        except Exception as exc:  # noqa: BLE001 - shown by the assertion
            out.append(repr(exc))
        finally:
            connection.close()

    threads = [threading.Thread(target=run, args=(c,)) for c in calls]
    [t.start() for t in threads]
    [t.join(60) for t in threads]
    return sorted(out)


def _agreed(folks, family_group, amount="100"):  # noqa: F811
    debt = d.add_debt(actor=folks["ama"], family_group=family_group, direction="lent", person_id=str(folks["kofi"].person_id), amount=amount,
                      currency="GHS", reason="Fees")
    return d.answer(actor=folks["kofi"], family_group=family_group, debt_id=debt.id, accept=True)


def test_two_payments_at_once_never_pay_more_than_is_owed(folks, family_group):  # noqa: F811
    debt = _agreed(folks, family_group)
    ask = {"family_group": family_group, "debt_id": debt.id}
    got = _together(lambda: money.repay(actor=folks["ama"], amount="60", **ask), lambda: money.repay(actor=folks["kofi"], amount="60", **ask))
    assert got == ["ok", "refused"] and d.room(debt) == 40


def test_the_same_payment_sent_twice_at_once_counts_once(folks, family_group):  # noqa: F811
    debt = _agreed(folks, family_group)
    send = lambda: money.repay(actor=folks["ama"], family_group=family_group, debt_id=debt.id, amount="20", client_key="k")  # noqa: E731
    assert _together(send, send) == ["ok", "ok"] and DebtRepayment.objects.filter(debt=debt).count() == 1


def test_forgiving_and_paying_at_once_keep_the_sums_right(folks, family_group):  # noqa: F811
    debt = _agreed(folks, family_group)
    ask = {"family_group": family_group, "debt_id": debt.id}
    got = _together(lambda: money.forgive(actor=folks["ama"], amount="100", **ask), lambda: money.repay(actor=folks["kofi"], amount="100", **ask))
    assert got == ["ok", "refused"] and d.room(debt) == 0


def test_the_same_debt_or_split_sent_twice_at_once_is_added_once(folks, family_group):  # noqa: F811
    ama, kofi = folks["ama"], str(folks["kofi"].person_id)
    add = lambda: d.add_debt(actor=ama, family_group=family_group, direction="lent", person_id=kofi, amount="5", currency="GHS",  # noqa: E731
                             reason="Taxi", client_key="a")
    assert _together(add, add) == ["ok", "ok"] and PersonDebt.objects.count() == 1
    share = lambda: splits.split_cost(actor=ama, family_group=family_group, total="30", currency="GHS", reason="Lunch",  # noqa: E731
                                      sharers=[{"person_id": kofi}], client_key="s")
    assert _together(share, share) == ["ok", "ok"] and CostSplit.objects.count() == 1 and PersonDebt.objects.count() == 2


def test_adding_to_my_book_twice_at_once_records_it_once(folks, family_group):  # noqa: F811
    _, wallet = personal_book(folks["ama"], family_group)
    debt = _agreed(folks, family_group)
    add = lambda: book.add_to_my_book(actor=folks["ama"], family_group=family_group, debt_id=debt.id, account_id=wallet.id)  # noqa: E731
    assert _together(add, add) == ["ok", "refused"] and Transaction.objects.filter(source_type="debt").count() == 1


def test_two_repayments_of_a_family_debt_at_once_never_overpay(fund):  # noqa: F811
    p, entity, bank, cash = fund
    _confirmed(bank, cash)
    loan = fd.add_debt(actor=p["kofi"], entity=entity, amount="100", lender_name="The bank", into="account", account_id=bank.id)
    pay = lambda amount: lambda: fd.repay(actor=p["kofi"], loan=loan, account_id=bank.id, amount=amount)  # noqa: E731
    assert _together(pay("60"), pay("70")) == ["ok", "refused"]
    loan.refresh_from_db()
    assert loan.principal_outstanding in (Decimal("40"), Decimal("30")) and loan.payments.count() == 1


def test_the_same_forgiving_sent_twice_counts_once(folks, family_group):  # noqa: F811
    debt = _agreed(folks, family_group)
    ask = {"actor": folks["ama"], "family_group": family_group, "debt_id": debt.id, "amount": "50", "client_key": "5f0c1d7e-0000-4000-8000-000000000001"}
    money.forgive(**ask)
    money.forgive(**ask)
    assert d.left(debt) == Decimal("50")
