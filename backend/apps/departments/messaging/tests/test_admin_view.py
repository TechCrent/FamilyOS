"""The console's administrator view of messages.

Family-wide, branch and household conversations are public to the console; custom
groups and one-to-one chats are private and read-only under a grant.
"""
import datetime

import pytest
from rest_framework.test import APIClient

from apps.departments.families.models import FamilyMembership
from apps.departments.messaging import services
from apps.departments.messaging.models import ConversationMember, Message
from apps.platform.authz import private_access
from apps.platform.identity.models import ConsoleOffice, Person, UserAccount

PASSWORD = "CorrectHorseBattery1!"


def _member(family_group, username, name):
    person = Person.objects.create(legal_name=name, date_of_birth=datetime.date(1990, 1, 1))
    account = UserAccount.objects.create_user(username=username, password=PASSWORD, person=person)
    FamilyMembership.objects.create(family_group=family_group, person=person, status=FamilyMembership.MembershipStatus.ACTIVE)
    return account


def _console(steward):
    person = Person.objects.create(legal_name="Console Admin", date_of_birth=datetime.date(1975, 1, 1))
    account = UserAccount.objects.create_user(username="admin", password=PASSWORD, person=person, is_staff=True, is_console_holder=True)
    ConsoleOffice.objects.create(holder=account, steward=steward)
    return account


def _client(account, family_group):
    client = APIClient(SERVER_NAME="localhost")
    client.force_authenticate(account)
    client.defaults["HTTP_X_FAMILY_GROUP_ID"] = str(family_group.id)
    return client


@pytest.fixture
def setup(account, membership, family_group):
    console = _console(membership.person)
    ama = _member(family_group, "ama", "Ama Appiah")
    kwame = _member(family_group, "kwame", "Kwame Appiah")
    family_chat = services.create_group(account=ama, family_group=family_group, title="Whole family", members=[kwame], category="family")
    friends = services.create_group(account=ama, family_group=family_group, title="Ama and Kwame plans", members=[kwame], category="custom")
    direct = services.direct_conversation(account=ama, family_group=family_group, other=kwame)
    for conv in (family_chat, friends, direct):
        member = services.membership(account=ama, conversation=conv)
        services.send_message(account=ama, conversation=conv, member=member, body=f"Hello in {conv.title or 'direct'}")
    return console, ama, family_chat, friends, direct


@pytest.mark.django_db
def test_console_lists_public_conversations_only(setup, family_group):
    console, _, family_chat, friends, direct = setup
    rows = _client(console, family_group).get("/api/v1/messages/conversations/").json()
    titles = {r["title"]: r for r in rows}
    assert set(titles) == {"Whole family"}
    assert titles["Whole family"]["observer"] is True
    assert titles["Whole family"]["unread"] == 0


@pytest.mark.django_db
def test_console_reads_history_without_joining(setup, family_group):
    console, _, family_chat, _, _ = setup
    client = _client(console, family_group)
    r = client.get(f"/api/v1/messages/conversations/{family_chat.id}/messages/")
    assert r.status_code == 200, r.content
    assert any("Hello in Whole family" in (m.get("body") or "") for m in (r.json() if isinstance(r.json(), list) else r.json()["messages"]))
    client.post(f"/api/v1/messages/conversations/{family_chat.id}/read/")
    assert not ConversationMember.objects.filter(conversation=family_chat, account=console).exists()


@pytest.mark.django_db
def test_console_joins_openly_to_post_signed_as_the_office(setup, family_group):
    console, _, family_chat, _, _ = setup
    r = _client(console, family_group).post(f"/api/v1/messages/conversations/{family_chat.id}/messages/", {"body": "Reunion is on"}, format="json")
    assert r.status_code in (200, 201), r.content
    member = ConversationMember.objects.get(conversation=family_chat, account=console, left_at__isnull=True)
    assert member.role == "admin"
    joined = Message.objects.filter(conversation=family_chat, kind=Message.Kind.SYSTEM).order_by("-created_at").first()
    assert joined.body.startswith("Family affairs manager")


@pytest.mark.django_db
def test_private_conversations_are_closed_and_read_only_under_a_grant(setup, family_group):
    console, ama, _, friends, direct = setup
    client = _client(console, family_group)
    assert client.get(f"/api/v1/messages/conversations/{friends.id}/messages/").status_code in (403, 404)
    assert client.get(f"/api/v1/messages/conversations/{direct.id}/messages/").status_code in (403, 404)
    row = private_access.create_request(
        actor=console, family_group=family_group, subject=ama.person, resource_type="Conversation",
        resource_id=str(friends.id), reason="Check the plans", access_level="view",
    )
    private_access.decide_consent(row=row, actor=ama, decision="view")
    assert client.get(f"/api/v1/messages/conversations/{friends.id}/messages/").status_code == 200
    r = client.post(f"/api/v1/messages/conversations/{friends.id}/messages/", {"body": "Hi"}, format="json")
    assert r.status_code in (403, 404)
    assert not ConversationMember.objects.filter(conversation=friends, account=console).exists()


def _chat_photo(ama, family_group, conv):
    import uuid

    from django.core.files.uploadedfile import SimpleUploadedFile

    c = APIClient(SERVER_NAME="localhost")
    c.force_authenticate(ama)
    c.defaults["HTTP_X_FAMILY_GROUP_ID"] = str(family_group.id)
    r = c.post(f"/api/v1/documents/records/Conversation/{conv.id}/",
               {"file": SimpleUploadedFile("f.pdf", b"%PDF-1.4 " + uuid.uuid4().hex.encode(), content_type="application/pdf"),
                "title": "Plan", "kind": "file"}, format="multipart")
    assert r.status_code == 201, r.content
    doc = r.json()["document"]["id"]
    from apps.departments.messaging import features

    member = services.membership(account=ama, conversation=conv)
    features.post_message(account=ama, conversation=conv, member=member, body="", document_ids=[doc])
    return doc


@pytest.mark.django_db
def test_console_opens_files_in_chats_it_may_read(setup, family_group):
    """Owner decision D-1: the console opens photos and files in public chats, and in
    private chats it reads under a grant; never in a private chat it may not read."""
    console, ama, family_chat, friends, _direct = setup
    public_doc = _chat_photo(ama, family_group, family_chat)
    private_doc = _chat_photo(ama, family_group, friends)
    client = _client(console, family_group)
    assert client.get(f"/api/v1/documents/{public_doc}/").status_code == 200
    assert client.get(f"/api/v1/documents/{private_doc}/").status_code in (403, 404)
    rows = client.get(f"/api/v1/messages/conversations/{family_chat.id}/messages/").json()
    att = next(a for m in rows for a in (m.get("attachments") or []))
    assert att["accessible"] is True and att["document_id"] == public_doc


@pytest.mark.django_db
def test_console_search_covers_exactly_the_chats_it_may_read(setup, family_group):
    console, _ama, _family_chat, _friends, _direct = setup
    found = _client(console, family_group).get("/api/v1/messages/search/?q=Hello").json()
    assert {f["conversation"]["title"] for f in found} == {"Whole family"}  # not the private group or the direct chat
    # Still so once the console has joined a chat by posting in it.
    services.get_conversation(account=console, conversation_id=_family_chat.id, family_group=family_group, write="post")
    found = _client(console, family_group).get("/api/v1/messages/search/?q=Hello").json()
    assert {f["conversation"]["title"] for f in found} == {"Whole family"}


@pytest.mark.django_db
def test_a_group_admin_removes_a_message_and_the_author_is_told(setup, family_group):
    from apps.departments.messaging import features
    from apps.platform.notifications.models import Notification

    _console, ama, family_chat, _friends, _direct = setup
    kwame = UserAccount.objects.get(username="kwame")
    msg = services.send_message(account=kwame, conversation=family_chat, member=services.membership(account=kwame, conversation=family_chat),
                                body="Something unkind")
    c = _client(ama, family_group)  # ama created the group, so she's its admin
    url = f"/api/v1/messages/conversations/{family_chat.id}/messages/{msg.id}/"
    assert c.post(url, {"action": "remove", "reason": ""}, format="json").status_code == 400
    r = c.post(url, {"action": "remove", "reason": "Please keep it kind"}, format="json")
    assert r.status_code == 200, r.content
    assert r.json()["removed"] is True and r.json()["body"] != "Something unkind"
    assert Notification.objects.filter(recipient=kwame, title__icontains="removed").exists()
    # Not a moderator: refused.
    other = services.send_message(account=ama, conversation=family_chat, member=services.membership(account=ama, conversation=family_chat), body="Hi")
    assert _client(kwame, family_group).post(f"/api/v1/messages/conversations/{family_chat.id}/messages/{other.id}/",
                                             {"action": "remove", "reason": "x"}, format="json").status_code == 403
    assert features.can_review(kwame, family_chat) is False


@pytest.mark.django_db
def test_a_report_in_a_private_chat_never_reaches_the_console(setup, family_group):
    from apps.departments.messaging import features
    from apps.platform.notifications.models import Notification

    console, ama, family_chat, friends, direct = setup
    kwame = UserAccount.objects.get(username="kwame")
    for conv in (direct, friends, family_chat):
        msg = Message.objects.filter(conversation=conv, author=ama).first()
        features.report(account=kwame, conversation=conv, member=services.membership(account=kwame, conversation=conv), message=msg, reason="Unkind")
    assert not features.can_review(console, direct) and not features.can_review(console, friends)
    assert features.can_review(console, family_chat)
    assert [r.message.conversation_id for r in features.visible_reports(account=console, family_group=family_group)] == [family_chat.id]
    assert Notification.objects.filter(recipient=console, title__icontains="reported").count() == 1
