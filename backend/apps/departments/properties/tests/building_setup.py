"""Shared set-up for the building tests: a family property with people who have no special roles, a book, and helpers."""

import datetime

from django.utils import timezone

from apps.departments.finance import area_money as am
from apps.departments.finance import ledger
from apps.departments.finance import services as fin
from apps.departments.finance.models import FinancialAccessGrant
from apps.departments.places.tests.helpers import client, console, member  # noqa: F401
from apps.departments.properties import building as b
from apps.departments.properties import building_money as bm
from apps.departments.properties import parts
from apps.departments.properties import services as ps

from .test_property_stage1 import _grant

TODAY = timezone.localdate()


def build_family(family_group, *, others=("kofi", "ama", "esi", "yaw")):
    """boss holds the property administrator role (the owner's authority). The rest have no roles."""
    p = {"boss": member("boss", family_group)}
    _grant(p["boss"], family_group, ps.PERM_ADMIN, fin.PERM_CREATE_COLLECTIVE)
    for n in others:
        p[n] = member(n, family_group)
    return p


def family_house(p, family_group, name="Lakeside Hotel", **kw):
    prop = ps.propose_property(account=p["kofi"], family_group=family_group, name=name, city="Accra", **kw)
    ps.review_registration(account=p["boss"], prop=prop, decision="approve")
    return prop


def give(p, prop, who, actions, *where):
    return ps.grant_access(account=p["boss"], prop=prop, grantee=p[who], actions=actions, purpose="Works on it", component_ids=[w.id for w in where])


def house_book(p, family_group, prop, keeper=None):
    book = am.set_book(actor=p["boss"], family=family_group, kind="property", area_id=prop.id, create=True, name="House book")
    bank = fin.add_account(actor=p["boss"], entity=book, name="Bank", currency="GHS", opening_balance="100000", keeper=keeper)
    prop.refresh_from_db()
    return book, bank


def manage(book, account, by):
    FinancialAccessGrant.objects.create(entity=book, account=account, access_level="manage", granted_by=by, reason="test")


def project(p, prop, who="kofi", name="New wing", **kw):
    return b.create_project(account=p[who], prop=prop, d={"name": name, **kw})


def stage(p, prop, proj, who="kofi", name="Foundation", **kw):
    return b.add_stage(account=p[who], prop=prop, project=proj, d={"name": name, **kw})


def cost(p, prop, st, who="kofi", amount="500", contractor_name="Kofi Mensah", what="Digging", **kw):
    return b.propose_cost(account=p[who], prop=prop, stage=st, d={"what": what, "amount": amount, "contractor_name": contractor_name, **kw})


def agreed_cost(p, prop, st, amount="800", **kw):
    c = cost(p, prop, st, amount=amount, **kw)
    assert c.status == "agreed"
    return c


def pay(p, prop, c, who, amount, bank=None, day=None, **kw):
    d = {"amount": amount, "date": str(day or TODAY), **kw}
    if bank is not None:
        d["account_id"] = str(bank.id)
    return bm.pay_cost(account=p[who] if isinstance(who, str) else who, prop=prop, cost=c, d=d)


def balanced(book):
    from apps.departments.deals.tests.helpers import assert_books_balance

    assert_books_balance(book)


def close_month(book, day):
    period = ledger.period_for(book, day)
    period.status = "closed"
    period.save()
    return period


def last_month() -> datetime.date:
    return (TODAY.replace(day=1) - datetime.timedelta(days=3))
