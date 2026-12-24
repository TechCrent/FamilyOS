"""Photos, files and voice notes in a Family Circle person's chats: they open a file only through a message they
can see in a chat they're in, while their messages are on; nothing else in Documents ever opens to them."""

import uuid

import pytest
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile

from apps.departments.circle import services
from apps.departments.messaging import features
from apps.departments.messaging import services as msg

from .test_circle_messages import _client, world  # noqa: F401  (fixture)


@pytest.fixture(autouse=True)
def _clear_cache():
    cache.clear()
    yield
    cache.clear()


def _pdf():
    return SimpleUploadedFile("plan.pdf", b"%PDF-1.4 " + uuid.uuid4().hex.encode(), content_type="application/pdf")


def _upload(client, conv):
    r = client.post(f"/api/v1/documents/records/Conversation/{conv.id}/", {"file": _pdf(), "title": "Plan", "kind": "file"},
                    format="multipart")
    assert r.status_code == 201, r.content
    return r.json()["document"]["id"]


def _send(client, conv, doc_id):
    r = client.post(f"/api/v1/messages/conversations/{conv.id}/messages/", {"body": "", "document_ids": [doc_id]}, format="json")
    assert r.status_code == 201, r.content
    return r.json()


def _setup(family_group, world):
    console, ama, yaw, kofi, esi = world
    services.set_messages(actor=console, family_group=family_group, account=kofi, enabled=True, reason="Works with Ama")
    group = msg.create_group(account=ama, family_group=family_group, title="Shop team", members=[kofi])
    return console, ama, yaw, kofi, group


def _file_url(conv, doc_id):
    return f"/api/v1/messages/conversations/{conv.id}/files/{doc_id}/"


@pytest.mark.django_db
@pytest.mark.phones_already_approved
def test_a_circle_person_opens_a_file_sent_in_their_chat_and_nothing_else(family_group, world):
    console, ama, yaw, kofi, group = _setup(family_group, world)
    ama_app = _client("ama", "ama-phone", "family", family_group)
    kofi_app = _client("kofi.g", "kofi-phone", "outsider", family_group)
    doc = _upload(ama_app, group)
    _send(ama_app, group, doc)
    rows = kofi_app.get(f"/api/v1/messages/conversations/{group.id}/messages/").json()
    rows = rows["results"] if isinstance(rows, dict) else rows
    att = next(m for m in rows if m.get("attachments"))["attachments"][0]
    assert att["accessible"] is True and att["document_id"] == doc and att["filename"] == "plan.pdf"
    r = kofi_app.get(_file_url(group, doc))
    assert r.status_code == 200 and b"".join(r.streaming_content).startswith(b"%PDF")
    # Documents itself stays closed to him.
    assert kofi_app.get(f"/api/v1/documents/{doc}/").status_code in (403, 404)
    assert kofi_app.get(f"/api/v1/documents/{doc}/download/").status_code in (403, 404)
    # A family document never opens through the chat endpoint, even with a real chat id.
    from apps.departments.documents.services import upload_document

    other = upload_document(account=ama, family_group=family_group, title="Ama's own", owner_type="personal", upload=_pdf())
    assert kofi_app.get(_file_url(group, other.id)).status_code in (403, 404)


@pytest.mark.django_db
@pytest.mark.phones_already_approved
def test_a_circle_person_sends_a_file_only_the_chat_can_open(family_group, world):
    console, ama, yaw, kofi, group = _setup(family_group, world)
    kofi_app = _client("kofi.g", "kofi-phone", "outsider", family_group)
    doc = _upload(kofi_app, group)
    sent = _send(kofi_app, group, doc)
    assert sent["attachments"][0]["accessible"] is True
    ama_app = _client("ama", "ama-phone", "family", family_group)
    assert ama_app.get(f"/api/v1/documents/{doc}/download/").status_code == 200
    assert ama_app.get(_file_url(group, doc)).status_code == 200
    yaw_app = _client("yaw", "yaw-phone", "family", family_group)  # in the family, not in the chat
    assert yaw_app.get(f"/api/v1/documents/{doc}/download/").status_code in (403, 404)
    assert yaw_app.get(_file_url(group, doc)).status_code in (403, 404)
    # He can't attach someone else's file to a message.
    from apps.departments.documents.services import upload_document

    other = upload_document(account=ama, family_group=family_group, title="Ama's own", owner_type="personal", upload=_pdf())
    r = kofi_app.post(f"/api/v1/messages/conversations/{group.id}/messages/", {"body": "", "document_ids": [str(other.id)]},
                      format="json")
    assert r.status_code == 400


@pytest.mark.django_db
@pytest.mark.phones_already_approved
def test_the_file_closes_when_he_leaves_or_his_messages_are_turned_off(family_group, world):
    console, ama, yaw, kofi, group = _setup(family_group, world)
    ama_app = _client("ama", "ama-phone", "family", family_group)
    kofi_app = _client("kofi.g", "kofi-phone", "outsider", family_group)
    doc = _upload(ama_app, group)
    _send(ama_app, group, doc)
    assert kofi_app.get(_file_url(group, doc)).status_code == 200
    services.set_messages(actor=console, family_group=family_group, account=kofi, enabled=False, reason="Done")
    assert kofi_app.get(_file_url(group, doc)).status_code in (403, 404)
    services.set_messages(actor=console, family_group=family_group, account=kofi, enabled=True, reason="Back")
    msg.remove_member(account=ama, conversation=group, member=msg.membership(account=ama, conversation=group), target_account=kofi)
    assert kofi_app.get(_file_url(group, doc)).status_code in (403, 404)


@pytest.mark.django_db
@pytest.mark.phones_already_approved
def test_a_file_sent_before_he_joined_from_now_on_stays_closed(family_group, world):
    console, ama, yaw, kofi, esi = world
    services.set_messages(actor=console, family_group=family_group, account=kofi, enabled=True, reason="Works with Ama")
    group = msg.create_group(account=ama, family_group=family_group, title="Shop team", members=[yaw])
    ama_app = _client("ama", "ama-phone", "family", family_group)
    doc = _upload(ama_app, group)
    _send(ama_app, group, doc)
    msg.add_member(account=ama, conversation=group, member=msg.membership(account=ama, conversation=group), new_account=kofi)
    kofi_app = _client("kofi.g", "kofi-phone", "outsider", family_group)
    assert kofi_app.get(_file_url(group, doc)).status_code in (403, 404)


@pytest.mark.django_db
@pytest.mark.phones_already_approved
def test_taking_back_the_message_closes_the_file(family_group, world):
    console, ama, yaw, kofi, group = _setup(family_group, world)
    ama_app = _client("ama", "ama-phone", "family", family_group)
    kofi_app = _client("kofi.g", "kofi-phone", "outsider", family_group)
    doc = _upload(ama_app, group)
    sent = _send(ama_app, group, doc)
    features.retract_message(account=ama, conversation=group, member=msg.membership(account=ama, conversation=group),
                             message=group.messages.get(id=sent["id"]))
    assert kofi_app.get(_file_url(group, doc)).status_code in (403, 404)


@pytest.mark.django_db
@pytest.mark.phones_already_approved
def test_a_chat_whose_last_message_is_only_a_file_says_so_in_the_list(family_group, world):
    console, ama, yaw, kofi, group = _setup(family_group, world)
    ama_app = _client("ama", "ama-phone", "family", family_group)
    kofi_app = _client("kofi.g", "kofi-phone", "outsider", family_group)
    _send(ama_app, group, _upload(ama_app, group))

    def line(client):
        rows = client.get("/api/v1/messages/conversations/").json()
        rows = rows["results"] if isinstance(rows, dict) else rows
        return next(c for c in rows if c["id"] == str(group.id))["last_message"]["body"]

    assert line(ama_app) == "File" and line(kofi_app) == "File"
    assert ama_app.get(f"/api/v1/messages/conversations/{group.id}/").json()["last_message"]["body"] == "File"
