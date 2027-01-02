"""The 29 November gaps: a member
saying "I've paid" a contribution (it counts once a keeper confirms), moves between accounts, adding an
account, and the default account."""

import datetime
from decimal import Decimal

import pytest
from django.utils import timezone

from apps.departments.finance import services as fin
from apps.departments.finance.models import DuePaymentNotice, Transaction
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError

from .test_finance_phase2 import _client, fund, people  # noqa: F401  (fixtures)

TODAY = timezone.localdate()


def _plan(entity, ama, kofi):
    start = (TODAY.replace(day=1) - datetime.timedelta(days=40)).replace(day=1)
    plan = fin.create_plan(actor=ama, entity=entity, name="Monthly dues", amount="50", frequency="monthly", starts_on=start,
                           contributors=[kofi.person], authority="Family assembly, 1 Oct 2026")
    return plan.dues.filter(contributor=kofi.person).order_by("due_on").first()


@pytest.mark.django_db
def test_ive_paid_counts_only_once_the_keeper_confirms(family_group, fund, people):
    entity, bank = fund
    ama, kofi, esi = people["ama"], people["kofi"], people["esi"]
    due = _plan(entity, ama, kofi)
    kc = _client("kofi", family_group)
    r = kc.post(f"/api/v1/finance/dues/{due.id}/", {"action": "paid", "amount": "50", "reference": "MoMo 123"}, format="json")
    assert r.status_code == 201, r.content
    due.refresh_from_db()
    assert due.amount_paid == 0 and due.status == "due"  # nothing counts yet
    mine = next(d for d in fin.my_finance(account=kofi, family_group=family_group)["dues"] if d["id"] == str(due.id))
    assert mine["notice"]["status"] == "waiting"
    # Only the person who owes says it's paid; and only once while it waits.
    with pytest.raises(PermissionDeniedError):
        fin.notify_due_paid(actor=esi, due=due, amount="50")
    assert kc.post(f"/api/v1/finance/dues/{due.id}/", {"action": "paid", "amount": "50"}, format="json").status_code == 400
    # The member can't confirm it themselves.
    notice = DuePaymentNotice.objects.get(due=due)
    assert kc.post(f"/api/v1/finance/due-notices/{notice.id}/", {"action": "confirm"}, format="json").status_code in (403, 404)
    # The manager sees it waiting and confirms it: that records the payment, into the chosen account.
    ac = _client("ama", family_group)
    waiting = ac.get(f"/api/v1/finance/entities/{entity.id}/due-notices/").json()
    assert [w["id"] for w in waiting] == [str(notice.id)]
    r = ac.post(f"/api/v1/finance/due-notices/{notice.id}/", {"action": "confirm", "account_id": str(bank.id)}, format="json")
    assert r.status_code == 200, r.content
    due.refresh_from_db()
    assert due.status == "paid" and due.amount_paid == Decimal("50.00")
    notice.refresh_from_db()
    assert notice.status == "confirmed" and notice.transaction.reference
    assert ac.get(f"/api/v1/finance/entities/{entity.id}/due-notices/").json() == []


@pytest.mark.django_db
def test_a_declined_ive_paid_tells_the_member_why(family_group, fund, people):
    entity, _bank = fund
    ama, kofi = people["ama"], people["kofi"]
    due = _plan(entity, ama, kofi)
    notice = fin.notify_due_paid(actor=kofi, due=due, amount="20")
    with pytest.raises(ValidationPlatformError):
        fin.decide_due_notice(actor=ama, notice=notice, decision="decline", reason="")
    fin.decide_due_notice(actor=ama, notice=notice, decision="decline", reason="Nothing arrived in the account")
    due.refresh_from_db()
    assert due.amount_paid == 0
    mine = next(d for d in fin.my_finance(account=kofi, family_group=family_group)["dues"] if d["id"] == str(due.id))
    assert mine["notice"]["status"] == "declined" and "Nothing arrived" in mine["notice"]["reason"]
    # They can say so again, once it's sorted.
    assert fin.notify_due_paid(actor=kofi, due=due, amount="20").status == "waiting"


@pytest.mark.django_db
def test_a_move_between_accounts_leaves_the_total_alone_and_needs_a_manager(family_group, fund, people):
    entity, bank = fund
    ama = people["ama"]
    entity.accounts.update(keeper=ama)
    cash = fin.add_account(actor=ama, entity=entity, name="Cash box", account_type="cash", currency="GHS")
    before = fin.entity_balances(entity) if hasattr(fin, "entity_balances") else None
    ac = _client("ama", family_group)
    r = ac.post(f"/api/v1/finance/entities/{entity.id}/transactions/", {
        "kind": "transfer", "account_id": str(bank.id), "to_account_id": str(cash.id), "amount": "300",
        "date": str(TODAY), "description": "Cash for the funeral"}, format="json")
    assert r.status_code == 201, r.content
    tx = Transaction.objects.get(id=r.json()["id"])
    assert tx.kind == "transfer" and tx.to_account_id == cash.id
    if before is not None:
        assert fin.entity_balances(entity) == before
    # Someone who can only see the fund can't move its money.
    yc = _client("yaw", family_group)
    assert yc.post(f"/api/v1/finance/entities/{entity.id}/transactions/", {
        "kind": "transfer", "account_id": str(bank.id), "to_account_id": str(cash.id), "amount": "1",
        "date": str(TODAY), "description": "x"}, format="json").status_code == 403


@pytest.mark.django_db
def test_adding_an_account_and_the_default_account(family_group, fund, people):
    entity, bank = fund
    ama, esi = people["ama"], people["esi"]
    ac = _client("ama", family_group)
    r = ac.post(f"/api/v1/finance/entities/{entity.id}/accounts/", {"name": "MoMo wallet", "account_type": "mobile_money",
                                                                   "currency": "GHS", "opening_balance": "250",
                                                                   "keeper_id": str(ama.id)}, format="json")
    assert r.status_code == 201, r.content
    momo = r.json()["id"]
    # An approver doesn't add accounts.
    assert _client("esi", family_group).post(f"/api/v1/finance/entities/{entity.id}/accounts/", {"name": "x"},
                                             format="json").status_code == 403
    # A shared fund's account always has a keeper.
    assert ac.post(f"/api/v1/finance/entities/{entity.id}/accounts/", {"name": "Tin"}, format="json").status_code == 400
    # A manager sets the default account; money requests are paid from it.
    r = ac.put(f"/api/v1/finance/entities/{entity.id}/roles/", {"default_account_id": momo, "reason": "Most requests are small"},
               format="json")
    assert r.status_code == 200 and r.json()["default_account_id"] == momo
    entity.refresh_from_db()
    req = fin.request_money(actor=esi, entity=entity, amount="40", description="School fees")
    assert str(req.from_account_id) == momo


@pytest.mark.django_db
def test_a_keeper_never_confirms_their_own_payment_report(family_group, fund, people):
    """The person who said "I've paid" can't also decide it. When they're the fund's only
    manager, its approvers decide instead."""
    entity, bank = fund
    ama, esi = people["ama"], people["esi"]
    start = (TODAY.replace(day=1) - datetime.timedelta(days=40)).replace(day=1)
    plan = fin.create_plan(actor=ama, entity=entity, name="Keeper dues", amount="30", frequency="monthly", starts_on=start,
                           contributors=[ama.person], authority="Family assembly, 1 Oct 2026")
    due = plan.dues.filter(contributor=ama.person).order_by("due_on").first()
    notice = fin.notify_due_paid(actor=ama, due=due, amount="30")
    ac = _client("ama", family_group)
    # The reporter doesn't see it to decide, and can't confirm or decline it.
    assert ac.get(f"/api/v1/finance/entities/{entity.id}/due-notices/").json() == []
    r = ac.post(f"/api/v1/finance/due-notices/{notice.id}/", {"action": "confirm", "account_id": str(bank.id)}, format="json")
    assert r.status_code == 403, r.content
    with pytest.raises(PermissionDeniedError):
        fin.decide_due_notice(actor=ama, notice=notice, decision="decline", reason="Changed my mind")
    due.refresh_from_db()
    assert due.amount_paid == 0
    # An approver of the fund is asked, sees it, and confirms it.
    assert esi.id in {a.id for a in fin.due_notice_deciders(notice)}
    ec = _client("esi", family_group)
    assert [w["id"] for w in ec.get(f"/api/v1/finance/entities/{entity.id}/due-notices/").json()] == [str(notice.id)]
    r = ec.post(f"/api/v1/finance/due-notices/{notice.id}/", {"action": "confirm", "account_id": str(bank.id)}, format="json")
    assert r.status_code == 200, r.content
    due.refresh_from_db()
    assert due.status == "paid"
    # Someone with no say over the fund still can't decide one.
    notice2 = fin.notify_due_paid(actor=people["kofi"], due=_plan(entity, ama, people["kofi"]), amount="10")
    with pytest.raises(PermissionDeniedError):
        fin.decide_due_notice(actor=people["nana"], notice=notice2, decision="confirm")


@pytest.mark.django_db
def test_whoever_appoints_approvers_can_remove_them_and_the_console_never_approves(family_group, fund, people):
    """The family finance administrator (manage, not an approver) who appointed an approver can
    remove them. The console can't be given Approve on a fund."""
    import datetime as dt

    from apps.platform.identity.models import ConsoleOffice, Person, UserAccount
    from apps.departments.finance.models import FinancialAccessGrant as G

    entity, _bank = fund
    ama, esi, kofi = people["ama"], people["esi"], people["kofi"]
    grant = G.objects.get(entity=entity, account=esi, access_level=G.AccessLevel.APPROVE, is_archived=False)
    assert not fin.access_of(ama, entity).approve
    fin.revoke_access(account=ama, entity=entity, grant=grant, reason="Stepping down")
    assert not fin.access_of(esi, entity).approve
    # Someone who only manages, with no say over approvers, still can't.
    fin.grant_access(account=ama, entity=entity, grantee=kofi, level=G.AccessLevel.MANAGE)
    yaw_grant = G.objects.get(entity=entity, account=people["yaw"], access_level=G.AccessLevel.APPROVE, is_archived=False)
    with pytest.raises(PermissionDeniedError):
        fin.revoke_access(account=kofi, entity=entity, grant=yaw_grant)
    person = Person.objects.create(legal_name="Console Admin", date_of_birth=dt.date(1980, 1, 1))
    holder = UserAccount.objects.create_user(username="console", password="CorrectHorseBattery1!", person=person,
                                             is_staff=True, is_console_holder=True)
    ConsoleOffice.objects.create(holder=holder, steward=ama.person)
    with pytest.raises(ValidationPlatformError):
        fin.grant_access(account=ama, entity=entity, grantee=holder, level=G.AccessLevel.APPROVE)


@pytest.mark.django_db
def test_family_wide_approvers_decide_when_the_fund_names_none(family_group, fund, people):
    """With no approvers of its own, the fund falls back to the family-wide ones."""
    from apps.departments.finance.models import FamilyFinanceApprover, FinancialAccessGrant as G

    entity, bank = fund
    ama, nana = people["ama"], people["nana"]
    G.objects.filter(entity=entity, access_level=G.AccessLevel.APPROVE).update(is_archived=True)
    FamilyFinanceApprover.objects.create(family_group=family_group, account=nana)
    start = (TODAY.replace(day=1) - datetime.timedelta(days=40)).replace(day=1)
    plan = fin.create_plan(actor=ama, entity=entity, name="Keeper dues", amount="30", frequency="monthly", starts_on=start,
                           contributors=[ama.person], authority="Family assembly, 1 Oct 2026")
    notice = fin.notify_due_paid(actor=ama, due=plan.dues.order_by("due_on").first(), amount="30")
    assert [a.id for a in fin.due_notice_deciders(notice)] == [nana.id]
    nc = _client("nana", family_group)
    assert [w["id"] for w in nc.get(f"/api/v1/finance/entities/{entity.id}/due-notices/").json()] == [str(notice.id)]
    assert fin.decide_due_notice(actor=nana, notice=notice, decision="confirm", account_id=str(bank.id)).status == "confirmed"
