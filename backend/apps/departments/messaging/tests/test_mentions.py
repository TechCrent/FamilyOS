"""@mentions and group permissions."""

import pytest

from apps.departments.messaging import features, services
from apps.platform.common.exceptions import PermissionDeniedError
from apps.platform.notifications.models import Notification

from .test_messaging import _client, _member, _send


@pytest.fixture
def people(family_group):
    return {u: _member(u, family_group) for u in ("ada", "kofi", "esi", "yaw")}


def _group(p, family_group, members=("kofi", "esi")):
    return services.create_group(account=p["ada"], family_group=family_group, title="Reunion", members=[p[m] for m in members])


def _titles(account):
    return [n.title for n in Notification.objects.filter(recipient=account).order_by("created_at")]


def _member_of(account, conv):
    return services.membership(account=account, conversation=conv)


@pytest.mark.django_db
def test_a_mention_tells_the_person_once_even_when_muted(family_group, people):
    p = people
    conv = _group(p, family_group)
    row = _member_of(p["kofi"], conv)
    row.muted = True
    row.save()
    before_kofi, before_esi = len(_titles(p["kofi"])), len(_titles(p["esi"]))
    msg = _send(p["ada"], conv, "Hi @kofi, can you bring chairs?")
    msg.refresh_from_db()
    assert msg.mentions == ["kofi"] and not msg.mentions_everyone
    kofi_new = _titles(p["kofi"])[before_kofi:]
    assert kofi_new == ["Ada mentioned you in Reunion"], "muted, but mentioned: told once"
    assert Notification.objects.filter(recipient=p["kofi"], title__contains="mentioned you").first().tag == "mentions"
    assert _titles(p["esi"])[before_esi:] == ["New message from Ada in Reunion"]


@pytest.mark.django_db
def test_mentioning_someone_outside_the_conversation_is_plain_text(family_group, people):
    p = people
    conv = _group(p, family_group)
    before = len(_titles(p["yaw"]))
    msg = _send(p["ada"], conv, "Should we ask @yaw? Email me at ada@example.com")
    msg.refresh_from_db()
    assert msg.mentions == [] and len(_titles(p["yaw"])) == before


@pytest.mark.django_db
def test_everyone_follows_the_group_setting(family_group, people):
    p = people
    conv = _group(p, family_group)
    # Default: admins only. Kofi is a member, so his @everyone is plain text.
    msg = _send(p["kofi"], conv, "@everyone dinner at 7")
    msg.refresh_from_db()
    assert not msg.mentions_everyone
    # Ada (the creator, an admin) may.
    before = len(_titles(p["esi"]))
    msg = _send(p["ada"], conv, "@everyone dinner at 7")
    msg.refresh_from_db()
    assert msg.mentions_everyone
    assert _titles(p["esi"])[before:] == ["Ada mentioned you (@everyone) in Reunion"]
    # Opened to everyone, Kofi may too; set to no one, nobody may.
    features.update_policy(account=p["ada"], conversation=conv, member=_member_of(p["ada"], conv), mention_everyone_policy="everyone")
    assert features.can_mention_everyone(conv, _member_of(p["kofi"], conv))
    features.update_policy(account=p["ada"], conversation=conv, member=_member_of(p["ada"], conv), mention_everyone_policy="nobody")
    assert not features.can_mention_everyone(conv, _member_of(p["ada"], conv))


@pytest.mark.django_db
def test_no_everyone_in_a_one_to_one_chat(family_group, people):
    p = people
    conv = services.direct_conversation(account=p["ada"], family_group=family_group, other=p["kofi"])
    assert not features.can_mention_everyone(conv, _member_of(p["ada"], conv))


@pytest.mark.django_db
def test_adding_members_and_editing_follow_the_settings(family_group, people):
    p = people
    conv = _group(p, family_group)
    kofi = _member_of(p["kofi"], conv)
    with pytest.raises(PermissionDeniedError):
        services.add_member(account=p["kofi"], conversation=conv, member=kofi, new_account=p["yaw"])
    with pytest.raises(PermissionDeniedError):
        services.update_group(account=p["kofi"], conversation=conv, member=kofi, changes={"title": "Kofi's group"})
    features.update_policy(account=p["ada"], conversation=conv, member=_member_of(p["ada"], conv),
                           add_members_policy="everyone", edit_info_policy="everyone")
    conv.refresh_from_db()
    services.add_member(account=p["kofi"], conversation=conv, member=kofi, new_account=p["yaw"])
    services.update_group(account=p["kofi"], conversation=conv, member=kofi, changes={"title": "Reunion 2027"})
    # Members still can't make admins, or change other settings.
    with pytest.raises(PermissionDeniedError):
        services.add_member(account=p["kofi"], conversation=conv, member=kofi, new_account=p["esi"], role="admin")
    with pytest.raises(PermissionDeniedError):
        services.update_group(account=p["kofi"], conversation=conv, member=kofi, changes={"history_visible_to_new_members": False})
    with pytest.raises(PermissionDeniedError):
        features.update_policy(account=p["kofi"], conversation=conv, member=kofi, mention_everyone_policy="everyone")


@pytest.mark.django_db
def test_the_api_shows_mentions_and_what_you_may_do(family_group, people):
    p = people
    conv = _group(p, family_group)
    _send(p["ada"], conv, "Thanks @esi")
    c = _client("esi", family_group)
    row = next(x for x in c.get("/api/v1/messages/conversations/").json() if x["id"] == str(conv.id))
    assert row["can_mention_everyone"] is False and row["can_add_members"] is False and row["mention_everyone_policy"] == "admins"
    msgs = c.get(f"/api/v1/messages/conversations/{conv.id}/messages/").json()
    assert any(m["mentions"] == ["esi"] for m in msgs)
    admin = _client("ada", family_group)
    r = admin.post(f"/api/v1/messages/conversations/{conv.id}/policy/", {"mention_everyone_policy": "everyone"}, format="json")
    assert r.status_code == 200 and r.json()["mention_everyone_policy"] == "everyone"


@pytest.mark.django_db
def test_mention_tags_are_set_and_edits_update_mentions(family_group, people):
    p = people
    conv = services.create_group(account=p["ada"], family_group=family_group, title="Elders vote 2027", members=[p["kofi"], p["esi"]])
    _send(p["ada"], conv, "Over to you @kofi")
    n = Notification.objects.filter(recipient=p["kofi"], title__contains="mentioned you").latest("created_at")
    assert n.tag == "mentions", "the group name says vote, but it's a mention"
    msg = _send(p["ada"], conv, "Thanks all")
    before = Notification.objects.filter(recipient=p["esi"], title__contains="mentioned you").count()
    features.edit_message(account=p["ada"], conversation=conv, member=_member_of(p["ada"], conv), message=msg, body="Thanks @esi")
    msg.refresh_from_db()
    assert msg.mentions == ["esi"]
    assert Notification.objects.filter(recipient=p["esi"], title__contains="mentioned you").count() == before + 1
