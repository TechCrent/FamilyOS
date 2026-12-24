"""The console's finance permissions page shows, in
one read of who can do what in each family and purpose fund, never personal or household
books; and the guards that keep a fund with someone holding it and approving for it."""

import pytest

from apps.departments.finance import services as fin
from apps.departments.finance.models import FamilyFinanceApprover, FinancialAccessGrant
from apps.platform.common.exceptions import ValidationPlatformError

from .test_finance_phase2 import _client, _grant_perm, fund, people  # noqa: F401  (fixtures)

G = FinancialAccessGrant.AccessLevel


@pytest.mark.django_db
def test_the_permissions_page_lists_family_funds_only_for_those_who_assign_roles(family_group, fund, people):
    entity, _bank = fund
    ama, kofi = people["ama"], people["kofi"]
    fin.grant_access(account=ama, entity=entity, grantee=kofi, level=G.MEMBER, reason="Contributes monthly")
    fin.create_financial_entity(account=kofi, family_group=family_group, name="Kofi's own money", entity_type="person")
    fin.create_financial_entity(account=ama, family_group=family_group, name="Kofi's household", entity_type="household")
    # Only someone who assigns roles (the console or a family finance administrator) sees it.
    assert _client("kofi", family_group).get("/api/v1/finance/permissions/").status_code == 403
    r = _client("ama", family_group).get("/api/v1/finance/permissions/")  # ama is a family finance administrator
    assert r.status_code == 200, r.content
    data = r.json()
    names = [f["name"] for f in data["funds"]]
    assert names == ["Family Welfare Fund"]  # no personal or household books
    row = data["funds"][0]
    assert {a["name"] for a in row["own_approvers"]} == {"Esi", "Yaw"}
    assert [m["name"] for m in row["members"]] == ["Kofi"] and row["members"][0]["reason"] == "Contributes monthly"
    assert data["outsiders"] is None and "children" in data and "family_approvers" in data


@pytest.mark.django_db
def test_a_fund_is_never_left_without_a_keeper(family_group, fund, people):
    entity, _bank = fund
    ama, kofi = people["ama"], people["kofi"]
    fin.set_roles(actor=ama, entity=entity, changes={"keeper": kofi, "reason": "Kofi holds it"})
    with pytest.raises(ValidationPlatformError):
        fin.set_roles(actor=ama, entity=entity, changes={"keeper": None, "reason": "nobody"})
    fin.set_roles(actor=ama, entity=entity, changes={"keeper": ama, "reason": "Ama takes over"})
    entity.refresh_from_db()
    assert entity.keeper_id == ama.id


@pytest.mark.django_db
def test_the_last_family_wide_approver_stays_while_a_fund_relies_on_them(family_group, people):
    ama, kofi, esi = people["ama"], people["kofi"], people["esi"]
    _grant_perm(ama, family_group, fin.PERM_CREATE_COLLECTIVE)
    fin.create_financial_entity(account=ama, family_group=family_group, name="Burial fund", entity_type="family_fund")
    fin.add_family_approver(actor=ama, family_group=family_group, account=kofi, reason="Head of family")
    only = FamilyFinanceApprover.objects.get(account=kofi)
    with pytest.raises(ValidationPlatformError):
        fin.remove_family_approver(actor=ama, family_group=family_group, row=only, reason="x")
    fin.add_family_approver(actor=ama, family_group=family_group, account=esi, reason="Second approver")
    fin.remove_family_approver(actor=ama, family_group=family_group, row=only, reason="Esi approves now")
    assert list(FamilyFinanceApprover.objects.values_list("account__username", flat=True)) == ["esi"]
