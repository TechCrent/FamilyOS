"""D07 Phase 2: accounting integrity, privacy, and every workflow's controls."""

import datetime
from decimal import Decimal

import pytest
from django.test import RequestFactory
from django.utils import timezone
from rest_framework.test import APIClient

from apps.platform.authn.services import login_with_password
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.departments.finance import ledger
from apps.departments.finance import services as fin
from apps.departments.finance.models import (
    ContributionDue,
    ExchangeRate,
    ExpenseClaim,
    FinancialAccessGrant,
    JournalEntry,
    JournalLine,
    Loan,
    PaymentRequest,
    Transaction,
)

PASSWORD = "CorrectHorseBattery1!"
TODAY = timezone.localdate()
G = FinancialAccessGrant.AccessLevel


def _member(username, family_group):
    from apps.departments.families.models import FamilyMembership
    from apps.platform.identity.models import Person, UserAccount

    person = Person.objects.create(legal_name=username.title(), date_of_birth=datetime.date(1985, 1, 1))
    account = UserAccount.objects.create_user(username=username, password=PASSWORD, person=person)
    FamilyMembership.objects.create(family_group=family_group, person=person, status=FamilyMembership.MembershipStatus.ACTIVE)
    return account


def _grant_perm(account, family_group, *codes):
    from apps.platform.authz.models import Permission, Role, RoleAssignment

    role = Role.objects.create(family_group=family_group, code=f"r-{account.username}", name="r", department="D07")
    for code in codes:
        role.permissions.add(Permission.objects.get_or_create(code=code, defaults={"name": code, "department": code[:3].upper()})[0])
    RoleAssignment.objects.create(account=account, family_group=family_group, role=role)


def _client(username, family_group):
    request = RequestFactory().post("/api/v1/auth/login/")
    request.request_id = "t"
    request.META["REMOTE_ADDR"] = "127.0.0.1"
    _, token = login_with_password(request=request, username=username, password=PASSWORD,
                                   device_fingerprint=f"{username}-d", family_group_id=str(family_group.id))
    c = APIClient()
    c.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
    c.defaults["HTTP_X_FAMILY_GROUP_ID"] = str(family_group.id)
    return c


def _cat(entity, name):
    return entity.ledger_accounts.get(name=name)


def _assert_books_balance(entity):
    for entry in JournalEntry.objects.filter(entity=entity):
        lines = entry.lines.all()
        assert sum(ln.debit for ln in lines) == sum(ln.credit for ln in lines), entry.reference
    assert ledger.trial_balance(entity, TODAY + datetime.timedelta(days=400))["balanced"]
    assert ledger.balance_sheet(entity, TODAY + datetime.timedelta(days=400))["balanced"]


@pytest.fixture
def people(family_group):
    return {name: _member(name, family_group) for name in ("ama", "kofi", "esi", "yaw", "nana")}


@pytest.fixture
def fund(family_group, people):
    """A family fund: ama manages, esi and yaw approve."""
    ama = people["ama"]
    _grant_perm(ama, family_group, fin.PERM_CREATE_COLLECTIVE)
    entity = fin.create_financial_entity(account=ama, family_group=family_group, name="Family Welfare Fund",
                                         entity_type="family_fund", purpose="Support members in hardship")
    fin.grant_access(account=ama, entity=entity, grantee=people["esi"], level=G.APPROVE)
    fin.grant_access(account=ama, entity=entity, grantee=people["yaw"], level=G.APPROVE)
    with pytest.raises(PermissionDeniedError):  # approving doesn't include sharing access
        fin.grant_access(account=people["esi"], entity=entity, grantee=people["nana"], level=G.VIEW)
    with pytest.raises(ValidationPlatformError):  # and nobody makes themselves an approver
        fin.grant_access(account=ama, entity=entity, grantee=ama, level=G.APPROVE)
    bank = fin.add_account(actor=ama, entity=entity, name="Fund bank account", currency="GHS", opening_balance="10000")
    return entity, bank


@pytest.fixture
def personal(family_group, people):
    ama = people["ama"]
    entity = fin.create_financial_entity(account=ama, family_group=family_group, name="Ama's money", entity_type="person")
    wallet = fin.add_account(actor=ama, entity=entity, name="MoMo", account_type="mobile_money", opening_balance="500")
    return entity, wallet


# --- privacy ------------------------------------------------------------------


@pytest.mark.django_db
def test_personal_finances_are_invisible_even_to_the_most_privileged(family_group, people, personal):
    entity, _ = personal
    kofi = people["kofi"]
    kofi.is_staff = True
    kofi.is_superuser = True
    kofi.save()
    _grant_perm(kofi, family_group, "d01.admin", "d07.finance.view_all", fin.PERM_CREATE_COLLECTIVE, "d02.members.view")
    assert fin.visible_entities(account=kofi, family_group=family_group) == []
    with pytest.raises(PermissionDeniedError):
        fin.get_entity(kofi, family_group, entity.id)
    assert _client("kofi", family_group).get(f"/api/v1/finance/entities/{entity.id}/").status_code == 403


@pytest.mark.django_db
def test_summary_access_shows_totals_but_not_transactions(family_group, people, personal):
    entity, wallet = personal
    ama, kofi = people["ama"], people["kofi"]
    fin.record_transaction(actor=ama, entity=entity, kind="expense", amount="40", date=TODAY, description="Pharmacy - private",
                           account_id=wallet.id, category_id=_cat(entity, "Healthcare").id)
    fin.grant_access(account=ama, entity=entity, grantee=kofi, level=G.SUMMARY)
    c = _client("kofi", family_group)
    assert c.get(f"/api/v1/finance/entities/{entity.id}/").status_code == 200
    assert c.get(f"/api/v1/finance/entities/{entity.id}/reports/income-statement/").json()["total_expenses"] == "40.00"
    assert c.get(f"/api/v1/finance/entities/{entity.id}/transactions/").status_code == 403
    assert c.get(f"/api/v1/finance/entities/{entity.id}/journal/").status_code == 403


@pytest.mark.django_db
def test_grants_expire_and_can_be_revoked_and_only_the_owner_shares_personal(family_group, people, personal):
    entity, _ = personal
    ama, kofi, esi = people["ama"], people["kofi"], people["esi"]
    grant = fin.grant_access(account=ama, entity=entity, grantee=kofi, level=G.MANAGE,
                             expires_at=timezone.now() + datetime.timedelta(hours=1))
    with pytest.raises(PermissionDeniedError):  # a manager of someone else's personal workspace can't re-share it
        fin.grant_access(account=kofi, entity=entity, grantee=esi, level=G.VIEW)
    FinancialAccessGrant.objects.filter(id=grant.id).update(expires_at=timezone.now() - datetime.timedelta(seconds=1))
    assert not fin.access_of(kofi, entity).summary
    grant = fin.grant_access(account=ama, entity=entity, grantee=kofi, level=G.VIEW)
    fin.revoke_access(account=ama, entity=entity, grant=grant)
    assert not fin.access_of(kofi, entity).summary


@pytest.mark.django_db
def test_collective_entities_need_the_family_finance_permission(family_group, people):
    with pytest.raises(PermissionDeniedError):
        fin.create_financial_entity(account=people["kofi"], family_group=family_group, name="X", entity_type="family_fund")


@pytest.mark.django_db
def test_emergency_access_is_read_only(family_group, people, personal):
    from apps.platform.authz.authority import request_emergency_access

    entity, wallet = personal
    kofi = people["kofi"]
    assert not fin.access_of(kofi, entity).summary
    _grant_perm(kofi, family_group, "d13.emergency_access.request")
    request_emergency_access(account=kofi, family_group=family_group, department="D07", resource_type="FinancialEntity",
                             resource_id=str(entity.id), justification="Ama is in hospital; rent is due",
                             verification_method="mfa", duration=datetime.timedelta(hours=1))
    a = fin.access_of(kofi, entity)
    assert a.view and a.via_emergency and not a.manage
    with pytest.raises(PermissionDeniedError):
        fin.record_transaction(actor=kofi, entity=entity, kind="expense", amount="1", date=TODAY, description="x",
                               account_id=wallet.id, category_id=_cat(entity, "Food and groceries").id)


@pytest.mark.django_db
def test_full_account_numbers_are_masked(fund, people):
    entity, _ = fund
    fa = fin.add_account(actor=people["ama"], entity=entity, name="Savings", masked_reference="0012 3456 7890 1234")
    assert fa.masked_reference == "••••1234"


# --- accounting integrity ------------------------------------------------------------


@pytest.mark.django_db
def test_every_movement_posts_a_balanced_journal_and_statements_balance(family_group, people, personal):
    entity, wallet = personal
    ama = people["ama"]
    bank = fin.add_account(actor=ama, entity=entity, name="Bank", opening_balance="2000")
    card = fin.add_account(actor=ama, entity=entity, name="Credit card", account_type="credit", opening_balance="300")
    fin.record_transaction(actor=ama, entity=entity, kind="income", amount="5000", date=TODAY, description="Salary",
                           account_id=bank.id, category_id=_cat(entity, "Salary and wages").id)
    fin.record_transaction(actor=ama, entity=entity, kind="expense", amount="120.50", date=TODAY, description="Groceries",
                           account_id=card.id, category_id=_cat(entity, "Food and groceries").id)
    fin.record_transaction(actor=ama, entity=entity, kind="transfer", amount="1000", date=TODAY, description="Top up MoMo",
                           account_id=bank.id, to_account_id=wallet.id)
    assert ledger.native_balance(bank) == Decimal("6000.00")
    assert ledger.native_balance(wallet) == Decimal("1500.00")
    assert ledger.native_balance(card) == Decimal("420.50")  # what's owed went up
    sheet = ledger.balance_sheet(entity, TODAY)
    assert sheet["net_worth"] == str(Decimal("6000") + Decimal("1500") - Decimal("420.50"))
    _assert_books_balance(entity)


@pytest.mark.django_db
def test_unbalanced_or_cross_entity_journals_are_refused(fund, personal, people):
    entity, _ = fund
    other_entity, _ = personal
    cash = _cat(entity, "Other income")
    with pytest.raises(ValidationPlatformError):
        ledger.post(entity=entity, date=TODAY, description="x", actor=people["ama"],
                    lines=[ledger.Line(cash, debit=Decimal("10")), ledger.Line(_cat(entity, "Other expenses"), credit=Decimal("9"))])
    with pytest.raises(ValidationPlatformError):
        ledger.post(entity=entity, date=TODAY, description="x", actor=people["ama"],
                    lines=[ledger.Line(cash, debit=Decimal("10")), ledger.Line(_cat(other_entity, "Other expenses"), credit=Decimal("10"))])


@pytest.mark.django_db
def test_expected_never_counts_as_actual_and_pending_is_gone(personal, people):
    entity, wallet = personal
    ama = people["ama"]
    salary = _cat(entity, "Salary and wages")
    expected = fin.record_transaction(actor=ama, entity=entity, kind="income", amount="900", date=TODAY, description="Bonus (promised)",
                                      account_id=wallet.id, category_id=salary.id, status="expected")
    with pytest.raises(ValidationPlatformError):  # a ledger, not a bank app
        fin.record_transaction(actor=ama, entity=entity, kind="income", amount="50", date=TODAY, description="Refund (processing)",
                               account_id=wallet.id, category_id=salary.id, status="pending")
    assert ledger.native_balance(wallet) == Decimal("500.00")
    assert ledger.income_statement(entity, TODAY.replace(day=1), TODAY)["total_income"] == "0.00"
    summary = fin.month_summary(entity)
    assert summary["expected_income"] == "900.00" and "pending" not in summary
    fin.change_transaction(actor=ama, tx=expected, action="settle")
    assert ledger.native_balance(wallet) == Decimal("1400.00")


@pytest.mark.django_db
def test_duplicates_are_caught_unless_confirmed(personal, people):
    entity, wallet = personal
    kwargs = {"actor": people["ama"], "entity": entity, "kind": "expense", "amount": "25", "date": TODAY, "description": "Taxi",
              "account_id": wallet.id, "category_id": _cat(entity, "Transport").id}
    fin.record_transaction(**kwargs)
    with pytest.raises(ValidationPlatformError) as err:
        fin.record_transaction(**kwargs)
    assert err.value.code == "possible_duplicate"
    fin.record_transaction(**kwargs, allow_duplicate=True)
    assert entity.transactions.filter(description="Taxi").count() == 2


@pytest.mark.django_db
def test_corrections_reverse_never_edit(personal, people):
    entity, wallet = personal
    ama = people["ama"]
    tx = fin.record_transaction(actor=ama, entity=entity, kind="expense", amount="80", date=TODAY, description="Wrong amount",
                                account_id=wallet.id, category_id=_cat(entity, "Transport").id)
    original = list(JournalLine.objects.filter(entry=tx.journal).values_list("debit", "credit"))
    with pytest.raises(ValidationPlatformError):
        fin.change_transaction(actor=ama, tx=tx, action="reverse", reason="")
    fin.change_transaction(actor=ama, tx=tx, action="reverse", reason="Entered 80 instead of 8")
    tx.refresh_from_db()
    assert tx.status == Transaction.Status.REVERSED and tx.reversal_journal.reversal_of_id == tx.journal_id
    assert list(JournalLine.objects.filter(entry=tx.journal).values_list("debit", "credit")) == original
    assert ledger.native_balance(wallet) == Decimal("500.00")
    with pytest.raises(ValidationPlatformError):
        fin.change_transaction(actor=ama, tx=tx, action="reverse", reason="again")
    _assert_books_balance(entity)


@pytest.mark.django_db
def test_closed_months_are_locked_and_history_stays_reproducible(fund, people):
    entity, bank = fund
    ama, esi, yaw = people["ama"], people["esi"], people["yaw"]
    entity.accounts.update(keeper=ama)
    last_month = (TODAY.replace(day=1) - datetime.timedelta(days=1)).replace(day=10)
    tx = fin.record_transaction(actor=ama, entity=entity, kind="expense", amount="300", date=last_month, description="Hall hire",
                                account_id=bank.id, category_id=_cat(entity, "Family events").id)
    report_before = ledger.income_statement(entity, last_month.replace(day=1), last_month.replace(day=28))
    period = fin.close_period(actor=ama, entity=entity, year=last_month.year, month=last_month.month)
    with pytest.raises(ValidationPlatformError):
        fin.record_transaction(actor=ama, entity=entity, kind="expense", amount="5", date=last_month, description="Late receipt",
                               account_id=bank.id, category_id=_cat(entity, "Family events").id)
    # Reversing a closed-month entry posts in the current month; the closed month's report doesn't change.
    fin.change_transaction(actor=ama, tx=tx, action="reverse", reason="Hall refunded the booking")
    assert ledger.income_statement(entity, last_month.replace(day=1), last_month.replace(day=28)) == report_before
    with pytest.raises(PermissionDeniedError):
        fin.reopen_period(actor=ama, entity=entity, period=period, reason="fix")  # ama only manages
    fin.reopen_period(actor=esi, entity=entity, period=period, reason="Receipt found late")
    assert yaw  # (a second approver exists but isn't needed to reopen)


@pytest.mark.django_db
def test_foreign_currency_needs_a_rate_and_keeps_it(family_group, personal, people):
    entity, wallet = personal
    ama = people["ama"]
    usd = fin.add_account(actor=ama, entity=entity, name="Dollar account", currency="USD")
    with pytest.raises(ValidationPlatformError):
        fin.record_transaction(actor=ama, entity=entity, kind="income", amount="100", date=TODAY, description="Freelance",
                               account_id=usd.id, category_id=_cat(entity, "Other income").id)
    fin.record_rate(actor=ama, family_group=family_group, from_currency="USD", to_currency="GHS", rate="15.5", as_of=TODAY)
    tx = fin.record_transaction(actor=ama, entity=entity, kind="income", amount="100", date=TODAY, description="Freelance",
                                account_id=usd.id, category_id=_cat(entity, "Other income").id)
    assert tx.exchange_rate == Decimal("15.5") and ledger.native_balance(usd) == Decimal("100.00")
    assert ledger.income_statement(entity, TODAY, TODAY)["total_income"] == "1550.00"
    with pytest.raises(ValidationPlatformError):  # history isn't overwritten
        fin.record_rate(actor=ama, family_group=family_group, from_currency="USD", to_currency="GHS", rate="16", as_of=TODAY)
    # A cross-currency transfer books the exchange difference and still balances.
    fin.record_transaction(actor=ama, entity=entity, kind="transfer", amount="50", date=TODAY, description="Convert",
                           account_id=usd.id, to_account_id=wallet.id, to_amount="760")
    assert ledger.native_balance(wallet) == Decimal("1260.00") and ledger.native_balance(usd) == Decimal("50.00")
    assert ExchangeRate.objects.count() == 1
    _assert_books_balance(entity)


@pytest.mark.django_db
def test_reconciliation_marks_only_when_the_statement_agrees(personal, people):
    entity, wallet = personal
    ama = people["ama"]
    fin.record_transaction(actor=ama, entity=entity, kind="expense", amount="100", date=TODAY, description="Airtime",
                           account_id=wallet.id, category_id=_cat(entity, "Communications").id)
    bad = fin.reconcile(actor=ama, fin_account=wallet, statement_date=TODAY, statement_balance="380")
    assert bad.status == "discrepancy" and bad.difference == Decimal("-20.00")
    assert not entity.transactions.filter(status=Transaction.Status.RECONCILED).exists()
    good = fin.reconcile(actor=ama, fin_account=wallet, statement_date=TODAY, statement_balance="400")
    assert good.status == "balanced"
    assert entity.transactions.filter(status=Transaction.Status.RECONCILED).count() == 2
    tx = entity.transactions.get(description="Airtime")
    with pytest.raises(ValidationPlatformError):  # reconciled entries must be disputed before they can be reversed
        fin.change_transaction(actor=ama, tx=tx, action="reverse", reason="x")


# --- budgets --------------------------------------------------------------------------


@pytest.mark.django_db
def test_budget_against_actual_and_independent_approval(fund, people):
    entity, bank = fund
    ama, esi = people["ama"], people["esi"]
    entity.accounts.update(keeper=ama)
    events = _cat(entity, "Family events")
    budget = fin.create_budget(actor=ama, entity=entity, name="2026 events", starts_on=TODAY.replace(month=1, day=1),
                               ends_on=TODAY.replace(month=12, day=31), lines=[{"category_id": events.id, "amount": "1000"}])
    with pytest.raises(PermissionDeniedError):
        fin.change_budget(actor=ama, budget=budget, action="activate")
    fin.change_budget(actor=esi, budget=budget, action="activate")
    fin.record_transaction(actor=ama, entity=entity, kind="expense", amount="950", date=TODAY, description="Reunion",
                           account_id=bank.id, category_id=events.id)
    row = fin.budget_vs_actual(budget)["rows"][0]
    assert row["actual"] == "950.00" and row["percent_used"] == 95 and not row["over"]
    from apps.platform.notifications.models import Notification

    assert Notification.objects.filter(recipient=ama, title__contains="90%").exists()
    revision = fin.change_budget(actor=ama, budget=budget, action="revise", lines=[{"category_id": events.id, "amount": "1500"}])
    fin.change_budget(actor=esi, budget=revision, action="activate")
    budget.refresh_from_db()
    assert budget.status == "superseded" and revision.version == 2


# --- contributions ------------------------------------------------------------------------


@pytest.mark.django_db
def test_contributions_dues_arrears_waivers_and_privacy(family_group, fund, people):
    entity, bank = fund
    ama, kofi, esi, nana = people["ama"], people["kofi"], people["esi"], people["nana"]
    start = (TODAY.replace(day=1) - datetime.timedelta(days=40)).replace(day=1)
    with pytest.raises(ValidationPlatformError):
        fin.create_plan(actor=ama, entity=entity, name="Monthly dues", amount="50", frequency="monthly", starts_on=start,
                        contributors=[kofi.person], authority="")
    plan = fin.create_plan(actor=ama, entity=entity, name="Monthly dues", amount="50", frequency="monthly", starts_on=start,
                           contributors=[kofi.person, esi.person], authority="Family assembly, 1 Oct 2026")
    assert not ContributionDue.objects.filter(contributor=nana.person).exists()  # only named contributors owe anything
    kofi_dues = list(plan.dues.filter(contributor=kofi.person).order_by("due_on"))
    assert len(kofi_dues) >= 2
    first = kofi_dues[0]
    fin.pay_due(actor=ama, due=first, amount="20", account_id=bank.id)
    first.refresh_from_db()
    assert first.status == "partially_paid" and first.outstanding == Decimal("30.00")
    with pytest.raises(ValidationPlatformError):
        fin.pay_due(actor=ama, due=first, amount="31", account_id=bank.id)
    arrears = {r["contributor"]: r for r in fin.arrears(entity)}
    assert Decimal(arrears[str(kofi.person)]["outstanding"]) >= Decimal("30")
    # Kofi sees his own dues without any access to the fund's books.
    mine = fin.my_finance(account=kofi, family_group=family_group)
    assert any(d["plan"] == "Monthly dues" for d in mine["dues"]) and not fin.access_of(kofi, entity).summary
    # Waiving needs an approver, and nobody waives their own.
    with pytest.raises(PermissionDeniedError):
        fin.change_due(actor=ama, due=first, action="waive", reason="hardship")
    esi_due = plan.dues.filter(contributor=esi.person).first()
    with pytest.raises(PermissionDeniedError):
        fin.change_due(actor=esi, due=esi_due, action="waive", reason="mine")
    fin.change_due(actor=esi, due=first, action="waive", reason="Hardship agreed by council")
    first.refresh_from_db()
    assert first.status == "waived" and first.outstanding == 0
    # Reversing a contribution puts it back on the member's dues.
    second = kofi_dues[1]
    tx = fin.pay_due(actor=ama, due=second, amount="50", account_id=bank.id)
    fin.change_transaction(actor=ama, tx=tx, action="reverse", reason="Cheque bounced")
    second.refresh_from_db()
    assert second.status == "due" and second.amount_paid == 0
    _assert_books_balance(entity)


@pytest.mark.django_db
def test_due_reminders_go_to_the_contributor_once_a_week(fund, people):
    from apps.platform.notifications.models import Notification

    entity, _ = fund
    kofi = people["kofi"]
    fin.create_plan(actor=people["ama"], entity=entity, name="Levy", amount="100", frequency="one_time",
                    starts_on=TODAY - datetime.timedelta(days=2), contributors=[kofi.person], authority="Council resolution 3")
    assert fin.remind_dues() == 1 and fin.remind_dues() == 0
    note = Notification.objects.get(recipient=kofi)
    assert "Overdue" in note.title


@pytest.mark.django_db
def test_no_reminder_while_a_payment_report_waits_for_the_keeper(fund, people):
    entity, _ = fund
    kofi = people["kofi"]
    plan = fin.create_plan(actor=people["ama"], entity=entity, name="Levy", amount="100", frequency="one_time",
                           starts_on=TODAY - datetime.timedelta(days=2), contributors=[kofi.person], authority="Council resolution 3")
    fin.generate_dues(plan)
    due = plan.dues.get()
    fin.notify_due_paid(actor=kofi, due=due, amount="100", reference="MoMo 1234")
    assert fin.remind_dues() == 0


# --- payments ---------------------------------------------------------------------------------


@pytest.mark.django_db
def test_maker_checker_cannot_be_bypassed(fund, people):
    entity, bank = fund
    ama, esi, yaw, kofi = people["ama"], people["esi"], people["yaw"], people["kofi"]
    entity.accounts.update(keeper=kofi)
    fin.grant_access(account=ama, entity=entity, grantee=kofi, level=G.MANAGE)
    fin.grant_access(account=ama, entity=entity, grantee=esi, level=G.MANAGE)
    fin.grant_access(account=esi, entity=entity, grantee=ama, level=G.APPROVE)  # ama now both manages and approves
    pay = fin.prepare_payment(actor=ama, entity=entity, kind="vendor", amount="400", from_account_id=bank.id, payee="ECG",
                              description="Electricity for the family house", category_id=_cat(entity, "Utilities").id)
    with pytest.raises(PermissionDeniedError):
        fin.decide_payment(actor=ama, payment=pay, decision="approved")  # own payment, whatever roles she holds
    with pytest.raises(PermissionDeniedError):
        fin.decide_payment(actor=kofi, payment=pay, decision="approved")  # manage isn't approve
    with pytest.raises(ValidationPlatformError):
        fin.change_payment(actor=kofi, payment=pay, action="settle")  # not approved yet
    with pytest.raises(ValidationPlatformError):
        fin.decide_payment(actor=esi, payment=pay, decision="rejected", reason="")
    fin.decide_payment(actor=esi, payment=pay, decision="approved")
    pay.refresh_from_db()
    assert pay.status == "approved"
    with pytest.raises(PermissionDeniedError):
        fin.change_payment(actor=ama, payment=pay, action="initiate")  # the preparer can't send it
    fin.change_payment(actor=kofi, payment=pay, action="initiate", provider_reference="MOMO-123")
    pay.refresh_from_db()
    assert pay.status == "initiated" and pay.transaction is None  # sent is not settled
    assert ledger.native_balance(bank) == Decimal("10000.00")
    fin.change_payment(actor=kofi, payment=pay, action="settle")
    pay.refresh_from_db()
    assert pay.status == "settled" and ledger.native_balance(bank) == Decimal("9600.00")
    assert pay.transaction.journal.approved_by == esi
    _assert_books_balance(entity)


@pytest.mark.django_db
def test_one_approval_is_enough_however_large_and_the_other_approvers_are_told(fund, people):
    """The number of approvers is kept, not the number of approvals."""
    from apps.platform.notifications.models import Notification

    entity, bank = fund
    ama, esi, yaw = people["ama"], people["esi"], people["yaw"]
    with pytest.raises(ValidationPlatformError):  # the two-approval rule is gone
        fin.update_entity(account=ama, entity=entity, changes={"second_approval_threshold": "1000"})
    pay = fin.prepare_payment(actor=ama, entity=entity, kind="distribution", amount="2500", from_account_id=bank.id, payee="Kofi",
                              description="Education grant", category_id=_cat(entity, "Distributions to beneficiaries").id)
    assert pay.required_approvals == 1
    fin.decide_payment(actor=esi, payment=pay, decision="approved")
    pay.refresh_from_db()
    assert pay.status == "approved"
    assert Notification.objects.filter(recipient=yaw, title__contains=f"approved {pay.reference}").exists()
    with pytest.raises(ValidationPlatformError):  # nobody acts on it twice
        fin.decide_payment(actor=yaw, payment=pay, decision="approved")


# --- claims ---------------------------------------------------------------------------------------


@pytest.mark.django_db
def test_expense_claim_full_cycle_with_independent_roles(family_group, fund, people):
    entity, bank = fund
    ama, esi, kofi = people["ama"], people["esi"], people["kofi"]
    events = _cat(entity, "Family events")
    claim = fin.submit_claim(actor=kofi, entity=entity, category_id=events.id, amount="200", spent_on=TODAY,
                             description="Chairs for the funeral reception")
    dup = fin.submit_claim(actor=kofi, entity=entity, category_id=events.id, amount="200", spent_on=TODAY, description="Chairs again")
    assert dup.possible_duplicate_of_id == claim.id
    with pytest.raises(PermissionDeniedError):
        fin.review_claim(actor=ama, claim=claim, decision="approve", pay_from_account_id=bank.id)  # ama manages, isn't an approver
    with pytest.raises(ValidationPlatformError):
        fin.review_claim(actor=esi, claim=claim, decision="partial", approved_amount="150", pay_from_account_id=bank.id)
    fin.review_claim(actor=esi, claim=claim, decision="partial", approved_amount="150", reason="One chair was personal",
                     pay_from_account_id=bank.id)
    claim.refresh_from_db()
    assert claim.status == "awaiting_payment" and claim.payment.status == "approved"
    owed = ledger.system_account(entity, "reimbursements_payable")
    assert ledger.balances(entity)[owed.id] == Decimal("150.00")
    with pytest.raises(PermissionDeniedError):
        fin.change_payment(actor=esi, payment=claim.payment, action="settle")  # an approver who keeps nothing
    with pytest.raises(PermissionDeniedError, match="Choose a keeper first"):
        fin.change_payment(actor=ama, payment=claim.payment, action="settle")
    entity.accounts.filter(pk=bank.pk).update(keeper=ama)
    fin.change_payment(actor=ama, payment=claim.payment, action="settle")
    claim.refresh_from_db()
    assert claim.status == "reimbursed" and ledger.balances(entity)[owed.id] == 0
    fin.change_claim(actor=kofi, claim=claim, action="dispute", reason="The chair was for the reception too")
    assert fin.my_finance(account=kofi, family_group=family_group)["claims"][0]["reference"] in {claim.reference, dup.reference}
    with pytest.raises(PermissionDeniedError):
        fin.change_claim(actor=ama, claim=dup, action="cancel")
    fin.change_claim(actor=kofi, claim=dup, action="cancel")
    _assert_books_balance(entity)


@pytest.mark.django_db
def test_nobody_reviews_their_own_claim(fund, people):
    entity, bank = fund
    esi = people["esi"]
    claim = fin.submit_claim(actor=esi, entity=entity, category_id=_cat(entity, "Transport").id, amount="30", spent_on=TODAY,
                             description="Taxi to the bank")
    with pytest.raises(PermissionDeniedError):
        fin.review_claim(actor=esi, claim=claim, decision="approve", pay_from_account_id=bank.id)


# --- loans ------------------------------------------------------------------------------------------


@pytest.mark.django_db
def test_family_loan_lifecycle(family_group, fund, people):
    entity, bank = fund
    ama, esi, kofi, yaw = people["ama"], people["esi"], people["kofi"], people["yaw"]
    fin.grant_access(account=ama, entity=entity, grantee=yaw, level=G.MANAGE)
    loan = fin.create_loan(actor=ama, entity=entity, direction="lent", counterparty="Kofi", counterparty_person=kofi.person,
                           principal="1200", term_months=12, first_due_on=TODAY + datetime.timedelta(days=30),
                           annual_interest_rate="12", purpose="School fees")
    assert loan.status == "application"
    with pytest.raises(PermissionDeniedError):
        fin.change_loan(actor=ama, loan=loan, action="approve")
    fin.change_loan(actor=esi, loan=loan, action="approve")
    fin.change_loan(actor=ama, loan=loan, action="disburse", account_id=bank.id)
    payout = PaymentRequest.objects.get(kind="loan_disbursement", source_id=str(loan.id))
    assert payout.status == "approved"
    with pytest.raises(PermissionDeniedError, match="Nobody keeps"):  # an approver, even one who manages the fund
        fin.change_payment(actor=yaw, payment=payout, action="settle", date=TODAY - datetime.timedelta(days=30))
    entity.accounts.filter(pk=bank.pk).update(keeper=ama)
    fin.change_payment(actor=ama, payment=payout, action="settle", date=TODAY - datetime.timedelta(days=30))
    loan.refresh_from_db()
    assert loan.status == "active" and loan.principal_outstanding == Decimal("1200.00")
    sched = fin.schedule(loan)
    assert len(sched["rows"]) == 12 and Decimal(sched["rows"][-1]["balance_after"]) == 0
    # 30 days at 12% on 1200 = 11.84 interest; the rest goes to principal.
    fin.change_loan(actor=ama, loan=loan, action="repay", account_id=bank.id, amount="111.84", date=TODAY)
    loan.refresh_from_db()
    assert loan.interest_paid == Decimal("11.84") and loan.principal_outstanding == Decimal("1100.00")
    mine = fin.my_finance(account=kofi, family_group=family_group)["loans"]
    assert mine[0]["outstanding"] == "1100.00" and not fin.access_of(kofi, entity).summary
    with pytest.raises(ValidationPlatformError):
        fin.change_loan(actor=ama, loan=loan, action="repay", account_id=bank.id, amount="5000", date=TODAY)
    fin.change_loan(actor=esi, loan=loan, action="write_off", reason="Agreed by council after hardship")
    loan.refresh_from_db()
    assert loan.status == "written_off" and loan.principal_outstanding == 0
    _assert_books_balance(entity)


@pytest.mark.django_db
def test_no_one_approves_a_loan_to_themselves(fund, people):
    entity, _ = fund
    esi = people["esi"]
    loan = fin.create_loan(actor=people["ama"], entity=entity, direction="lent", counterparty="Esi", counterparty_person=esi.person,
                           principal="500", term_months=5, first_due_on=TODAY)
    with pytest.raises(PermissionDeniedError):
        fin.change_loan(actor=esi, loan=loan, action="approve")


@pytest.mark.django_db
def test_borrowing_is_a_liability(personal, people):
    entity, wallet = personal
    ama = people["ama"]
    loan = fin.create_loan(actor=ama, entity=entity, direction="borrowed", counterparty="Bank of Ghana Credit Union",
                           principal="3000", term_months=6, first_due_on=TODAY, annual_interest_rate="0")
    fin.change_loan(actor=ama, loan=loan, action="receive", account_id=wallet.id)
    sheet = ledger.balance_sheet(entity, TODAY)
    assert sheet["total_liabilities"] == "3000.00" and sheet["net_worth"] == "500.00"
    fin.change_loan(actor=ama, loan=loan, action="repay", account_id=wallet.id, amount="500")
    assert ledger.balance_sheet(entity, TODAY)["total_liabilities"] == "2500.00"
    _assert_books_balance(entity)


# --- API and integrations -------------------------------------------------------------------------


@pytest.mark.django_db
def test_api_flow(family_group, fund, people):
    entity, bank = fund
    entity.accounts.update(keeper=people["ama"])
    ama = _client("ama", family_group)
    kofi = _client("kofi", family_group)
    base = f"/api/v1/finance/entities/{entity.id}/"
    detail = ama.get(base).json()
    assert detail["access"]["manage"] and detail["accounts"][0]["balance"] == "10000.00"
    groceries = next(c["id"] for c in detail["categories"] if c["name"] == "Food and groceries")
    r = ama.post(base + "transactions/", {"kind": "expense", "amount": "75", "date": str(TODAY), "description": "Rice",
                                          "account_id": str(bank.id), "category_id": groceries}, format="json")
    assert r.status_code == 201, r.json()
    dup = ama.post(base + "transactions/", {"kind": "expense", "amount": "75", "date": str(TODAY), "description": "Rice",
                                            "account_id": str(bank.id), "category_id": groceries}, format="json")
    assert dup.status_code == 400 and dup.json()["error"]["code"] == "possible_duplicate"
    assert ama.get(base + "reports/trial-balance/").json()["balanced"]
    assert kofi.get(base + "transactions/").status_code == 403
    # Any member can claim against a collective fund, and sees it under "me".
    mine = kofi.get("/api/v1/finance/me/").json()
    assert any(e["id"] == str(entity.id) for e in mine["claimable"])
    claim = kofi.post(base + "claims/", {"category_id": groceries, "amount": "12", "spent_on": str(TODAY),
                                         "description": "Bread for the meeting"}, format="json")
    assert claim.status_code == 201
    assert kofi.get("/api/v1/finance/me/").json()["claims"][0]["status"] == "submitted"
    assert ama.get(base + "events/").status_code == 200


@pytest.mark.django_db
def test_analytics_spending_counts_only_visible_entities(family_group, personal, fund, people):
    from apps.departments.analytics import services as an

    entity, wallet = personal
    ama, kofi = people["ama"], people["kofi"]
    fin.record_transaction(actor=ama, entity=entity, kind="expense", amount="40", date=TODAY, description="Lunch",
                           account_id=wallet.id, category_id=_cat(entity, "Food and groceries").id)
    assert {r["label"]: r["value"] for r in an.run(account=ama, family_group=family_group, code="d07.spending.this_month")["rows"]} == {
        "Food and groceries": 40.0}
    assert an.run(account=kofi, family_group=family_group, code="d07.spending.this_month")["rows"] == []


# --- outsider-review regressions -------------------------------------------


@pytest.mark.django_db
def test_approvers_who_dont_manage_can_use_their_powers_through_the_api(family_group, fund, people):
    entity, bank = fund
    ama = people["ama"]
    esi = _client("esi", family_group)  # approve only
    base = f"/api/v1/finance/entities/{entity.id}/"
    budget = fin.create_budget(actor=ama, entity=entity, name="B", starts_on=TODAY.replace(day=1), ends_on=TODAY,
                               lines=[{"category_id": _cat(entity, "Utilities").id, "amount": "100"}])
    assert esi.post(base + f"budgets/{budget.id}/", {"action": "activate"}, format="json").status_code == 200
    assert esi.patch(base, {"name": "Renamed"}, format="json").status_code == 403  # approving isn't managing
    last_month = TODAY.replace(day=1) - datetime.timedelta(days=1)
    period = fin.close_period(actor=ama, entity=entity, year=last_month.year, month=last_month.month)
    r = esi.post(base + "periods/", {"action": "reopen", "period_id": str(period.id), "reason": "Late bank charge"}, format="json")
    assert r.status_code == 200 and r.json()["status"] == "open"


@pytest.mark.django_db
def test_loan_and_payment_transactions_are_corrected_through_their_workflow(fund, personal, people):
    entity, wallet = personal
    ama = people["ama"]
    loan = fin.create_loan(actor=ama, entity=entity, direction="borrowed", counterparty="Credit union", principal="1000",
                           term_months=4, first_due_on=TODAY)
    fin.change_loan(actor=ama, loan=loan, action="receive", account_id=wallet.id)
    fin.change_loan(actor=ama, loan=loan, action="repay", account_id=wallet.id, amount="250")
    repayment = entity.transactions.get(kind="loan_repayment")
    with pytest.raises(ValidationPlatformError):
        fin.change_transaction(actor=ama, tx=repayment, action="reverse", reason="typo")
    loan.refresh_from_db()
    assert loan.principal_outstanding == Decimal("750.00")


@pytest.mark.django_db
def test_only_bookkeepers_record_shared_exchange_rates(family_group, people, personal):
    with pytest.raises(PermissionDeniedError):
        fin.record_rate(actor=people["kofi"], family_group=family_group, from_currency="USD", to_currency="GHS", rate="1", as_of=TODAY)
    fin.record_rate(actor=people["ama"], family_group=family_group, from_currency="USD", to_currency="GHS", rate="15", as_of=TODAY)


@pytest.mark.django_db
def test_csv_export_is_audited_and_neutralises_formulas(family_group, personal, people):
    from apps.platform.audit.models import AuditRecord

    entity, wallet = personal
    fin.record_transaction(actor=people["ama"], entity=entity, kind="expense", amount="9", date=TODAY,
                           description="=HYPERLINK(\"http://evil\")", account_id=wallet.id, category_id=_cat(entity, "Other expenses").id)
    r = _client("ama", family_group).get(f"/api/v1/finance/entities/{entity.id}/export/transactions.csv")
    body = r.content.decode()
    assert r.status_code == 200 and "'=HYPERLINK" in body and "MoMo" in body
    assert AuditRecord.objects.filter(action="finance.exported").exists()
    assert _client("kofi", family_group).get(f"/api/v1/finance/entities/{entity.id}/export/transactions.csv").status_code == 403


@pytest.mark.django_db
def test_transactions_say_whether_money_came_in_or_went_out(family_group, personal, people):
    """The opening balance was shown as money out."""
    entity, wallet = personal
    ama = people["ama"]
    card = fin.add_account(actor=ama, entity=entity, name="Card", account_type="credit")
    fin.record_transaction(actor=ama, entity=entity, kind="expense", amount="20", date=TODAY, description="Fuel",
                           account_id=card.id, category_id=_cat(entity, "Transport").id)
    rows = {t["description"]: t["direction"] for t in
            _client("ama", family_group).get(f"/api/v1/finance/entities/{entity.id}/transactions/").json()}
    assert rows["Opening balance of MoMo"] == "in" and rows["Fuel"] == "out"


@pytest.mark.django_db
def test_bad_query_parameters_are_client_errors(family_group, personal):
    entity, _ = personal
    r = _client("ama", family_group).get(f"/api/v1/finance/entities/{entity.id}/transactions/?limit=lots")
    assert r.status_code == 400

@pytest.mark.django_db
def test_a_share_until_a_date_lasts_to_the_end_of_that_day(fund, people, family_group):
    """The console sends a bare date; it used to be a 500."""
    from django.utils import timezone

    entity, _ = fund
    c = _client("ama", family_group)
    day = TODAY + datetime.timedelta(days=5)
    r = c.post(f"/api/v1/finance/entities/{entity.id}/grants/", {"username": "kofi", "level": "view", "reason": "Helping this month",
                                                                 "expires_at": day.isoformat()}, format="json")
    assert r.status_code == 201, r.content
    from apps.departments.finance.models import FinancialAccessGrant

    g = FinancialAccessGrant.objects.get(id=r.json()["id"])
    assert timezone.localtime(g.expires_at).date() == day and timezone.localtime(g.expires_at).hour == 23
    listed = c.get(f"/api/v1/finance/entities/{entity.id}/grants/").json()
    rows = listed["grants"] if isinstance(listed, dict) else listed
    assert any(x["id"] == str(g.id) and x["expires_at"] for x in rows)
