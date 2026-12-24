"""The console asks for an area; the member chooses what to share; a vote can follow a refusal
or a missed deadline."""

import datetime

import pytest
from django.utils import timezone

from apps.departments.tasks.services import create_task
from apps.platform.authz import private_access
from apps.platform.authz.models import PrivateAccessRequest
from apps.platform.authz.record_visibility import visible_record_ids
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError

from .test_private_access import _console, _member


def _seen(console, family_group, tasks):
    return visible_record_ids(account=console, family_group=family_group, object_type="Task", object_ids=[t.id for t in tasks])


def _ask(console, family_group, subject, **kw):
    return private_access.create_request(actor=console, family_group=family_group, subject=subject.person, resource_type="Task",
                                         resource_id=kw.get("resource_id", ""), reason="Need the plot papers task", access_level="view",
                                         is_emergency=kw.get("is_emergency", False))


@pytest.mark.django_db
def test_an_area_grant_opens_only_that_members_records(account, membership, family_group):
    console = _console(_member(family_group, "kojo", "Kojo Steward").person)
    other = _member(family_group, "esi", "Esi Other")
    mine = create_task(account=account, family_group=family_group, title="My errand")
    theirs = create_task(account=other, family_group=family_group, title="Esi's errand")
    row = _ask(console, family_group, account)
    private_access.decide_consent(row=row, actor=account, decision="view")
    assert _seen(console, family_group, [mine, theirs]) == {str(mine.id)}, "never another member's records"


@pytest.mark.django_db
def test_share_some_opens_only_the_ticked_records(account, membership, family_group):
    console = _console(_member(family_group, "kojo", "Kojo Steward").person)
    other = _member(family_group, "esi", "Esi Other")
    a = create_task(account=account, family_group=family_group, title="Plot papers")
    b = create_task(account=account, family_group=family_group, title="Diary")
    theirs = create_task(account=other, family_group=family_group, title="Esi's errand")
    row = _ask(console, family_group, account)
    with pytest.raises(ValidationPlatformError, match="your own records"):
        private_access.decide_consent(row=row, actor=account, decision="some", chosen=[str(a.id), str(theirs.id)])
    with pytest.raises(ValidationPlatformError, match="at least one"):
        private_access.decide_consent(row=row, actor=account, decision="some", chosen=[])
    private_access.decide_consent(row=row, actor=account, decision="some", chosen=[str(a.id)])
    assert _seen(console, family_group, [a, b, theirs]) == {str(a.id)}


@pytest.mark.django_db
def test_a_record_must_belong_to_the_member(account, membership, family_group):
    console = _console(_member(family_group, "kojo", "Kojo Steward").person)
    other = _member(family_group, "esi", "Esi Other")
    theirs = create_task(account=other, family_group=family_group, title="Esi's errand")
    with pytest.raises(ValidationPlatformError, match="Ask for an area"):
        _ask(console, family_group, account, resource_id=str(theirs.id))


@pytest.mark.django_db
def test_a_vote_follows_a_missed_deadline_and_grants_the_area_view_only(account, membership, family_group):
    console = _console(_member(family_group, "kojo", "Kojo Steward").person)
    voters = [_member(family_group, f"voter{i}", f"Voter {i}") for i in range(3)]
    mine = create_task(account=account, family_group=family_group, title="Plot papers")
    row = _ask(console, family_group, account)
    assert not private_access.can_open_vote(row, console)
    PrivateAccessRequest.objects.filter(id=row.id).update(deadline_at=timezone.now() - datetime.timedelta(minutes=1))
    row.refresh_from_db()
    assert private_access.can_open_vote(row, console)
    row = private_access.open_vote(row=row, actor=console)
    private_access.cast_vote(row=row, actor=voters[0], decision="approve")
    row = private_access.cast_vote(row=row, actor=voters[1], decision="approve")
    assert row.status == "approved" and row.access_level == "view"
    assert _seen(console, family_group, [mine]) == {str(mine.id)}


@pytest.mark.django_db
def test_a_refusal_reason_reaches_the_voters(account, membership, family_group):
    from apps.platform.notifications.models import Notification

    console = _console(_member(family_group, "kojo", "Kojo Steward").person)
    voter = _member(family_group, "voter0", "Voter Zero")
    _member(family_group, "voter1", "Voter One")
    row = _ask(console, family_group, account)
    private_access.decide_consent(row=row, actor=account, decision="refuse", reason="Those are my own errands")
    row.refresh_from_db()
    assert private_access.serialize(row, console)["can_open_vote"] is True
    private_access.open_vote(row=row, actor=console)
    note = Notification.objects.filter(recipient=voter, title="Private access vote").latest("created_at")
    assert "Those are my own errands" in note.body


@pytest.mark.django_db
def test_only_the_member_sees_their_list_to_choose_from(account, membership, family_group):
    console = _console(_member(family_group, "kojo", "Kojo Steward").person)
    other = _member(family_group, "esi", "Esi Other")
    create_task(account=account, family_group=family_group, title="Plot papers")
    create_task(account=other, family_group=family_group, title="Esi's errand")
    row = _ask(console, family_group, account)
    qs, fields = private_access.member_records(row=row, actor=account)
    assert [t.title for t in qs] == ["Plot papers"] and fields == ("title", "created_at")
    with pytest.raises(PermissionDeniedError):
        private_access.member_records(row=row, actor=other)
    with pytest.raises(PermissionDeniedError):
        private_access.member_records(row=row, actor=console)


@pytest.mark.django_db
def test_records_added_after_the_grant_do_not_join_it(account, membership, family_group):
    console = _console(_member(family_group, "kojo", "Kojo Steward").person)
    before = create_task(account=account, family_group=family_group, title="Before")
    row = _ask(console, family_group, account)
    private_access.decide_consent(row=row, actor=account, decision="view")
    after = create_task(account=account, family_group=family_group, title="After")
    assert _seen(console, family_group, [before, after]) == {str(before.id)}


@pytest.mark.django_db
def test_an_older_request_without_a_deadline_waits_its_three_days(account, membership, family_group):
    console = _console(_member(family_group, "kojo", "Kojo Steward").person)
    row = _ask(console, family_group, account)
    PrivateAccessRequest.objects.filter(id=row.id).update(deadline_at=None)
    row.refresh_from_db()
    assert not private_access.can_open_vote(row, console), "created just now: not yet"
    PrivateAccessRequest.objects.filter(id=row.id).update(created_at=timezone.now() - datetime.timedelta(days=4))
    row.refresh_from_db()
    assert private_access.can_open_vote(row, console)


@pytest.mark.django_db
def test_the_contacts_list_can_be_searched(account, membership, family_group):
    console = _console(_member(family_group, "kojo", "Kojo Steward").person)
    row = private_access.create_request(actor=console, family_group=family_group, subject=account.person, resource_type="ContactRecord",
                                        resource_id="", reason="The plumber's number", access_level="view")
    qs, fields = private_access.member_records(row=row, actor=account, q="plumb")
    assert list(qs) == [] and fields[0] == "identity__display_name"
