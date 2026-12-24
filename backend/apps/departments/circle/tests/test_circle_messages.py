"""Messages for the wider family: off until the console turns
them on; one-to-one with their connections only; added to custom groups by family members; never
family-wide, branch, household or siblings chats; no starting groups, no adding people, no Circle-to-Circle chats."""

import datetime

import pytest
from django.test import RequestFactory
from rest_framework.test import APIClient

from apps.departments.circle import services
from apps.departments.families.models import FamilyMembership
from apps.departments.messaging import services as msg
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.platform.identity.models import ConsoleOffice, Person, UserAccount

PASSWORD = "CorrectHorseBattery1!"


def _client(username, fingerprint, surface, family_group=None):
    from apps.platform.authn.services import login_with_password

    request = RequestFactory().post("/api/v1/auth/login/")
    request.request_id = "t"
    request.META["REMOTE_ADDR"] = "127.0.0.1"
    _, token = login_with_password(request=request, username=username, password=PASSWORD, device_fingerprint=fingerprint, surface=surface)
    c = APIClient(SERVER_NAME="localhost")
    extra = {"HTTP_X_FAMILY_GROUP_ID": str(family_group.id)} if family_group else {}
    c.credentials(HTTP_AUTHORIZATION=f"Bearer {token}", **extra)
    return c


def _family(family_group, username, name):
    p = Person.objects.create(legal_name=name, date_of_birth=datetime.date(1985, 1, 1))
    a = UserAccount.objects.create_user(username=username, password=PASSWORD, person=p)
    FamilyMembership.objects.create(family_group=family_group, person=p, status=FamilyMembership.MembershipStatus.ACTIVE)
    return a


def _guest(console, family_group, username, connected):
    types = [t.id for t in services.member_types(family_group) if t.name == "Friend of the family"]
    a, _ = services.invite(actor=console, family_group=family_group, username=username, legal_name=username.title(),
                           date_of_birth="1980-03-03", type_ids=types, connected_ids=[c.person_id for c in connected])
    a.set_password(PASSWORD)
    a.save()
    return a


@pytest.fixture
def world(family_group, membership, account):
    person = Person.objects.create(legal_name="Console Admin", date_of_birth=datetime.date(1975, 1, 1))
    console = UserAccount.objects.create_user(username="console", password=PASSWORD, person=person, is_staff=True, is_console_holder=True)
    ConsoleOffice.objects.create(holder=console, steward=account.person)
    ama, yaw = _family(family_group, "ama", "Ama Appiah"), _family(family_group, "yaw", "Yaw Appiah")
    kofi = _guest(console, family_group, "kofi.g", [ama])
    esi = _guest(console, family_group, "esi.g", [ama])
    return console, ama, yaw, kofi, esi


@pytest.mark.django_db
@pytest.mark.phones_already_approved
def test_messages_are_off_until_the_console_turns_them_on(family_group, world):
    console, ama, yaw, kofi, esi = world
    app = _client("kofi.g", "kofi-phone", "outsider")
    assert app.get("/api/v1/circle/me/").json()["messages"] is False
    assert app.get("/api/v1/circle/me/contacts/").status_code == 403
    assert app.get("/api/v1/messages/conversations/").json() == []
    assert app.post("/api/v1/messages/conversations/direct/", {"username": "ama"}, format="json").status_code in (400, 403)
    with pytest.raises(ValidationPlatformError):
        services.set_messages(actor=console, family_group=family_group, account=kofi, enabled=True, reason="")
    services.set_messages(actor=console, family_group=family_group, account=kofi, enabled=True, reason="Works with Ama")
    assert [c["username"] for c in app.get("/api/v1/circle/me/contacts/").json()] == ["ama"]
    r = app.post("/api/v1/messages/conversations/direct/", {"username": "ama"}, format="json")
    assert r.status_code == 200, r.content
    conv_id = r.json()["id"]
    assert app.post(f"/api/v1/messages/conversations/{conv_id}/messages/", {"body": "Hello Ama"}, format="json").status_code == 201
    # Ama sees who he is.
    ama_app = _client("ama", "ama-phone", "family", family_group)
    chats = ama_app.get("/api/v1/messages/conversations/").json()
    card = next(c for c in chats if c["id"] == conv_id)["circle"]
    assert card and card["name"] == "Kofi.G" and card["types"] == ["Friend of the family"]
    # Not with anyone else: not Yaw (not his connection), not another Circle person.
    for other in ("yaw", "esi.g"):
        assert app.post("/api/v1/messages/conversations/direct/", {"username": other}, format="json").status_code in (400, 403)
    # Off again: he can't open or send; his messages stay.
    services.set_messages(actor=console, family_group=family_group, account=kofi, enabled=False, reason="Contract ended")
    assert app.get("/api/v1/messages/conversations/").json() == []
    assert app.post(f"/api/v1/messages/conversations/{conv_id}/messages/", {"body": "Still here?"}, format="json").status_code in (403, 404)
    assert any(m["body"] == "Hello Ama" for m in ama_app.get(f"/api/v1/messages/conversations/{conv_id}/messages/").json())
    # Ama can still write there, but he isn't sent a notice he couldn't open.
    from apps.platform.notifications.models import Notification
    before = Notification.objects.filter(recipient=kofi).count()
    assert ama_app.post(f"/api/v1/messages/conversations/{conv_id}/messages/", {"body": "Thanks Kofi"}, format="json").status_code == 201
    assert Notification.objects.filter(recipient=kofi).count() == before


@pytest.mark.django_db
def test_groups_family_members_run_but_never_family_wide(family_group, world):
    console, ama, yaw, kofi, esi = world
    services.set_messages(actor=console, family_group=family_group, account=kofi, enabled=True, reason="Works with Ama")
    with pytest.raises(PermissionDeniedError):
        msg.create_group(account=kofi, family_group=family_group, title="Kofi's group", members=[ama])
    with pytest.raises(ValidationPlatformError):
        msg.create_group(account=ama, family_group=family_group, title="Everyone", members=[kofi], category="family")
    # A siblings chat is the family's own too, whether he's there from the start or added later.
    with pytest.raises(ValidationPlatformError):
        msg.create_group(account=ama, family_group=family_group, title="Siblings", members=[kofi], category="siblings")
    siblings = msg.create_group(account=ama, family_group=family_group, title="Siblings", members=[yaw], category="siblings")
    with pytest.raises(ValidationPlatformError):
        msg.add_member(account=ama, conversation=siblings, member=msg.membership(account=ama, conversation=siblings), new_account=kofi)
    group = msg.create_group(account=ama, family_group=family_group, title="Shop team", members=[kofi, yaw])
    kofi_member = msg.membership(account=kofi, conversation=group)
    assert kofi_member is not None
    with pytest.raises(PermissionDeniedError):
        msg.add_member(account=kofi, conversation=group, member=kofi_member, new_account=esi)
    # Esi's messages are off, so she can't be added at all.
    ama_member = msg.membership(account=ama, conversation=group)
    with pytest.raises(ValidationPlatformError):
        msg.add_member(account=ama, conversation=group, member=ama_member, new_account=esi)


@pytest.mark.django_db
def test_a_circle_persons_notices_show_for_their_own_records_only(family_group, world):
    from apps.platform.authz.record_visibility import visible_record_ids

    console, ama, yaw, kofi, esi = world
    services.set_messages(actor=console, family_group=family_group, account=kofi, enabled=True, reason="Works with Ama")
    conv = msg.direct_conversation(account=kofi, family_group=family_group, other=ama)
    other = msg.create_group(account=ama, family_group=family_group, title="Family only", members=[yaw])
    seen = visible_record_ids(account=kofi, family_group=family_group, object_type="Conversation", object_ids=[conv.id, other.id])
    assert seen == {str(conv.id)}
    profile = kofi.circle_profile
    assert visible_record_ids(account=kofi, family_group=family_group, object_type="CircleProfile", object_ids=[profile.id]) == {str(profile.id)}
    # Anything else stays hidden, whatever its rule would say for a family member.
    assert visible_record_ids(account=kofi, family_group=family_group, object_type="Person", object_ids=[ama.person_id]) == set()


@pytest.mark.django_db
def test_a_circle_person_starts_from_now_on_unless_the_adder_shares_history(family_group, world):
    console, ama, yaw, kofi, esi = world
    services.set_messages(actor=console, family_group=family_group, account=kofi, enabled=True, reason="Works with Ama")
    services.set_messages(actor=console, family_group=family_group, account=esi, enabled=True, reason="Works with Ama")
    group = msg.create_group(account=ama, family_group=family_group, title="Shop team", members=[yaw])
    from apps.departments.messaging import features

    features.post_message(account=ama, conversation=group, member=msg.membership(account=ama, conversation=group), body="Family only, before")
    msg.add_member(account=ama, conversation=group, member=msg.membership(account=ama, conversation=group), new_account=kofi)
    msg.add_member(account=ama, conversation=group, member=msg.membership(account=ama, conversation=group), new_account=esi, share_history=True)

    def bodies(who):
        return [m.body for m in msg.list_messages(account=who, conversation=group, member=msg.membership(account=who, conversation=group))
                if m.kind == "text"]

    assert bodies(kofi) == []
    assert bodies(esi) == ["Family only, before"]
