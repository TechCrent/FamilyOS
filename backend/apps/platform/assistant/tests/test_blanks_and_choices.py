"""Cards for people who don't know everything yet, tasks for several people, and categories."""

import datetime

import pytest
from django.utils import timezone

from apps.departments.calendars.models import Event
from apps.departments.calendars.services import create_calendar
from apps.departments.tasks import services as ts
from apps.departments.tasks.models import Task
from apps.platform.assistant import pending
from apps.platform.assistant.models import PendingAction
from apps.platform.assistant.tools import Ctx
from apps.platform.common.exceptions import ValidationPlatformError

from .test_actions import people  # noqa: F401
from .test_editing import _card, _edit, _open

pytestmark = pytest.mark.django_db
SOON = timezone.localdate() + datetime.timedelta(days=20)


def _confirm(pa, fingerprint=None):
    return pending.confirm(account=pa.account, family_group=pa.family_group, action_id=str(pa.id),
                           shown_fingerprint=fingerprint or pa.fingerprint)


def _no_card(account, family_group, code, inputs):
    deps = Ctx(account=account, family_group=family_group)
    out = pending.prepare(deps, code, inputs)
    assert not deps.cards
    return out


def test_an_event_without_a_time_asks_then_makes_the_card_with_a_blank(family_group, people):  # noqa: F811
    ama = people["ama"]
    create_calendar(account=ama, family_group=family_group, name="Mine", category="personal")
    assert "Still needed" in _no_card(ama, family_group, "add_event", {"title": "Picnic"})
    pa = _card(ama, family_group, "add_event", {"title": "Picnic", "leave_blank": True})
    shown = pending.present(pa, ama)
    assert shown["missing"] == ["When"] and ["When", pending.BLANK] in shown["rows"]
    with pytest.raises(ValidationPlatformError, match="Fill in When first"):
        _confirm(pa)
    assert not Event.objects.exists() and PendingAction.objects.get(id=pa.id).status == "waiting"
    assert _open(pa)["starts_at"]["required"] and not _open(pa)["ends_at"]["required"]
    with pytest.raises(ValidationPlatformError, match="Starts is needed"):
        _edit(pa, {"title": "Big picnic"})
    card = _edit(pa, {"starts_at": f"{SOON}T10:00"})
    assert card["missing"] == []
    assert _confirm(pa, card["fingerprint"])["status"] == "done"
    assert Event.objects.get().title == "Picnic"


def test_a_task_for_several_people(family_group, people):  # noqa: F811
    ama, kofi = people["ama"], people["kofi"]
    pa = _card(ama, family_group, "create_task", {"title": "Sweep", "assignee": "Kofi and me"})
    assert ["For", f"Any of {_name(kofi)}, You"] in pa.card["rows"]
    _confirm(pa)
    assert set(ts.doers(Task.objects.get())) == {ama, kofi}


def _name(account):
    from apps.platform.assistant.actions import display

    return display(account)


def test_the_category_fits_or_is_left_to_pick(family_group, people):  # noqa: F811
    ama = people["ama"]
    for said, shown in (("finance", "Finance"), ("Family", "Family"), ("Educational", "Educational"), ("Zebra", "None")):
        pa = _card(ama, family_group, "create_task", {"title": "x", "category": said})
        assert ["Category", shown] in pa.card["rows"]


def test_medium_is_understood(family_group, people):  # noqa: F811
    pa = _card(people["ama"], family_group, "create_task", {"title": "x", "priority": "medium"})
    assert pa.values["priority"] == "normal" and ["Priority", "Medium"] in pa.card["rows"]
