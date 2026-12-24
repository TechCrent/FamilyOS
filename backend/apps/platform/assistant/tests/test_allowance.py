"""Each person's own share of the monthly limit, blocking someone, and keeping a question until usage refreshes
(stage 9; ADR 0005 C66-C68)."""

import datetime
from decimal import Decimal

import pytest
from django.utils import timezone

from apps.platform.assistant import allowance, memory, pending, proactive
from apps.platform.assistant import services as ai
from apps.platform.assistant.models import (
    AssistantMemberUsage,
    AssistantReminder,
    AssistantUsage,
    PersonalAssistantSetting,
)
from apps.platform.assistant.providers.test import TestProvider
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError

from .test_actions import people  # noqa: F401 - the fixture

pytestmark = pytest.mark.django_db


def _spend(who, family_group, usd, questions=1):
    month = ai._month()
    AssistantMemberUsage.objects.update_or_create(account=who, family_group=family_group, month=month,
                                                  defaults={"cost_usd": Decimal(usd), "questions": questions})
    total, _ = AssistantUsage.objects.get_or_create(family_group=family_group, month=month)
    total.cost_usd += Decimal(usd)
    total.questions += questions
    total.save()


def _cap(family_group, usd):
    s = ai.family_setting(family_group)
    s.monthly_cap_usd = Decimal(usd)
    s.save()


@pytest.fixture
def admin(people):  # noqa: F811
    from apps.platform.identity.models import ConsoleOffice, Person, UserAccount

    person = Person.objects.create(legal_name="Console Admin", date_of_birth=datetime.date(1980, 1, 1))
    account = UserAccount.objects.create_user(username="admin", password="x-Long-Passw0rd!", person=person, is_staff=True,
                                              is_console_holder=True)
    ConsoleOffice.objects.create(holder=account, steward=people["ama"].person)
    return account


def test_the_limit_is_shared_equally_unless_the_console_sets_one(family_group, people, admin):  # noqa: F811
    ama, kofi = people["ama"], people["kofi"]
    _cap(family_group, "10")
    assert allowance.limit_of(ama, family_group) == allowance.limit_of(kofi, family_group) == 5
    rows = allowance.set_person(account=admin, family_group=family_group, person_account=ama.id, limit="2")
    assert next(r for r in rows if r["account"] == str(ama.id))["limit_usd"] == "2.00"
    assert allowance.limit_of(ama, family_group) == 2 and allowance.limit_of(kofi, family_group) == 8
    allowance.set_person(account=admin, family_group=family_group, person_account=ama.id, limit="")
    assert allowance.limit_of(ama, family_group) == 5
    for bad in ("-1", "lots", "NaN", "99999999"):
        with pytest.raises(ValidationPlatformError):
            allowance.set_person(account=admin, family_group=family_group, person_account=ama.id, limit=bad)
    with pytest.raises(PermissionDeniedError):
        allowance.set_person(account=kofi, family_group=family_group, person_account=ama.id, blocked=True)


def test_someone_past_their_share_stops_and_nobody_else_does(family_group, people):  # noqa: F811
    ama, kofi = people["ama"], people["kofi"]
    _cap(family_group, "10")
    _spend(ama, family_group, "5")
    st = ai.status(account=ama, family_group=family_group)
    assert st.code == "paused_cap" and "$" not in st.detail
    with pytest.raises(ValidationPlatformError):
        ai.ask(account=ama, family_group=family_group, question="What's due this week?")
    with pytest.raises(ValidationPlatformError):  # nor in the background
        ai._structured(family_group=family_group, account=ama, instructions="x", prompt="y", schema={}, job="memory")
    assert ai.status(account=kofi, family_group=family_group).code == "available"
    assert allowance.mine(account=ama, family_group=family_group)["month"]["used_percent"] == 100


def test_what_is_left_is_never_more_than_the_family_has(family_group, people):  # noqa: F811
    _cap(family_group, "10")
    _spend(people["kofi"], family_group, "9")
    assert allowance.left_for(people["ama"], family_group) == 1


def test_blocking_turns_everything_off_and_unblocking_gives_it_back(family_group, people, admin):  # noqa: F811
    from apps.platform.audit.models import AuditRecord

    ama = people["ama"]
    pending.set_easy_mode(account=ama, family_group=family_group, enabled=True)
    memory.set_enabled(account=ama, family_group=family_group, on=True)
    allowance.set_person(account=admin, family_group=family_group, person_account=ama.id, blocked=True)
    assert ai.status(account=ama, family_group=family_group).code == "blocked"
    assert not pending.actions_allowed(ama, family_group) and not pending.easy_mode(ama, family_group)
    assert not memory.enabled(ama, family_group) and not proactive.reminders_on(ama, family_group)
    with pytest.raises(ValidationPlatformError):
        ai._structured(family_group=family_group, account=ama, instructions="x", prompt="y", schema={}, job="memory")
    with pytest.raises(ValidationPlatformError):
        allowance.keep_for_later(account=ama, family_group=family_group, question="What's due?")
    ai.set_personal(account=ama, family_group=family_group, enabled=True)  # their own switch doesn't undo it
    assert ai.status(account=ama, family_group=family_group).code == "blocked"
    assert AuditRecord.objects.filter(action="familyai.person_changed").count() == 1
    allowance.set_person(account=admin, family_group=family_group, person_account=ama.id, blocked=False)
    assert ai.status(account=ama, family_group=family_group).code == "available"


def test_the_ai_is_told_what_is_left_as_a_share_and_can_offer_a_reminder(family_group, people):  # noqa: F811
    ama = people["ama"]
    _cap(family_group, "10")
    _spend(ama, family_group, "4", questions=10)
    TestProvider.script = [("remind_when_refreshed", {})]
    out = ai.ask(account=ama, family_group=family_group, question="Go through every record we have", phone=True)
    sent = TestProvider.sent[-1]
    assert "20% of this month's share is left" in sent["question"] and "one question takes about 8%" in sent["question"]
    assert "$" not in sent["question"] and "remind_when_refreshed" in sent["tools"]
    assert out["messages"][-1]["suggestions"][0]["area"] == "usage_later"
    TestProvider.script = []
    ai.ask(account=ama, family_group=family_group, question="What's due this week?")
    assert "remind_when_refreshed" not in TestProvider.sent[-1]["tools"]  # only where the button exists


def test_it_says_once_a_month_that_most_is_used(family_group, people):  # noqa: F811
    ama = people["ama"]
    _cap(family_group, "10")
    _spend(ama, family_group, "3")
    assert allowance.warn_once(ama, family_group) == ""
    _spend(ama, family_group, "4.1")
    assert "82%" in allowance.warn_once(ama, family_group)
    assert allowance.warn_once(ama, family_group) == ""


def test_a_question_is_kept_until_the_refresh_even_when_nothing_is_left(family_group, people):  # noqa: F811
    ama = people["ama"]
    _cap(family_group, "10")
    _spend(ama, family_group, "5")
    PersonalAssistantSetting.objects.filter(account=ama).update(reminders_enabled=False)
    kept = allowance.keep_for_later(account=ama, family_group=family_group, question="  Go through every  record ")
    again = allowance.keep_for_later(account=ama, family_group=family_group, question="Go through every record")
    assert kept["id"] == again["id"] and kept["question"] == "Go through every record"
    r = AssistantReminder.objects.get(id=kept["id"])
    assert r.remind_at.date() == ai._next_month() and r.notification_id
    assert allowance.later(ama, family_group) == []  # not yet
    assert allowance.later(people["kofi"], family_group, ready=False) == []
    AssistantReminder.objects.filter(id=r.id).update(remind_at=timezone.now() - datetime.timedelta(hours=1))
    assert [x["question"] for x in allowance.later(ama, family_group)] == ["Go through every record"]
    allowance.forget_later(account=people["kofi"], family_group=family_group, reminder_id=r.id)
    assert allowance.later(ama, family_group)
    allowance.forget_later(account=ama, family_group=family_group, reminder_id=r.id)
    assert allowance.later(ama, family_group) == []


def test_the_app_shows_no_money(family_group, people):  # noqa: F811
    ama = people["ama"]
    _cap(family_group, "10")
    _spend(ama, family_group, "1")
    out = allowance.mine(account=ama, family_group=family_group)
    assert out["month"]["used_percent"] == 20 and out["day"]["used"] == 0
    assert "usd" not in str(out) and "cost" not in str(out)
