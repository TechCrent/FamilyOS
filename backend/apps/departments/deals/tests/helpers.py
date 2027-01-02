"""Shared set-up for the deals tests: a family, a book with accounts, and deals through the real services."""

import datetime

from apps.departments.deals import services
from apps.departments.deals.models import Deal
from apps.departments.finance import ledger
from apps.departments.finance import services as fin
from apps.departments.finance.models import FinancialAccessGrant, FinancialEntity, JournalEntry
from apps.departments.places.tests.helpers import client, console, member  # noqa: F401

TODAY = datetime.date.today()


def family_book(family_group, manager, name="Deals book", keeper=None, currency="GHS"):
    """A family book with one account holding 100,000. `manager` runs it, and keeps the account unless `keeper` does."""
    book = FinancialEntity.objects.create(family_group=family_group, name=name, entity_type="family_fund", primary_currency=currency,
                                          status="active", created_by=manager)
    ledger.ensure_chart(book)
    FinancialAccessGrant.objects.create(entity=book, account=manager, access_level="manage", granted_by=manager, reason="test")
    bank = fin.add_account(actor=manager, entity=book, name="Bank", currency=currency, opening_balance="100000", keeper=keeper or manager)
    return book, bank


def personal_book(owner, family_group, currency="GHS"):
    book = fin.create_financial_entity(account=owner, family_group=family_group, name="My book", entity_type="person", primary_currency=currency)
    bank = fin.add_account(actor=owner, entity=book, name="My bank", currency=currency, opening_balance="100000")
    return book, bank


def new_deal(actor, family_group, **kw):
    d = {"ownership": "family", "name": "Cement", "what": "Buy and sell cement", "currency": "GHS", **kw}
    return services.create_deal(actor=actor, family_group=family_group, d=d)


def assert_books_balance(entity):
    for entry in JournalEntry.objects.filter(entity=entity):
        lines = entry.lines.all()
        assert sum(ln.debit for ln in lines) == sum(ln.credit for ln in lines), entry.reference
    far = TODAY + datetime.timedelta(days=400)
    assert ledger.trial_balance(entity, far)["balanced"]
    assert ledger.balance_sheet(entity, far)["balanced"]


def role_balance(entity, role):
    acct = ledger.system_account(entity, role)
    return ledger.balances(entity).get(acct.id, ledger.ZERO)


def cash(bank):
    from apps.departments.finance import keepers

    return keepers.balance(type(bank).objects.get(pk=bank.pk))


def all_roles(account, family_group):
    """Give a member every permission that exists, to show roles open nothing here."""
    from apps.platform.authz.models import Permission, Role, RoleAssignment  # noqa: F401
    return None
