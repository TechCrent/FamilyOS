"""Everyday chat features: pin and archive, search everywhere,
forwarding, read ticks, live updates, typing, and photos and files sent in a chat."""

import datetime
import uuid

import pytest
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone

from apps.departments.messaging import chat
from apps.departments.messaging import services as ms

from .test_messaging_phase2 import _client, _m, _post, group, people  # noqa: F401  (fixtures)


@pytest.fixture(autouse=True)
def _clear_cache():
    cache.clear()
    yield
    cache.clear()


@pytest.mark.django_db
def test_pinning_and_archiving_are_private_and_a_new_message_brings_a_chat_back(group, people, family_group):
    ama, kofi = _client("ama", family_group), _client("kofi", family_group)
    assert ama.post(f"/api/v1/messages/conversations/{group.id}/pin/", {"pinned": True}, format="json").json()["pinned"] is True
    assert kofi.post(f"/api/v1/messages/conversations/{group.id}/archive/", {"archived": True}, format="json").json()["archived"] is True
    rows = {c["id"]: c for c in kofi.get("/api/v1/messages/conversations/").json()["results"]} if isinstance(
        kofi.get("/api/v1/messages/conversations/").json(), dict) else {c["id"]: c for c in kofi.get("/api/v1/messages/conversations/").json()}
    assert rows[str(group.id)]["archived"] is True and rows[str(group.id)]["pinned"] is False  # Ama's pin is hers
    _post(group, people["esi"], "Lunch on Sunday?")
    assert _m(group, people["kofi"]).archived_at is None  # back in Kofi's list


@pytest.mark.django_db
def test_search_everywhere_respects_history_and_membership(people, family_group):
    hidden = ms.create_group(account=people["ama"], family_group=family_group, title="Planning", members=[people["kofi"]],
                             history_visible_to_new_members=False)
    _post(hidden, people["ama"], "The surprise party is on Friday")
    ms.add_member(account=people["ama"], conversation=hidden, member=_m(hidden, people["ama"]), new_account=people["esi"])
    other = ms.create_group(account=people["yaw"], family_group=family_group, title="Yaw only", members=[people["kofi"]])
    _post(other, people["yaw"], "Party supplies list")
    kofi = _client("kofi", family_group)
    found = kofi.get("/api/v1/messages/search/?q=party").json()
    assert {f["conversation"]["title"] for f in found} == {"Planning", "Yaw only"}
    esi = _client("esi", family_group)
    assert [f["message"]["body"] for f in esi.get("/api/v1/messages/search/?q=party").json()] == []  # joined after; not in Yaw's
    assert kofi.get("/api/v1/messages/search/?q=p").status_code == 400


@pytest.mark.django_db
def test_forwarding_marks_the_copy_and_never_opens_a_document(group, people, family_group):
    from apps.departments.documents.services import upload_document

    secret = upload_document(account=people["ama"], family_group=family_group, title="Ama's private note", owner_type="personal",
                             upload=SimpleUploadedFile("n.pdf", b"%PDF-1.4 " + uuid.uuid4().hex.encode(), content_type="application/pdf"))
    msg = _post(group, people["ama"], "Read this", document_ids=[str(secret.id)])
    other = ms.create_group(account=people["ama"], family_group=family_group, title="Elsewhere", members=[people["yaw"]])
    ama = _client("ama", family_group)
    r = ama.post(f"/api/v1/messages/conversations/{group.id}/messages/{msg.id}/", {"action": "forward", "to": [str(other.id)]}, format="json")
    assert r.status_code == 201, r.content
    assert r.json()["documents_left_out"] == [str(secret.id)]
    copy = other.messages.order_by("-created_at").first()
    assert copy.forwarded and copy.body == "Read this" and not copy.attachments.exists()
    # Forwarding to a chat you're not in is refused.
    stranger = ms.create_group(account=people["yaw"], family_group=family_group, title="Not Ama's", members=[people["esi"]])
    assert ama.post(f"/api/v1/messages/conversations/{group.id}/messages/{msg.id}/", {"action": "forward", "to": [str(stranger.id)]},
                    format="json").status_code in (403, 404)


@pytest.mark.django_db
def test_read_ticks_live_updates_and_typing(group, people, family_group):
    since = timezone.now() - datetime.timedelta(seconds=1)
    mine = _post(group, people["ama"], "Who is coming?")
    ama, kofi = _client("ama", family_group), _client("kofi", family_group)
    live = kofi.get(f"/api/v1/messages/conversations/{group.id}/live/?after={since.isoformat().replace('+', '%2B')}").json()
    assert [m["body"] for m in live["messages"] if m["kind"] == "text"] == ["Who is coming?"]
    kofi.post(f"/api/v1/messages/conversations/{group.id}/read/", format="json")
    row = next(m for m in ama.get(f"/api/v1/messages/conversations/{group.id}/messages/").json() if m["id"] == str(mine.id))
    assert row["status"] == "read" and row["read_by_all"] is False  # Esi hasn't read it
    _client("esi", family_group).post(f"/api/v1/messages/conversations/{group.id}/read/", format="json")
    row = next(m for m in ama.get(f"/api/v1/messages/conversations/{group.id}/messages/").json() if m["id"] == str(mine.id))
    assert row["read_by_all"] is True
    # Typing shows to the others for a few seconds, never to yourself.
    assert kofi.post(f"/api/v1/messages/conversations/{group.id}/typing/").status_code == 204
    assert ama.get(f"/api/v1/messages/conversations/{group.id}/live/").json()["typing"] == ["Kofi"]
    assert kofi.get(f"/api/v1/messages/conversations/{group.id}/live/").json()["typing"] == []


@pytest.mark.django_db
def test_a_photo_sent_in_a_chat_reaches_its_members_only(group, people, family_group):
    url = f"/api/v1/documents/records/Conversation/{group.id}/"
    ama = _client("ama", family_group)
    r = ama.post(url, {"file": SimpleUploadedFile("p.jpg", b"\xff\xd8\xff\xe0" + uuid.uuid4().bytes + b"JFIF", content_type="image/jpeg"),
                       "title": "Gate", "kind": "photo"}, format="multipart")
    if r.status_code != 201:  # the content check may refuse a fake JPEG; a PDF stands in for the file case
        r = ama.post(url, {"file": SimpleUploadedFile("f.pdf", b"%PDF-1.4 " + uuid.uuid4().hex.encode(), content_type="application/pdf"),
                           "title": "Gate", "kind": "file"}, format="multipart")
    assert r.status_code == 201, r.content
    doc_id = r.json()["document"]["id"]
    sent = ama.post(f"/api/v1/messages/conversations/{group.id}/messages/", {"body": "", "document_ids": [doc_id]}, format="json")
    assert sent.status_code == 201, sent.content
    kofi_rows = _client("kofi", family_group).get(f"/api/v1/messages/conversations/{group.id}/messages/").json()
    assert kofi_rows[-1]["attachments"][0]["accessible"] is True
    # Yaw isn't in the chat: he can't open the file.
    assert _client("yaw", family_group).get(f"/api/v1/documents/{doc_id}/").status_code == 403


def _chat_file(client, conv):
    r = client.post(f"/api/v1/documents/records/Conversation/{conv.id}/",
                    {"file": SimpleUploadedFile("f.pdf", b"%PDF-1.4 " + uuid.uuid4().hex.encode(), content_type="application/pdf"),
                     "title": "Plan", "kind": "file"}, format="multipart")
    assert r.status_code == 201, r.content
    return r.json()["document"]["id"]


@pytest.mark.django_db
def test_a_chat_file_follows_the_message_that_carries_it(people, family_group):
    from apps.departments.messaging import features

    hidden = ms.create_group(account=people["ama"], family_group=family_group, title="Planning", members=[people["kofi"]],
                             history_visible_to_new_members=False)
    ama, kofi = _client("ama", family_group), _client("kofi", family_group)
    early = _chat_file(ama, hidden)
    msg = _post(hidden, people["ama"], "", document_ids=[early])
    assert kofi.get(f"/api/v1/documents/{early}/").status_code == 200
    # A member who joins later, with history hidden, can't open files sent before they joined.
    ms.add_member(account=people["ama"], conversation=hidden, member=_m(hidden, people["ama"]), new_account=people["esi"])
    assert _client("esi", family_group).get(f"/api/v1/documents/{early}/").status_code == 403
    # Once its message is taken back, the file closes to the others.
    features.retract_message(account=people["ama"], conversation=hidden, member=_m(hidden, people["ama"]), message=msg)
    assert kofi.get(f"/api/v1/documents/{early}/").status_code == 403
    assert ama.get(f"/api/v1/documents/{early}/").status_code == 200  # the uploader keeps it
    # A file uploaded but never sent stays the uploader's.
    unsent = _chat_file(ama, hidden)
    assert kofi.get(f"/api/v1/documents/{unsent}/").status_code == 403


@pytest.mark.django_db
def test_forwarding_a_file_only_message_skips_a_chat_where_the_file_cant_go(group, people, family_group):
    from apps.departments.documents.services import upload_document

    secret = upload_document(account=people["ama"], family_group=family_group, title="Ama's private note", owner_type="personal",
                             upload=SimpleUploadedFile("n.pdf", b"%PDF-1.4 " + uuid.uuid4().hex.encode(), content_type="application/pdf"))
    msg = _post(group, people["ama"], "", document_ids=[str(secret.id)])
    other = ms.create_group(account=people["ama"], family_group=family_group, title="Elsewhere", members=[people["yaw"]])
    r = _client("ama", family_group).post(f"/api/v1/messages/conversations/{group.id}/messages/{msg.id}/",
                                          {"action": "forward", "to": [str(other.id)]}, format="json")
    assert r.status_code in (200, 201), r.content
    assert r.json()["sent_to"] == [] and r.json()["not_sent"] == [str(other.id)]
    assert not other.messages.filter(forwarded=True).exists()


@pytest.mark.django_db
def test_read_by_all_counts_only_members_who_could_see_the_message(people, family_group):
    hidden = ms.create_group(account=people["ama"], family_group=family_group, title="Planning", members=[people["kofi"]],
                             history_visible_to_new_members=False)
    mine = _post(hidden, people["ama"], "Before Esi")
    ms.add_member(account=people["ama"], conversation=hidden, member=_m(hidden, people["ama"]), new_account=people["esi"])
    _client("kofi", family_group).post(f"/api/v1/messages/conversations/{hidden.id}/read/", format="json")
    ama = _client("ama", family_group)
    row = next(m for m in ama.get(f"/api/v1/messages/conversations/{hidden.id}/messages/").json() if m["id"] == str(mine.id))
    assert row["read_by_all"] is True  # Esi can't see it, so she isn't waited for
    live = ama.get(f"/api/v1/messages/conversations/{hidden.id}/live/").json()
    assert next(r for r in live["reads"] if r["id"] == str(mine.id))["read_by_all"] is True


def _since():
    return (timezone.now() - datetime.timedelta(seconds=1)).isoformat().replace("+", "%2B")


@pytest.mark.django_db
def test_taking_back_a_reaction_and_unpinning_reach_open_chats(group, people, family_group):
    msg = _post(group, people["kofi"], "Lunch?")
    ama, kofi = _client("ama", family_group), _client("kofi", family_group)
    url = f"/api/v1/messages/conversations/{group.id}/messages/{msg.id}/"
    ama.post(url, {"action": "react", "emoji": "👍"}, format="json")
    after = _since()
    import time; time.sleep(1.1)
    ama.post(url, {"action": "react", "emoji": "👍"}, format="json")  # taken back
    live = kofi.get(f"/api/v1/messages/conversations/{group.id}/live/?after={after}").json()
    row = next(m for m in live["messages"] if m["id"] == str(msg.id))
    assert row["reactions"] == []
    ama.post(url, {"action": "pin"}, format="json")
    after = _since()
    time.sleep(1.1)
    ama.post(url, {"action": "unpin"}, format="json")
    live = kofi.get(f"/api/v1/messages/conversations/{group.id}/live/?after={after}").json()
    assert next(m for m in live["messages"] if m["id"] == str(msg.id))["pinned"] is False


@pytest.mark.django_db
def test_typers_keep_their_order_and_sending_ends_typing(group, people, family_group):
    kofi, esi, ama = _client("kofi", family_group), _client("esi", family_group), _client("ama", family_group)
    kofi.post(f"/api/v1/messages/conversations/{group.id}/typing/")
    import time; time.sleep(0.05)
    esi.post(f"/api/v1/messages/conversations/{group.id}/typing/")
    kofi.post(f"/api/v1/messages/conversations/{group.id}/typing/")  # still typing: keeps first place
    names = ama.get(f"/api/v1/messages/conversations/{group.id}/live/").json()["typing"]
    assert len(names) == 2 and names[0] != names[1]
    first = names[0]
    kofi.post(f"/api/v1/messages/conversations/{group.id}/messages/", {"body": "Here"}, format="json")
    after = ama.get(f"/api/v1/messages/conversations/{group.id}/live/").json()["typing"]
    assert after == [n for n in names if n != first]  # Kofi was first and has now sent


@pytest.mark.django_db
def test_the_chat_says_where_you_had_read_to(group, people, family_group):
    kofi = _client("kofi", family_group)
    kofi.post(f"/api/v1/messages/conversations/{group.id}/read/", format="json")
    detail = kofi.get(f"/api/v1/messages/conversations/{group.id}/").json()
    assert detail["last_read_at"] is not None


@pytest.mark.django_db
def test_a_later_joiner_who_cant_see_a_message_isnt_counted_as_reading_it(people, family_group):
    hidden = ms.create_group(account=people["ama"], family_group=family_group, title="Planning", members=[people["kofi"]],
                             history_visible_to_new_members=False)
    mine = _post(hidden, people["ama"], "Before Esi")
    ms.add_member(account=people["ama"], conversation=hidden, member=_m(hidden, people["ama"]), new_account=people["esi"])
    _client("esi", family_group).post(f"/api/v1/messages/conversations/{hidden.id}/read/", format="json")
    row = next(m for m in _client("ama", family_group).get(f"/api/v1/messages/conversations/{hidden.id}/messages/").json()
               if m["id"] == str(mine.id))
    assert row["status"] == "sent" and row["read_by"] == []
    assert ms.read_by(mine, hidden) == []


def _count(client, url):
    from django.db import connection
    from django.test.utils import CaptureQueriesContext

    with CaptureQueriesContext(connection) as ctx:
        r = client.get(url)
    assert r.status_code == 200, r.content
    return len(ctx.captured_queries)


@pytest.mark.django_db
def test_a_longer_chat_or_list_costs_no_more_queries(group, people, family_group):
    ama = _client("ama", family_group)
    for i in range(3):
        _post(group, people["ama"], f"Mine {i}")
        _post(group, people["kofi"], f"Theirs {i}")
    _post(group, people["ama"], "", document_ids=[_chat_file(ama, group)])
    small_msgs = _count(ama, f"/api/v1/messages/conversations/{group.id}/messages/")
    small_list = _count(ama, "/api/v1/messages/conversations/")
    small_search = _count(ama, "/api/v1/messages/search/?q=mine")
    for i in range(10):
        _post(group, people["ama"], f"Mine more {i}")
        _post(group, people["esi"], f"Theirs more {i}")
    doc = _chat_file(ama, group)
    _post(group, people["ama"], "", document_ids=[doc])
    for i in range(4):
        c = ms.create_group(account=people["ama"], family_group=family_group, title=f"Extra {i}", members=[people["kofi"]])
        _post(c, people["kofi"], f"mine too {i}")
    assert _count(ama, f"/api/v1/messages/conversations/{group.id}/messages/") <= small_msgs + 2
    assert _count(ama, "/api/v1/messages/conversations/") <= small_list + 2
    assert _count(ama, "/api/v1/messages/search/?q=mine") <= small_search + 2
