"""D01 v1.0 reconciliation defect D-6 (search restricted flag)."""

import pytest

from apps.platform.search.services import search, upsert_index_entry


@pytest.mark.django_db
def test_restricted_entry_without_permissions_is_hidden(account, family_group, membership):
    upsert_index_entry(
        family_group=family_group,
        department="D07",
        object_type="ledger",
        object_id="x",
        title="Restricted ledger",
        body="amounts",
        is_restricted=True,
    )
    assert search(account=account, family_group=family_group, query="Restricted") == []


@pytest.mark.django_db
def test_restricted_entry_visible_with_its_permission(
    account, family_group, membership, role_assignment
):
    upsert_index_entry(
        family_group=family_group,
        department="D02",
        object_type="person",
        object_id=str(account.person_id),
        title="Restricted person",
        required_permissions=["d02.members.view"],
        is_restricted=True,
    )
    results = search(account=account, family_group=family_group, query="Restricted")
    assert [r["object_id"] for r in results] == [str(account.person_id)]
