"""The family is told what the console changed."""
import datetime
import json
import re

import pytest
from django.http import JsonResponse
from django.test import RequestFactory
from django.urls import get_resolver, resolve
from django.utils import timezone

from apps.departments.families.models import FamilyMembership
from apps.departments.families.news import tell_family
from apps.departments.households import services as households
from apps.departments.tasks.models import Task
from apps.departments.tasks.services import create_task
from apps.platform.audit.context import say
from apps.platform.audit.recorder import SKIP_ROUTES, SKIP_SEGMENTS, ActionRecorderMiddleware, private_to_asker
from apps.platform.authz.models import Permission, Role, RoleAssignment
from apps.platform.identity.models import ConsoleOffice, Person, UserAccount
from apps.platform.notifications import channels
from apps.platform.notifications.models import Notification
from apps.platform.notifications.services import create_notification
from apps.surfaces.console_alerts import AREA, NO_ALERT_ROUTES, NO_ALERT_SEGMENTS

PASSWORD = "CorrectHorseBattery1!"


def _member(family_group, username):
    person = Person.objects.create(legal_name=username.title(), date_of_birth=datetime.date(1990, 1, 1))
    account = UserAccount.objects.create_user(username=username, password=PASSWORD, person=person)
    FamilyMembership.objects.create(family_group=family_group, person=person, status=FamilyMembership.MembershipStatus.ACTIVE)
    return account


def _console(steward):
    person = Person.objects.create(legal_name="Console Admin", date_of_birth=datetime.date(1975, 1, 1))
    account = UserAccount.objects.create_user(username="admin", password=PASSWORD, person=person, is_staff=True, is_console_holder=True)
    ConsoleOffice.objects.create(holder=account, steward=steward)
    return account


def _act(account, family_group, path, method="patch", status=200, doing=lambda: {}):
    request = getattr(RequestFactory(), method)(path, data=json.dumps({"x": 1}), content_type="application/json",
                                                HTTP_X_FAMILY_GROUP_ID=str(family_group.id))
    request.user = account
    request.request_id = "r"
    request.resolver_match = resolve(path)
    
    def view(req):
        response = JsonResponse({}, status=status)
        response.data = doing()
        return response

    ActionRecorderMiddleware(view)(request)


def _grant(account, family_group):
    FamilyMembership.objects.create(family_group=family_group, person=account.person, status=FamilyMembership.MembershipStatus.ACTIVE)
    role = Role.objects.create(family_group=family_group, code="hh", name="hh", department="D17")
    role.permissions.add(Permission.objects.get_or_create(code=households.PERM_ADMIN, defaults={"name": "x", "department": "D17"})[0])
    RoleAssignment.objects.create(account=account, family_group=family_group, role=role)


@pytest.fixture
def family(account, membership, family_group):
    console = _console(membership.person)  # Ada holds the office
    kofi, esi = _member(family_group, "kofi"), _member(family_group, "esi")
    return console, account, kofi, esi


def _told(*accounts):
    return {a.username: list(Notification.objects.filter(recipient=a).values_list("tag", flat=True)) for a in accounts}


@pytest.mark.django_db
def test_a_family_wide_change_tells_every_member_the_steward_included(family, family_group):
    console, ada, kofi, esi = family
    task = create_task(account=kofi, family_group=family_group, title="Fix the roof", owner_type=Task.OwnerType.FAMILY)
    Notification.objects.all().delete()
    _act(console, family_group, f"/api/v1/tasks/{task.id}/")
    told = _told(ada, kofi, esi)
    assert told["kofi"] == ["family"] and told["esi"] == ["family"]
    assert told["ada"] == ["family"]  # the console's holder hears on their own account too
    n = Notification.objects.get(recipient=kofi)
    assert n.title == "“Fix the roof” was changed in Tasks"
    assert n.body.startswith("By Family affairs manager") and "told" not in n.body  # no reasons
    assert n.source_object_type == "Task" and n.source_object_id == str(task.id)


@pytest.mark.django_db
def test_the_title_says_added_changed_or_removed(family, family_group):
    from apps.surfaces.console_alerts import announce

    console, _, kofi, _ = family
    task = create_task(account=kofi, family_group=family_group, title="Fix the roof", owner_type=Task.OwnerType.FAMILY)

    def title(method):
        Notification.objects.all().delete()
        announce(account=console, family_group=family_group, method=method, segment="tasks", route="task-list",
                 object_type="Task", object_id=str(task.id), department="D09")
        return Notification.objects.get(recipient=kofi).title

    assert title("POST") == "“Fix the roof” was added to Tasks"
    Task.objects.filter(id=task.id).update(created_at=timezone.now() - datetime.timedelta(hours=1))
    assert title("POST") == "“Fix the roof” was changed in Tasks"
    assert title("DELETE") == "“Fix the roof” was removed from Tasks"


@pytest.mark.django_db
def test_a_change_to_someones_record_tells_only_them(family, family_group):
    console, ada, kofi, esi = family
    Notification.objects.all().delete()
    _act(console, family_group, f"/api/v1/families/people/{kofi.person_id}/")
    assert _told(ada, kofi, esi) == {"ada": [], "kofi": ["private"], "esi": []}


@pytest.mark.django_db
def test_members_own_changes_and_failed_changes_tell_no_one(family, family_group):
    console, ada, kofi, esi = family
    task = create_task(account=kofi, family_group=family_group, title="Fix the roof", owner_type=Task.OwnerType.FAMILY)
    Notification.objects.all().delete()
    _act(kofi, family_group, f"/api/v1/tasks/{task.id}/")
    _act(console, family_group, f"/api/v1/tasks/{task.id}/", status=403)
    assert not Notification.objects.exists()


def _pushed(account):
    return [channels.push_content(n) for n in Notification.objects.filter(recipient=account).order_by("created_at")]


def _home(console, family_group, name="East Legon"):
    made = {}

    def create():
        made["home"] = households.create_household(account=console, family_group=family_group, data={"name": name, "category": "family_residence"})
        return {"id": str(made["home"].id)}

    return made, create


@pytest.mark.django_db
def test_a_new_household_tells_the_holder_what_it_is_and_everyone_else_only_the_area(family, family_group):
    console, ada, kofi, esi = family
    _grant(console, family_group)
    Notification.objects.all().delete()
    made, create = _home(console, family_group)
    _act(console, family_group, "/api/v1/households/", method="post", status=201, doing=create)
    assert [t for t, _ in _pushed(ada)] == ["New household: “East Legon”"]
    assert [t for t, _ in _pushed(kofi)] == ["Something was added to Households"]  # not in it


@pytest.mark.django_db
def test_someone_added_to_a_household_is_named_only_to_those_who_see_its_members(family, family_group):
    console, ada, kofi, esi = family
    _grant(console, family_group)
    made, create = _home(console, family_group)
    create()
    home = made["home"]
    view = households.View(level="admin")
    households.add_member(account=console, household=home, view=view, person=esi.person, occupancy="guest")
    Notification.objects.all().delete()

    def add():
        households.add_member(account=console, household=home, view=view, person=kofi.person, occupancy="permanent_resident")
        return {}

    _act(console, family_group, f"/api/v1/households/{home.id}/members/", method="post", status=201, doing=add)
    named = "Kofi was added to the household “East Legon”"
    assert [t for t, _ in _pushed(ada)] == [named] and [t for t, _ in _pushed(kofi)] == [named]
    assert [t for t, _ in _pushed(esi)] == ["The household “East Legon” was updated"]  # a guest


@pytest.mark.django_db
def test_one_change_is_one_notice(family, family_group):
    console, ada, kofi, esi = family
    Notification.objects.all().delete()

    def branch():
        tell_family(family_group, console, "The family tree was updated", "By the family office.", source_type="FamilyNews",
                    source_id=family_group.id)
        return {}

    _act(console, family_group, "/api/v1/families/relationships/", method="post", status=201, doing=branch)
    for person in (ada, kofi, esi):
        assert _pushed(person) == [("The family tree was updated", "By the family office.")]


@pytest.mark.django_db
def test_a_sad_family_notice_from_the_console_keeps_its_details_off_the_phone(family, family_group):
    console, ada, kofi, esi = family
    Notification.objects.all().delete()

    def report():
        create_notification(recipient=kofi, department="D02", family_group=family_group, title="Esi was reported as having died",
                            source_object_type="Person", source_object_id=str(kofi.person_id), tag="family")
        return {}

    _act(console, family_group, f"/api/v1/families/people/{kofi.person_id}/", doing=report)
    assert _pushed(kofi) == [("FamilyOS", "Something new is waiting for you")]
    assert Notification.objects.get(recipient=kofi).metadata["console_change"] is True  # its log entry still opens to him


@pytest.mark.django_db
def test_typing_in_a_chat_from_the_console_tells_no_one(family, family_group):
    from apps.departments.messaging import services as msg

    console, ada, kofi, esi = family
    chat = msg.create_group(account=kofi, family_group=family_group, title="Siblings", members=[esi])
    Notification.objects.all().delete()
    _act(console, family_group, f"/api/v1/messages/conversations/{chat.id}/typing/", method="post", status=204)
    assert not Notification.objects.exists()


@pytest.mark.django_db
def test_words_for_a_change_are_dropped_outside_a_request():
    say("nobody is listening")  # a scheduled job has no request: nothing to keep, nothing breaks


def test_tags_follow_what_a_notification_is_about():
    from apps.platform.notifications.services import tag_for

    assert tag_for(department="D01", title="x", source_object_type="ApprovalRequest") == "approvals"
    assert tag_for(department="D14", title="Voting is open: Budget") == "votes"
    assert tag_for(department="D15", title="x", source_object_type="Incident") == "emergencies"
    assert tag_for(department="D13", title="New sign-in") == "security"
    assert tag_for(department="D14", title="Meeting: AGM") == "family"
    assert tag_for(department="D09", title="Task assigned to you") == "private"


@pytest.mark.django_db
def test_arranging_the_consoles_own_dashboard_tells_no_one(family, family_group):
    console, *_ = family
    _act(console, family_group, "/api/v1/dashboards/home/widgets/", method="post")
    assert not Notification.objects.exists()


@pytest.mark.django_db
def test_the_same_notice_reaches_a_person_once_however_many_calls_it_took(family, family_group):
    console, _, kofi, _ = family
    for _ in range(5):
        _act(console, family_group, "/api/v1/undo/", method="post")
    assert Notification.objects.filter(recipient=kofi).count() == 1
    Notification.objects.update(created_at=timezone.now() - datetime.timedelta(hours=1))
    _act(console, family_group, "/api/v1/undo/", method="post")
    assert Notification.objects.filter(recipient=kofi).count() == 2


def _changing_routes(patterns=None, before=""):
    """(address, name) of every call that isn't only a read."""
    for p in patterns if patterns is not None else get_resolver().url_patterns:
        address = before + str(p.pattern)
        if hasattr(p, "url_patterns"):
            yield from _changing_routes(p.url_patterns, address)
        elif address.startswith("api/v1/") and any(hasattr(getattr(p.callback, "view_class", None), m) for m in ("post", "put", "patch", "delete")):
            yield address.removeprefix("api/v1/"), p.name or ""


def _announced():
    for address, name in _changing_routes():
        segment = address.split("/")[0]
        if not (segment in NO_ALERT_SEGMENTS | SKIP_SEGMENTS or name in NO_ALERT_ROUTES | SKIP_ROUTES or private_to_asker(segment, name)):
            yield segment, address, name


def test_every_area_has_decided_whether_the_family_is_told():
    """A new area is told to the whole family unless it says otherwise. App updates never said, so every piece of an
    uploaded file was announced. Give a new area its words in AREA, or list it in NO_ALERT_SEGMENTS."""
    assert {segment for segment, _, _ in _announced()} <= set(AREA)


def test_calls_that_change_nothing_are_never_announced():
    """If this fails for a real change, rename its route; otherwise add it to NO_ALERT_ROUTES."""
    words = re.compile(r"upload|piece|chunk|preview|typing|seen|-read\b|reveal|export|step-up|-ask\b|integrity|evaluate|-pin\b|-mute\b|recent")
    assert [name for _, _, name in _announced() if words.search(name)] == []


@pytest.mark.django_db
@pytest.mark.parametrize("path", [
    "/api/v1/files/", "/api/v1/contacts/import/", "/api/v1/vault/step-up/", "/api/v1/vault/events/",
])
def test_checks_previews_and_own_keys_tell_no_one(family, family_group, path):
    console, *_ = family
    _act(console, family_group, path, method="post")
    assert not Notification.objects.exists()
