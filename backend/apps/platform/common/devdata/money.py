"""A house that keeps its own money in Finance: rent, a deposit held for the tenant, and a repair."""

import datetime

from django.utils import timezone

from apps.departments.finance import area_money
from apps.departments.finance.area_money_records import record_payment as put_in_finance
from apps.departments.finance.services import add_account
from apps.departments.properties import services as properties
from apps.departments.properties.models import PropertyAccessGrant


def seed_money(world) -> None:
    _house_money(world.family, world.ada, world.kwame, world.house)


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
