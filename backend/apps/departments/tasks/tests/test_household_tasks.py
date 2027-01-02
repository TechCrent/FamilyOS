"""Household tasks: who sees, makes, gives out, checks and gives back; leaving; repeats; staff who can't open the app."""

import datetime

import pytest
from django.utils import timezone

from apps.departments.households import handoff
from apps.departments.households import operations as ops
from apps.departments.households import services as hh
from apps.departments.households.tests.test_households import _client, _grant, _member
from apps.departments.households.tests.test_operations import V, house  # noqa: F401
from apps.departments.tasks import homes, system, work
from apps.departments.tasks import services as ts
from apps.departments.tasks.models import Task
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.platform.identity.models import Person, UserAccount
from apps.platform.notifications.models import Notification

pytestmark = pytest.mark.django_db


@pytest.fixture
def h(family_group, house):  # noqa: F811
    """admin: household administrator (lives elsewhere); ama: organiser; kofi, esi, kid: residents; nanny, cook: staff; outsider."""
    home, p = house
    av = V(p, "admin", family_group, home)
    for name, occ in (("esi", "relative"), ("kid", "child_dependant")):
        p[name] = _member(name, family_group)
        hh.add_member(account=p["admin"], household=home, view=av, person=p[name].person, occupancy=occ)
    Person.objects.filter(id=p["kid"].person_id).update(date_of_birth=timezone.localdate() - datetime.timedelta(days=365 * 12))
    p["kid"].refresh_from_db()
    p["kid"].person.refresh_from_db()
    p["boss"] = _member("boss", family_group)
    _grant(p["boss"], family_group, ts.PERM_MANAGE_COLLECTIVE)
    return {"home": home, "p": p, "fg": family_group, "av": av}


def make(h, who="kofi", to=None, title="Fix the gate", **kw):
    return ts.create_task(account=h["p"][who], family_group=h["fg"], title=title, owner_type="household", owner_object_id=str(h["home"].id),
                          assignee=h["p"][to] if to else None, **kw)


def sees(h, who, task):
    account = h["p"][who]
    listed = task in ts.visible_tasks(account=account, family_group=h["fg"])
    assert listed == ts.can_view(account=account, task=task), "the list and the page agree"
    return listed


def say_done(account, task):
    if task.status == "assigned":
        ts.perform_action(account=account, task=task, action="accept")
    ts.perform_action(account=account, task=task, action="submit")


def leave(h, who):
    m = h["home"].members.get(person=h["p"][who].person)
    hh.change_member_status(account=h["p"]["admin"], household=h["home"], view=h["av"], member=m, status="ended", reason="Moved out")


def test_residents_see_every_household_task_and_nobody_else_does(h):
    t = make(h)
    assert all(sees(h, w, t) for w in ("kofi", "ama", "esi", "kid", "admin"))
    assert not any(sees(h, w, t) for w in ("nanny", "cook", "outsider", "boss")), "family-wide task rights give nothing here"
    assert t not in ts.visible_tasks(account=h["p"]["boss"], family_group=h["fg"])
    assert all(r["username"] != "nanny" for r in work.workload(account=h["p"]["boss"], family_group=h["fg"]))


def test_staff_see_only_what_they_are_given_even_with_a_household_role(h):
    hh.grant_role(account=h["p"]["admin"], household=h["home"], view=h["av"], grantee=h["p"]["nanny"], role="coordinator", powers=["organise_activities"])
    other, mine = make(h, to="esi"), make(h, to="nanny", title="Wash up")
    assert not sees(h, "nanny", other) and sees(h, "nanny", mine)
    can = ts.allowed_actions(account=h["p"]["nanny"], task=mine)
    assert can["start"] and can["decline"] and not any(can[k] for k in ("edit", "assign", "cancel", "handover", "structure", "take"))
    with pytest.raises(PermissionDeniedError):
        make(h, who="nanny")
    with pytest.raises(PermissionDeniedError, match="Give it back"):
        work.handover(account=h["p"]["nanny"], task=mine, to=h["p"]["cook"], reason="Busy")
    ts.perform_action(account=h["p"]["nanny"], task=mine, action="start")
    ts.perform_action(account=h["p"]["nanny"], task=mine, action="decline", reason="I'm off tomorrow")
    mine.refresh_from_db()
    assert mine.status == "awaiting_assignment" and mine.assignee is None and not sees(h, "nanny", mine)


def test_a_resident_changes_their_own_and_an_organiser_changes_all(h):
    t = make(h, who="kofi")
    assert ts.can_manage(account=h["p"]["kofi"], task=t) and ts.can_manage(account=h["p"]["ama"], task=t) and ts.can_manage(account=h["p"]["admin"], task=t)
    assert not ts.can_manage(account=h["p"]["esi"], task=t)
    with pytest.raises(PermissionDeniedError):
        ts.update_task(account=h["p"]["esi"], task=t, changes={"title": "Mine now"})
    work.add_comment(account=h["p"]["esi"], task=t, body="The hinge is in the shed")


def test_only_people_of_the_household_can_be_given_its_tasks(h):
    for call in (lambda: make(h, to="outsider"), lambda: ts.assign_task(account=h["p"]["ama"], task=make(h), assignee=h["p"]["outsider"]),
                 lambda: work.add_participant(account=h["p"]["ama"], task=make(h), user=h["p"]["outsider"], role="support"),
                 lambda: work.handover(account=h["p"]["esi"], task=make(h, to="esi"), to=h["p"]["outsider"], reason="Away")):
        with pytest.raises(ValidationPlatformError, match="lives or works"):
            call()
    with pytest.raises(ValidationPlatformError, match="not found"):
        make(h, who="outsider")
    with pytest.raises(ValidationPlatformError, match="not found"):
        ts.create_task(account=h["p"]["kofi"], family_group=h["fg"], title="x", owner_type="household", owner_object_id="nonsense")


def test_anyone_living_there_can_take_a_task_nobody_has(h):
    t = make(h)
    assert ts.allowed_actions(account=h["p"]["esi"], task=t)["take"]
    ts.assign_task(account=h["p"]["esi"], task=t, assignee=h["p"]["esi"])
    assert t.assignee == h["p"]["esi"] and t.status == "accepted"
    with pytest.raises(PermissionDeniedError):
        ts.assign_task(account=h["p"]["esi"], task=t, assignee=h["p"]["kofi"])


def test_work_is_checked_by_an_organiser_then_an_adult_who_lives_there(h):
    t = make(h, to="esi", requires_verification=True)
    p = h["p"]
    say_done(p["esi"], t)
    assert t.status == "under_review"
    assert {a.username for a in homes.checkers(t)} == {"ama", "admin"}
    for who in ("esi", "kofi", "kid"):
        assert not ts.allowed_actions(account=p[who], task=t)["approve"]
        with pytest.raises(PermissionDeniedError):
            ts.perform_action(account=p[who], task=t, action="approve")
    assert Notification.objects.filter(recipient=p["ama"], title__startswith="Ready for review").exists()
    ts.perform_action(account=p["ama"], task=t, action="approve")
    assert t.status == "completed"


def test_without_an_organiser_an_adult_resident_checks_and_with_nobody_it_finishes_and_says_so(h):
    from apps.platform.authz.models import RoleAssignment

    p, home = h["p"], h["home"]
    RoleAssignment.objects.filter(account=p["admin"]).delete()
    home.roles.all().delete()
    t = make(h, to="ama", requires_verification=True)
    say_done(p["ama"], t)
    assert {a.username for a in homes.checkers(t)} == {"kofi", "esi"}, "adults who live there; never a child or staff"
    home.members.filter(person__in=[p["kofi"].person, p["esi"].person]).update(status="ended")
    alone = make(h, who="ama", to="ama", requires_verification=True)
    say_done(p["ama"], alone)
    assert alone.status == "completed" and homes.NO_CHECK in alone.history.order_by("-created_at").first().reason


def test_ticking_it_off_on_the_household_page_does_not_skip_the_check(h):
    p, today = h["p"], timezone.localdate()
    ops.add_responsibility(account=p["ama"], household=h["home"], view=V(p, "ama", h["fg"], h["home"]), name="Clean the tank", frequency="weekly",
                           next_due=today, assignee=p["nanny"], needs_review=True)
    ops.routines_daily(today=today)
    t = Task.objects.get(title__startswith="Clean the tank")
    assert t.owner_type == "household" and t.owner_object_id == str(h["home"].id)
    assert system.finish_task(t.id, p["nanny"], "Done.")
    t.refresh_from_db()
    assert t.status == "under_review" and t.completion_claimed_by == p["nanny"]
    assert not system.finish_task(t.id, p["nanny"])
    system.finish_task(t.id, p["ama"])
    t.refresh_from_db()
    assert t.status == "completed"


def test_moving_out_ends_everything_but_keeps_the_history(h):
    p = h["p"]
    made, doing, shared = make(h, who="esi"), make(h, to="esi", title="Paint"), make(h, title="Carry")
    done = make(h, to="esi", title="Old job")
    say_done(p["esi"], done)
    ts.assign_task(account=p["ama"], task=shared, assignees=[p["esi"], p["kofi"]])
    claimed = make(h, to="esi", title="Said done", requires_verification=True)
    say_done(p["esi"], claimed)
    leave(h, "esi")
    assert not any(sees(h, "esi", Task.objects.get(id=t.id)) for t in (made, doing, shared, done, claimed))
    doing.refresh_from_db(), shared.refresh_from_db(), done.refresh_from_db(), claimed.refresh_from_db()
    assert doing.assignee is None and doing.status == "awaiting_assignment"
    assert [a.username for a in ts.doers(shared)] == ["kofi"]
    assert done.status == "completed" and done.assignee == p["esi"] and sees(h, "kofi", done)
    assert claimed.status == "under_review"
    ts.perform_action(account=p["ama"], task=claimed, action="reject", reason="Not finished")
    assert claimed.status == "awaiting_assignment" and claimed.assignee is None
    assert Notification.objects.filter(recipient=p["ama"], body__icontains="Paint").exists()


def test_a_repeating_household_task_goes_on_after_its_maker_leaves_and_stops_when_the_household_closes(h):
    p, today = h["p"], timezone.localdate()
    t = make(h, who="kofi", to="esi", due_date=today - datetime.timedelta(days=1), title="Bins out")
    s = work.make_recurring(account=p["kofi"], task=t, frequency="daily")
    leave(h, "kofi")
    leave(h, "esi")
    nxt = work.ensure_next_occurrence(s, today)
    assert nxt.assignee is None and nxt.owner_object_id == str(h["home"].id) and sees(h, "ama", nxt)
    assert Notification.objects.filter(recipient=p["ama"], title__startswith="Nobody has this task").exists()
    h["home"].status = "archived"
    h["home"].save()
    assert work.ensure_next_occurrence(s, today + datetime.timedelta(days=3)) is None
    with pytest.raises(ValidationPlatformError, match="closed"):
        make(h, who="ama")


def test_a_household_task_can_repeat_on_chosen_days_from_the_start(h):
    p, today = h["p"], timezone.localdate()
    t = work.create_repeating(account=p["kofi"], subtasks=[], repeat={"frequency": "weekly", "weekdays": [0, 3]}, family_group=h["fg"], title="Bins",
                              owner_type="household", owner_object_id=str(h["home"].id), due_date=today)
    assert t.series.weekdays == [0, 3] and t.series.frequency == "weekly"


def test_someone_who_cant_open_the_app_gets_theirs_through_an_organiser(h):
    p = h["p"]
    driver = Person.objects.create(legal_name="Yaw Driver", date_of_birth=datetime.date(1980, 1, 1))
    m = hh.add_member(account=p["admin"], household=h["home"], view=h["av"], person=driver, occupancy="domestic_employee")
    c = _client("ama", h["fg"])
    homes_list = c.get("/api/v1/tasks/households/").json()
    row = next(x for x in homes_list[0]["people"] if x["member_id"] == str(m.id))
    assert row["can_open"] is False and row["username"] is None
    made = c.post("/api/v1/tasks/", {"title": "Wash the car", "owner_type": "household", "owner_object_id": str(h["home"].id), "for_member_id": str(m.id)}, format="json")
    assert made.status_code == 201, made.content
    assert made.json()["for_name"] == "Yaw Driver" and made.json()["assignee"] == "ama" and made.json()["household"]["name"] == "East Legon house"
    ops.add_responsibility(account=p["ama"], household=h["home"], view=V(p, "ama", h["fg"], h["home"]), name="Fuel", frequency="weekly",
                           next_due=timezone.localdate(), member_id=str(m.id))
    ops.routines_daily()
    assert Task.objects.get(title__startswith="Fuel").for_person == driver
    handoff.member_left(h["home"], driver, "Left", p["admin"])
    assert _client("nanny", h["fg"]).get("/api/v1/tasks/households/").json() == [], "staff can't make tasks, so nobody's name is sent"


def test_the_list_can_show_one_household_and_the_calendar_only_your_own(h):
    t, mine = make(h), make(h, to="esi", title="Iron")
    rows = _client("esi", h["fg"]).get(f"/api/v1/tasks/?household={h['home'].id}").json()
    assert {r["title"] for r in rows} == {"Fix the gate", "Iron"}
    feed = ts.visible_tasks(account=h["p"]["esi"], family_group=h["fg"], concerning=True)
    assert mine in feed and t not in feed


def test_the_console_sees_manages_and_checks_but_is_never_given_one(h):
    console = _member("console", h["fg"])
    UserAccount.objects.filter(id=console.id).update(is_console_holder=True, is_staff=True)
    console = UserAccount.objects.get(id=console.id)
    h["p"]["console"] = console
    t = make(h, to="esi", requires_verification=True)
    assert sees(h, "console", t) and ts.can_manage(account=console, task=t)
    assert not homes.may_have(console, h["home"])
    say_done(h["p"]["esi"], t)
    ts.perform_action(account=console, task=t, action="approve")
    assert t.status == "completed"


def test_opening_a_finished_task_again_leaves_out_whoever_moved_out(h):
    p = h["p"]
    t = make(h, to="esi", title="Old roof")
    say_done(p["esi"], t)
    leave(h, "esi")
    Notification.objects.filter(recipient=p["esi"]).delete()
    work.add_comment(account=p["ama"], task=t, body="Thanks")
    ts.perform_action(account=p["ama"], task=t, action="reopen", reason="It leaks again")
    t.refresh_from_db()
    assert t.assignee is None and t.status == "awaiting_assignment" and ts.doers(t) == []
    assert not Notification.objects.filter(recipient=p["esi"]).exists(), "someone who moved out hears nothing more"


def test_a_helper_whose_role_ends_has_no_more_to_do_with_its_tasks(h):
    p = h["p"]
    role = hh.grant_role(account=p["admin"], household=h["home"], view=h["av"], grantee=p["outsider"], role="coordinator", powers=["organise_activities"])
    t = make(h, who="ama", to="outsider", title="Order gas")
    hh.revoke_role(account=p["admin"], household=h["home"], view=h["av"], role=role, reason="Done helping")
    t.refresh_from_db()
    assert t.assignee is None and t.status == "awaiting_assignment"
    assert Notification.objects.filter(recipient=p["ama"], body__icontains="Order gas").exists()


def test_a_change_by_the_console_is_told_only_to_that_household(h):
    from apps.surfaces.console_alerts import concerned

    t = make(h, to="nanny")
    _obj, people = concerned("Task", str(t.id))
    assert people == {str(h["p"][w].person_id) for w in ("ama", "kofi", "esi", "kid", "nanny")}


def test_two_people_cant_both_take_the_same_task(h):
    p = h["p"]
    t = make(h)
    first, second = Task.objects.get(id=t.id), Task.objects.get(id=t.id)
    ts.assign_task(account=p["esi"], task=first, assignee=p["esi"])
    with pytest.raises(PermissionDeniedError):
        ts.assign_task(account=p["kofi"] if t.created_by != p["kofi"] else p["kid"], task=second, assignee=p["kid"])
    t.refresh_from_db()
    assert t.assignee == p["esi"]


def test_nobody_outside_can_be_named_beside_someone_without_the_app(h):
    p = h["p"]
    driver = Person.objects.create(legal_name="Yaw Driver", date_of_birth=datetime.date(1980, 1, 1))
    m = hh.add_member(account=p["admin"], household=h["home"], view=h["av"], person=driver, occupancy="domestic_employee")
    with pytest.raises(ValidationPlatformError, match="lives or works"):
        ops.add_responsibility(account=p["ama"], household=h["home"], view=V(p, "ama", h["fg"], h["home"]), name="Fuel", frequency="weekly",
                               next_due=timezone.localdate(), assignee=p["outsider"], member_id=str(m.id))


def test_someone_who_moved_out_no_longer_finds_its_tasks_on_home(h):
    from apps.departments.dashboards import home

    nanny, today = h["p"]["nanny"], timezone.localdate()
    checked, done = make(h, to="nanny", title="Iron the shirts", due_date=today, requires_verification=True), make(h, to="nanny", title="Wash up", due_date=today)
    say_done(nanny, checked)
    say_done(nanny, done)
    titles = lambda: {r["title"] for r in home._tasks(nanny, h["fg"], today)}  # noqa: E731
    assert titles() == {"Iron the shirts", "Wash up"}
    leave(h, "nanny")
    assert titles() == set()


def test_nobody_passes_a_task_on_to_someone_who_moved_out(h):
    p = h["p"]
    driver = Person.objects.create(legal_name="Yaw Driver", date_of_birth=datetime.date(1980, 1, 1))
    hh.add_member(account=p["admin"], household=h["home"], view=h["av"], person=driver, occupancy="domestic_employee")
    t = make(h, who="ama", to="ama", title="Wash the car", due_date=timezone.localdate(), for_person=driver)
    work.make_recurring(account=p["ama"], task=t, frequency="weekly")
    handoff.member_left(h["home"], driver, "Left", p["admin"])
    t.refresh_from_db()
    t.series.refresh_from_db()
    assert t.for_person is None and t.assignee == p["ama"] and t.series.template["for_person_id"] is None


def test_a_helpers_tasks_come_back_when_their_role_runs_out(h):
    role = hh.grant_role(account=h["p"]["admin"], household=h["home"], view=h["av"], grantee=h["p"]["outsider"], role="custom", title="Helper", powers=["manage_supplies"],
                         expires_at=timezone.now() + datetime.timedelta(days=1))
    t = make(h, to="outsider")
    handoff.roles_ran_out()
    t.refresh_from_db()
    assert t.assignee == h["p"]["outsider"]
    type(role).objects.filter(id=role.id).update(expires_at=timezone.now() - datetime.timedelta(minutes=1))
    handoff.roles_ran_out()
    t.refresh_from_db()
    assert t.assignee is None and t.status == "awaiting_assignment"
