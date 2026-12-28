"""When the regular background jobs run (config/settings.py)."""

import datetime
from zoneinfo import ZoneInfo

import pytest
from celery.schedules import crontab
from django.core.exceptions import ImproperlyConfigured

from config.settings import home_time_zone

HOUR = 60 * 60


def test_jobs_that_run_less_than_hourly_have_set_times(settings):
    """A plain wait starts again whenever the worker restarts, so with frequent updates a daily job might never run."""
    waits = {name for name, entry in settings.CELERY_BEAT_SCHEDULE.items()
             if isinstance(entry["schedule"], (int, float)) and entry["schedule"] > HOUR}
    assert waits == set()


@pytest.mark.parametrize("zone, utc_hour", [("UTC", 7), ("Asia/Tokyo", 22), ("America/New_York", 12)])
def test_seven_in_the_morning_is_the_familys_own(settings, zone, utc_hour):
    from celery import Celery

    app = Celery("t", set_as_current=False)
    app.conf.timezone = zone
    seven = settings.CELERY_BEAT_SCHEDULE["send-monthly-report-summaries"]["schedule"]
    assert isinstance(seven, crontab) and seven.hour == {7}
    schedule = crontab(hour=7, minute=0, app=app)
    midnight = datetime.datetime(2026, 1, 15, tzinfo=ZoneInfo(zone))
    schedule.nowfun = lambda: midnight
    due = midnight + schedule.remaining_estimate(midnight)
    assert due.astimezone(datetime.UTC).hour == utc_hour


def test_the_jobs_use_the_home_time_zone(settings):
    assert settings.CELERY_TIMEZONE == settings.HOME_TIME_ZONE


def test_a_time_zone_that_does_not_exist_is_refused_at_start():
    assert home_time_zone("") == "UTC"
    assert home_time_zone(" Africa/Nairobi ") == "Africa/Nairobi"
    for wrong in ("Nairobi", "../etc", "GMT+25"):
        with pytest.raises(ImproperlyConfigured, match="HOME_TIME_ZONE"):
            home_time_zone(wrong)
