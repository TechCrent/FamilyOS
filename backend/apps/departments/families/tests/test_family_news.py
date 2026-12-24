"""When the admin adds someone or does something everyone should know, everyone hears, in the app and
as a phone notice."""

import pytest

from apps.departments.families import services as s
from apps.departments.families.news import tell_family
from apps.platform.notifications.contacts import push_targets
from apps.platform.notifications.models import ContactMethod, Notification, NotificationDelivery
from apps.platform.notifications.services import create_notification, get_or_create_preferences

from django.utils import timezone

from .test_d02_stage2 import client_for, fam, submit  # noqa: F401


def _told(title):
    return set(Notification.objects.filter(title__icontains=title).values_list("recipient__username", flat=True))


@pytest.mark.django_db
def test_adding_someone_reaches_everyone_else_in_the_app_and_on_their_phone(fam, family_group):  # noqa: F811
    submit(client_for(fam["ada"], family_group), "Akua Mensah")
    assert _told("Akua") == {"kofi", "esi", "yaw", "ben"}
    assert all("push" in n.channels for n in Notification.objects.filter(title__icontains="Akua"))


@pytest.mark.django_db
def test_family_changes_reach_everyone_but_whoever_made_them(fam, family_group):  # noqa: F811
    s.create_branch(account=fam["ada"], fg=family_group, name="Cape Coast")
    assert _told("Cape Coast") == {"kofi", "esi", "yaw", "ben"}
    s.update_family(account=fam["ada"], fg=family_group, data={"description": "Only the description"})
    assert _told("now called") == set()
    s.update_family(account=fam["ada"], fg=family_group, data={"name": "The Mensahs"})
    assert _told("The Mensahs") == {"kofi", "esi", "yaw", "ben"}


@pytest.mark.django_db
def test_news_can_be_limited_to_who_may_open_it(fam, family_group):  # noqa: F811
    told = tell_family(family_group, None, "Quiet news", only_if=lambda a: a.username == "yaw")
    assert told == {fam["yaw"].id}


def _phone(account, app, token):
    return ContactMethod.objects.create(account=account, kind="push", address=token, app=app, verified_at=timezone.now())


@pytest.mark.django_db
def test_familyai_notices_go_to_familyai_and_the_rest_to_the_family_app(fam):  # noqa: F811
    yaw = fam["yaw"]
    family, ai = _phone(yaw, "main", "ExponentPushToken[a]"), _phone(yaw, "familyai", "ExponentPushToken[b]")
    prefs = get_or_create_preferences(account=yaw)
    prefs.channels_enabled = {**prefs.channels_enabled, "push": True}
    prefs.save()
    answer = create_notification(recipient=yaw, department="D01", title="Your answer is ready", source_object_type="AssistantJob")
    news = create_notification(recipient=yaw, department="D02", title="News", source_object_type="Person")
    assert push_targets(answer, prefs) == [ai] and push_targets(news, prefs) == [family]
    assert NotificationDelivery.objects.filter(notification=news, channel="push").count() == 1
    ai.delete()
    assert push_targets(answer, prefs) == [family]
    prefs.channels_enabled = {**prefs.channels_enabled, "push": False}
    assert push_targets(news, prefs) == []


@pytest.mark.django_db
def test_the_news_can_be_read_in_the_inbox(fam, family_group):  # noqa: F811
    s.create_branch(account=fam["ada"], fg=family_group, name="Cape Coast")
    assert "New family branch: Cape Coast" in client_for(fam["yaw"], family_group).get("/api/v1/notifications/").content.decode()


@pytest.mark.django_db
def test_tree_changes_name_nobody_and_come_as_one_notice(fam, family_group):  # noqa: F811
    ids = {k: str(a.person_id) for k, a in fam.items()}
    for a, b in (("ada", "esi"), ("ada", "ben")):
        s.record_relationship(account=fam["kofi"], fg=family_group,
                              data={"from_person_id": ids[a], "to_person_id": ids[b], "relationship_type": "sibling"})
    mine = Notification.objects.filter(recipient=fam["yaw"], title__icontains="tree")
    assert [n.title for n in mine] == ["The family tree was updated"]


@pytest.mark.django_db
def test_sad_or_private_events_are_not_announced(fam, family_group):  # noqa: F811
    for kind in ("death", "divorce", "adoption"):
        s.record_life_event(account=fam["ada"], fg=family_group, data={"event_type": kind, "title": f"A {kind}"})
    assert not Notification.objects.filter(title__startswith="Family news").exists()
    s.record_life_event(account=fam["ada"], fg=family_group, data={"event_type": "graduation", "title": "Esi graduated"})
    assert _told("Esi graduated") == {"kofi", "esi", "yaw", "ben"}


@pytest.mark.django_db
def test_a_nights_messages_make_one_phone_notice_per_chat(fam):  # noqa: F811
    from apps.platform.notifications.services import deliver_notification

    held = [Notification.objects.create(recipient=fam["yaw"], department="D10", title="Hi", channels=["in_app", "push"],
                                        source_object_type="Conversation", source_object_id="c1", scheduled_for=timezone.now()) for _ in range(3)]
    for n in held:
        deliver_notification(n)
    pushes = [n.deliveries.get(channel="push").status for n in held]
    assert pushes[:2] == ["skipped_newer"] * 2 and pushes[2] != "skipped_newer"


@pytest.mark.django_db
def test_a_signed_out_phone_gets_nothing_more(fam):  # noqa: F811
    from apps.platform.authn.models import AuthSession, RegisteredDevice

    yaw = fam["yaw"]
    device = RegisteredDevice.objects.create(account=yaw, device_fingerprint_hash="f" * 64, device_label="Yaw's phone")
    session, _ = AuthSession.issue(account=yaw, device=device, family_group=None, user_agent="", ip_address=None,
                                   auth_methods=["password"], surface="family")
    phone = _phone(yaw, "main", "ExponentPushToken[c]")
    phone.device = device
    phone.save()
    prefs = get_or_create_preferences(account=yaw)
    prefs.channels_enabled = {**prefs.channels_enabled, "push": True}
    news = create_notification(recipient=yaw, department="D02", title="News", source_object_type="Person")
    assert push_targets(news, prefs) == [phone]
    session.revoke()
    assert push_targets(news, prefs) == []
