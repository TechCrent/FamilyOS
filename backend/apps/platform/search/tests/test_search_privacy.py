import pytest

from apps.platform.search.services import search, upsert_index_entry


@pytest.mark.django_db
def test_restricted_results_do_not_leak(
    account, family_group, membership, role_assignment
):
    import uuid

    upsert_index_entry(
        family_group=family_group,
        department="D07",
        object_type="ledger",
        object_id=str(uuid.uuid4()),
        title="Private ledger",
        body="secret amounts",
        required_permissions=["d07.finance.view_all"],
        is_restricted=True,
    )
    upsert_index_entry(
        family_group=family_group,
        department="D02",
        object_type="person",
        object_id=str(account.person_id),
        title="Ada Appiah",
        body="family member",
        required_permissions=["d02.members.view"],
    )

    results = search(account=account, family_group=family_group, query="Ada")
    assert len(results) == 1
    assert results[0]["title"] == "Ada Appiah"

    leaked = search(account=account, family_group=family_group, query="Private")
    assert leaked == []
    leaked2 = search(account=account, family_group=family_group, query="secret")
    assert leaked2 == []


@pytest.mark.django_db
def test_a_family_member_appears_in_search(account, family_group, membership, role_assignment):
    from apps.departments.families.services import _index_member

    _index_member(membership)
    results = search(account=account, family_group=family_group, query="Ada")
    hit = next(row for row in results if row["object_type"] == "Person")
    assert hit["object_id"] == str(account.person_id)
    assert hit["department"] == "D02"
