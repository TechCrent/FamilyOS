"""Shared setup for the debt tests."""

import datetime

import pytest
from django.utils import timezone

from apps.departments.finance import services as fin
from apps.departments.finance.tests.test_finance_children import _child
from apps.departments.finance.tests.test_finance_phase2 import _client, _grant_perm, _member

TODAY = timezone.localdate()
DAY = datetime.timedelta(days=1)


@pytest.fixture
def folks(family_group):
    """ama, kofi, esi and yaw are adults; boss is a finance administrator and, once `signed_in` runs, holds the console; abena is 12; zed is Circle."""
    p = {n: _member(n, family_group) for n in ("ama", "kofi", "esi", "yaw", "boss")}
    _grant_perm(p["boss"], family_group, fin.PERM_CREATE_COLLECTIVE)
    p["abena"] = _child(family_group, "abena", 12)
    p["zed"] = _member("zed", family_group)
    p["zed"].realm = "outside"
    p["zed"].save()
    return p


def personal_book(account, family_group, money="500", currency="GHS"):
    """The person's own book with one account, and that account."""
    book = fin.create_financial_entity(account=account, family_group=family_group, name=f"{account.username}'s money", entity_type="person")
    wallet = fin.add_account(actor=account, entity=book, name="Phone wallet", account_type="mobile_money", currency=currency, opening_balance=money)
    return book, wallet


def signed_in(folks, family_group):
    """A signed-in API client for everyone, then boss becomes the console holder. (Once a console holder exists, a new device waits
    for their approval, so everyone signs in first.)"""
    clients = {}
    for who in folks:
        try:
            clients[who] = _client(who, family_group)
        except Exception:  # noqa: BLE001 - a Circle or child account may not sign in this way; then it has no API calls to make
            continue
    folks["boss"].is_console_holder = True
    folks["boss"].save()
    return clients


__all__ = ["folks", "personal_book", "signed_in", "_client", "TODAY", "DAY"]
