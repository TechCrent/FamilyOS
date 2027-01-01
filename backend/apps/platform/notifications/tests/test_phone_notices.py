"""What a phone notice says, which kind it is on Android, and what a tap opens."""

import re
from types import SimpleNamespace

import pytest

from apps.platform.notifications import channels, email_design, hints
from apps.platform.notifications.about import opened_by
from apps.platform.notifications.hints import hint
from apps.platform.notifications.models import Notification, NotificationPreference
from apps.platform.notifications.services import create_notification, get_or_create_preferences, present

pytestmark = pytest.mark.django_db


def _message(account, family_group=None, **message):
    return create_notification(recipient=account, department="D10", title="New message from Ama in Cousins", locked_preview="New message",
                               family_group=family_group, metadata={"message": {"sender": "Ama", "group": "", "says": "New message", **message}})


def test_a_notice_hints_what_it_is_about_and_never_says_its_title(account):
    n = create_notification(recipient=account, department="D07", title="Loan of 500 to Kofi", locked_preview="Finance update")
    assert channels.push_content(n) == ("FamilyOS", "There's news on a loan")
    assert channels.push_content(n, "familyai")[0] == "FamilyAI"


def test_a_message_names_its_sender_and_group(account):
    assert channels.push_content(_message(account)) == ("Ama", "New message")
    assert channels.push_content(_message(account, group="Cousins", says="Mentioned you")) == ("Ama", "Mentioned you in Cousins")


def test_the_sender_can_be_hidden(account):
    NotificationPreference.objects.update_or_create(account=account, defaults={"show_sender": False})
    assert channels.push_content(_message(account, group="Cousins")) == ("FamilyOS", "You have a new message in a chat")


def test_a_locked_phone_is_given_only_the_plain_words(account):
    plain = {"locked_title": "FamilyOS", "locked_text": "New message"}
    assert channels.locked_push(_message(account, group="Cousins")) == plain
    NotificationPreference.objects.update_or_create(account=account, defaults={"lock_screen_details": True})
    assert channels.locked_push(_message(account)) == {}


def test_phones_whose_app_closes_on_words_to_swap_never_get_any(account):
    """0.18.0 to 0.72.6 say they made set 1. Older apps ignore the extra words, and later ones swap them safely."""
    n, swap = _message(account, group="Cousins"), {"locked_title": "FamilyOS", "locked_text": "New message"}
    phone = lambda made, app="main": SimpleNamespace(channel_set=made, app=app)  # noqa: E731
    assert channels.phone_words(n, phone(1)) == ("FamilyOS", "New message", {})
    for fine in (phone(0), phone(2)):
        assert channels.phone_words(n, fine) == ("Ama", "New message in Cousins", swap)
    assert channels.phone_words(n, phone(1, "familyai"))[2]["locked_text"] == "New message"
    NotificationPreference.objects.update_or_create(account=account, defaults={"lock_screen_details": True})
    title, text, extra = channels.phone_words(n, phone(1))
    assert "Ama" in title + text and extra == {}


@pytest.mark.parametrize(("department", "title", "preview", "said"), [
    ("D09", "Task assigned to you: Pick up Esi's HIV results", "A task was assigned to you", "You've been given a task"),
    ("D13", "New sign-in to your account", "Security update", "There was a new sign-in to your account"),
    ("D15", "Welfare case WC-12 is now approved", "Welfare update", "There's an update in family welfare"),
    ("D12", "A vault has been left to you by Kofi", "Vault update", "There's news about a vault"),
    ("D05", "Something nobody foresaw about Kofi", "Property update", "There's news about a property"),
])
def test_hints(department, title, preview, said):
    assert hint(SimpleNamespace(department=department, title=title, locked_preview=preview)) == said


def test_no_hint_names_anyone_or_carries_a_department_code():
    said = [h for _, _, h in hints._RULES] + list(hints._LINES.values())
    assert not [h for h in said if "{" in h or re.search(r"\bD\d\d\b", h)]


def test_an_email_has_a_hint_and_no_department_code(account):
    n = create_notification(recipient=account, department="D13", title="Signed out after wrong passwords", locked_preview="Security update")
    subject, text = channels.safe_content(n)
    assert subject == "FamilyOS: Someone entered wrong passwords for your account"
    html = email_design.render_html(channels.safe_mail(n), base_url="https://a.test")
    for said in (subject, text, html):
        assert not re.search(r"\bD\d\d\b", said) and "new notification" not in said.lower()


def test_a_chat_they_can_no_longer_open_names_nobody(account, family_group):
    n = _message(account, family_group)
    Notification.objects.filter(id=n.id).update(source_object_type="Conversation", source_object_id="6f1c1c52-6d0c-4c0e-9a55-0d6b4a6c9b11")
    n.refresh_from_db()
    assert channels.push_content(n) == ("FamilyOS", "New message")


@pytest.mark.parametrize(("app", "known", "about", "kind"), [
    ("main", 0, {"department": "D10"}, "default"),
    ("familyai", 0, {"department": "D10"}, "familyai-push"),
    ("main", 1, {"department": "D10"}, "familyos-messages"),
    ("main", 1, {"department": "D09"}, "familyos-tasks"),
    ("main", 1, {"department": "D08"}, "familyos-calendar"),
    ("main", 1, {"department": "D07"}, "familyos-notices"),
    ("main", 1, {"department": "D13", "tag": "security"}, "familyos-security"),
    ("main", 1, {"department": "D20", "source_object_type": "AppUpdate"}, "familyos-updates"),
    ("familyai", 1, {"department": "D01", "source_object_type": "AssistantJob"}, "familyos-answers"),
])
def test_each_kind_goes_to_a_channel_the_app_has_made(app, known, about, kind):
    notice = SimpleNamespace(**{"tag": "private", "source_object_type": "", **about})
    assert channels.android_channel(notice, SimpleNamespace(app=app, channel_set=known)) == kind


@pytest.mark.parametrize("before,push", [
    ({"in_app": True, "email": False, "push": False, "sms": False}, True),  # an older account that never chose
    ({}, True),
    ({"in_app": True, "push": False}, False),  # switched off on the phone
    ({"in_app": True, "email": True, "push": False}, False),  # chosen on the console
    ({"in_app": True, "push": True}, True),
])
def test_older_accounts_get_notices_on_unless_they_switched_them_off(account, before, push):
    from importlib import import_module

    from django.apps import apps

    prefs = get_or_create_preferences(account=account)
    type(prefs).objects.filter(pk=prefs.pk).update(channels_enabled=before)
    import_module("apps.platform.notifications.migrations.0015_push_on_by_default").turn_on(apps, None)
    prefs.refresh_from_db()
    assert prefs.channels_enabled["push"] is push
    assert prefs.channels_enabled.get("email", False) is before.get("email", False)


def test_switching_phone_notices_keeps_the_email_choice(account):
    from rest_framework.test import APIRequestFactory, force_authenticate

    from apps.platform.notifications.views import NotificationPreferencesView

    prefs = get_or_create_preferences(account=account)
    prefs.channels_enabled = {"in_app": True, "email": True, "push": False}
    prefs.save()
    request = APIRequestFactory().patch("/", {"channels_enabled": {"push": True}}, format="json")
    force_authenticate(request, user=account)
    assert NotificationPreferencesView.as_view()(request).status_code == 200
    prefs.refresh_from_db()
    assert prefs.channels_enabled == {"in_app": True, "email": True, "push": True}


def test_a_named_record_opens_only_for_someone_who_can_open_it(account, family_group):
    """The notice itself is never hidden by it."""
    n = create_notification(recipient=account, department="D04", title="A contact is due for review", family_group=family_group,
                            opens=("ContactRecord", "6f1c1c52-6d0c-4c0e-9a55-0d6b4a6c9b11"))
    shown = present(n, restricted=False)
    assert shown["title"] == "A contact is due for review" and opened_by(n, shown, account=account) is None


def test_a_family_member_is_never_sent_to_the_console_from_an_email(account):
    n = create_notification(recipient=account, department="D07", title="x", locked_preview="Finance update")
    assert "/command-centre" not in channels.safe_content(n)[1] and not channels.safe_mail(n).button_url


@pytest.mark.django_db
@pytest.mark.parametrize("provider", ["", "expo"])
def test_a_new_account_has_phone_notices_on_from_the_start(settings, account, provider):
    """Also before the server is set up to send any, so they work the day it is."""
    from apps.platform.notifications.models import NotificationPreference
    from apps.platform.notifications.services import get_or_create_preferences

    settings.PUSH_PROVIDER = provider
    NotificationPreference.objects.filter(account=account).delete()
    assert get_or_create_preferences(account=account).channels_enabled["push"] is True
