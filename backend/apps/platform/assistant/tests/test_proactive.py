"""Stage 6: proactive help. Every kind is off until the person turns it
on; the briefing holds only what they can see (never-read material excluded); its notice carries no details; quiet
hours hold it; at most 3 proactive notices a day; switching a kind off stops it at once, scheduled ones included."""

from __future__ import annotations

import datetime

import pytest
from django.utils import timezone

from apps.platform.assistant import pending, proactive
from apps.platform.assistant import services as ai
from apps.platform.assistant.models import AssistantBriefing, AssistantReminder, PendingAction
from apps.platform.assistant.providers.test import TestProvider
from apps.platform.assistant.tools import Ctx
from apps.platform.common.exceptions import ValidationPlatformError
from apps.platform.notifications.models import Notification
from apps.platform.notifications.services import get_or_create_preferences

from .test_actions import _confirm, people  # noqa: F401 - the fixture

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def _clean():
    TestProvider.data = []
    yield
    TestProvider.data = []


def _briefing_on(account, family_group, at="07:00", **extra):
    return proactive.update_settings(account=account, family_group=family_group,
                                     data={"briefing": {"enabled": True, "time": at, **extra}})


def _task(account, family_group, title, due, assignee=None, **kw):
    from apps.departments.tasks import services as tasks

    return tasks.create_task(account=account, family_group=family_group, title=title, owner_person=account.person,
                             due_date=due, assignee=assignee or account, **kw)


def _now_at(hour, minute=0):
    return timezone.now().astimezone(datetime.timezone.utc).replace(hour=hour, minute=minute, second=0, microsecond=0)


def _notices(account, kind="AssistantBriefing"):
    return Notification.objects.filter(recipient=account, source_object_type=kind)


def test_everything_is_off_by_default(family_group, people):
    ama = people["ama"]
    s = proactive.settings_for(account=ama, family_group=family_group)
    assert s["briefing"]["enabled"] is False and s["reminders"]["enabled"] is False
    assert proactive.sweep_briefings(_now_at(7, 5)) == 0 and not AssistantBriefing.objects.exists()
    deps = Ctx(account=ama, family_group=family_group)
    out = pending.prepare(deps, "set_reminder", {"about": "call Dad", "at": "2099-01-01T18:00"})
    assert not deps.cards and "Reminders are off" in out
    # No reminder tool for the AI either, and it's told to offer a task instead.
    ai.ask(account=ama, family_group=family_group, question="Remind me to call Dad")
    assert "prepare_reminder" not in TestProvider.sent[-1]["tools"]
    assert "Reminders are off" in TestProvider.sent[-1]["instructions"]


def test_the_briefing_comes_at_its_time_once_with_only_what_the_person_can_see(family_group, people):
    from apps.departments.tasks.models import Task

    ama, kofi = people["ama"], people["kofi"]
    today = _now_at(7, 5).date()
    _briefing_on(ama, family_group, covers=["tasks"])
    proactive.PersonalAssistantSetting.objects.filter(account=ama).update(briefing_last_on=None)
    _task(ama, family_group, "Pay the plumber", today)
    _task(ama, family_group, "Renew insurance", today - datetime.timedelta(days=2))
    _task(ama, family_group, "Next month", today + datetime.timedelta(days=30))
    _task(kofi, family_group, "Kofi's own errand", today)  # not hers
    hidden = _task(ama, family_group, "Kumasi responder", today)
    Task.objects.filter(id=hidden.id).update(source_object_type="Incident", source_object_id="x")  # never read

    assert proactive.sweep_briefings(_now_at(6, 55)) == 0  # not yet
    assert proactive.sweep_briefings(_now_at(7, 5)) == 1
    assert proactive.sweep_briefings(_now_at(7, 20)) == 0  # once a day
    b = proactive.get_briefing(account=ama, family_group=family_group)
    texts = [i["text"] for s in b["sections"] for i in s["items"]]
    assert any("Pay the plumber, due today" == t for t in texts)
    assert any(t.startswith("Renew insurance, overdue since") for t in texts)
    assert not any("Next month" in t or "Kofi" in t or "Kumasi" in t for t in texts)
    # The notice says only that it's ready and why: no task, on the lock screen or off it.
    n = _notices(ama).get()
    assert n.title == "Your briefing is ready" and n.locked_preview == "Your briefing is ready"
    assert "plumber" not in n.body and "07:00" in n.body and n.metadata["proactive"] is True
    # Nobody else can open it.
    assert proactive.get_briefing(account=kofi, family_group=family_group) is None


def test_a_stored_briefing_drops_what_the_person_can_no_longer_see(family_group, people):
    from apps.departments.tasks.models import Task

    ama = people["ama"]
    _briefing_on(ama, family_group, covers=["tasks"])
    proactive.PersonalAssistantSetting.objects.filter(account=ama).update(briefing_last_on=None)
    t = _task(ama, family_group, "Pay the plumber", _now_at(7, 5).date())
    proactive.sweep_briefings(_now_at(7, 5))
    Task.objects.filter(id=t.id).update(source_object_type="Incident", source_object_id="x")
    b = proactive.get_briefing(account=ama, family_group=family_group)
    assert not [i for s in b["sections"] for i in s["items"]]


def test_quiet_hours_hold_the_briefing_notice(family_group, people):
    ama = people["ama"]
    prefs = get_or_create_preferences(account=ama)
    prefs.quiet_hours_enabled, prefs.quiet_hours_start, prefs.quiet_hours_end = True, datetime.time(0, 0), datetime.time(23, 59)
    prefs.save()
    _briefing_on(ama, family_group)
    proactive.PersonalAssistantSetting.objects.filter(account=ama).update(
        briefing_time=timezone.now().astimezone(datetime.timezone.utc).time().replace(second=0, microsecond=0),
        briefing_last_on=None)
    assert proactive.sweep_briefings() == 1
    n = _notices(ama).get()
    assert n.status == Notification.Status.PENDING and n.scheduled_for > timezone.now()


def test_at_most_three_proactive_notices_a_day(family_group, people):
    from apps.platform.notifications.services import create_notification

    ama = people["ama"]
    for _ in range(3):
        create_notification(recipient=ama, family_group=family_group, department="D01", title="x",
                            metadata={"proactive": True})
    _briefing_on(ama, family_group)
    proactive.PersonalAssistantSetting.objects.filter(account=ama).update(briefing_last_on=None)
    assert proactive.make_briefing(account=ama, family_group=family_group) is None
    assert not _notices(ama).exists()


def test_the_optional_summary_line_uses_the_ai_and_only_the_lists(family_group, people):
    ama = people["ama"]
    _briefing_on(ama, family_group, covers=["tasks"], summary=True)
    proactive.PersonalAssistantSetting.objects.filter(account=ama).update(briefing_last_on=None)
    _task(ama, family_group, "Pay the plumber", _now_at(7, 5).date())
    TestProvider.data = [{"summary": "One task due today."}]
    proactive.sweep_briefings(_now_at(7, 5))
    b = AssistantBriefing.objects.get(account=ama)
    assert b.summary == "One task due today."
    sent = TestProvider.sent[-1]
    assert sent["schema"] is proactive.SUMMARY_SCHEMA and "Pay the plumber" in sent["question"]


def _reminder_card(account, family_group, about="call Dad", at=None):
    at = at or (timezone.localtime() + datetime.timedelta(days=2)).strftime("%Y-%m-%dT18:00")
    deps = Ctx(account=account, family_group=family_group)
    out = pending.prepare(deps, "set_reminder", {"about": about, "at": at})
    assert deps.cards, out
    return PendingAction.objects.get(id=deps.cards[0])


def test_a_reminder_is_a_card_then_a_scheduled_notice_and_can_be_cancelled(family_group, people):
    from apps.platform.notifications.tasks import deliver_due_notifications

    ama = people["ama"]
    proactive.update_settings(account=ama, family_group=family_group, data={"reminders": {"enabled": True}})
    ai.ask(account=ama, family_group=family_group, question="Remind me to call Dad")
    assert "prepare_reminder" in TestProvider.sent[-1]["tools"]
    pa = _reminder_card(ama, family_group)
    assert not AssistantReminder.objects.exists()  # nothing until Confirm
    done = _confirm(ama, family_group, pa)
    r = AssistantReminder.objects.get()
    assert done["status"] == "done" and r.status == "scheduled"
    n = r.notification
    assert n.status == Notification.Status.PENDING and n.locked_preview == "You have a reminder"
    assert "asked FamilyAI for" in n.metadata["why"]
    assert proactive.list_reminders(account=ama, family_group=family_group)[0]["status"] == "scheduled"
    proactive.cancel_reminder(account=ama, family_group=family_group, reminder_id=r.id)
    Notification.objects.filter(id=n.id).update(scheduled_for=timezone.now() - datetime.timedelta(minutes=1))
    deliver_due_notifications()
    n.refresh_from_db()
    assert n.status == Notification.Status.DISMISSED and n.delivered_at is None
    with pytest.raises(ValidationPlatformError):
        proactive.cancel_reminder(account=ama, family_group=family_group, reminder_id=r.id)
    # Someone else's reminder can't be cancelled.
    pa = _reminder_card(ama, family_group, about="buy bread")
    _confirm(ama, family_group, pa)
    with pytest.raises(ValidationPlatformError):
        proactive.cancel_reminder(account=people["kofi"], family_group=family_group,
                                  reminder_id=AssistantReminder.objects.get(text="buy bread").id)


def test_switching_off_stops_everything_already_scheduled(family_group, people):
    ama = people["ama"]
    proactive.update_settings(account=ama, family_group=family_group, data={"reminders": {"enabled": True}})
    _confirm(ama, family_group, _reminder_card(ama, family_group))
    prefs = get_or_create_preferences(account=ama)
    prefs.quiet_hours_enabled, prefs.quiet_hours_start, prefs.quiet_hours_end = True, datetime.time(0, 0), datetime.time(23, 59)
    prefs.save()
    _briefing_on(ama, family_group)
    proactive.PersonalAssistantSetting.objects.filter(account=ama).update(briefing_last_on=None)
    proactive.make_briefing(account=ama, family_group=family_group)
    assert _notices(ama).get().status == Notification.Status.PENDING  # held by quiet hours

    proactive.update_settings(account=ama, family_group=family_group,
                              data={"briefing": {"enabled": False}, "reminders": {"enabled": False}})
    assert _notices(ama).get().status == Notification.Status.DISMISSED
    assert AssistantReminder.objects.get().status == "cancelled"
    assert list(_notices(ama, "AssistantReminder").values_list("status", flat=True)) == [Notification.Status.DISMISSED] * 4  # one for each time
    # Turning the whole assistant off does the same.
    proactive.update_settings(account=ama, family_group=family_group, data={"reminders": {"enabled": True}})
    _confirm(ama, family_group, _reminder_card(ama, family_group, about="second"))
    ai.set_personal(account=ama, family_group=family_group, enabled=False)
    assert AssistantReminder.objects.get(text="second").status == "cancelled"


