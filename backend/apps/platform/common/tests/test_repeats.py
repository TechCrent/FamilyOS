import datetime

import pytest

from apps.platform.common import repeats
from apps.platform.common.exceptions import ValidationPlatformError

D = datetime.date
WED = D(2026, 12, 30)


def run(first, count, **rule):
    days, at = [first], first
    while len(days) < count and (at := repeats.next_after(first=first, after=at, **rule)):
        days.append(at)
    return days


def test_every_few_days():
    assert run(WED, 3, frequency="daily", interval=2) == [WED, D(2027, 1, 1), D(2027, 1, 3)]


def test_chosen_weekdays_in_order():
    assert run(WED, 5, frequency="weekly", weekdays=[0, 2, 4]) == [WED, D(2027, 1, 1), D(2027, 1, 4), D(2027, 1, 6), D(2027, 1, 8)]


def test_chosen_weekdays_every_other_week():
    assert run(WED, 4, frequency="weekly", interval=2, weekdays=[0, 2]) == [WED, D(2027, 1, 11), D(2027, 1, 13), D(2027, 1, 25)]


def test_a_first_day_that_is_not_a_chosen_one_still_counts():
    assert run(WED, 3, frequency="weekly", weekdays=[4]) == [WED, D(2027, 1, 1), D(2027, 1, 8)]


def test_a_short_month_uses_its_last_day_and_the_next_goes_back():
    assert run(D(2027, 1, 31), 4, frequency="monthly") == [D(2027, 1, 31), D(2027, 2, 28), D(2027, 3, 31), D(2027, 4, 30)]


def test_29_february_every_year():
    assert run(D(2028, 2, 29), 3, frequency="yearly") == [D(2028, 2, 29), D(2029, 2, 28), D(2030, 2, 28)]


def test_the_last_day_counts_and_nothing_after_it():
    rule = {"frequency": "weekly", "until": D(2027, 1, 6)}
    assert run(WED, 9, **rule) == [WED, D(2027, 1, 6)]


def test_catches_up_after_a_long_gap():
    assert repeats.next_after(first=WED, after=D(2030, 5, 17), frequency="monthly", interval=3) == D(2030, 6, 30)


@pytest.mark.parametrize("bad", [
    {"frequency": "hourly"}, {"frequency": "daily", "interval": 0.2}, {"frequency": "daily", "interval": 53}, {"frequency": "daily", "interval": "x"},
    {"frequency": "daily", "interval": float("inf")},
    {"frequency": "daily", "weekdays": [1]}, {"frequency": "weekly", "weekdays": [7]}, {"frequency": "weekly", "weekdays": [True]},
    {"frequency": "weekly", "until": "soon"}, {"frequency": "weekly", "until": "2026-12-29"}])
def test_refuses_what_makes_no_sense(bad):
    with pytest.raises(ValidationPlatformError):
        repeats.clean(first=WED, **bad)


def test_in_words():
    assert repeats.said(frequency="weekly", weekdays=[2, 0], until=D(2027, 3, 3)) == "Every week on Mon, Wed, until 3 Mar 2027"
    assert repeats.said(frequency="monthly", interval=2) == "Every 2 months"
