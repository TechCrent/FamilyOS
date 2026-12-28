"""Deleted records in the overview totals and the money history."""

import datetime

import pytest
from django.utils import timezone

from apps.departments.finance import changes
from apps.departments.finance import services as fin

from .test_changes_delete import _bill, _confirmed, _say, console  # noqa: F401
from .test_finance_requests import fund  # noqa: F401
from .test_finance_totals_history import _held, _principal

TODAY = timezone.localdate()
D = datetime.timedelta


def _client(username, family_group):
    """Signed in without the new-device step (the console fixture makes new devices wait for its approval)."""
    from rest_framework.test import APIClient

    from apps.platform.identity.models import UserAccount

    c = APIClient()
    c.force_authenticate(UserAccount.objects.get(username=username))
    c.defaults["HTTP_X_FAMILY_GROUP_ID"] = str(family_group.id)
    return c


def _get(who, family_group, path, **params):
    r = _client(who, family_group).get(path, params)
    assert r.status_code == 200, r.content
    return r.json()


def _delete(p, console, who, kind, obj, family_group, approver="yaw"):
    c = changes.ask(actor=p[who], family_group=family_group, kind="delete", target_type=kind, target_id=obj.id, reason="Mistake", approver_id=p[approver].id)
    _say(c, p[approver]), _say(c, console)
    c.refresh_from_db()
    return c


def _history(who, family_group):
    r = _client(who, family_group).get("/api/v1/finance/history/", {"investments": "1"})
    assert r.status_code == 200, r.content
    return r.text


@pytest.mark.django_db
def test_a_deleted_investment_leaves_the_totals_and_history_and_returns_on_restore(fund, console, family_group):
    p, e, bank, cash = fund
    _confirmed(bank, cash)
    inv = _bill(p, e, bank, name="Wrong bill")
    assert _principal(_get("kofi", family_group, "/api/v1/finance/totals/")) == "1000.00" and "Wrong bill" in _history("kofi", family_group)
    c = _delete(p, console, "kofi", "investment", inv, family_group)
    assert c.status == "done", c.note
    data = _get("kofi", family_group, "/api/v1/finance/totals/")
    assert _principal(data) is None and _held(data)["held"] == "5300.00"  # the money is back in the account, counted once
    # The money did move and come back: the book keeps that as a reversed record, and no live investment row is left.
    rows = [x for x in __import__("json").loads(_history("kofi", family_group)) if "Wrong bill" in x.get("description", "")]
    assert rows and all(x["status"] == "reversed" for x in rows) and not any(x.get("investment_id") == str(inv.id) and x["status"] != "reversed" for x in rows)
    changes.restore(actor=p["kofi"], family_group=family_group, change_id=c.id)
    assert "Wrong bill" in _history("kofi", family_group)
    assert _principal(_get("kofi", family_group, "/api/v1/finance/totals/")) == "1000.00"


@pytest.mark.django_db
def test_a_deleted_book_leaves_the_totals_and_history_and_its_records_are_kept(fund, console, family_group):
    p, e, bank, cash = fund
    mine = fin.create_financial_entity(account=p["esi"], family_group=family_group, name="Esi's money", entity_type="person")
    wallet = fin.add_account(actor=p["esi"], entity=mine, name="MoMo", account_type="mobile_money", opening_balance="500")
    fin.record_transaction(actor=p["esi"], entity=mine, kind="expense", amount="500", date=TODAY, description="Private spend",
                           account_id=wallet.id, category_id=mine.ledger_accounts.filter(kind="expense").first().id)
    assert "Private spend" in _history("esi", family_group)
    books = _get("esi", family_group, "/api/v1/finance/totals/")["funds"]["books"]
    c = _delete(p, console, "esi", "book", mine, family_group, approver="kofi")
    assert c.status == "done", c.note
    assert "Private spend" not in _history("esi", family_group)
    assert _get("esi", family_group, "/api/v1/finance/totals/")["funds"]["books"] == books - 1
    from apps.departments.finance.models import Transaction

    assert Transaction.objects.filter(entity_id=mine.id).count() == 2  # kept, only hidden
    changes.restore(actor=p["esi"], family_group=family_group, change_id=c.id)
    assert "Private spend" in _history("esi", family_group)
    assert _get("esi", family_group, "/api/v1/finance/totals/")["funds"]["books"] == books
