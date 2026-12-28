"""Deleting accounts, books, investments, budgets and plans, each with the console and another adult's approval."""

import datetime
from decimal import Decimal

import pytest
from django.utils import timezone

from apps.departments.finance import changes, changes_checks as chk, changes_clean
from apps.departments.finance import investments as inv_s
from apps.departments.finance import ledger
from apps.departments.finance import services as fin
from apps.departments.finance.models import (
    ContributionDue,
    FinanceChange,
    FinancialAccount,
    FinancialEntity,
    Investment,
    Transaction,
)
from apps.platform.approvals.models import ApprovalRequest
from apps.platform.approvals.services import open_queue_for, record_decision
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.platform.identity.models import ConsoleOffice, Person, UserAccount
from apps.platform.notifications.models import Notification

from .test_finance_phase2 import PASSWORD, _assert_books_balance, _client, _member
from .test_finance_requests import fund  # noqa: F401  (admin manages; kofi keeps both accounts; yaw and ama approve; nana, abena 12)

TODAY = timezone.localdate()
D = datetime.timedelta
S = FinanceChange.Status


@pytest.fixture
def console(db, fund):
    p, *_ = fund
    person = Person.objects.create(legal_name="Console Office", date_of_birth=datetime.date(1980, 1, 1))
    holder = UserAccount.objects.create_user(username="console", password=PASSWORD, person=person, is_staff=True, is_console_holder=True)
    ConsoleOffice.objects.create(holder=holder, steward=p["nana"].person)
    return holder


def _spare(p, e, keeper=None, name="Spare account"):
    return fin.add_account(actor=p["admin"], entity=e, name=name, currency="GHS", keeper=p[keeper] if keeper else None)


def _confirmed(*accounts):
    from apps.departments.finance.models import AccountHandover

    AccountHandover.objects.filter(account__in=accounts, status="waiting").update(status="confirmed")


def _bill(p, e, bank, **kw):
    data = {"name": "182-day T-bill", "kind": "tbill", "platform": "Databank", "amount": "1000", "invested_on": str(TODAY - D(days=30)),
            "paid_from_id": str(bank.id), "return_kind": "percent_year", "return_value": "20", "access": "maturity",
            "maturity_on": str(TODAY + D(days=152)), "investors": [{"person_id": str(p["nana"].person_id)}]}
    data.update(kw)
    return inv_s.create_investment(actor=p["kofi"], entity=e, data=data)


def _ask(p, who, target_type, obj, approver="yaw", reason="Opened by mistake", **kw):
    return changes.ask(actor=p[who], family_group=obj.entity.family_group if hasattr(obj, "entity") else obj.family_group, kind="delete",
                       target_type=target_type, target_id=obj.id, reason=reason, approver_id=p[approver].id if approver else None, **kw)


def _say(change, who, decision="approve"):
    return changes.decide(actor=who, family_group=change.family_group, change_id=change.id, decision=decision)


def _names(change):
    return {a.username for a in changes._assignees(change)}


# --- asking ---------------------------------------------------------------------------------------------------------


@pytest.mark.django_db
def test_asking_names_the_console_and_one_adult_and_tells_them_without_amounts(fund, console):
    p, e, bank, cash = fund
    spare = _spare(p, e)
    c = _ask(p, "kofi", "account", spare)
    assert c.status == S.WAITING and _names(c) == {"yaw", "console"}
    assert c.approval.status == "in_review" and c.approval.source_object_type == "FinanceChange" and c.approval.metadata["no_stand_in"]
    for who in (p["yaw"], console):
        n = Notification.objects.get(recipient=who, source_object_id=str(c.approval_id))
        assert n.locked_preview == "An approval is waiting" and n.title == "Delete Spare account"
        assert not any(ch.isdigit() for ch in n.title + n.locked_preview)
    assert not Notification.objects.filter(recipient=p["kofi"], source_object_id=str(c.approval_id)).exists()
    assert c.approval in open_queue_for(account=console, family_group=c.family_group)
    assert FinancialAccount.objects.filter(id=spare.id).exists()


@pytest.mark.django_db
def test_what_would_go_and_what_must_be_settled_first(fund, console):
    p, e, bank, cash = fund
    _confirmed(bank, cash)
    pv = changes.preview(p["kofi"], e.family_group, "delete", "account", cash.id)
    assert pv["blockers"] and "still holds GHS 300.00" in pv["blockers"][0]
    assert "2 records" in pv["impact"] or "1 record" in pv["impact"]
    assert "GHS 300.00" in pv["impact"]  # money moved, with the comma where it belongs
    assert {a["name"] for a in pv["approvers"]} >= {"Yaw", "Ama"} and pv["console_approves"]
    with pytest.raises(ValidationPlatformError, match="still holds"):
        _ask(p, "kofi", "account", cash)
    fin.record_transaction(actor=p["kofi"], entity=e, kind="transfer", amount="300", date=TODAY, description="Banked", account_id=cash.id,
                           to_account_id=bank.id)
    assert changes.preview(p["kofi"], e.family_group, "delete", "account", cash.id)["blockers"] == []


@pytest.mark.django_db
def test_only_the_right_people_may_ask(fund, console):
    p, e, bank, cash = fund
    spare = _spare(p, e)
    with pytest.raises(ValidationPlatformError, match="keeps this account"):  # kofi keeps this one: a manager who doesn't can't delete someone's account
        _ask(p, "admin", "account", cash)
    with pytest.raises(PermissionDeniedError):  # only views the fund
        _ask(p, "esi", "account", spare)
    with pytest.raises(PermissionDeniedError):  # under 18
        _ask(p, "abena", "account", spare)
    with pytest.raises(ValidationPlatformError):  # a reason is needed
        _ask(p, "kofi", "account", spare, reason=" ")
    other = _member("outsider", e.family_group)
    other_fam = type(e.family_group).objects.create(slug="other", name="Other")
    with pytest.raises(PermissionDeniedError):  # nobody from another family
        changes.ask(actor=other, family_group=other_fam, kind="delete", target_type="account", target_id=spare.id, reason="no", approver_id=None)
    _ask(p, "kofi", "account", spare)
    with pytest.raises(ValidationPlatformError, match="already"):
        _ask(p, "kofi", "account", spare)


@pytest.mark.django_db
def test_the_adult_must_be_a_real_adult_of_the_family_with_access(fund, console):
    p, e, bank, cash = fund
    spare = _spare(p, e)
    for bad in ("abena", "esi", "nana", "kofi"):  # a child, no approving role, the console's holder, the asker
        with pytest.raises(ValidationPlatformError):
            _ask(p, "kofi", "account", spare, approver=bad)
    outsider = _member("stranger", e.family_group)
    from apps.departments.families.models import FamilyMembership

    FamilyMembership.objects.filter(person=outsider.person).update(status=FamilyMembership.MembershipStatus.INACTIVE)
    with pytest.raises(ValidationPlatformError):
        changes.ask(actor=p["kofi"], family_group=e.family_group, kind="delete", target_type="account", target_id=spare.id, reason="x y z",
                    approver_id=outsider.id)
    with pytest.raises(ValidationPlatformError):  # the console isn't "the adult"
        changes.ask(actor=p["kofi"], family_group=e.family_group, kind="delete", target_type="account", target_id=spare.id, reason="x y z",
                    approver_id=console.id)


# --- approving ----------------------------------------------------------------------------------------------------------


@pytest.mark.django_db
def test_both_must_say_yes_and_then_it_is_gone_but_can_be_restored_for_30_days(fund, console):
    p, e, bank, cash = fund
    spare = _spare(p, e)
    c = _ask(p, "kofi", "account", spare)
    _say(c, p["yaw"])
    c.refresh_from_db()
    assert c.status == S.WAITING and changes.waiting_for(c) == ["the console"]
    assert changes.change_dict(c, p["kofi"])["status_label"] == "Waiting for the console"
    _say(c, console)
    c.refresh_from_db()
    assert c.status == S.DONE and c.restorable_until > timezone.now() + datetime.timedelta(days=29)
    assert not FinancialAccount.objects.filter(id=spare.id).exists() and FinancialAccount.all_objects.filter(id=spare.id).exists()
    assert spare.id not in {a.id for a in e.accounts.all()}
    assert changes.mine(p["kofi"], e.family_group, scope="deleted") == [c]
    assert changes.mine(console, e.family_group, scope="deleted") == [c]
    assert changes.mine(p["yaw"], e.family_group, scope="deleted") == []  # only who asked, or the console, can restore
    assert Notification.objects.filter(recipient=p["kofi"], title="Deleted: Spare account").exists()
    # restore: by the requester, once, and recorded
    with pytest.raises(PermissionDeniedError):
        changes.restore(actor=p["yaw"], family_group=e.family_group, change_id=c.id)
    changes.restore(actor=p["kofi"], family_group=e.family_group, change_id=c.id)
    c.refresh_from_db()
    assert c.status == S.RESTORED and c.restored_by == p["kofi"] and FinancialAccount.objects.filter(id=spare.id).exists()
    with pytest.raises(ValidationPlatformError):
        changes.restore(actor=p["kofi"], family_group=e.family_group, change_id=c.id)
    _assert_books_balance(e)


@pytest.mark.django_db
def test_the_console_can_restore_and_after_30_days_nothing_can(fund, console):
    p, e, bank, cash = fund
    spare = _spare(p, e)
    c = _ask(p, "kofi", "account", spare)
    _say(c, p["yaw"]), _say(c, console)
    changes.restore(actor=console, family_group=e.family_group, change_id=c.id)
    c2 = _ask(p, "kofi", "account", spare)
    _say(c2, p["ama"]) if "ama" in _names(c2) else _say(c2, p["yaw"])
    _say(c2, console)
    FinanceChange.objects.filter(id=c2.id).update(restorable_until=timezone.now() - datetime.timedelta(hours=1))
    with pytest.raises(ValidationPlatformError):
        changes.restore(actor=p["kofi"], family_group=e.family_group, change_id=c2.id)


@pytest.mark.django_db
def test_the_asker_never_approves_and_nobody_else_gets_a_say(fund, console):
    p, e, bank, cash = fund
    spare = _spare(p, e)
    c = _ask(p, "kofi", "account", spare)
    for who in (p["kofi"], p["ama"], p["esi"], p["admin"]):  # the asker, another approver, a viewer, the manager
        with pytest.raises(PermissionDeniedError):
            _say(c, who)
    with pytest.raises(PermissionDeniedError):  # straight through the approvals engine too
        record_decision(request=c.approval, actor=p["kofi"], decision="approve")
    with pytest.raises(PermissionDeniedError):
        record_decision(request=c.approval, actor=p["ama"], decision="approve")
    c.refresh_from_db()
    assert c.status == S.WAITING


@pytest.mark.django_db
def test_one_person_twice_is_still_one_and_an_abstention_is_not_a_yes(fund, console):
    p, e, bank, cash = fund
    spare = _spare(p, e)
    c = _ask(p, "kofi", "account", spare)
    _say(c, p["yaw"])
    _say(c, p["yaw"])  # again: counts once
    c.refresh_from_db()
    assert c.status == S.WAITING
    record_decision(request=c.approval, actor=console, decision="abstain")  # the engine alone would call this "approved"
    c.refresh_from_db(), c.approval.refresh_from_db()
    assert c.status == S.WAITING and c.approval.status == "in_review"
    assert FinancialAccount.objects.filter(id=spare.id).exists()
    record_decision(request=c.approval, actor=console, decision="conditional", conditions=["only if"])
    c.refresh_from_db()
    assert c.status == S.WAITING
    _say(c, console)
    c.refresh_from_db()
    assert c.status == S.DONE
    with pytest.raises(ValidationPlatformError):  # replay: a finished request takes no more answers
        _say(c, console)
    assert FinanceChange.objects.filter(status=S.DONE).count() == 1


@pytest.mark.django_db
def test_a_no_ends_it_and_a_stand_in_cannot_answer_for_an_approver(fund, console):
    p, e, bank, cash = fund
    from apps.platform.approvals.depth import create_delegation

    spare = _spare(p, e)
    c = _ask(p, "kofi", "account", spare)
    create_delegation(account=p["yaw"], family_group=e.family_group, delegate_username="esi", ends_at=timezone.now() + datetime.timedelta(days=2))
    with pytest.raises(PermissionDeniedError):
        record_decision(request=c.approval, actor=p["esi"], decision="approve", on_behalf_of=p["yaw"].id)
    changes.decide(actor=p["yaw"], family_group=e.family_group, change_id=c.id, decision="reject", reason="not now")
    c.refresh_from_db()
    assert c.status == S.REJECTED and FinancialAccount.objects.filter(id=spare.id).exists()
    assert Notification.objects.filter(recipient=p["kofi"], title__contains="not approved").exists()


@pytest.mark.django_db
def test_an_approver_who_has_left_the_family_cannot_finish_it(fund, console):
    p, e, bank, cash = fund
    from apps.departments.families.models import FamilyMembership

    spare = _spare(p, e)
    c = _ask(p, "kofi", "account", spare)
    _say(c, p["yaw"])
    FamilyMembership.objects.filter(person=p["yaw"].person).update(status=FamilyMembership.MembershipStatus.INACTIVE)
    _say(c, console)
    c.refresh_from_db()
    assert c.status == S.LAPSED and "active adult" in c.note
    assert FinancialAccount.objects.filter(id=spare.id).exists()


@pytest.mark.django_db
def test_a_payment_arriving_after_the_request_stops_it(fund, console):
    p, e, bank, cash = fund
    spare = _spare(p, e)
    c = _ask(p, "kofi", "account", spare)
    fin.record_transaction(actor=p["kofi"], entity=e, kind="income", amount="40", date=TODAY, description="Late gift",
                           account_id=spare.id, category_id=e.ledger_accounts.filter(kind="income").first().id)
    _say(c, p["yaw"]), _say(c, console)
    c.refresh_from_db()
    assert c.status == S.LAPSED and FinancialAccount.objects.filter(id=spare.id).exists()
    assert Notification.objects.filter(recipient=p["kofi"], title__contains="can't go ahead").exists()


@pytest.mark.django_db
def test_when_the_console_asks_one_adult_approves_and_the_holder_cannot_be_that_adult(fund, console):
    p, e, bank, cash = fund
    spare = _spare(p, e)
    c = changes.ask(actor=console, family_group=e.family_group, kind="delete", target_type="account", target_id=spare.id,
                    reason="Opened by mistake", approver_id=p["yaw"].id)
    assert _names(c) == {"yaw"}
    with pytest.raises(PermissionDeniedError):
        _say(c, console)  # the asker is never the approver
    with pytest.raises(PermissionDeniedError):
        _say(c, p["nana"])  # nor the family member who holds the console
    _say(c, p["yaw"])
    c.refresh_from_db()
    assert c.status == S.DONE
    # the person who holds the console, asking as a member: the console doesn't count, an adult does
    spare2 = _spare(p, e, name="Second")
    fin.grant_access(account=p["admin"], entity=e, grantee=p["nana"], level="manage")
    c2 = _ask(p, "nana", "account", spare2, approver="yaw")
    assert _names(c2) == {"yaw"}


@pytest.mark.django_db
def test_the_console_holders_own_account_cannot_be_the_adult_beside_the_console(fund, console):
    p, e, bank, cash = fund
    spare = _spare(p, e)
    fin.add_family_approver(actor=p["admin"], family_group=e.family_group, account=p["nana"])
    with pytest.raises(ValidationPlatformError):
        _ask(p, "kofi", "account", spare, approver="nana")
    assert "Nana" not in {a["name"] for a in changes.preview(p["kofi"], e.family_group, "delete", "account", spare.id)["approvers"]}


@pytest.mark.django_db
def test_withdraw_is_for_the_asker_only(fund, console):
    p, e, bank, cash = fund
    spare = _spare(p, e)
    c = _ask(p, "kofi", "account", spare)
    with pytest.raises(PermissionDeniedError):
        changes.withdraw(actor=p["yaw"], family_group=e.family_group, change_id=c.id)
    changes.withdraw(actor=p["kofi"], family_group=e.family_group, change_id=c.id)
    c.refresh_from_db()
    assert c.status == S.WITHDRAWN and c.approval.status == "withdrawn"
    with pytest.raises(ValidationPlatformError):
        _say(c, p["yaw"])
    assert Notification.objects.filter(recipient=p["yaw"], title__startswith="Withdrawn").exists()


@pytest.mark.django_db
def test_the_approvals_page_shows_what_it_is_without_private_figures(fund, console):
    from apps.platform.approvals.views import present_detail

    p, e, bank, cash = fund
    _confirmed(bank, cash)
    fin.record_transaction(actor=p["kofi"], entity=e, kind="transfer", amount="300", date=TODAY, description="Banked", account_id=cash.id,
                           to_account_id=bank.id)
    c = _ask(p, "kofi", "account", cash)
    d = present_detail(c.approval, p["yaw"])["finance_change"]
    assert d["kind"] == "delete" and d["name"] == "Cash box" and "GHS 600.00" in d["impact"] and d["you"]["approve"]
    assert "What goes: " in c.approval.summary and "GHS 600.00" in c.approval.summary  # older phones show only this text
    n = Notification.objects.get(recipient=p["yaw"], source_object_id=str(c.approval_id))
    assert "GHS" not in n.body and not any(ch.isdigit() for ch in n.locked_preview)


# --- private books ----------------------------------------------------------------------------------------------------


@pytest.mark.django_db
def test_a_private_book_shows_its_name_and_reason_only(fund, console, family_group):
    p, e, bank, cash = fund
    mine = fin.create_financial_entity(account=p["esi"], family_group=family_group, name="Esi's money", entity_type="person")
    wallet = fin.add_account(actor=p["esi"], entity=mine, name="MoMo", account_type="mobile_money", opening_balance="500")
    fin.record_transaction(actor=p["esi"], entity=mine, kind="expense", amount="500", date=TODAY, description="Private spend",
                           account_id=wallet.id, category_id=mine.ledger_accounts.filter(kind="expense").first().id)
    assert not fin.access_of(console, mine).summary
    # anyone is a candidate for a private book, picked by its owner; the console must say yes too
    pv = changes.preview(p["esi"], family_group, "delete", "book", mine.id)
    assert pv["private_book"] and pv["console_approves"] and {"Yaw", "Kofi"} <= {a["name"] for a in pv["approvers"]}
    c = changes.ask(actor=p["esi"], family_group=family_group, kind="delete", target_type="book", target_id=mine.id, reason="Closing it",
                    approver_id=p["kofi"].id)
    assert _names(c) == {"kofi", "console"}
    assert "Esi's money" in c.approval.summary and "Closing it" in c.approval.summary and not any(ch.isdigit() for ch in c.approval.summary)
    for who in (p["kofi"], console):
        d = changes.change_dict(c, who)
        assert d["impact"] is None and d["private_book"]
    assert changes.change_dict(c, p["esi"])["impact"]  # the owner sees what would go
    with pytest.raises(PermissionDeniedError):  # only the owner (or whoever looks after a child's money) asks
        changes.ask(actor=p["kofi"], family_group=family_group, kind="delete", target_type="book", target_id=mine.id, reason="my turn", approver_id=p["yaw"].id)
    _say(c, p["kofi"]), _say(c, console)
    c.refresh_from_db()
    assert c.status == S.DONE and mine.id not in {x.id for x in fin.visible_entities(account=p["esi"], family_group=family_group)}
    assert not FinancialEntity.objects.filter(id=mine.id).exists()
    # it has records: after 30 days it stays hidden and every record is kept
    FinanceChange.objects.filter(id=c.id).update(restorable_until=timezone.now() - datetime.timedelta(days=1))
    assert changes_clean.run()["kept"] == 1 and changes_clean.run() == {"erased": 0, "kept": 0, "lapsed": 0}  # again: nothing more
    assert FinancialEntity.all_objects.filter(id=mine.id).exists() and Transaction.objects.filter(entity=mine).count() == 2
    _assert_books_balance(mine)


# --- books, investments, budgets, plans ------------------------------------------------------------------------------


@pytest.mark.django_db
def test_deleting_a_book_waits_for_everything_to_settle(fund, console):
    p, e, bank, cash = fund
    with pytest.raises(ValidationPlatformError, match="still holds"):
        _ask(p, "admin", "book", e)
    pv = chk.blockers("book", e)
    assert any("Bank" in b or "Cash" in b for b in pv)


@pytest.mark.django_db
def test_an_empty_book_goes_and_is_erased_after_30_days_while_a_used_account_stays(fund, console, family_group):
    p, e, bank, cash = fund
    fresh = fin.create_financial_entity(account=p["admin"], family_group=family_group, name="Trial book", entity_type="family_fund")
    unused = fin.add_account(actor=p["admin"], entity=fresh, name="Unused", currency="GHS")
    c = changes.ask(actor=p["admin"], family_group=family_group, kind="delete", target_type="book", target_id=fresh.id, reason="Just a test",
                    approver_id=p["yaw"].id)
    _say(c, p["yaw"]), _say(c, console)
    assert not FinancialEntity.objects.filter(id=fresh.id).exists() and fresh.id not in {x.id for x in fin.visible_entities(account=console, family_group=family_group)}
    FinanceChange.objects.filter(id=c.id).update(restorable_until=timezone.now() - datetime.timedelta(days=1))
    assert changes_clean.run()["erased"] == 1
    assert not FinancialEntity.all_objects.filter(id=fresh.id).exists() and not FinancialAccount.all_objects.filter(id=unused.id).exists()
    # an account with a history stays hidden, and the book still adds up
    _confirmed(bank, cash)
    fin.record_transaction(actor=p["kofi"], entity=e, kind="transfer", amount="300", date=TODAY, description="Banked", account_id=cash.id,
                           to_account_id=bank.id)
    c2 = _ask(p, "kofi", "account", cash)
    _say(c2, p["yaw"]), _say(c2, console)
    FinanceChange.objects.filter(id=c2.id).update(restorable_until=timezone.now() - datetime.timedelta(days=1))
    assert changes_clean.run()["kept"] == 1
    c2.refresh_from_db()
    assert c2.status == S.KEPT and FinancialAccount.all_objects.filter(id=cash.id).exists()
    assert Transaction.objects.filter(account=cash).count() == 2
    _assert_books_balance(e)
    assert ledger.native_balance(FinancialAccount.all_objects.get(id=cash.id)) == 0
    assert cash.id not in {a.id for a in e.accounts.all()}


@pytest.mark.django_db
def test_a_mistaken_investment_goes_with_its_money_and_comes_back_whole(fund, console):

    p, e, bank, cash = fund
    inv = inv_s.create_investment(actor=p["kofi"], entity=e, data={
        "name": "Wrong T-bill", "kind": "tbill", "platform": "Databank", "amount": "1000", "invested_on": str(TODAY - datetime.timedelta(days=5)),
        "paid_from_id": str(bank.id), "return_kind": "percent_year", "return_value": "20", "access": "maturity",
        "maturity_on": str(TODAY + datetime.timedelta(days=90)), "investors": [{"person_id": str(p["nana"].person_id)}]})
    assert ledger.native_balance(bank) == Decimal("4000")
    fin.grant_access(account=p["admin"], entity=e, grantee=p["kofi"], level="manage")
    c = changes.ask(actor=p["kofi"], family_group=e.family_group, kind="delete", target_type="investment", target_id=inv.id, reason="Entered twice",
                    approver_id=p["yaw"].id)
    _say(c, p["yaw"]), _say(c, console)
    c.refresh_from_db()
    assert c.status == S.DONE and not Investment.objects.filter(id=inv.id).exists()
    assert ledger.native_balance(bank) == Decimal("5000")  # the money went back where it came from
    assert ledger.balances(e, as_of=TODAY).get(ledger.system_account(e, "investments").id, Decimal("0")) == 0
    _assert_books_balance(e)
    changes.restore(actor=p["kofi"], family_group=e.family_group, change_id=c.id)
    inv = Investment.objects.get(id=inv.id)
    assert inv.capital == Decimal("1000") and ledger.native_balance(bank) == Decimal("4000")
    assert ledger.balances(e, as_of=TODAY).get(ledger.system_account(e, "investments").id) == inv.capital_base == Decimal("1000")
    _assert_books_balance(e)


@pytest.mark.django_db
def test_an_investment_with_money_in_it_must_be_settled_first(fund, console):

    p, e, bank, cash = fund
    fin.grant_access(account=p["admin"], entity=e, grantee=p["kofi"], level="manage")
    inv = inv_s.create_investment(actor=p["kofi"], entity=e, data={
        "name": "T-bill", "kind": "tbill", "platform": "Databank", "amount": "1000", "invested_on": str(TODAY - datetime.timedelta(days=5)),
        "paid_from_id": str(bank.id), "return_kind": "percent_year", "return_value": "20", "access": "maturity",
        "maturity_on": str(TODAY + datetime.timedelta(days=90)), "investors": [{"person_id": str(p["nana"].person_id)}]})
    inv_s.record(actor=p["kofi"], inv=inv, kind="top_up", data={"amount": "100", "account_id": str(bank.id), "date": str(TODAY)})
    with pytest.raises(ValidationPlatformError, match="Money has been added"):
        changes.ask(actor=p["kofi"], family_group=e.family_group, kind="delete", target_type="investment", target_id=inv.id, reason="Wrong",
                    approver_id=p["yaw"].id)


@pytest.mark.django_db
def test_budgets_and_plans(fund, console):
    p, e, bank, cash = fund
    fin.grant_access(account=p["admin"], entity=e, grantee=p["kofi"], level="manage")
    cat = e.ledger_accounts.filter(kind="expense").first()
    b = fin.create_budget(actor=p["kofi"], entity=e, name="Q1", starts_on=TODAY, ends_on=TODAY + datetime.timedelta(days=30),
                          lines=[{"category_id": str(cat.id), "amount": "100"}])
    c = changes.ask(actor=p["kofi"], family_group=e.family_group, kind="delete", target_type="budget", target_id=b.id, reason="Not needed",
                    approver_id=p["yaw"].id)
    _say(c, p["yaw"]), _say(c, console)
    assert not e.budgets.filter(id=b.id).exists()
    FinanceChange.objects.filter(id=c.id).update(restorable_until=timezone.now() - datetime.timedelta(days=1))
    assert changes_clean.run()["erased"] == 1  # a budget was never "used": nothing posts to it
    plan = fin.create_plan(actor=p["kofi"], entity=e, name="Monthly", amount="50", frequency="monthly", starts_on=TODAY,
                           contributors=[p["nana"].person_id], authority="Family meeting")
    fin.generate_dues(plan, until=TODAY)
    assert ContributionDue.objects.filter(plan=plan).exists()
    with pytest.raises(ValidationPlatformError, match="still owed"):
        changes.ask(actor=p["kofi"], family_group=e.family_group, kind="delete", target_type="plan", target_id=plan.id, reason="Ended",
                    approver_id=p["yaw"].id)


# --- findings of the security review --------------------------------------------------------------------------------


@pytest.mark.django_db
def test_a_book_with_an_active_investment_cannot_go_even_if_it_has_only_its_first_entry(fund, console):
    p, e, bank, cash = fund
    _confirmed(bank, cash)
    _bill(p, e, bank)
    assert any("still hold" in b for b in chk.blockers("book", e))


@pytest.mark.django_db
def test_withdrawing_calls_off_the_three_family_votes_and_the_finance_request(fund, console):
    from apps.platform.approvals import hooks
    from apps.platform.approvals.services import withdraw_request

    p, e, bank, cash = fund
    for source in ("LifeStatusReport", "AdminEditDispute", "FullLogRequest"):
        assert hooks._HANDLERS.get(source), source
        c = _ask(p, "kofi", "account", _spare(p, e, name=f"S {source}"))
        ApprovalRequest.objects.filter(pk=c.approval_id).update(source_object_type=source)
        req = ApprovalRequest.objects.get(pk=c.approval_id)
        withdraw_request(request=req, actor=p["kofi"], reason="no")
        req.refresh_from_db()
        assert req.status == "withdrawn", source


@pytest.mark.django_db
def test_an_approver_who_may_no_longer_approve_for_the_book_lapses_it(fund, console):
    p, e, bank, cash = fund
    spare = _spare(p, e)
    c = _ask(p, "kofi", "account", spare, approver="yaw")
    from apps.platform.approvals.models import ApprovalAssignment

    other = p["ama"]
    ApprovalAssignment.objects.filter(request_id=c.approval_id, assignee=p["yaw"]).update(assignee=p["esi"])  # esi only views the fund
    _say(c, p["esi"]), _say(c, console)
    c.refresh_from_db()
    assert c.status == S.LAPSED and "may no longer approve" in c.note


@pytest.mark.django_db
def test_closed_investment_can_be_deleted_and_posting_into_a_deleted_book_is_refused(fund, console, family_group):
    p, e, bank, cash = fund
    _confirmed(bank, cash)
    inv = _bill(p, e, bank)
    inv_s.record(actor=p["kofi"], inv=inv, kind="matured", data={"amount": "1100", "account_id": str(bank.id), "date": str(TODAY)})
    c = _ask(p, "kofi", "investment", Investment.objects.get(id=inv.id))
    _say(c, p["yaw"]), _say(c, console)
    c.refresh_from_db()
    assert c.status == S.DONE, c.note
    fresh = fin.create_financial_entity(account=p["admin"], family_group=family_group, name="Trial", entity_type="family_fund")
    ledger.ensure_chart(fresh)
    a, b = ledger.system_account(fresh, "investments"), ledger.system_account(fresh, "contributions")
    FinancialEntity.all_objects.filter(pk=fresh.pk).update(is_archived=True)
    with pytest.raises(ValidationPlatformError, match="deleted"):
        ledger.post(entity=fresh, date=TODAY, description="x", lines=[ledger.Line(a, debit=Decimal("5")), ledger.Line(b, credit=Decimal("5"))],
                    actor=p["admin"])


@pytest.mark.django_db
def test_plain_edits_need_manage_move_no_money_and_are_recorded(fund, console, family_group):
    from apps.departments.finance import changes_edit
    from apps.departments.finance.models import FinancialAccount as FA, ContributionPlan

    p, e, bank, cash = fund
    plan = fin.create_plan(actor=p["admin"], entity=e, name="Dues", amount="50", frequency="monthly", starts_on=TODAY.replace(day=1),
                           contributors=[p["nana"].person], authority="Family assembly")
    before = ledger.native_balance(bank)
    changes_edit.edit(actor=p["admin"], family_group=family_group, target_type="plan", target_id=plan.id, values={"name": "Monthly dues"})
    assert ContributionPlan.objects.get(id=plan.id).name == "Monthly dues"
    changes_edit.edit(actor=p["kofi"], family_group=family_group, target_type="account", target_id=bank.id, values={"name": "Main bank"})
    assert FA.objects.get(id=bank.id).name == "Main bank" and ledger.native_balance(bank) == before
    with pytest.raises(ValidationPlatformError):  # currency and kind are not editable
        changes_edit.edit(actor=p["kofi"], family_group=family_group, target_type="account", target_id=bank.id, values={"currency": "USD"})
    with pytest.raises(PermissionDeniedError):
        changes_edit.edit(actor=p["esi"], family_group=family_group, target_type="plan", target_id=plan.id, values={"name": "Hacked"})
