"""D10 Phase 2: replies, editing and retraction, reactions, pins and
bookmarks, announcements and acknowledgement, scheduling, polls, D11
attachments, reports and moderation (spec §5-§8, §14, §16)."""

import datetime

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import RequestFactory
from django.utils import timezone
from rest_framework.test import APIClient

from apps.platform.authn.services import login_with_password
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.departments.messaging import features
from apps.departments.messaging import services as ms
from apps.departments.messaging.models import Message, MessageVersion
from apps.platform.notifications.models import Notification

PASSWORD = "CorrectHorseBattery1!"


def _member(username, family_group):
    from apps.departments.families.models import FamilyMembership
    from apps.platform.identity.models import Person, UserAccount

    person = Person.objects.create(legal_name=username.title(), date_of_birth=datetime.date(1985, 1, 1))
    account = UserAccount.objects.create_user(username=username, password=PASSWORD, person=person)
    FamilyMembership.objects.create(family_group=family_group, person=person, status=FamilyMembership.MembershipStatus.ACTIVE)
    return account


def _client(username, family_group):
    request = RequestFactory().post("/api/v1/auth/login/")
    request.request_id = "t"
    request.META["REMOTE_ADDR"] = "127.0.0.1"
    _, token = login_with_password(request=request, username=username, password=PASSWORD,
                                   device_fingerprint=f"{username}-d", family_group_id=str(family_group.id))
    c = APIClient()
    c.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
    c.defaults["HTTP_X_FAMILY_GROUP_ID"] = str(family_group.id)
    return c


@pytest.fixture
def people(family_group):
    return {n: _member(n, family_group) for n in ("ama", "kofi", "esi", "yaw")}


@pytest.fixture
def group(people, family_group):
    return ms.create_group(account=people["ama"], family_group=family_group, title="Cousins", members=[people["kofi"], people["esi"]])


def _m(conv, account):
    return ms.membership(account=account, conversation=conv)


def _post(conv, account, body="Hello", **kw):
    return features.post_message(account=account, conversation=conv, member=_m(conv, account), body=body, **kw)


def _titles(account):
    return list(Notification.objects.filter(recipient=account).values_list("title", flat=True))


# --- replies, editing, retraction ---------------------------------------------------------------


@pytest.mark.django_db
def test_replies_form_a_thread_and_reach_the_author_even_when_muted(group, people):
    kofi, esi = people["kofi"], people["esi"]
    root = _post(group, kofi, "Who's bringing the drinks?")
    ms.set_muted(member=_m(group, kofi), muted=True)
    reply = _post(group, esi, "Me!", reply_to_id=root.id)
    assert reply.reply_to == root
    assert [m.id for m in features.thread(conversation=group, member=_m(group, esi), message=root)] == [reply.id]
    assert any("replied to you" in t for t in _titles(kofi))


@pytest.mark.django_db
def test_editing_keeps_the_earlier_version_and_respects_the_window(group, people):
    kofi = people["kofi"]
    msg = _post(group, kofi, "Lunch at 1")
    features.edit_message(account=kofi, conversation=group, member=_m(group, kofi), message=msg, body="Lunch at 2")
    msg.refresh_from_db()
    assert msg.body == "Lunch at 2" and msg.edited_at and MessageVersion.objects.get(message=msg).body == "Lunch at 1"
    with pytest.raises(PermissionDeniedError):
        features.edit_message(account=people["esi"], conversation=group, member=_m(group, people["esi"]), message=msg, body="x")
    Message.objects.filter(id=msg.id).update(created_at=timezone.now() - datetime.timedelta(minutes=16))
    msg.refresh_from_db()
    with pytest.raises(ValidationPlatformError):
        features.edit_message(account=kofi, conversation=group, member=_m(group, kofi), message=msg, body="Lunch at 3")


@pytest.mark.django_db
def test_retracting_hides_the_text_from_members_but_keeps_it_for_review(group, people, family_group):
    kofi = people["kofi"]
    msg = _post(group, kofi, "Something I regret")
    features.retract_message(account=kofi, conversation=group, member=_m(group, kofi), message=msg)
    rows = _client("esi", family_group).get(f"/api/v1/messages/conversations/{group.id}/messages/").json()
    row = next(r for r in rows if r["id"] == str(msg.id))
    assert row["retracted"] and row["body"] == "This message was retracted." and "regret" not in str(rows)
    assert MessageVersion.objects.get(message=msg, reason="retracted").body == "Something I regret"
    with pytest.raises(ValidationPlatformError):
        features.search(conversation=group, member=_m(group, kofi), q="r")
    assert features.search(conversation=group, member=_m(group, kofi), q="regret") == []


# --- reactions, pins, bookmarks -----------------------------------------------------------------


@pytest.mark.django_db
def test_reactions_toggle_quietly(group, people):
    msg = _post(group, people["kofi"], "We won!")
    before = Notification.objects.count()
    assert features.react(account=people["esi"], conversation=group, member=_m(group, people["esi"]), message=msg, emoji="🎉") is True
    assert features.react(account=people["esi"], conversation=group, member=_m(group, people["esi"]), message=msg, emoji="🎉") is False
    with pytest.raises(ValidationPlatformError):
        features.react(account=people["esi"], conversation=group, member=_m(group, people["esi"]), message=msg, emoji="💩")
    assert Notification.objects.count() == before


@pytest.mark.django_db
def test_pins_are_for_admins_and_bookmarks_are_personal(group, people, family_group):
    msg = _post(group, people["kofi"], "Venue: East Legon")
    with pytest.raises(PermissionDeniedError):
        features.pin(account=people["kofi"], conversation=group, member=_m(group, people["kofi"]), message=msg, pinned=True)
    features.pin(account=people["ama"], conversation=group, member=_m(group, people["ama"]), message=msg, pinned=True)
    features.bookmark(account=people["esi"], message=msg)
    esi = _client("esi", family_group)
    assert [r["body"] for r in esi.get(f"/api/v1/messages/conversations/{group.id}/pinned/").json()] == ["Venue: East Legon"]
    assert len(esi.get("/api/v1/messages/bookmarks/").json()) == 1
    assert _client("kofi", family_group).get("/api/v1/messages/bookmarks/").json() == []
    ms.remove_member(account=people["ama"], conversation=group, member=_m(group, people["ama"]), target_account=people["esi"])
    assert esi.get("/api/v1/messages/bookmarks/").json() == []  # leaving ends sight, bookmarks included


@pytest.mark.django_db
def test_saved_messages_name_their_chat_and_drop_deleted_ones(group, people, family_group):
    direct = ms.direct_conversation(account=people["kofi"], other=people["esi"], family_group=family_group)
    first, second = _post(group, people["kofi"], "Gate code is with Ama"), _post(direct, people["kofi"], "Bring the blue folder")
    for msg in (first, second):
        features.bookmark(account=people["esi"], message=msg)
    esi = _client("esi", family_group)
    rows = {r["body"]: r for r in esi.get("/api/v1/messages/bookmarks/").json()}
    assert rows["Gate code is with Ama"]["conversation"] == group.title
    assert "kofi" in rows["Bring the blue folder"]["conversation"].lower()
    assert rows["Bring the blue folder"]["conversation_id"] == str(direct.id)
    kofi = _client("kofi", family_group)
    assert kofi.post(f"/api/v1/messages/conversations/{direct.id}/messages/{second.id}/", {"action": "retract"}, format="json").status_code == 200
    assert [r["body"] for r in esi.get("/api/v1/messages/bookmarks/").json()] == ["Gate code is with Ama"]


# --- announcements ----------------------------------------------------------------------------


@pytest.mark.django_db
def test_announcement_channels_acknowledgement_and_viewing_are_different(group, people):
    ama, kofi = people["ama"], people["kofi"]
    features.update_policy(account=ama, conversation=group, member=_m(group, ama), posting_policy="admins")
    with pytest.raises(PermissionDeniedError):
        _post(group, kofi, "Can I post?")
    ms.set_muted(member=_m(group, kofi), muted=True)
    note = _post(group, ama, "New constitution adopted, please read", announcement=True, requires_ack=True)
    assert any("Announcement" in t for t in _titles(kofi))  # reaches muted members
    ms.mark_read(conversation=group, member=_m(group, kofi))
    assert not note.acks.exists()  # viewing isn't acknowledging (§8.3)
    features.acknowledge(account=kofi, conversation=group, member=_m(group, kofi), message=note)
    assert note.acks.filter(account=kofi).exists()
    with pytest.raises(PermissionDeniedError):
        features.post_message(account=kofi, conversation=group, member=_m(group, kofi), body="x", announcement=True)


@pytest.mark.django_db
def test_acknowledging_the_announcements_notice_acknowledges_the_announcement(group, people):
    """The console acknowledges from its notifications; the author must see it counted."""
    from apps.platform.notifications.models import Notification
    from apps.platform.notifications.services import acknowledge_notification

    ama, kofi = people["ama"], people["kofi"]
    note = _post(group, ama, "Meeting moved to Saturday", announcement=True, requires_ack=True)
    notice = Notification.objects.get(recipient=kofi, requires_acknowledgement=True, source_object_id=str(group.id))
    acknowledge_notification(notification=notice, account=kofi)
    assert note.acks.filter(account=kofi).exists()


@pytest.mark.django_db
def test_scheduled_announcements_publish_on_time_or_not_at_all(group, people):
    ama = people["ama"]
    later = timezone.now() + datetime.timedelta(hours=2)
    features.schedule_announcement(account=ama, conversation=group, member=_m(group, ama), body="Dues are due Friday", publish_at=later)
    assert features.publish_due() == 0
    assert features.publish_due(now=later + datetime.timedelta(minutes=1)) == 1
    assert group.messages.filter(kind="announce", body="Dues are due Friday").exists()
    item = features.schedule_announcement(account=ama, conversation=group, member=_m(group, ama), body="Second", publish_at=later)
    ms.set_role(account=ama, conversation=group, member=_m(group, ama), target_account=people["kofi"], role="admin")
    ms.set_role(account=people["kofi"], conversation=group, member=_m(group, people["kofi"]), target_account=ama, role="member")
    features.publish_due(now=later + datetime.timedelta(minutes=1))
    item.refresh_from_db()
    assert item.status == "cancelled"  # the author no longer publishes here


# --- polls --------------------------------------------------------------------------------------


@pytest.mark.django_db
def test_polls_are_informal_and_follow_their_rules(group, people):
    kofi, esi = people["kofi"], people["esi"]
    msg = _post(group, kofi, "", poll={"question": "Where for the reunion?", "options": ["Accra", "Kumasi", "Cape Coast"], "anonymous": True})
    with pytest.raises(ValidationPlatformError):
        features.vote(account=esi, conversation=group, member=_m(group, esi), message=msg, options=[0, 1])
    features.vote(account=esi, conversation=group, member=_m(group, esi), message=msg, options=[2])
    results = features.poll_results(msg.poll, kofi)
    assert results["results"][2]["votes"] == 1 and "voters" not in results["results"][2]
    assert "not a family governance decision" in results["note"]
    msg.poll.closes_at = timezone.now() - datetime.timedelta(minutes=1)
    msg.poll.save()
    with pytest.raises(ValidationPlatformError):
        features.vote(account=kofi, conversation=group, member=_m(group, kofi), message=msg, options=[0])
    with pytest.raises(ValidationPlatformError):
        _post(group, kofi, "", poll={"question": "Only one?", "options": ["Yes"]})


# --- attachments ----------------------------------------------------------------------------------


@pytest.mark.django_db
def test_attachments_never_open_documents_to_people_without_access(group, people, family_group):
    from apps.departments.documents.services import upload_document

    doc = upload_document(account=people["kofi"], family_group=family_group, upload=SimpleUploadedFile(
        "will.pdf", b"%PDF-1.4 test", content_type="application/pdf"), title="Grandpa's will", owner_type="personal")
    with pytest.raises(ValidationPlatformError):
        _post(group, people["esi"], "See this", document_ids=[str(doc.id)])
    _post(group, people["kofi"], "Attached", document_ids=[str(doc.id)])
    rows = _client("esi", family_group).get(f"/api/v1/messages/conversations/{group.id}/messages/").json()
    att = next(r for r in rows if r["body"] == "Attached")["attachments"][0]
    # Only the attachment's own id (to ask to see it, Batch 12.2); nothing about the document.
    assert {k: v for k, v in att.items() if k != "id"} == {"document_id": None, "title": None, "accessible": False} and att["id"]
    mine = _client("kofi", family_group).get(f"/api/v1/messages/conversations/{group.id}/messages/").json()
    assert next(r for r in mine if r["body"] == "Attached")["attachments"][0]["title"] == "Grandpa's will"


# --- reports and moderation ------------------------------------------------------------------------


@pytest.mark.django_db
def test_reports_preserve_evidence_without_opening_the_conversation(group, people, family_group):
    from apps.platform.authz.models import Permission, Role, RoleAssignment

    ama, kofi, esi, yaw = people["ama"], people["kofi"], people["esi"], people["yaw"]
    bad = _post(group, kofi, "Something nasty about Esi")
    _post(group, kofi, "An unrelated private remark")
    with pytest.raises(ValidationPlatformError):
        features.report(account=kofi, conversation=group, member=_m(group, kofi), message=bad, reason="mine")
    features.report(account=esi, conversation=group, member=_m(group, esi), message=bad, reason="Hurtful")
    role = Role.objects.create(family_group=family_group, code="mod", name="Moderator", department="D10")
    role.permissions.add(Permission.objects.get_or_create(code=features.PERM_MODERATE, defaults={"name": "m", "department": "D10"})[0])
    RoleAssignment.objects.create(account=yaw, family_group=family_group, role=role)
    yaw_c = _client("yaw", family_group)
    reports = yaw_c.get("/api/v1/messages/reports/").json()
    assert reports[0]["text"] == "Something nasty about Esi"
    assert yaw_c.get(f"/api/v1/messages/conversations/{group.id}/messages/").status_code == 403  # nothing more
    assert _client("esi", family_group).get("/api/v1/messages/reports/").json() == []
    r = yaw_c.post(f"/api/v1/messages/reports/{reports[0]['id']}/", {"remove": True, "decision": "Personal attack"}, format="json")
    assert r.json()["status"] == "actioned"
    bad.refresh_from_db()
    assert bad.moderated_at and bad.moderation_reason == "Personal attack"
    assert any("removed by a moderator" in t for t in _titles(kofi)) and any("report was reviewed" in t for t in _titles(esi))
    assert ama  # conversation admin could also have reviewed


@pytest.mark.django_db
def test_posting_restrictions_explain_themselves(group, people):
    ama, kofi = people["ama"], people["kofi"]
    with pytest.raises(ValidationPlatformError):
        features.restrict_posting(account=ama, conversation=group, member=_m(group, ama), target_account=kofi, allowed=False)
    features.restrict_posting(account=ama, conversation=group, member=_m(group, ama), target_account=kofi, allowed=False,
                              reason="Cooling off for a day")
    with pytest.raises(PermissionDeniedError) as err:
        _post(group, kofi, "Let me speak")
    assert "Cooling off" in str(err.value.message)


@pytest.mark.django_db
def test_api_stays_compatible_and_adds_the_new_fields(group, people, family_group):
    kofi = _client("kofi", family_group)
    base = f"/api/v1/messages/conversations/{group.id}/messages/"
    r = kofi.post(base, {"body": "Hi all", "client_id": "abc"}, format="json").json()
    for key in ("id", "kind", "author", "body", "created_at", "status", "read_by"):
        assert key in r  # the mobile app's fields are unchanged
    reply = kofi.post(base, {"body": "And me", "reply_to": r["id"]}, format="json").json()
    assert reply["reply_to"]["snippet"] == "Hi all"
    reacted = _client("esi", family_group).post(base + f"{r['id']}/", {"action": "react", "emoji": "👍"}, format="json").json()
    assert reacted["reactions"] == [{"emoji": "👍", "count": 1, "mine": True}]
    thread = kofi.get(base + f"{r['id']}/thread/").json()
    assert len(thread["replies"]) == 1



@pytest.mark.django_db
def test_conversation_list_preview_never_shows_retracted_text(group, people, family_group):
    """Outsider-review finding: the list preview used the raw text."""
    kofi = people["kofi"]
    msg = _post(group, kofi, "Oops, wrong group: my PIN is 4421")
    features.retract_message(account=kofi, conversation=group, member=_m(group, kofi), message=msg)
    rows = _client("esi", family_group).get("/api/v1/messages/conversations/").json()
    assert "wrong group" not in str(rows) and "PIN is" not in str(rows)  # words: a number can turn up in a time or an id
