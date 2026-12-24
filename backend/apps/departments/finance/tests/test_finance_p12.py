"""A family-wide approver who doesn't manage the fund sees its claims and
decides them, so the phone loads claims for approvers too."""

import datetime

import pytest

from apps.departments.finance import services as fin

from .test_finance_phase2 import _cat, _client, fund, people  # noqa: F401  (fixtures)

TODAY = datetime.date.today()


@pytest.mark.django_db
def test_a_family_wide_approver_lists_and_decides_claims(family_group, fund, people):
    from apps.departments.finance.models import FamilyFinanceApprover, FinancialAccessGrant as G

    entity, bank = fund
    kofi, nana = people["kofi"], people["nana"]
    G.objects.filter(entity=entity, access_level=G.AccessLevel.APPROVE).update(is_archived=True)
    FamilyFinanceApprover.objects.create(family_group=family_group, account=nana)
    claim = fin.submit_claim(actor=kofi, entity=entity, category_id=_cat(entity, "Family events").id, amount="40", spent_on=TODAY,
                             description="Drinks for the meeting")
    nc = _client("nana", family_group)
    book = nc.get(f"/api/v1/finance/entities/{entity.id}/").json()
    assert book["access"]["approve"] and not book["access"]["manage"]
    rows = nc.get(f"/api/v1/finance/entities/{entity.id}/claims/").json()
    assert [r["id"] for r in rows] == [str(claim.id)]
    r = nc.post(f"/api/v1/finance/claims/{claim.id}/", {"action": "approve", "pay_from_account_id": str(bank.id)}, format="json")
    assert r.status_code == 200, r.json()
