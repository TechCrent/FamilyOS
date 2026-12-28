"""Correcting a card or a plan before it runs: the same checks as when it was made, a new
fingerprint, and still nothing until Confirm."""

import datetime

import pytest
from django.utils import timezone

from apps.departments.tasks.models import Task
from apps.platform.assistant import actions, editing, pending
from apps.platform.assistant.actions.change import DETAIL
from apps.platform.assistant.changes import CHANGES
from apps.platform.assistant.models import AssistantTask, PendingAction
from apps.platform.assistant.tools import Ctx
from apps.platform.audit.models import AuditRecord
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError

from .test_actions import people  # noqa: F401
from .test_console_actions import _ask, _confirm, room  # noqa: F401
from .test_pages import setup  # noqa: F401
from .test_tasks import welfare_fund  # noqa: F401

pytestmark = pytest.mark.django_db
A = "/api/v1/assistant/"
SOON = timezone.localdate() + datetime.timedelta(days=20)


def _card(account, family_group, code, inputs, phone=False, session=None):
    deps = Ctx(account=account, family_group=family_group, phone=phone, session=session)
    out = pending.prepare(deps, code, inputs)
    assert deps.cards, out
    return PendingAction.objects.get(id=deps.cards[0])


def _open(pa, **more):
    out = editing.fields(account=pa.account, family_group=pa.family_group, action_id=str(pa.id), **more)
    return {f["name"]: f for f in out["fields"]}


def _edit(pa, given, **more):
    return editing.correct(account=pa.account, family_group=pa.family_group, action_id=str(pa.id),
                           shown_fingerprint=pa.fingerprint, given=given, **more)


def test_a_wrong_name_is_corrected_and_the_card_as_it_was_is_refused(family_group, people):  # noqa: F811
    ama, kofi = people["ama"], people["kofi"]
    pa = _card(ama, family_group, "create_task", {"title": "Call Amma", "assignee": "me"})
    f = _open(pa)
    assert f["title"]["value"] == "Call Amma" and f["assignee"]["value"] == [str(ama.id)]
    card = _edit(pa, {"title": "Call Ama", "assignee": [str(kofi.id)], "due_date": str(SOON)})
    assert card["status"] == "waiting" and ["Title", "Call Ama"] in card["rows"] and card["fingerprint"] != pa.fingerprint
    assert not Task.objects.exists()
    with pytest.raises(ValidationPlatformError, match="changed after it was shown"):
        pending.confirm(account=ama, family_group=family_group, action_id=str(pa.id), shown_fingerprint=pa.fingerprint)
    done = pending.confirm(account=ama, family_group=family_group, action_id=str(pa.id), shown_fingerprint=card["fingerprint"])
    task = Task.objects.get()
    assert done["status"] == "done" and (task.title, task.assignee_id, task.due_date) == ("Call Ama", kofi.id, SOON)
    assert AuditRecord.objects.get(action="familyai.action_confirmed").metadata["corrected"] == ["Due", "For", "Title"]
    pa.refresh_from_db()
    assert "corrected by the person to Title: Call Ama" in editing.note(pa)


def test_a_correction_gets_the_same_checks_and_leaves_the_card_alone_when_refused(family_group, people):  # noqa: F811
    ama = people["ama"]
    pa = _card(ama, family_group, "create_task", {"title": "Sweep"})
    for given, why in (({"title": "  "}, "Title is needed"), ({"due_date": "2020-01-01"}, "in the past"), ({"assignee": ["Kofi"]}, "from the list"),
                       ({"assignee": []}, "For is needed"), ({"assignee": ["11111111-1111-1111-1111-111111111111"]}, "from the list"), ({"title": ["x"]}, "too long"), ("x", "what to change")):
        with pytest.raises(ValidationPlatformError, match=why):
            _edit(pa, given)
    was = pa.fingerprint
    pa.refresh_from_db()
    assert pa.fingerprint == was and pa.card["title"] == "Create this task?"
    assert _edit(pa, {"title": "Sweep", "nonsense": "x"})["fingerprint"] == was  # nothing changed


def test_only_the_person_and_only_while_it_waits(family_group, people):  # noqa: F811
    ama, kofi = people["ama"], people["kofi"]
    pa = _card(ama, family_group, "create_task", {"title": "Sweep"})
    with pytest.raises(PermissionDeniedError):
        editing.fields(account=kofi, family_group=family_group, action_id=str(pa.id))
    with pytest.raises(PermissionDeniedError):
        editing.correct(account=kofi, family_group=family_group, action_id=str(pa.id), shown_fingerprint=pa.fingerprint, given={"title": "x"})
    with pytest.raises(ValidationPlatformError, match="changed after"):
        editing.correct(account=ama, family_group=family_group, action_id=str(pa.id), shown_fingerprint="old", given={"title": "x"})
    PendingAction.objects.filter(id=pa.id).update(expires_at=timezone.now() - datetime.timedelta(seconds=1))
    with pytest.raises(ValidationPlatformError, match="expired"):
        _edit(pa, {"title": "x"})
    PendingAction.objects.filter(id=pa.id).update(expires_at=timezone.now() + datetime.timedelta(minutes=5))
    pending.cancel(account=ama, family_group=family_group, action_id=str(pa.id))
    with pytest.raises(ValidationPlatformError, match="already cancelled"):
        _edit(pa, {"title": "x"})
    pending.set_actions(account=ama, family_group=family_group, enabled=False)
    other = PendingAction.objects.create(account=ama, family_group=family_group, action="create_task", kind="change", values={}, card={}, inputs={},
                                         fingerprint="x", expires_at=timezone.now() + datetime.timedelta(minutes=5))
    with pytest.raises(PermissionDeniedError, match="do things"):
        _open(other)


PHONE = [
    ("set_alarm", {"time": "6:30", "label": "Up"}, {"time": "07:15"}, ["Time", "07:15"]),
    ("set_alarms", {"times": ["06:00", "06:30"]}, {"times": ["06:00", "06:45", ""]}, ["Times", "06:00, 06:45"]),
    ("set_timer", {"minutes": 1.5}, {"minutes": "2"}, ["Length", "2 min 30 s"]),
    ("phone_call", {"to": "Amma"}, {"to": "Ama"}, ["To", "Ama"]),
    ("start_message", {"to": "0240000001", "text_": "Hi"}, {"text_": "Hello", "app": "whatsapp"}, ["Message", "Hello"]),
    ("open_app", {"app": "camera"}, {"app": "Clock"}, ["App", "Clock"]),
    ("use_apps", {"app": "whatsapp", "goal": "Text Amma", "steps": ["Open Amma's chat"]}, {"goal": "Text Ama", "steps": ["Open Ama's chat"]}, ["Task", "Text Ama"]),
    ("phone_calendar_event", {"title": "Dentist", "starts_at": f"{SOON}T09:00"}, {"title": "Dentist, Ama"}, ["Title", "Dentist, Ama"]),
]


@pytest.mark.parametrize(("code", "inputs", "given", "row"), PHONE)
def test_phone_cards_only_in_the_app_on_the_phone(family_group, people, code, inputs, given, row):  # noqa: F811
    pa = _card(people["ama"], family_group, code, inputs, phone=True)
    with pytest.raises(ValidationPlatformError, match="FamilyAI app"):
        _open(pa)
    shown = {name: f["value"] for name, f in _open(pa, phone=True).items()}
    assert _edit(pa, shown, phone=True)["fingerprint"] == pa.fingerprint, "what it shows is what the card holds"
    assert row in _edit(pa, {**shown, **given}, phone=True)["rows"]


def test_every_kind_of_card_can_be_corrected():
    actions.get("create_task")
    closed = {code for code, a in actions.REGISTRY.items() if type(a).fields is actions.Action.fields}
    assert closed == {"quick_panel"}


def test_moving_the_start_moves_the_end(family_group, people):  # noqa: F811
    from apps.departments.calendars.services import create_calendar

    ama = people["ama"]
    create_calendar(account=ama, family_group=family_group, name="Mine", category="personal")
    pa = _card(ama, family_group, "add_event", {"title": "Lunch", "calendar": "Mine", "starts_at": f"{SOON}T13:00", "ends_at": f"{SOON}T15:00"})
    shown = {n: f["value"] for n, f in _open(pa).items()}
    later = SOON + datetime.timedelta(days=1)
    card = _edit(pa, {**shown, "starts_at": f"{later}T10:00"})
    pa.refresh_from_db()
    assert "10:00 to" in dict(card["rows"])["When"] and _open(pa)["ends_at"]["value"] == f"{later}T12:00"


def test_a_payment_can_be_moved_to_another_contribution(family_group, people, welfare_fund):  # noqa: F811
    from apps.departments.finance import services as fin

    entity, bank, plan = welfare_fund
    ama, kofi = people["ama"], people["kofi"]
    other = fin.create_plan(actor=ama, entity=entity, name="Funeral levy", amount="80", frequency="one_time", starts_on=SOON.replace(day=1),
                            contributors=[ama.person], authority="Family assembly")
    pa = _card(ama, family_group, "record_due_payment", {"contributor": "kofi", "amount": "30"})
    due = str(other.dues.get().id)
    f = _open(pa, chosen={"due": due})
    assert f["amount"]["value"].startswith("80") and f["into_account"]["value"] == str(bank.id)
    assert _open(pa, chosen={"due": "nonsense", "amount": "1"})["amount"]["value"] == "30"
    card = _edit(pa, {n: x["value"] for n, x in f.items()})
    assert ["Contribution", "Funeral levy"] in card["rows"] and card["sensitive"] is True
    pa.refresh_from_db()
    with pytest.raises(ValidationPlatformError, match="still owed"):
        _edit(pa, {"amount": "900"})


def test_the_general_change_card_through_the_console(room, family_group):  # noqa: F811
    _, ama, c = room
    chat = _ask(c, "Add a project", [("prepare_change", {"change": "add_project", "details": ["name=Roof", "objective=New roof", "members=Ama"]})])
    card = chat["messages"][-1]["cards"][0]
    assert card["can_edit"] is True
    url = f"{A}actions/{card['id']}/edit/"
    f = {x["name"]: x for x in c.get(url).json()["fields"]}
    who = f[DETAIL + "manager"]
    assert who["kind"] == "choice" and who["extra"] and str(ama.id) in {o["id"] for o in who["options"]} and f[DETAIL + "members"]["kind"] == "many" and f[DETAIL + "target_date"]["extra"] is True
    shown = {n: x["value"] for n, x in f.items()}
    assert c.post(url, {"fingerprint": card["fingerprint"], "values": shown}, format="json").json()["fingerprint"] == card["fingerprint"]
    new = c.post(url, {"fingerprint": card["fingerprint"], "values": {**shown, DETAIL + "name": "Roof at Tema", DETAIL + "manager": str(ama.id),
                                                                       DETAIL + "target_date": str(SOON)}}, format="json")
    assert new.status_code == 200, new.content
    new = new.json()
    assert "Roof at Tema" in dict(new["rows"]).values() and "Ama" in str(new["rows"])
    assert _confirm(c, card).status_code == 400
    assert _confirm(c, new).json()["status"] == "done"
    assert c.post(url, {"fingerprint": new["fingerprint"], "values": shown}, format="json").status_code == 400


def test_every_listed_change_can_show_its_details(room, family_group):  # noqa: F811
    """No detail of any change breaks the edit screen, filled in or not."""
    console, _, _ = room
    action, deps = actions.get("make_change"), Ctx(account=console, family_group=family_group)
    kinds = {"text", "long", "number", "date", "time", "moment", "choice", "many", "lines"}
    for code, spec in CHANGES.items():
        values = {"change": code, "id": "11111111-1111-1111-1111-111111111111", "item": "", "sent": {}}
        found = action.fields(account=console, family_group=family_group, deps=deps, inputs={"details": []}, values=values)
        assert {f.kind for f in found} <= kinds, code
        assert len(found) == len(spec.fields) + bool(spec.on) + bool(spec.part), code


def test_an_easy_mode_card_that_was_corrected_waits_for_confirm(family_group, people):  # noqa: F811
    ama = people["ama"]
    pending.set_easy_mode(account=ama, family_group=family_group, enabled=True)
    pa = _card(ama, family_group, "create_task", {"title": "Sweep"}, phone=True)
    assert pending.present(pa)["now"] is True
    card = _edit(pa, {"title": "Mop"})
    assert card["easy"] is False and card["now"] is False and card["ask_now"] is False


def test_a_plan_is_corrected_before_start_only(room, family_group):  # noqa: F811
    console, _, c = room
    chat = _ask(c, "Get ready", [("plan_task", {"goal": "Call Amma", "steps": ["Look up tasks", "Make a task for Amma"], "uses": ["tasks", "prepare_task"]})])
    task = AssistantTask.objects.get()
    assert chat["messages"][-1]["tasks"][0]["can_start"]
    url = f"{A}tasks/{task.id}/edit/"
    good = {"goal": "Call Ama", "steps": ["Look up tasks", "Make a task for Ama"]}
    for bad in ({"goal": "", "steps": good["steps"]}, {"goal": "x", "steps": ["one"]}, {"goal": "x", "steps": ["a", ""]}, {"goal": "x", "steps": ["a", "b" * 201]}, {"goal": "x"}):
        assert c.post(url, bad, format="json").status_code == 400
    out = c.post(url, good, format="json").json()
    assert out["goal"] == "Call Ama" and out["steps"][1]["text"] == "Make a task for Ama"
    task.refresh_from_db()
    assert task.steps[1]["uses"] == "prepare_task" and task.steps[1]["status"] == "pending"
    AssistantTask.objects.filter(id=task.id).update(status="running")
    assert c.post(url, good, format="json").status_code == 400
