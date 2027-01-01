"""FamilyAI reminders that repeat: one waiting row that the sweep moves on after its last notice; the
old row stays in the list; down for days it goes to the next time still to come; cancelling stops it for good."""

import datetime
from zoneinfo import ZoneInfo

import pytest
from django.utils import timezone

from apps.platform.assistant import editing, pending, proactive
from apps.platform.assistant.models import AssistantReminder, PendingAction
from apps.platform.assistant.tools import Ctx
from apps.platform.common.exceptions import ValidationPlatformError
from apps.platform.notifications.models import Notification
from apps.platform.notifications.services import get_or_create_preferences

from .test_actions import _confirm, people  # noqa: F401 - the fixture

pytestmark = pytest.mark.django_db
DAY = datetime.timedelta(days=1)


def _on(ama, family_group):
    proactive.update_settings(account=ama, family_group=family_group, data={"reminders": {"enabled": True}})


def _at(days=2, hour=18):
    return (timezone.now() + datetime.timedelta(days=days)).replace(hour=hour, minute=0, second=0, microsecond=0)


def _card(account, family_group, **inputs):
    deps = Ctx(account=account, family_group=family_group)
    out = pending.prepare(deps, "set_reminder", {"about": "take the bins out", "at": _at().isoformat(), **inputs})
    assert deps.cards, out
    return PendingAction.objects.get(id=deps.cards[0])


def _made(account, family_group, **inputs):
    _confirm(account, family_group, _card(account, family_group, **inputs))
    return AssistantReminder.objects.filter(account=account).order_by("-created_at").first()


def _sent(r):
    """Its notices have gone."""
    Notification.objects.filter(source_object_type="AssistantReminder", source_object_id=str(r.id)).update(
        status=Notification.Status.DELIVERED)


def _waiting(account):
    return [r for r in AssistantReminder.objects.filter(account=account, status="scheduled")
            if r.notification and r.notification.status == Notification.Status.PENDING]


def test_the_card_says_how_it_repeats_and_moves_to_the_first_chosen_day(family_group, people):
    ama = people["ama"]
    _on(ama, family_group)
    at = _at()
    other = [d for d in range(7) if d != at.weekday()][:2]
    pa = _card(ama, family_group, repeat="weekly", weekdays=other, until=(at + 30 * DAY).date().isoformat())
    rows = dict(pa.card["rows"])
    assert rows["Repeats"].startswith("Every week on ") and "until" in rows["Repeats"]
    first = datetime.datetime.fromisoformat(pa.values["at"])
    assert first.weekday() in other and first >= at and first - at < 7 * DAY and first.hour == 18
    _confirm(ama, family_group, pa)
    r = AssistantReminder.objects.get()
    assert r.repeat == "weekly" and r.repeat_days == other and r.remind_at == first
    [item] = proactive.list_reminders(account=ama, family_group=family_group)
    assert item["repeat"] == {"frequency": "weekly", "interval": 1, "weekdays": other, "until": (at + 30 * DAY).date().isoformat()}
    assert item["repeats"].startswith("Every week on ") and item["next_times"][0] == r.remind_at.isoformat()
    assert 2 <= len(item["next_times"]) <= 14


def test_once_stays_once_and_a_bad_repeat_is_refused(family_group, people):
    ama = people["ama"]
    _on(ama, family_group)
    r = _made(ama, family_group)
    [item] = proactive.list_reminders(account=ama, family_group=family_group)
    assert item["repeat"] is None and item["repeats"] == "" and r.repeat == ""
    deps = Ctx(account=ama, family_group=family_group)
    out = pending.prepare(deps, "set_reminder", {"about": "x", "at": _at().isoformat(), "repeat": "daily", "until": "2020-01-01"})
    assert not deps.cards and "last day" in out.lower()
    out = pending.prepare(deps, "set_reminder", {"about": "x", "at": _at().isoformat(), "repeat": "daily", "weekdays": ["Mon"]})
    assert not deps.cards and "week" in out.lower()


def test_the_repeat_can_be_changed_on_the_card(family_group, people):
    ama = people["ama"]
    _on(ama, family_group)
    pa = _card(ama, family_group)
    got = editing.fields(account=ama, family_group=family_group, action_id=pa.id)["fields"]
    assert {"repeat", "every", "weekdays", "until"} <= {f["name"] for f in got}
    given = {f["name"]: f["value"] for f in got}
    given.update(repeat="daily", every="2")
    card = editing.correct(account=ama, family_group=family_group, action_id=pa.id, shown_fingerprint=pa.fingerprint, given=given)
    assert dict(card["rows"])["Repeats"] == "Every 2 days"


def test_the_next_one_is_made_after_the_last_notice_and_one_row_waits(family_group, people):
    ama = people["ama"]
    _on(ama, family_group)
    r = _made(ama, family_group, repeat="daily")
    sweep = proactive.sweep_reminder_repeats
    assert sweep() == 0  # its notices are still to come
    _sent(r)
    now = r.remind_at + datetime.timedelta(minutes=5)
    assert sweep(now) == 1 and sweep(now) == 0  # a second run makes no second one
    r.refresh_from_db()
    assert r.repeat == "" and r.status == "sent"
    [nxt] = _waiting(ama)
    assert nxt.remind_at == r.remind_at + DAY and nxt.repeat == "daily" and nxt.minutes == r.minutes
    assert Notification.objects.filter(source_object_type="AssistantReminder", source_object_id=str(nxt.id)).count() >= 1
    listed = {i["id"]: i for i in proactive.list_reminders(account=ama, family_group=family_group)}
    assert listed[str(r.id)]["status"] == "sent" and listed[str(nxt.id)]["status"] == "scheduled"
    assert listed[str(nxt.id)]["repeats"] == "Every day"


def test_a_server_off_for_days_goes_to_the_next_time_to_come_and_sends_no_late_ones(family_group, people):
    ama = people["ama"]
    _on(ama, family_group)
    r = _made(ama, family_group, repeat="daily")
    _sent(r)
    now = r.remind_at + 3 * DAY + datetime.timedelta(hours=2)
    assert proactive.sweep_reminder_repeats(now) == 1
    [nxt] = _waiting(ama)
    assert nxt.remind_at > now and nxt.remind_at - now <= DAY
    assert AssistantReminder.objects.filter(account=ama).count() == 2
    assert not Notification.objects.filter(source_object_id__in=[str(x.id) for x in AssistantReminder.objects.all()],
                                           scheduled_for__lt=now).exclude(source_object_id=str(r.id)).exists()


def test_it_stops_after_the_last_day_and_cancelling_stops_it_for_good(family_group, people):
    ama = people["ama"]
    _on(ama, family_group)
    r = _made(ama, family_group, repeat="daily", until=_at().date().isoformat())
    _sent(r)
    assert proactive.sweep_reminder_repeats(r.remind_at + datetime.timedelta(minutes=5)) == 0
    assert AssistantReminder.objects.count() == 1 and not _waiting(ama)
    r2 = _made(ama, family_group, repeat="daily")
    proactive.cancel_reminder(account=ama, family_group=family_group, reminder_id=r2.id)
    _sent(r2)
    assert proactive.sweep_reminder_repeats(r2.remind_at + DAY) == 0
    r2.refresh_from_db()
    assert r2.status == "cancelled" and r2.repeat == "" and AssistantReminder.objects.count() == 2


def test_a_repeating_one_whose_notice_has_gone_can_still_be_cancelled(family_group, people):
    ama = people["ama"]
    _on(ama, family_group)
    r = _made(ama, family_group, repeat="daily")
    _sent(r)
    proactive.cancel_reminder(account=ama, family_group=family_group, reminder_id=r.id)
    assert proactive.sweep_reminder_repeats(r.remind_at + DAY) == 0 and not _waiting(ama)
    with pytest.raises(ValidationPlatformError):
        proactive.cancel_reminder(account=ama, family_group=family_group, reminder_id=r.id)


def test_switching_reminders_off_ends_the_repeat(family_group, people):
    ama = people["ama"]
    _on(ama, family_group)
    r = _made(ama, family_group, repeat="daily")
    _sent(r)
    proactive.update_settings(account=ama, family_group=family_group, data={"reminders": {"enabled": False}})
    r.refresh_from_db()
    assert r.repeat == ""
    assert proactive.sweep_reminder_repeats(r.remind_at + DAY) == 0 and AssistantReminder.objects.count() == 1


def test_someone_who_left_or_is_suspended_gets_no_more(family_group, people):
    ama = people["ama"]
    _on(ama, family_group)
    r = _made(ama, family_group, repeat="daily")
    _sent(r)
    ama.is_active = False
    ama.save(update_fields=["is_active"])
    assert proactive.sweep_reminder_repeats(r.remind_at + DAY) == 0
    r.refresh_from_db()
    assert r.repeat == "" and AssistantReminder.objects.count() == 1


def test_one_failing_reminder_does_not_stop_the_others(family_group, people, monkeypatch):
    ama, kofi = people["ama"], people["kofi"]
    _on(ama, family_group)
    _on(kofi, family_group)
    a, k = _made(ama, family_group, repeat="daily"), _made(kofi, family_group, repeat="daily")
    _sent(a)
    _sent(k)
    real = proactive._advance

    def broken(rid, now):
        if str(rid) == str(a.id):
            raise RuntimeError("boom")
        return real(rid, now)

    monkeypatch.setattr(proactive, "_advance", broken)
    assert proactive.sweep_reminder_repeats(max(a.remind_at, k.remind_at) + datetime.timedelta(minutes=5)) == 1
    assert len(_waiting(kofi)) == 1 and not _waiting(ama)


def test_the_clock_time_stays_the_same_in_the_persons_own_zone(family_group, people):
    ama = people["ama"]
    _on(ama, family_group)
    prefs = get_or_create_preferences(account=ama)
    prefs.timezone = "Europe/London"
    prefs.save()
    zone = ZoneInfo("Europe/London")
    r = _made(ama, family_group, repeat="daily")
    local = datetime.datetime(2027, 3, 27, 9, 0, tzinfo=zone)  # the day before the clocks go forward
    AssistantReminder.objects.filter(id=r.id).update(remind_at=local, repeat_from=local.date())
    r.refresh_from_db()
    _sent(r)
    assert proactive.sweep_reminder_repeats(local + datetime.timedelta(minutes=5)) == 1
    nxt = AssistantReminder.objects.exclude(id=r.id).get()
    assert nxt.remind_at.astimezone(zone).hour == 9 and nxt.remind_at.astimezone(zone).day == 28
    assert nxt.remind_at == datetime.datetime(2027, 3, 28, 8, 0, tzinfo=datetime.timezone.utc)


def test_the_reminder_limit_counts_waiting_ones_and_a_repeat_is_one(family_group, people, monkeypatch):
    ama = people["ama"]
    _on(ama, family_group)
    monkeypatch.setattr(proactive, "REMINDER_LIMIT", 2)
    a = _made(ama, family_group, repeat="daily")
    _made(ama, family_group)
    with pytest.raises(ValidationPlatformError):
        proactive.schedule_reminder(account=ama, family_group=family_group, about="x", at=_at())
    _sent(a)
    proactive.sweep_reminder_repeats(a.remind_at + datetime.timedelta(minutes=5))
    assert len(_waiting(ama)) == 2  # the next one took the place of the old one
