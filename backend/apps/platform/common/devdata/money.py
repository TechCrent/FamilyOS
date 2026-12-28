"""A house that keeps its own money in Finance (rent, a deposit held for the tenant, a repair), a debt of the family,
debts between Ada and Kwame, and a cash box that Abena holds and they record."""

import datetime

from django.utils import timezone

from apps.departments.finance import area_money, debts, debts_money, debts_split, family_debt
from apps.departments.finance.area_money_records import record_payment as put_in_finance
from apps.departments.finance.models import FinancialEntity, LedgerAccount, Loan
from apps.departments.finance.services import add_account, record_transaction
from apps.platform.identity.models import Person
from apps.departments.properties import services as properties
from apps.departments.properties.models import PropertyAccessGrant


def seed_money(world) -> None:
    _house_money(world.family, world.ada, world.kwame, world.house)
    _family_debt(world.family, world.ada)
    _people_debts(world.family, world.ada, world.kwame)
    _cash_box(world.family, world.ada, world.kwame)


def _house_money(family, ada, kwame, house) -> None:
    if house.finance_entity_id:
        return
    today = timezone.localdate()
    tenancy = house.tenancies.get(tenant_name="Mensah family (Dev)")
    if tenancy.status == "draft":
        tenancy = properties.change_tenancy(account=ada, tenancy=tenancy, action="activate")
    if not PropertyAccessGrant.objects.filter(property=house, grantee=kwame).exists():
        properties.grant_access(account=ada, prop=house, grantee=kwame, actions=["view", "finance"], purpose="Checks the rent (Dev)")

    def paid(kind, amount, days_ago):
        payment = properties.record_payment(account=ada, tenancy=tenancy, amount=amount, kind=kind,
                                            paid_on=today - datetime.timedelta(days=days_ago))
        return properties.verify_payment(account=kwame, payment=payment, accept=True)

    deposit, first, _latest = paid("deposit", "3000.00", 70), paid("rent", "1500.00", 40), paid("rent", "1500.00", 9)
    book = area_money.set_book(actor=ada, family=family, kind="property", area_id=house.id, create=True, name="Accra house money (Dev)",
                               currency=tenancy.currency)
    account = add_account(actor=ada, entity=book, name="House account (Dev)", institution_name="Dev Bank", keeper=ada, currency=tenancy.currency)
    house.refresh_from_db()
    for payment in (deposit, first):  # the last rent stays "Not in Finance yet", so the button that records it can be seen
        put_in_finance(actor=ada, prop=house, payment_id=payment.id, account_id=account.id)
    fix = properties.report_maintenance(account=kwame, prop=house, category="plumbing", description="Kitchen tap leaks (Dev)")
    properties.plan_maintenance(account=ada, request=fix, estimated_cost="220.00", contractor_name="Dev Plumbing")


def _family_debt(family, ada) -> None:
    """Borrowed for the roof, paid back over a year: one payment made, the next one coming."""
    fund = FinancialEntity.objects.get(family_group=family, name="Appiah family fund (Dev)")
    if Loan.objects.filter(entity=fund, direction=Loan.Direction.BORROWED).exists():
        return
    today = timezone.localdate()
    account = fund.accounts.get(name="Fund account (Dev)")
    debt = family_debt.add_debt(
        actor=ada, entity=fund, amount="1200.00", lender_name="Dev Bank", rate=6, plan="instalments", term_months=12,
        first_due_on=today - datetime.timedelta(days=16), purpose="New roof (Dev)", account_id=account.id, date=today - datetime.timedelta(days=46))
    family_debt.repay(actor=ada, loan=debt, account_id=account.id, amount="103.28", date=today - datetime.timedelta(days=16))


def _people_debts(family, ada, kwame) -> None:
    """One agreed and partly paid back, and one waiting for Ada's yes."""
    if debts.mine(ada, family).exists():
        return
    today = timezone.localdate()

    def debt(actor, other, amount, reason, days_ago, **more):
        return debts.add_debt(actor=actor, family_group=family, direction="lent", person_id=str(other.person_id), amount=amount, currency="USD",
                              reason=reason, happened_on=today - datetime.timedelta(days=days_ago), **more)

    fare = debt(ada, kwame, "120.00", "Bus fare to Kumasi (Dev)", 21, pay_back_by=today + datetime.timedelta(days=10))
    debts.answer(actor=kwame, family_group=family, debt_id=fare.id, accept=True)
    debts_money.repay(actor=ada, family_group=family, debt_id=fare.id, amount="50.00", note="First part (Dev)")
    debt(kwame, ada, "35.00", "Birthday cake (Dev)", 3)
    debts_split.split_cost(actor=ada, family_group=family, total="84.00", currency="USD", reason="Weekend groceries (Dev)",
                           sharers=[{"person_id": str(ada.person_id)}, {"person_id": str(kwame.person_id)}, {"outside_name": "Yaa (Dev)"}])


def _cash_box(family, ada, kwame) -> None:
    """Abena holds it but doesn't use the app, so Ada and Kwame record it for her."""
    fund = FinancialEntity.objects.get(family_group=family, name="Appiah family fund (Dev)")
    if fund.accounts.filter(name="Cash box (Dev)").exists():
        return
    abena = Person.objects.get(legal_name="Abena Appiah (Dev)", family_memberships__family_group=family)
    box = add_account(actor=ada, entity=fund, name="Cash box (Dev)", account_type="cash", currency=fund.primary_currency, opening_balance="200.00",
                      held_by=abena, recorders=[ada, kwame])
    spent_on = LedgerAccount.objects.get(entity=fund, code="5000")
    record_transaction(actor=ada, entity=fund, kind="expense", amount="25.00", date=timezone.localdate(), account_id=box.id,
                       description="Drinks for visitors (Dev)", category_id=spent_on.id)
