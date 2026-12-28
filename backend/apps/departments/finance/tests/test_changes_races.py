"""Two people at the same moment. SQLite has no row locks, so these only mean something on Postgres (what production uses)."""

import threading

import pytest
from django.db import connection, connections, transaction

from apps.departments.finance import changes, ledger
from apps.departments.finance.models import FinanceChange, FinancialAccount, FinancialEntity, JournalLine, LedgerAccount
from apps.platform.approvals.models import ApprovalRequest
from apps.platform.common.exceptions import PlatformError

from .test_changes_delete import S, TODAY, _ask, _say, _spare, console  # noqa: F401
from .test_finance_requests import fund  # noqa: F401

pytestmark = [pytest.mark.django_db(transaction=True),
              pytest.mark.skipif(connection.vendor != "postgresql", reason="needs real row locks")]


def _together(*jobs):
    """Run every job at once, each on its own connection. Returns what each gave back or raised."""
    gate, out = threading.Barrier(len(jobs)), [None] * len(jobs)

    def run(i, job):
        try:
            gate.wait(10)
            out[i] = job()
        except Exception as exc:  # noqa: BLE001 - the test looks at what was raised
            out[i] = exc
        finally:
            connections.close_all()

    threads = [threading.Thread(target=run, args=(i, j)) for i, j in enumerate(jobs)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(30)
    assert not any(t.is_alive() for t in threads), "a deadlock or an endless wait"
    return out


def _only_plain_refusals(results):
    assert not [r for r in results if isinstance(r, Exception) and not isinstance(r, PlatformError)], results


def test_money_never_lands_in_an_account_deleted_while_it_was_being_recorded(fund, console):
    p, e, bank, cash = fund
    spare = _spare(p, e)
    entity = FinancialEntity.objects.get(id=e.id)
    lines = [ledger.Line(LedgerAccount.objects.get(id=spare.ledger_account_id), debit=5),
             ledger.Line(LedgerAccount.objects.get(id=bank.ledger_account_id), credit=5)]  # loaded before the deletion
    holding, asked = threading.Event(), threading.Event()

    def delete():
        with transaction.atomic():
            FinancialEntity.all_objects.select_for_update().get(pk=e.id)
            LedgerAccount.objects.filter(id=spare.ledger_account_id).update(is_archived=True)
            holding.set()
            asked.wait(10)
            connection.cursor().execute("SELECT pg_sleep(0.5)")

    def record():
        holding.wait(10)
        asked.set()
        return ledger.post(entity=entity, date=TODAY, description="Late", lines=lines, actor=p["admin"])

    _, late = _together(delete, record)
    assert isinstance(late, PlatformError), late
    assert not JournalLine.objects.filter(ledger_account_id=spare.ledger_account_id).exists()


def test_two_last_approvals_at_once_carry_it_out_once(fund, console):
    p, e, *_ = fund
    for n in range(5):
        spare = _spare(p, e, name=f"Spare {n}")
        c = _ask(p, "kofi", "account", spare)
        _only_plain_refusals(_together(lambda: _say(c, p["yaw"]), lambda: _say(c, console)))
        c.refresh_from_db()
        assert c.status == S.DONE
        assert not FinancialAccount.objects.filter(id=spare.id).exists()


def test_withdrawing_while_the_last_approval_lands_ends_one_way_only(fund, console):
    p, e, *_ = fund
    for n in range(8):
        spare = _spare(p, e, name=f"Spare {n}")
        c = _ask(p, "kofi", "account", spare)
        _say(c, p["yaw"])
        _only_plain_refusals(_together(
            lambda: _say(c, console),
            lambda: changes.withdraw(actor=p["kofi"], family_group=c.family_group, change_id=c.id)))
        c = FinanceChange.objects.get(id=c.id)
        approval = ApprovalRequest.objects.get(id=c.approval_id)
        gone = not FinancialAccount.objects.filter(id=spare.id).exists()
        assert (c.status, approval.status, gone) in {(S.DONE, "approved", True), (S.WITHDRAWN, "withdrawn", False)}
