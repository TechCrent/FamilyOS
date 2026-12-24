import datetime

import pytest

from apps.departments.families.models import FamilyMembership
from apps.departments.tasks.services import create_task
from apps.platform.authz import private_access
from apps.platform.authz.record_visibility import visible_record_ids
from apps.platform.identity.models import ConsoleOffice, Person, UserAccount
from apps.platform.common.exceptions import ValidationPlatformError

PASSWORD = "CorrectHorseBattery1!"


def _person(name, dob=datetime.date(1990, 4, 12)):
    return Person.objects.create(legal_name=name, date_of_birth=dob)


def _account(username, person):
    return UserAccount.objects.create_user(username=username, password=PASSWORD, person=person)


def _member(family_group, username, name):
    person = _person(name)
    account = _account(username, person)
    FamilyMembership.objects.create(
        family_group=family_group,
        person=person,
        status=FamilyMembership.MembershipStatus.ACTIVE,
    )
    return account


def _console(steward):
    person = _person("Console Admin", datetime.date(1975, 1, 1))
    account = UserAccount.objects.create_user(
        username="admin",
        password=PASSWORD,
        person=person,
        is_staff=True,
        is_console_holder=True,
    )
    ConsoleOffice.objects.create(holder=account, steward=steward)
    return account


@pytest.mark.django_db
def test_member_grant_opens_and_revoke_closes_a_private_record(account, membership, family_group):
    console = _console(_member(family_group, "kojo", "Kojo Steward").person)
    task = create_task(account=account, family_group=family_group, title="Private errand")
    assert visible_record_ids(account=console, family_group=family_group, object_type="Task", object_ids=[task.id]) == set()

    row = private_access.create_request(
        actor=console,
        family_group=family_group,
        subject=account.person,
        resource_type="Task",
        resource_id=str(task.id),
        reason="Need to check this errand",
        access_level="view",
    )
    private_access.decide_consent(row=row, actor=account, decision="view")
    row.refresh_from_db()
    assert row.status == "approved"
    assert row.grant.expires_at > row.grant.starts_at
    assert visible_record_ids(account=console, family_group=family_group, object_type="Task", object_ids=[task.id]) == {str(task.id)}

    private_access.revoke(row=row, actor=account)
    assert visible_record_ids(account=console, family_group=family_group, object_type="Task", object_ids=[task.id]) == set()


@pytest.mark.django_db
def test_family_vote_passes_with_two_approvals(account, membership, family_group):
    console = _console(_member(family_group, "kojo", "Kojo Steward").person)
    voters = [_member(family_group, f"voter{i}", f"Voter {i}") for i in range(3)]
    task = create_task(account=account, family_group=family_group, title="Private vote errand")
    row = private_access.create_request(
        actor=console,
        family_group=family_group,
        subject=account.person,
        resource_type="Task",
        resource_id=str(task.id),
        reason="Member is away",
        access_level="view",
    )
    # A vote only after the member refuses or the deadline passes.
    with pytest.raises(ValidationPlatformError, match="once the member has refused"):
        private_access.open_vote(row=row, actor=console)
    private_access.decide_consent(row=row, actor=account, decision="refuse", reason="It is mine")
    row.refresh_from_db()

    row = private_access.open_vote(row=row, actor=console)
    assert row.status == "vote"
    assert row.access_level == "view"
    private_access.add_objection(row=row, actor=account, objection="Do not share this")
    private_access.cast_vote(row=row, actor=voters[0], decision="approve")
    row.refresh_from_db()
    assert row.status == "vote"
    row = private_access.cast_vote(row=row, actor=voters[1], decision="approve")
    assert row.status == "approved"
    assert row.objection == "Do not share this"
    assert visible_record_ids(account=console, family_group=family_group, object_type="Task", object_ids=[task.id]) == {str(task.id)}


@pytest.mark.django_db
def test_vault_is_never_requestable(account, membership, family_group):
    console = _console(_member(family_group, "kojo", "Kojo Steward").person)
    with pytest.raises(ValidationPlatformError, match="cannot be requested"):
        private_access.create_request(
            actor=console,
            family_group=family_group,
            subject=account.person,
            resource_type="VaultEntry",
            resource_id="",
            reason="Need a secret",
            access_level="view",
        )


@pytest.mark.django_db
def test_private_access_is_read_only(account, membership, family_group):
    """Rule 3: the console can never edit private records."""
    from apps.platform.authz.models import PrivateAccessRequest
    from apps.platform.authz.services import has_permission
    from apps.platform.common.exceptions import ValidationPlatformError as VE

    console = _console(_member(family_group, "kojo", "Kojo Steward").person)
    task = create_task(account=account, family_group=family_group, title="Private note")
    with pytest.raises(VE, match="read-only"):
        private_access.create_request(
            actor=console, family_group=family_group, subject=account.person, resource_type="Task",
            resource_id=str(task.id), reason="Fix it", access_level="edit",
        )
    row = private_access.create_request(
        actor=console, family_group=family_group, subject=account.person, resource_type="Task",
        resource_id="", reason="Check the errands", access_level="view",
    )
    with pytest.raises(VE, match="read-only"):
        private_access.decide_consent(row=row, actor=account, decision="edit")
    private_access.decide_consent(row=row, actor=account, decision="view")
    # Even an edit-level grant left over from before the rule opens nothing for editing.
    PrivateAccessRequest.objects.filter(id=row.id).update(access_level="edit")
    assert not private_access.has_private_record_access(account=console, family_group=family_group, object_type="Task", action="edit")
    assert private_access.has_private_record_access(account=console, family_group=family_group, object_type="Task", action="view")
    assert not has_permission(account=console, family_group=family_group, permission_code="d09.tasks.manage_personal")


@pytest.mark.django_db
def test_an_expired_vote_closes_on_the_schedule_and_tells_the_requester(account, membership, family_group):
    """The job closes votes past their deadline; nobody has to try voting first."""
    import datetime

    from django.conf import settings
    from django.utils import timezone

    from apps.platform.authz.tasks import expire_private_access_votes_task
    from apps.platform.notifications.models import Notification

    console = _console(_member(family_group, "kojo", "Kojo Steward").person)
    task = create_task(account=account, family_group=family_group, title="Private vote errand")
    row = private_access.create_request(actor=console, family_group=family_group, subject=account.person, resource_type="Task",
                                        resource_id=str(task.id), reason="Member is away", access_level="view")
    private_access.decide_consent(row=row, actor=account, decision="refuse", reason="It is mine")
    row.refresh_from_db()
    row = private_access.open_vote(row=row, actor=console)
    row.deadline_at = timezone.now() - datetime.timedelta(minutes=1)
    row.save(update_fields=["deadline_at"])
    assert "expire-private-access-votes" in settings.CELERY_BEAT_SCHEDULE
    assert expire_private_access_votes_task() == 1
    row.refresh_from_db()
    assert row.status == "expired"
    assert Notification.objects.filter(recipient=console, title="Private access vote closed", body__contains="deadline").exists()


@pytest.mark.django_db
def test_the_member_sees_every_use_of_access_to_their_record(account, membership, family_group):
    """The console's views appear in the member's own family log, not only the console's."""
    from apps.platform.audit.models import AuditRecord
    from apps.platform.audit.sealing import readable

    console = _console(_member(family_group, "kojo", "Kojo Steward").person)
    other = _member(family_group, "efia", "Efia Other")
    task = create_task(account=account, family_group=family_group, title="Private errand")
    row = private_access.create_request(actor=console, family_group=family_group, subject=account.person, resource_type="Task",
                                        resource_id=str(task.id), reason="Member is away", access_level="view")
    private_access.decide_consent(row=row, actor=account, decision="view", reason="Fine")
    private_access.record_private_access_use(account=console, family_group=family_group, object_type="Task", object_ids=[task.id])
    views = AuditRecord.objects.filter(action="private_access.view", object_id=str(row.id))
    assert views.exists()
    assert set(readable(views, account=account, family_group=family_group)) == set(views)
    assert readable(views, account=other, family_group=family_group) == []


@pytest.mark.django_db
def test_share_all_is_recorded_as_all_not_as_chosen(account, membership, family_group):
    """"Share all my events" read as "1 record chosen by the member"."""
    console = _console(_member(family_group, "kojo", "Kojo Steward").person)
    task = create_task(account=account, family_group=family_group, title="Private errand")
    row = private_access.create_request(actor=console, family_group=family_group, subject=account.person, resource_type="Task",
                                        resource_id="", reason="Member is away", access_level="view")
    private_access.decide_consent(row=row, actor=account, decision="view", reason="Fine")
    row.refresh_from_db()
    assert row.shared_all is True and str(task.id) in row.chosen_ids
    assert private_access.serialize(row, console)["shared_all"] is True


@pytest.mark.django_db
def test_one_look_logs_one_view_and_the_member_sees_plain_labels(account, membership, family_group):
    """One view is recorded per look, times are the server's, and an objection says whose it is."""
    from apps.platform.audit.models import AuditRecord

    console = _console(_member(family_group, "kojo", "Kojo Steward").person)
    other = _member(family_group, "efia", "Efia Other")
    task = create_task(account=account, family_group=family_group, title="Private errand")
    row = private_access.create_request(actor=console, family_group=family_group, subject=account.person, resource_type="Task",
                                        resource_id=str(task.id), reason="Member is away", access_level="view")
    private_access.decide_consent(row=row, actor=account, decision="view", reason="Fine")
    for _ in range(2):  # a list and a record loaded in the same moment
        private_access.record_private_access_use(account=console, family_group=family_group, object_type="Task", object_ids=[task.id])
    assert AuditRecord.objects.filter(action="private_access.view", object_id=str(row.id)).count() == 1
    mine = private_access.serialize(row, account)
    assert mine["grant_hours"] == 12 and mine["objection_is_mine"] is True
    assert mine["requester_label"] and mine["requester_label"] != console.username  # the console's role label, not "admin"
    assert private_access.serialize(row, other)["objection_is_mine"] is False
