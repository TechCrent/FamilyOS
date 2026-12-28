"""FamilyAI in the console does what the phone's does (ADR 0004 A13 as changed), through a real
console session: every action confirmed by hand, never Easy mode, nothing that needs a phone, and nothing of a member's."""

import datetime
from decimal import Decimal

import pytest
from django.utils import timezone

from apps.departments.circle.tests.test_circle import PASSWORD
from apps.departments.documents.tests.test_documents import _upload, private_media  # noqa: F401
from apps.departments.tasks.models import Task
from apps.platform.assistant import allowance, jobs, memory, office, pending, proactive
from apps.platform.assistant import services as ai
from apps.platform.assistant.models import AssistantJob, PendingAction, PersonalAssistantSetting
from apps.platform.assistant.providers.test import TestProvider
from apps.platform.assistant.tools import Ctx
from apps.platform.audit.models import AuditRecord
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.platform.notifications.models import Notification

from .test_pages import _client, setup  # noqa: F401

pytestmark = pytest.mark.django_db
A = "/api/v1/assistant/"


@pytest.fixture
def room(setup, family_group, settings):  # noqa: F811
    """(the console account, a member, a signed-in console)."""
    console, ama = setup
    settings.ASSISTANT_PROVIDER = "test"
    TestProvider.sent, TestProvider.script, TestProvider.scripts = [], [], []
    s = ai.family_setting(family_group)
    s.enabled, s.monthly_cap_usd = True, Decimal("20")
    s.save()
    yield console, ama, _client(console, family_group)
    TestProvider.script, TestProvider.scripts = [], []


def _ask(c, question, script):
    TestProvider.script = script
    res = c.post(f"{A}ask/", {"question": question}, format="json")
    assert res.status_code == 201, res.content
    return res.json()


def _confirm(c, card, **more):
    return c.post(f"{A}actions/{card['id']}/confirm/", {"fingerprint": card["fingerprint"], **more}, format="json")


def test_a_family_task_is_made_only_after_confirm_and_the_family_is_told_as_usual(room, family_group):
    console, ama, c = room
    chat = _ask(c, "Give Ama the job of buying cement", [("prepare_task", {"title": "Buy cement", "assignee": "Ama"})])
    card = chat["messages"][-1]["cards"][0]
    assert not Task.objects.exists() and card["status"] == "waiting" and card["easy"] is False
    done = _confirm(c, card).json()
    task = Task.objects.get()
    assert done["status"] == "done" and task.owner_type == "family" and task.assignee_id == ama.id and task.created_by_id == console.id
    entry = AuditRecord.objects.get(action="familyai.action_confirmed")
    assert entry.metadata["surface"] == "console" and entry.metadata["via"] == "familyai"
    assert Notification.objects.filter(recipient=ama, source_object_type="Task", source_object_id=str(task.id)).count() == 1


def test_a_task_for_nobody_is_left_open_and_never_given_to_the_console(room):
    _, _, c = room
    card = _ask(c, "Add a task to paint the gate", [("prepare_task", {"title": "Paint the gate"})])["messages"][-1]["cards"][0]
    assert ["For", "Nobody yet"] in card["rows"]
    assert _confirm(c, card).json()["status"] == "done"
    assert Task.objects.get().assignee_id is None


def test_several_tasks_on_one_card(room):
    _, _, c = room
    card = _ask(c, "Add tasks to sweep and mop", [("prepare_tasks", {"titles": ["Sweep", "Mop"], "assignee": "Ama"})])["messages"][-1]["cards"][0]
    assert _confirm(c, card).json()["status"] == "done"
    assert Task.objects.filter(owner_type="family").count() == 2


def test_easy_mode_never_applies(room, family_group):
    console, _, c = room
    assert c.put(f"{A}me/", {"easy_mode": True}, format="json").status_code == 403
    office.settings_row(console, family_group)
    PersonalAssistantSetting.objects.filter(account=console).update(easy_mode=True)  # however it got there
    assert pending.easy_mode(console, family_group) is False
    c.put(f"{A}proactive/", {"reminders": {"enabled": True}}, format="json")
    at = (timezone.localtime() + datetime.timedelta(days=1)).strftime("%Y-%m-%dT%H:%M")
    card = _ask(c, "Remind me to call the bank", [("prepare_reminder", {"about": "Call the bank", "at": at})])["messages"][-1]["cards"][0]
    assert card["easy"] is False and card["now"] is False and card["status"] == "waiting"
    assert c.get(f"{A}status/").json()["easy_mode"] is False


def test_nothing_that_needs_a_phone_is_offered_or_made(room, family_group):
    console, _, c = room
    _ask(c, "Set an alarm for six", [])
    offered = set(TestProvider.sent[-1]["tools"])
    assert not offered & {"phone_call", "set_alarm", "start_message", "open_app", "use_app", "my_texts", "my_calls", "my_notifications"}
    assert {"prepare_task", "prepare_document_share", "plan_task", "offer_background", "my_past_chats", "open_office_page"} <= offered
    deps = Ctx(account=console, family_group=family_group)
    assert "can't be done" in pending.prepare(deps, "set_alarm", {"time": "06:30"}) and not deps.cards
    for path in ("phone-result", "agent-step"):
        assert c.post(f"{A}actions/11111111-1111-1111-1111-111111111111/{path}/", {}, format="json").status_code == 403


def test_sharing_a_document_needs_the_password_as_well(room, family_group, private_media):  # noqa: F811
    from apps.departments.documents.models import DocumentShare

    console, ama, c = room
    doc = _upload(console, family_group, title="Land title", owner_type="family")
    card = _ask(c, "Share the land title with Ama", [("prepare_document_share", {"document": "Land title", "with_person": "Ama"})])["messages"][-1]["cards"][0]
    assert card["sensitive"] is True
    for wrong in ({}, {"password": "nope"}):  # the password given a minute ago to sign in doesn't count
        assert _confirm(c, card, **wrong).status_code in (400, 403)
    assert not DocumentShare.objects.exists()
    assert _confirm(c, card, password=PASSWORD).json()["status"] == "done"
    assert DocumentShare.objects.get().account_id == ama.id and DocumentShare.objects.get().document_id == doc.id


def test_a_member_cannot_confirm_the_consoles_card_nor_the_console_a_members(room, family_group):
    console, ama, c = room
    card = _ask(c, "Add a task", [("prepare_task", {"title": "Paint"})])["messages"][-1]["cards"][0]
    with pytest.raises(PermissionDeniedError):
        pending.confirm(account=ama, family_group=family_group, action_id=card["id"], shown_fingerprint=card["fingerprint"])
    ai.set_personal(account=ama, family_group=family_group, enabled=True)
    pending.set_actions(account=ama, family_group=family_group, enabled=True)
    deps = Ctx(account=ama, family_group=family_group)
    pending.prepare(deps, "create_task", {"title": "Mine"})
    hers = PendingAction.objects.get(id=deps.cards[0])
    assert c.post(f"{A}actions/{hers.id}/confirm/", {"fingerprint": hers.fingerprint}, format="json").status_code in (403, 404)
    assert not Task.objects.exists()


def test_with_doing_things_off_no_action_is_offered_or_confirmed(room):
    _, _, c = room
    card = _ask(c, "Add a task", [("prepare_task", {"title": "Paint"})])["messages"][-1]["cards"][0]
    assert c.put(f"{A}me/", {"actions_enabled": False}, format="json").json()["actions_enabled"] is False
    assert _confirm(c, card).status_code == 403
    _ask(c, "Add another task", [])
    assert "prepare_task" not in TestProvider.sent[-1]["tools"]
    assert c.put(f"{A}me/", {"enabled": False}, format="json").status_code == 400  # turned off for the family instead


def test_a_plan_runs_step_by_step_and_waits_for_each_card(room):
    _, _, c = room
    from apps.platform.assistant import multistep

    chat = _ask(c, "Find what's open, then add a task", [("plan_task", {"goal": "Tidy up", "steps": ["Look at tasks", "Add a task"], "uses": ["tasks", "prepare_task"]})])
    plan = chat["messages"][-1]["tasks"][0]
    TestProvider.scripts = [[("tasks", {})], [("prepare_task", {"title": "Sweep"})]]
    assert c.post(f"{A}tasks/{plan['id']}/start/", {}, format="json").status_code == 200
    for _ in range(3):
        multistep.advance(plan["id"])
    now = c.get(f"{A}tasks/{plan['id']}/").json()
    assert now["status"] == "waiting" and not Task.objects.exists()
    assert _confirm(c, now["steps"][1]["cards"][0]).json()["status"] == "done"
    assert Task.objects.get().title == "Sweep"
    assert any(x["type"] == "task" for x in c.get(f"{A}activity/").json())


def test_background_work_is_offered_and_answered_in_the_same_chat(room, family_group):
    console, _, c = room
    chat = _ask(c, "Go through every record", [("offer_background", {"minutes": 2})])
    job = chat["messages"][-1]["job"]
    TestProvider.script = [("tasks", {})]
    assert c.post(f"{A}jobs/{job['id']}/start/", {}, format="json").json()["status"] == "running"
    assert c.get(f"{A}jobs/current/").json()["job"]["id"] == job["id"]
    jobs.run(job["id"])
    assert "open_office_page" in TestProvider.sent[-1]["tools"]
    assert c.get(f"{A}jobs/{job['id']}/").json()["status"] == "done"
    assert len(c.get(f"{A}conversations/{chat['id']}/").json()["messages"]) == 3
    assert AssistantJob.objects.get().limit_usd == Decimal("0.50")  # held by the family's limit, not a member's share


def test_memory_briefing_and_reminders_are_the_offices_own(room, family_group):
    console, ama, c = room
    ai.set_personal(account=ama, family_group=family_group, enabled=True)
    memory.set_enabled(account=ama, family_group=family_group, on=True)
    memory.add(account=ama, family_group=family_group, text="Prefers mornings")
    page = c.get(f"{A}memory/").json()
    assert page["enabled"] is False and page["memories"] == [] and page["history"] == []
    c.put(f"{A}memory/", {"enabled": True}, format="json")
    assert [m["text"] for m in c.post(f"{A}memory/", {"text": "Keep answers short", "kind": "rule"}, format="json").json()["memories"]] == ["Keep answers short"]
    hers = memory.overview(account=ama, family_group=family_group)["memories"][0]
    assert c.delete(f"{A}memory/{hers['id']}/").status_code in (403, 404)
    from apps.departments.tasks.services import create_task

    create_task(account=console, family_group=family_group, title="Late one", owner_type="family", due_date=timezone.localdate())
    create_task(account=ama, family_group=family_group, title="Hers alone", due_date=timezone.localdate())
    c.put(f"{A}proactive/", {"briefing": {"enabled": True, "time": "00:00"}}, format="json")
    PersonalAssistantSetting.objects.filter(account=console).update(briefing_last_on=None)
    assert proactive.make_briefing(account=console, family_group=family_group) is not None
    shown = str(c.get(f"{A}briefing/").json())
    assert "Late one" in shown and "Hers alone" not in shown


def test_the_console_takes_no_share_of_the_familys_limit(room, family_group):
    console, ama, c = room
    ai.set_personal(account=ama, family_group=family_group, enabled=True)
    before = allowance.limit_of(ama, family_group)
    c.get(f"{A}status/")
    office.settings_row(console, family_group)
    assert PersonalAssistantSetting.objects.get(account=console).enabled
    assert allowance.limit_of(ama, family_group) == before == Decimal("20")
    assert c.get(f"{A}settings/").json()["people_on"] == 1
    assert c.get(f"{A}usage/me/").json()["month"]["used_percent"] == 0
    assert c.post(f"{A}usage/later/", {"question": "What did we spend?"}, format="json").status_code == 201


def test_asking_tells_nobody_and_the_log_keeps_none_of_the_words(room, family_group):
    _, ama, c = room
    _ask(c, "Who owes the fund money?", [])
    c.put(f"{A}memory/", {"enabled": True}, format="json")
    c.post(f"{A}memory/", {"text": "Likes short answers"}, format="json")
    assert not Notification.objects.filter(recipient=ama).exists()
    m = _client(ama, family_group)
    m.post(f"{A}ask/", {"question": "A private thing"}, format="json")
    kept = " ".join(str(r.__dict__) for r in AuditRecord.objects.all())
    assert "owes the fund" not in kept and "short answers" not in kept and "A private thing" not in kept


def test_which_ai_does_a_job_can_be_changed_over_the_address_the_console_uses(room):
    _, _, c = room
    r = c.put(f"{A}jobs/phone/", {"provider": ""}, format="json")
    assert r.status_code == 200, r.content


def test_a_former_console_account_can_do_nothing(room, family_group):
    console, _, _ = room
    console.is_active = False
    console.save(update_fields=["is_active"])
    assert not pending.actions_allowed(console, family_group)
    with pytest.raises((PermissionDeniedError, ValidationPlatformError)):
        pending.set_easy_mode(account=console, family_group=family_group, enabled=True)


def _people(family_group, *names):
    from apps.departments.families.models import FamilyMembership
    from apps.platform.identity.models import Person

    made = [Person.objects.create(legal_name=n) for n in names]
    for p in made:
        FamilyMembership.objects.create(person=p, family_group=family_group, status=FamilyMembership.MembershipStatus.ACTIVE)
    return made


def test_a_relationship_is_added_the_right_way_round_after_confirm(room, family_group):
    from apps.departments.families.models import FamilyRelationship

    console, ama, c = room
    kojo, efua = _people(family_group, "Kojo Badu", "Efua Badu")  # neither has an account
    script = [("prepare_relationship", {"person": "Efua Badu", "relation": "child", "other": "Kojo"})]
    card = _ask(c, "Efua is Kojo's daughter", script)["messages"][-1]["cards"][0]
    assert card["rows"] == [["Person", "Efua Badu"], ["Is the", "child"], ["Of", "Kojo Badu"]] and not FamilyRelationship.objects.exists()
    Notification.objects.all().delete()
    done = _confirm(c, card).json()
    assert done["status"] == "done" and done["result"]["id"] == str(efua.id)
    rel = FamilyRelationship.objects.get()
    assert (rel.from_person_id, rel.to_person_id, rel.relationship_type) == (kojo.id, efua.id, "biological_parent")
    assert Notification.objects.filter(recipient=ama).count() == 1  # told once, as when it's added by hand
    again = Ctx(account=console, family_group=family_group)
    assert "already recorded" in pending.prepare(again, "add_relationship", {"person": "Kojo", "relation": "parent", "other": "Efua"})


def test_a_relationship_card_asks_when_a_name_is_unclear_and_never_guesses(room, family_group):
    console, _, _ = room
    _people(family_group, "Yaw Boateng", "Yaw Asante", "Esi Asante")
    deps = Ctx(account=console, family_group=family_group)

    def ask(person, relation, other):
        return pending.prepare(deps, "add_relationship", {"person": person, "relation": relation, "other": other})

    assert "More than one person matches Yaw" in ask("Yaw", "sibling", "Esi")
    assert "Nobody called" in ask("Zed", "sibling", "Esi")
    assert "both people" in ask("me", "sibling", "Esi")
    assert "Choose how" in ask("Yaw Asante", "cousin", "Esi") and "same person" in ask("Esi", "sibling", "Esi Asante")
    assert not deps.cards
    ask("Yaw Asante", "sibling", "Esi")
    assert len(deps.cards) == 1


def test_a_couple_who_marry_replace_their_old_record_and_the_card_says_so(room, family_group):
    from apps.departments.families.models import FamilyRelationship

    _, _, c = room
    _people(family_group, "Kwame Osei", "Abena Osei")

    def card(relation):
        script = [("prepare_relationship", {"person": "Kwame", "relation": relation, "other": "Abena"})]
        return _ask(c, "Link them", script)["messages"][-1]["cards"][0]

    assert _confirm(c, card("partner")).json()["status"] == "done"
    married = card("husband_or_wife")
    assert ["Replaces", "Partner"] in married["rows"]
    result = _confirm(c, married).json()
    assert result["status"] == "done", result
    assert FamilyRelationship.objects.get(superseded_by__isnull=True).relationship_type == "spouse"
