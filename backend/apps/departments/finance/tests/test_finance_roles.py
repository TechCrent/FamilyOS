"""Finance phase 1: keepers, approvers (fund and family-wide), linked members, and what
children see."""

import datetime

import pytest
from django.utils import timezone

from apps.departments.finance import services as fin
from apps.departments.finance.models import FamilyFinanceApprover, FinancialAccessGrant
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.platform.notifications.models import Notification

from .test_finance_phase2 import _cat, _client, _grant_perm, _member

G = FinancialAccessGrant.AccessLevel
TODAY = timezone.localdate()


def _child(username, family_group, age=12):
    acct = _member(username, family_group)
    acct.person.date_of_birth = TODAY.replace(year=TODAY.year - age) - datetime.timedelta(days=1)
    acct.person.save(update_fields=["date_of_birth"])
    return acct


@pytest.fixture
def family(family_group):
    """ama sets funds up (family finance administrator); kofi and esi are adults; abena is 12."""
    people = {n: _member(n, family_group) for n in ("ama", "kofi", "esi", "yaw")}
    people["abena"] = _child("abena", family_group)
    _grant_perm(people["ama"], family_group, fin.PERM_CREATE_COLLECTIVE)
    fund = fin.create_financial_entity(account=people["ama"], family_group=family_group, name="Reunion fund", entity_type="family_fund")
    bank = fin.add_account(actor=people["ama"], entity=fund, name="Fund bank", currency="GHS", opening_balance="5000")
    return people, fund, bank


@pytest.mark.django_db
def test_family_wide_approvers_cover_funds_without_their_own(family_group, family):
    people, fund, _ = family
    ama, kofi, esi, yaw = (people[n] for n in ("ama", "kofi", "esi", "yaw"))
    assert fin.approvers(fund) == []
    with pytest.raises(PermissionDeniedError):  # only the console or a finance administrator sets them
        fin.add_family_approver(actor=kofi, family_group=family_group, account=esi)
    with pytest.raises(ValidationPlatformError):  # and never themselves
        fin.add_family_approver(actor=ama, family_group=family_group, account=ama)
    fin.add_family_approver(actor=ama, family_group=family_group, account=kofi)
    fin.add_family_approver(actor=ama, family_group=family_group, account=esi)  # one or more
    assert {a.username for a in fin.approvers(fund)} == {"kofi", "esi"}
    assert fin.access_of(kofi, fund).approve and fin.access_of(kofi, fund).view
    assert fund in fin.visible_entities(account=kofi, family_group=family_group)
    assert Notification.objects.filter(recipient=kofi, title__contains="approve the family").exists()
    # A fund that names its own approvers uses only those.
    fin.grant_access(account=ama, entity=fund, grantee=yaw, level=G.APPROVE)
    assert [a.username for a in fin.approvers(fund)] == ["yaw"]
    assert not fin.access_of(kofi, fund).approve
    # Personal books never use family approvers.
    mine = fin.create_financial_entity(account=kofi, family_group=family_group, name="Kofi's money", entity_type="person")
    assert fin.approvers(mine) == []
    with pytest.raises(ValidationPlatformError):
        fin.add_family_approver(actor=ama, family_group=family_group, account=people["abena"])  # under 18


@pytest.mark.django_db
def test_keepers_hold_the_money_and_hand_it_over(family_group, family):
    people, fund, bank = family
    ama, kofi, esi, yaw = (people[n] for n in ("ama", "kofi", "esi", "yaw"))
    fin.add_family_approver(actor=ama, family_group=family_group, account=yaw)
    with pytest.raises(PermissionDeniedError):
        fin.set_roles(actor=kofi, entity=fund, changes={"keeper": kofi})
    fin.set_roles(actor=ama, entity=fund, changes={"keeper": kofi, "second_keeper": esi, "default_account_id": str(bank.id)})
    fund.refresh_from_db()
    assert (fund.keeper, fund.second_keeper, fund.default_account) == (kofi, esi, bank)
    a = fin.access_of(kofi, fund)
    assert a.keeper and a.manage and not a.approve
    assert Notification.objects.filter(recipient=kofi, title__contains="You now hold").exists()
    with pytest.raises(ValidationPlatformError):
        fin.set_roles(actor=ama, entity=fund, changes={"second_keeper": kofi})  # two different people
    with pytest.raises(ValidationPlatformError):
        fin.set_roles(actor=ama, entity=fund, changes={"keeper": people["abena"]})  # under 18
    # A keeper may change the default account, not who keeps.
    other = fin.add_account(actor=kofi, entity=fund, name="Cash box", account_type="cash", currency="GHS")
    fin.set_roles(actor=kofi, entity=fund, changes={"default_account_id": str(other.id)})
    with pytest.raises(PermissionDeniedError):
        fin.set_roles(actor=kofi, entity=fund, changes={"second_keeper": None})
    # Handing over: only a keeper, with a reason; the approvers hear of it.
    with pytest.raises(PermissionDeniedError):
        fin.hand_over(actor=yaw, entity=fund, to=yaw, reason="x")
    with pytest.raises(ValidationPlatformError):
        fin.hand_over(actor=kofi, entity=fund, to=ama, reason="")
    with pytest.raises(ValidationPlatformError):
        fin.hand_over(actor=kofi, entity=fund, to=esi, reason="Travelling")  # already holds it
    fin.hand_over(actor=kofi, entity=fund, to=ama, reason="Travelling for a month")
    fund.refresh_from_db()
    assert fund.keeper == ama and not fin.access_of(kofi, fund).keeper
    assert Notification.objects.filter(recipient=yaw, title__contains="changed hands").exists()
    assert fund.events.filter(action="handed_over").exists()


@pytest.mark.django_db
def test_children_see_that_records_exist_but_never_amounts(family_group, family):
    people, fund, bank = family
    ama, abena = people["ama"], people["abena"]
    with pytest.raises(ValidationPlatformError):
        fin.grant_access(account=ama, entity=fund, grantee=abena, level=G.MANAGE)
    fin.grant_access(account=ama, entity=fund, grantee=abena, level=G.VIEW)
    fin.record_transaction(actor=ama, entity=fund, kind="expense", amount="120", date=TODAY, description="Chairs for the reunion",
                           account_id=bank.id, category_id=_cat(fund, "Food and groceries").id, counterparty="Mr Mensah")
    a = fin.access_of(abena, fund)
    assert a.minor and a.view and not a.manage and not a.approve
    c = _client("abena", family_group)
    base = f"/api/v1/finance/entities/{fund.id}/"
    book = c.get(base).json()
    assert book["month"] is None and all(x["balance"] is None for x in book["accounts"])
    rows = c.get(base + "transactions/").json()
    assert any(r["description"] == "Chairs for the reunion" for r in rows)
    assert all(r["amount"] is None and r["counterparty"] is None for r in rows)
    for path in ("reports/trial-balance/", "journal/", "events/", "loans/", "plans/", "budgets/", "export/transactions.csv"):
        assert c.get(base + path).status_code == 403, path
    # An adult with the same access sees everything.
    fin.grant_access(account=ama, entity=fund, grantee=people["esi"], level=G.VIEW)
    adult = _client("esi", family_group).get(base + "transactions/").json()
    assert all(r["amount"] is not None for r in adult)


@pytest.mark.django_db
def test_the_child_view_lifts_by_itself_at_18(family_group, family):
    people, fund, _ = family
    abena = people["abena"]
    fin.grant_access(account=people["ama"], entity=fund, grantee=abena, level=G.VIEW)
    assert fin.access_of(abena, fund).minor
    abena.person.date_of_birth = TODAY.replace(year=TODAY.year - 18)
    abena.person.save(update_fields=["date_of_birth"])
    abena.refresh_from_db()
    assert not fin.access_of(abena, fund).minor


@pytest.mark.django_db
def test_linked_members_see_the_summary_and_the_roles_api(family_group, family):
    people, fund, bank = family
    ama, kofi, esi = people["ama"], people["kofi"], people["esi"]
    fin.grant_access(account=ama, entity=fund, grantee=esi, level=G.MEMBER)
    a = fin.access_of(esi, fund)
    assert a.member and a.summary and not a.view
    fin.add_family_approver(actor=ama, family_group=family_group, account=kofi)
    fin.set_roles(actor=ama, entity=fund, changes={"keeper": ama, "default_account_id": str(bank.id)})
    c = _client("esi", family_group)
    book = c.get(f"/api/v1/finance/entities/{fund.id}/").json()
    assert book["keeper"]["id"] == str(ama.id) and book["approvers_from"] == "family"
    assert [x["id"] for x in book["approvers"]] == [str(kofi.id)]
    assert book["access"]["member"] is True
    roles = c.get(f"/api/v1/finance/entities/{fund.id}/roles/").json()
    assert roles["can_assign"] is False and "abena" not in {x["name"].lower() for x in roles["candidates"]}
    assert c.put(f"/api/v1/finance/entities/{fund.id}/roles/", {"keeper_id": str(esi.id)}, format="json").status_code == 403
    admin = _client("ama", family_group)
    r = admin.post("/api/v1/finance/approvers/", {"account_id": str(esi.id), "reason": "Second eldest"}, format="json")
    assert r.status_code == 201
    listed = c.get("/api/v1/finance/approvers/").json()
    assert {x["id"] for x in listed["approvers"]} == {str(kofi.id), str(esi.id)} and listed["candidates"] == []
    assert admin.delete(f"/api/v1/finance/approvers/{r.json()['row_id']}/").status_code == 204
    assert not FamilyFinanceApprover.objects.filter(account=esi).exists()
