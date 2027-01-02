"""A fund's managers hear, for information, when someone else is asked to approve."""

import pytest
from django.utils import timezone

from apps.departments.finance import changes
from apps.departments.finance import services as fin
from apps.departments.finance.models import FinancialAccessGrant, LedgerAccount
from apps.platform.identity.models import ConsoleOffice, UserAccount
from apps.platform.notifications.models import Notification
from apps.platform.notifications.services import restricted_ids

from .test_finance_requests import fund  # noqa: F401

G = FinancialAccessGrant.AccessLevel
WAITING = "Waiting for approval"


def _told(title=WAITING):
    return sorted(Notification.objects.filter(title__startswith=title).values_list("recipient__username", flat=True))


def _category(e):
    return LedgerAccount.objects.filter(entity=e, kind=LedgerAccount.Kind.EXPENSE).first()


def _claim(p, e, who="abena"):
    category = _category(e)
    return fin.submit_claim(actor=p[who], entity=e, category_id=category.id, amount="40", spent_on=timezone.localdate(), description="Bus fare")


@pytest.mark.django_db
def test_managers_hear_about_a_childs_claim_and_can_open_it(fund):  # noqa: F811
    p, e, *_ = fund
    _claim(p, e)
    assert _told("Expense claim to review") == ["ama", "yaw"]
    assert _told() == ["admin", "kofi"]  # the two managers: not esi, who only looks, nor the child
    note = Notification.objects.get(recipient=p["kofi"], title__startswith=WAITING)
    assert "To decide: " in note.body and "Bus fare" in note.body and not note.requires_acknowledgement
    assert not restricted_ids([note], account=p["kofi"])


@pytest.mark.django_db
def test_nobody_hears_twice(fund):  # noqa: F811
    p, e, *_ = fund
    fin.grant_access(account=p["admin"], entity=e, grantee=p["yaw"], level=G.MANAGE)
    _claim(p, e, "kofi")  # a manager's own claim; yaw both manages and approves
    assert _told() == ["admin"]
    fin.request_money(actor=p["nana"], entity=e, amount="50", description="School fees")
    assert _told() == ["admin", "admin"]  # kofi keeps the money, so was asked already


@pytest.mark.django_db
def test_whoever_runs_the_console_hears_once_on_their_own_account(fund):  # noqa: F811
    p, e, *_ = fund
    UserAccount.objects.filter(id=p["admin"].id).update(is_console_holder=True)
    ConsoleOffice.objects.create(holder=p["admin"], steward=p["kofi"].person)
    _claim(p, e)
    assert _told() == ["kofi"]


@pytest.mark.django_db
def test_a_payment_a_loan_and_a_change_to_the_books(fund):  # noqa: F811
    p, e, bank, _ = fund
    fin.prepare_payment(actor=p["kofi"], entity=e, kind="vendor", amount="60", from_account_id=str(bank.id), payee="Printer",
                        description="Cards", category_id=_category(e).id)
    assert _told() == ["admin"]
    fin.create_loan(actor=p["kofi"], entity=e, direction="lent", counterparty="Kwesi", principal="100", term_months=2, first_due_on=timezone.localdate())
    assert _told() == ["admin", "admin"]
    spare = fin.add_account(actor=p["admin"], entity=e, name="Spare", currency="GHS")
    changes.ask(actor=p["kofi"], family_group=e.family_group, kind="delete", target_type="account", target_id=str(spare.id), reason="Not used",
                approver_id=str(p["yaw"].id))
    assert _told() == ["admin"] * 3


@pytest.mark.django_db
def test_a_private_book_tells_nobody(fund, family_group):  # noqa: F811
    p, *_ = fund
    own = fin.create_financial_entity(account=p["nana"], family_group=family_group, name="Mine", entity_type="person")
    fin.grant_access(account=p["nana"], entity=own, grantee=p["esi"], level=G.MANAGE)
    assert fin.managers_to_tell(own) == []
