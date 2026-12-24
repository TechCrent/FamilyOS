"""Earlier messages for new group members:
the group's admins set the rule; when it allows, whoever adds someone chooses; changing the rule later
leaves existing members as they were."""

import uuid

import pytest
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile

from apps.departments.messaging import chat
from apps.departments.messaging import services as ms
from apps.departments.messaging.models import ConversationMember
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError

from .test_messaging_phase2 import _client, _m, _post, people  # noqa: F401  (fixtures)


@pytest.fixture(autouse=True)
def _clear_cache():
    cache.clear()
    yield
    cache.clear()


def _bodies(conv, account):
    return [m.body for m in ms.list_messages(account=account, conversation=conv, member=_m(conv, account)) if m.kind == "text"]


@pytest.mark.django_db
def test_when_the_group_shares_history_the_adder_chooses(people, family_group):
    conv = ms.create_group(account=people["ama"], family_group=family_group, title="Planning", members=[people["kofi"]])
    _post(conv, people["ama"], "Old news")
    ms.add_member(account=people["ama"], conversation=conv, member=_m(conv, people["ama"]), new_account=people["esi"])
    ms.add_member(account=people["ama"], conversation=conv, member=_m(conv, people["ama"]), new_account=people["yaw"], share_history=False)
    _post(conv, people["ama"], "New news")
    assert _bodies(conv, people["esi"]) == ["Old news", "New news"]  # a family member gets them by default
    assert _bodies(conv, people["yaw"]) == ["New news"]
    lines = list(conv.messages.filter(kind="system").values_list("body", flat=True))
    assert any("added Esi with earlier messages" in line for line in lines)
    assert any("added Yaw from now on" in line for line in lines)
    ama = _client("ama", family_group)
    rows = {r["username"]: r["from_now_on"] for r in ama.get(f"/api/v1/messages/conversations/{conv.id}/members/").json()}
    assert rows["esi"] is False and rows["yaw"] is True


@pytest.mark.django_db
def test_when_the_group_doesnt_share_history_nobody_can_override_it(people, family_group):
    conv = ms.create_group(account=people["ama"], family_group=family_group, title="Planning", members=[people["kofi"]],
                           history_visible_to_new_members=False)
    _post(conv, people["ama"], "Before")
    with pytest.raises(ValidationPlatformError):
        ms.add_member(account=people["ama"], conversation=conv, member=_m(conv, people["ama"]), new_account=people["esi"], share_history=True)
    ama = _client("ama", family_group)
    r = ama.post(f"/api/v1/messages/conversations/{conv.id}/members/", {"username": "esi", "share_history": True}, format="json")
    assert r.status_code == 400
    r = ama.post(f"/api/v1/messages/conversations/{conv.id}/members/", {"username": "esi"}, format="json")
    assert r.status_code == 201 and r.json()["from_now_on"] is True
    assert _bodies(conv, people["esi"]) == []


@pytest.mark.django_db
def test_only_admins_change_the_rule_and_it_only_affects_people_added_later(people, family_group):
    conv = ms.create_group(account=people["ama"], family_group=family_group, title="Planning", members=[people["kofi"]])
    _post(conv, people["ama"], "Before")
    ms.add_member(account=people["ama"], conversation=conv, member=_m(conv, people["ama"]), new_account=people["esi"])
    with pytest.raises(PermissionDeniedError):
        ms.update_group(account=people["kofi"], conversation=conv, member=_m(conv, people["kofi"]),
                        changes={"history_visible_to_new_members": False})
    ms.update_group(account=people["ama"], conversation=conv, member=_m(conv, people["ama"]),
                    changes={"history_visible_to_new_members": False})
    assert "Before" in _bodies(conv, people["esi"])  # Esi keeps what she was given
    ms.add_member(account=people["ama"], conversation=conv, member=_m(conv, people["ama"]), new_account=people["yaw"])
    assert "Before" not in _bodies(conv, people["yaw"])
    assert conv.messages.filter(kind="system", body__contains="stopped new members seeing earlier messages").exists()


@pytest.mark.django_db
def test_someone_added_from_now_on_cant_find_count_or_open_older_messages(people, family_group):
    from apps.departments.documents.services import upload_document

    conv = ms.create_group(account=people["ama"], family_group=family_group, title="Planning", members=[people["kofi"]])
    doc = upload_document(account=people["ama"], family_group=family_group, title="Plan", owner_type="personal",
                          upload=SimpleUploadedFile("p.pdf", b"%PDF-1.4 " + uuid.uuid4().hex.encode(), content_type="application/pdf"))
    old = _post(conv, people["ama"], "The surprise party plan", document_ids=[str(doc.id)])
    ms.add_member(account=people["ama"], conversation=conv, member=_m(conv, people["ama"]), new_account=people["esi"], share_history=False)
    esi = _client("esi", family_group)
    assert esi.get("/api/v1/messages/search/?q=surprise").json() == []
    assert esi.get(f"/api/v1/documents/{doc.id}/").status_code in (403, 404)
    rows = esi.get("/api/v1/messages/conversations/").json()
    rows = rows["results"] if isinstance(rows, dict) else rows
    mine = next(r for r in rows if r["id"] == str(conv.id))
    assert mine["unread"] == 0 and (mine["last_message"] is None or mine["last_message"].get("body") != "The surprise party plan")
    # Esi reading the chat doesn't count as reading a message she can't see.
    esi.post(f"/api/v1/messages/conversations/{conv.id}/read/", format="json")
    info = chat.read_info(conv, people["ama"], [old])[old.id]
    assert "esi" not in info["read_by"]


@pytest.mark.django_db
def test_rejoining_takes_the_new_choice(people, family_group):
    conv = ms.create_group(account=people["ama"], family_group=family_group, title="Planning", members=[people["kofi"]])
    _post(conv, people["ama"], "Before")
    ms.add_member(account=people["ama"], conversation=conv, member=_m(conv, people["ama"]), new_account=people["esi"])
    ms.remove_member(account=people["ama"], conversation=conv, member=_m(conv, people["ama"]), target_account=people["esi"])
    ms.add_member(account=people["ama"], conversation=conv, member=_m(conv, people["ama"]), new_account=people["esi"], share_history=False)
    assert "Before" not in _bodies(conv, people["esi"])


@pytest.mark.django_db
def test_the_migration_keeps_todays_view(people, family_group):
    import importlib

    from django.apps import apps as django_apps

    hidden = ms.create_group(account=people["ama"], family_group=family_group, title="Hidden", members=[people["kofi"]],
                             history_visible_to_new_members=False)
    shared = ms.create_group(account=people["ama"], family_group=family_group, title="Shared", members=[people["kofi"]])
    ConversationMember.objects.update(sees_history_from=None)  # as before the migration
    migration = importlib.import_module("apps.departments.messaging.migrations.0005_member_sees_history_from")
    migration.keep_todays_view(django_apps, None)
    assert all(m.sees_history_from == m.joined_at for m in hidden.members.all())
    assert all(m.sees_history_from is None for m in shared.members.all())
