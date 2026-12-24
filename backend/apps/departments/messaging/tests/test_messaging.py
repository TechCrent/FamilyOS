"""D10 Communications and Messaging, Phase 1 (spec §3-§5, §12, §17, §27)."""

import datetime

import pytest
from django.test import RequestFactory
from rest_framework.test import APIClient

from apps.platform.audit.models import AuditRecord
from apps.platform.authn.services import login_with_password
from apps.platform.authz.record_visibility import can_view_record
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.departments.messaging import services
from apps.departments.messaging.models import Conversation, Message
from apps.platform.notifications.models import Notification
from apps.platform.search.models import SearchIndexEntry

PASSWORD = "CorrectHorseBattery1!"


def _member(username, family_group):
    from apps.departments.families.models import FamilyMembership
    from apps.platform.identity.models import Person, UserAccount

    person = Person.objects.create(legal_name=username.title(), date_of_birth=datetime.date(1990, 1, 1))
    account = UserAccount.objects.create_user(username=username, password=PASSWORD, person=person)
    FamilyMembership.objects.create(
        family_group=family_group, person=person, status=FamilyMembership.MembershipStatus.ACTIVE
    )
    return account


def _grant_everything(account, family_group):
    """A family administrator with every permission that exists."""
    from apps.platform.authz.models import Permission, Role, RoleAssignment

    role = Role.objects.create(family_group=family_group, code="admin-all", name="Admin", department="D01")
    for code in ("d10.conversations.view_all", "d13.emergency_access.request", "d01.admin"):
        perm, _ = Permission.objects.get_or_create(code=code, defaults={"name": code, "department": "D10"})
        role.permissions.add(perm)
    RoleAssignment.objects.create(account=account, family_group=family_group, role=role)


def _client(username, family_group):
    request = RequestFactory().post("/api/v1/auth/login/")
    request.request_id = "t"
    request.META["REMOTE_ADDR"] = "127.0.0.1"
    _, token = login_with_password(
        request=request, username=username, password=PASSWORD,
        device_fingerprint=f"{username}-device", family_group_id=str(family_group.id),
    )
    c = APIClient()
    c.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
    c.defaults["HTTP_X_FAMILY_GROUP_ID"] = str(family_group.id)
    return c


def _send(account, conv, body):
    member = services.membership(account=account, conversation=conv)
    return services.send_message(account=account, conversation=conv, member=member, body=body)


def _bodies(account, conv):
    member = services.membership(account=account, conversation=conv)
    return [m.body for m in services.list_messages(account=account, conversation=conv, member=member) if m.kind == "text"]


@pytest.fixture
def ada(family_group):
    return _member("ada", family_group)


@pytest.fixture
def kofi(family_group):
    return _member("kofi", family_group)


@pytest.fixture
def esi(family_group):
    return _member("esi", family_group)


@pytest.mark.django_db
def test_one_to_one_is_unique_and_private(family_group, ada, kofi, esi):
    _grant_everything(esi, family_group)
    conv = services.direct_conversation(account=ada, family_group=family_group, other=kofi)
    assert services.direct_conversation(account=kofi, family_group=family_group, other=ada) == conv
    _send(ada, conv, "Hello Kofi")
    assert _bodies(kofi, conv) == ["Hello Kofi"]
    # A family administrator holding every permission still cannot read it.
    with pytest.raises(PermissionDeniedError):
        services.get_conversation(account=esi, conversation_id=conv.id, family_group=family_group)
    assert not can_view_record(account=esi, family_group=family_group, object_type="Conversation", object_id=conv.id)
    assert services.my_conversations(account=esi, family_group=family_group) == []
    with pytest.raises(ValidationPlatformError):
        services.direct_conversation(account=ada, family_group=family_group, other=ada)


@pytest.mark.django_db
def test_message_content_never_leaves_the_conversation(family_group, ada, kofi):
    conv = services.direct_conversation(account=ada, family_group=family_group, other=kofi)
    _send(ada, conv, "The safe code is 4321")
    note = Notification.objects.get(recipient=kofi)
    assert "4321" not in note.title + note.body and note.locked_preview == "New message"
    assert not SearchIndexEntry.objects.filter(indexed_text__contains="4321").exists()
    assert not AuditRecord.objects.filter(summary__contains="4321").exists()


@pytest.mark.django_db
def test_sent_is_not_read(family_group, ada, kofi):
    conv = services.direct_conversation(account=ada, family_group=family_group, other=kofi)
    msg = _send(ada, conv, "Are you coming?")
    assert services.read_by(msg, conv) == []
    kofi_member = services.membership(account=kofi, conversation=conv)
    assert services.unread_count(conv, kofi_member) == 1
    services.mark_read(conversation=conv, member=kofi_member)
    assert services.read_by(msg, conv) == ["kofi"]
    assert services.unread_count(conv, kofi_member) == 0


@pytest.mark.django_db
def test_group_membership_controls_access(family_group, ada, kofi, esi):
    group = services.create_group(account=ada, family_group=family_group, title="Siblings", members=[kofi])
    _send(kofi, group, "First")
    with pytest.raises(PermissionDeniedError):
        services.get_conversation(account=esi, conversation_id=group.id, family_group=family_group)
    ada_member = services.membership(account=ada, conversation=group)
    kofi_member = services.membership(account=kofi, conversation=group)
    # Ordinary members can't add people.
    with pytest.raises(PermissionDeniedError):
        services.add_member(account=kofi, conversation=group, member=kofi_member, new_account=esi)
    services.add_member(account=ada, conversation=group, member=ada_member, new_account=esi)
    assert _bodies(esi, group) == ["First"]  # history is visible to new members by default
    # Removing Kofi stops his access but keeps what he wrote.
    services.remove_member(account=ada, conversation=group, member=ada_member, target_account=kofi)
    with pytest.raises(PermissionDeniedError):
        services.get_conversation(account=kofi, conversation_id=group.id, family_group=family_group)
    assert _bodies(esi, group) == ["First"]
    assert Message.objects.filter(author=kofi).count() == 1
    actions = [(e.account.username, e.action) for e in group.membership_events.all()]
    assert actions == [("ada", "joined"), ("kofi", "added"), ("esi", "added"), ("kofi", "removed")]


@pytest.mark.django_db
def test_new_members_can_be_kept_from_earlier_history(family_group, ada, kofi, esi):
    group = services.create_group(
        account=ada, family_group=family_group, title="Planning", members=[kofi], history_visible_to_new_members=False
    )
    _send(ada, group, "Before Esi")
    services.add_member(account=ada, conversation=group, member=services.membership(account=ada, conversation=group), new_account=esi)
    _send(kofi, group, "After Esi")
    assert _bodies(esi, group) == ["After Esi"]
    assert _bodies(kofi, group) == ["Before Esi", "After Esi"]


@pytest.mark.django_db
def test_a_group_always_keeps_an_administrator(family_group, ada, kofi):
    group = services.create_group(account=ada, family_group=family_group, title="Trip", members=[kofi])
    ada_member = services.membership(account=ada, conversation=group)
    with pytest.raises(ValidationPlatformError):
        services.remove_member(account=ada, conversation=group, member=ada_member, target_account=ada)
    with pytest.raises(ValidationPlatformError):
        services.set_role(account=ada, conversation=group, member=ada_member, target_account=ada, role="member")
    services.set_role(account=ada, conversation=group, member=ada_member, target_account=kofi, role="admin")
    services.remove_member(account=ada, conversation=group, member=ada_member, target_account=ada)  # leaves
    assert services.membership(account=ada, conversation=group) is None


@pytest.mark.django_db
def test_closed_conversations_are_read_only(family_group, ada, kofi):
    group = services.create_group(account=ada, family_group=family_group, title="Old", members=[kofi])
    _send(kofi, group, "Bye")
    kofi_member = services.membership(account=kofi, conversation=group)
    with pytest.raises(PermissionDeniedError):
        services.set_status(account=kofi, conversation=group, member=kofi_member, status="closed")
    services.set_status(account=ada, conversation=group, member=services.membership(account=ada, conversation=group), status="closed")
    with pytest.raises(ValidationPlatformError):
        _send(kofi, group, "Still here?")
    assert _bodies(kofi, group) == ["Bye"]


@pytest.mark.django_db
def test_only_family_members_can_take_part(family_group, other_family, ada):
    outsider = _member("outsider", other_family)
    with pytest.raises(ValidationPlatformError):
        services.direct_conversation(account=ada, family_group=family_group, other=outsider)
    with pytest.raises(ValidationPlatformError):
        services.create_group(account=ada, family_group=family_group, title="X", members=[outsider])


@pytest.mark.django_db
def test_retried_send_is_stored_once(family_group, ada, kofi):
    conv = services.direct_conversation(account=ada, family_group=family_group, other=kofi)
    member = services.membership(account=ada, conversation=conv)
    a = services.send_message(account=ada, conversation=conv, member=member, body="Hi", client_id="abc")
    b = services.send_message(account=ada, conversation=conv, member=member, body="Hi", client_id="abc")
    assert a.id == b.id and conv.messages.count() == 1


@pytest.mark.django_db
def test_api_flow(family_group, ada, kofi, esi):
    a = _client("ada", family_group)
    r = a.post("/api/v1/messages/conversations/", {"title": "Cousins", "members": ["kofi"]}, format="json")
    assert r.status_code == 201, r.content
    cid = r.json()["id"]
    r = a.post(f"/api/v1/messages/conversations/{cid}/messages/", {"body": "Dinner on Sunday?"}, format="json")
    assert r.status_code == 201 and r.json()["status"] == "sent"
    k = _client("kofi", family_group)
    listed = k.get("/api/v1/messages/conversations/").json()
    assert listed[0]["unread"] == 1 and listed[0]["title"] == "Cousins"
    assert [m["body"] for m in k.get(f"/api/v1/messages/conversations/{cid}/messages/").json() if m["kind"] == "text"] == ["Dinner on Sunday?"]
    k.post(f"/api/v1/messages/conversations/{cid}/read/")
    mine = [m for m in a.get(f"/api/v1/messages/conversations/{cid}/messages/").json() if m["kind"] == "text"]
    assert mine[0]["status"] == "read" and mine[0]["read_by"] == ["kofi"]
    e = _client("esi", family_group)
    assert e.get(f"/api/v1/messages/conversations/{cid}/messages/").status_code in (403, 404)
    d = a.post("/api/v1/messages/conversations/direct/", {"username": "esi"}, format="json").json()
    assert d["kind"] == "direct" and d["title"] == "Esi"
    assert k.delete(f"/api/v1/messages/conversations/{cid}/members/kofi/").status_code == 204
    assert k.get(f"/api/v1/messages/conversations/{cid}/").status_code in (403, 404)
