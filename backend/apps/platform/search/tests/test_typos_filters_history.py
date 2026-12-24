"""Batch 15, G6: typo tolerance, the "changed" filter, and clearing search history."""

import uuid
from datetime import timedelta
from types import SimpleNamespace
from unittest import mock

import pytest
from django.utils import timezone

from apps.platform.search.models import SearchHistoryEntry, SearchIndexEntry
from apps.platform.search.services import clear_history, run_search, search, upsert_index_entry


def _ada(family_group, account):
    return upsert_index_entry(
        family_group=family_group,
        department="D02",
        object_type="person",
        object_id=str(account.person_id),
        title="Ada Appiah",
        body="family member",
        required_permissions=["d02.members.view"],
    )


@pytest.mark.django_db
def test_a_typo_finds_the_visible_record(account, family_group, membership, role_assignment):
    _ada(family_group, account)
    found = run_search(account=account, family_group=family_group, query="Apiah")
    assert [r["title"] for r in found["results"]] == ["Ada Appiah"]
    assert found["corrected_query"] == "appiah"
    # Words in a visible record's text count too ("member" is in Ada's body, not her title).
    assert run_search(account=account, family_group=family_group, query="membre")["corrected_query"] == "member"
    # A correct spelling isn't "corrected".
    plain = run_search(account=account, family_group=family_group, query="Family")
    assert plain["corrected_query"] is None and len(plain["results"]) == 1


@pytest.mark.django_db
def test_a_typo_never_reveals_a_restricted_title(account, family_group, membership, role_assignment):
    _ada(family_group, account)
    upsert_index_entry(
        family_group=family_group,
        department="D07",
        object_type="ledger",
        object_id=str(uuid.uuid4()),
        title="Kwesitrust ledger",
        body="secret amounts Zanzibarite",
        required_permissions=["d07.finance.view_all"],
        is_restricted=True,
    )
    found = run_search(account=account, family_group=family_group, query="Kwesitrst")
    assert found == {"results": [], "corrected_query": None}
    # ...nor a word in a restricted record's text.
    found = run_search(account=account, family_group=family_group, query="Zanzibarte")
    assert found == {"results": [], "corrected_query": None}


@pytest.mark.django_db
def test_changed_filter(account, family_group, membership, role_assignment):
    _ada(family_group, account)
    assert len(search(account=account, family_group=family_group, query="Ada", changed="week")) == 1
    SearchIndexEntry.objects.filter(family_group=family_group).update(indexed_at=timezone.now() - timedelta(days=40))
    assert search(account=account, family_group=family_group, query="Ada", changed="week") == []
    assert search(account=account, family_group=family_group, query="Ada", changed="month") == []
    assert len(search(account=account, family_group=family_group, query="Ada", changed="year")) == 1


@pytest.mark.django_db
def test_history_can_be_cleared(account, family_group, membership, role_assignment):
    from rest_framework.test import APIClient

    from django.utils import timezone

    from apps.platform.navigation.models import RecentItem

    _ada(family_group, account)
    search(account=account, family_group=family_group, query="Ada")
    assert SearchHistoryEntry.objects.filter(account=account).count() == 1
    # "Recently opened" is cleared with it: it's the history people see on the Search screen.
    RecentItem.objects.create(account=account, family_group=family_group, object_type="Task", object_id="t1",
                              opened_at=timezone.now())
    client = APIClient()
    client.force_authenticate(account)
    r = client.delete("/api/v1/search/history/", HTTP_X_FAMILY_GROUP_ID=str(family_group.id))
    assert r.status_code == 200, r.content
    assert r.json()["cleared"] == 2
    assert not SearchHistoryEntry.objects.filter(account=account).exists()
    assert not RecentItem.objects.filter(account=account).exists()
    bad = client.get("/api/v1/search/?q=Ada&changed=decade", HTTP_X_FAMILY_GROUP_ID=str(family_group.id))
    assert bad.status_code == 400


@pytest.mark.django_db
def test_signing_out_clears_search_history(account, other_account, family_group, membership, role_assignment):
    from apps.platform.authn import services as authn

    search(account=account, family_group=family_group, query="Ada")
    SearchHistoryEntry.objects.create(account=other_account, query="kept")
    request = SimpleNamespace(auth_session=mock.Mock(account=account), META={})
    with mock.patch.object(authn, "AuthenticationEvent"):
        authn.logout(request=request)
    assert not SearchHistoryEntry.objects.filter(account=account).exists()
    # Only the person signing out loses theirs.
    assert clear_history(account=other_account) == 1
