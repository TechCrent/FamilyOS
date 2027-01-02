"""Private money: the owner (or a child's guardian) deletes and corrects alone, at once, with 30 days to restore by them only."""

import datetime

import pytest
from django.utils import timezone

from apps.departments.finance import changes, changes_private, coming_of_age
from apps.departments.finance import services as fin
from apps.departments.finance.models import FinanceChange, FinancialAccessGrant, Transaction
from apps.platform.common.exceptions import PermissionDeniedError
from apps.platform.notifications.models import Notification

from .test_changes_delete import _say, console  # noqa: F401
from .test_finance_children import _child
from .test_finance_requests import fund  # noqa: F401

TODAY = timezone.localdate()
S = FinanceChange.Status
G = FinancialAccessGrant.AccessLevel


def _book(p, family_group, name="Esi's money", **kw):
    mine = fin.create_financial_entity(account=p["esi"], family_group=family_group, name=name, entity_type="person", **kw)
    wallet = fin.add_account(actor=p["esi"], entity=mine, name="MoMo", account_type="mobile_money", opening_balance="500")
    return mine, wallet


def _spend(p, mine, wallet, amount="100", who="esi"):
    return fin.record_transaction(actor=p[who], entity=mine, kind="expense", amount=amount, date=TODAY, description="Private spend",
                                  account_id=wallet.id, category_id=mine.ledger_accounts.filter(kind="expense").first().id)


def _delete(p, who, family_group, target_type, obj, **kw):
    return changes.ask(actor=p[who], family_group=family_group, kind="delete", target_type=target_type, target_id=obj.id, reason="Not needed", **kw)


@pytest.mark.django_db
def test_the_owner_deletes_a_private_account_at_once_with_nobody_asked(fund, console, family_group):
    p, e, bank, cash = fund
    mine, wallet = _book(p, family_group)
    spare = fin.add_account(actor=p["esi"], entity=mine, name="Spare", account_type="cash")
    c = _delete(p, "esi", family_group, "account", spare, approver_id=p["kofi"].id)  # old phones still send an approver: ignored
    assert c.status == S.DONE and c.approval_id is None and c.private_book and c.restorable_until
    d = changes.change_dict(c, p["esi"])
    assert d["status"] == "done" and d["approval_request_id"] is None and d["you"]["restore"] and d["days_left"] in (30, 31)
    assert not mine.accounts.filter(id=spare.id).exists()
    assert not Notification.objects.filter(recipient=p["kofi"], source_object_type="ApprovalRequest").exists()
    assert not Notification.objects.filter(recipient=console).exists()


@pytest.mark.django_db
def test_the_console_never_sees_a_private_deletion_and_cannot_restore_it(fund, console, family_group):
    p, e, bank, cash = fund
    mine, wallet = _book(p, family_group)
    spare = fin.add_account(actor=p["esi"], entity=mine, name="Spare", account_type="cash")
    c = _delete(p, "esi", family_group, "account", spare)
    assert changes.mine(console, family_group, scope="deleted") == []
    assert [x.id for x in changes.mine(p["esi"], family_group, scope="deleted")] == [c.id]
    with pytest.raises(PermissionDeniedError):
        changes.restore(actor=console, family_group=family_group, change_id=c.id)
    with pytest.raises(PermissionDeniedError):
        changes.restore(actor=p["kofi"], family_group=family_group, change_id=c.id)
    from apps.platform.audit.models import AuditRecord as AuditEvent

    assert not AuditEvent.objects.filter(summary__contains="Spare", action__in=["finance.delete_done", "finance.change_delete_done"]).exists()
    changes.restore(actor=p["esi"], family_group=family_group, change_id=c.id)
    assert not AuditEvent.objects.filter(summary__contains="Spare", action__contains="restored").exists()
    assert mine.accounts.filter(id=spare.id).exists()
    assert not Notification.objects.filter(recipient=console).exists()


@pytest.mark.django_db
def test_someone_with_access_to_the_book_cannot_delete_or_correct(fund, console, family_group):
    p, e, bank, cash = fund
    mine, wallet = _book(p, family_group)
    tx = _spend(p, mine, wallet)
    fin.grant_access(account=p["esi"], entity=mine, grantee=p["kofi"], level=G.MANAGE)
    for target, obj, kind in (("account", wallet, "delete"), ("transaction", tx, "correct")):
        with pytest.raises(PermissionDeniedError):
            changes.ask(actor=p["kofi"], family_group=family_group, kind=kind, target_type=target, target_id=obj.id, reason="my turn",
                        changes={"amount": "50"} if kind == "correct" else None)
    assert Transaction.objects.get(id=tx.id).status == "settled"


@pytest.mark.django_db
def test_the_owner_corrects_a_private_record_alone(fund, console, family_group):
    p, e, bank, cash = fund
    mine, wallet = _book(p, family_group)
    tx = _spend(p, mine, wallet, "100")
    c = changes.ask(actor=p["esi"], family_group=family_group, kind="correct", target_type="transaction", target_id=tx.id, reason="Typo",
                    approver_id=p["yaw"].id, changes={"amount": "80"})
    assert c.status == S.DONE and c.approval_id is None
    new = Transaction.objects.get(id=c.result["new_transaction"])
    assert str(new.amount) == "80.00" and new.journal.approved_by is None
    tx.refresh_from_db()
    assert tx.status == "reversed"


@pytest.mark.django_db
def test_a_guardian_deletes_for_a_child_and_it_passes_to_them_at_18(fund, console, family_group):
    p, e, bank, cash = fund
    kojo = _child(family_group)
    fin.name_money_guardian(actor=p["admin"], family_group=family_group, child=kojo.person, account=p["esi"], reason="His big sister")
    book = fin.create_financial_entity(account=p["esi"], family_group=family_group, name="Kojo's", entity_type="person", owner_person=kojo.person)
    spare = fin.add_account(actor=p["esi"], entity=book, name="Spare", account_type="cash")
    c = _delete(p, "esi", family_group, "account", spare)
    assert c.status == S.DONE and c.requester == p["esi"]
    assert coming_of_age.pass_to_adults() == 0  # still a child
    kojo.person.date_of_birth = TODAY - datetime.timedelta(days=365 * 19)
    kojo.person.save()
    assert coming_of_age.pass_to_adults() == 1 and coming_of_age.pass_to_adults() == 0  # once
    c.refresh_from_db()
    assert c.requester == kojo and [x.id for x in changes.mine(kojo, family_group, scope="deleted")] == [c.id]
    changes.restore(actor=kojo, family_group=family_group, change_id=c.id)


def _waiting_private(p, console_acct, family_group, mine, spare):
    """What an older version left behind: a request about a private book, waiting on two approvers."""
    change = FinanceChange.objects.create(family_group=family_group, kind="delete", target_type="account", target_id=spare.id, target_name=spare.name,
                                          entity_ref=mine.id, requester=p["esi"], reason="Old", private_book=True, fingerprint="x")
    change.approval = changes._open_approval(change, p["esi"], [p["kofi"], console_acct], spare.name)
    change.save(update_fields=["approval"])
    return change


@pytest.mark.django_db
def test_requests_waiting_about_a_private_book_are_closed_daily_and_the_owner_is_told(fund, console, family_group):
    p, e, bank, cash = fund
    mine, wallet = _book(p, family_group)
    spare = fin.add_account(actor=p["esi"], entity=mine, name="Spare", account_type="cash")
    change = _waiting_private(p, console, family_group, mine, spare)
    assert changes_private.close_waiting() == 1 and changes_private.close_waiting() == 0
    change.refresh_from_db()
    assert change.status == S.LAPSED and "changes it alone" in change.note
    assert Notification.objects.filter(recipient=p["esi"], body__contains="changes it alone").exists()
    assert mine.accounts.filter(id=spare.id).exists()


@pytest.mark.django_db
def test_an_approval_that_arrives_before_the_daily_task_is_not_carried_out(fund, console, family_group):
    p, e, bank, cash = fund
    mine, wallet = _book(p, family_group)
    spare = fin.add_account(actor=p["esi"], entity=mine, name="Spare", account_type="cash")
    change = _waiting_private(p, console, family_group, mine, spare)
    changes.decide(actor=p["kofi"], family_group=family_group, change_id=change.id, decision="approve")
    change.refresh_from_db()
    assert change.status == S.LAPSED
    assert mine.accounts.filter(id=spare.id).exists()


@pytest.mark.django_db
def test_family_books_still_need_the_console_and_another_adult(fund, console, family_group):
    p, e, bank, cash = fund
    spare = fin.add_account(actor=p["admin"], entity=e, name="Spare", account_type="cash")
    c = changes.ask(actor=p["admin"], family_group=family_group, kind="delete", target_type="account", target_id=spare.id, reason="Not needed",
                    approver_id=p["yaw"].id)
    assert c.status == S.WAITING and not c.private_book
