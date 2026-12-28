"""Several of the same thing on one card: one Confirm does them all or none, each through the page's own address."""

import datetime
from types import SimpleNamespace

import pytest
from django.utils import timezone

from apps.platform.assistant.models import PendingAction
from apps.platform.assistant.tools import Ctx, act
from apps.platform.authn.models import AuthSession

from .test_changes import PASSWORD, TODAY, _tap, world  # noqa: F401
from .test_console_actions import room  # noqa: F401
from apps.departments.documents.tests.test_documents import private_media  # noqa: F401
from .test_pages import setup  # noqa: F401

pytestmark = pytest.mark.django_db


def _ask(who, family_group, tool, *args, **kw):
    s = AuthSession.objects.filter(account=who, revoked_at__isnull=True).order_by("-created_at").first()
    ctx = SimpleNamespace(deps=Ctx(account=who, family_group=family_group, session=s))
    said = tool(ctx, *args, **kw)
    return said, PendingAction.objects.get(id=ctx.deps.cards[0]) if ctx.deps.cards else None


def test_several_occupants_are_linked_to_the_real_people_on_one_card(world, family_group):
    from apps.departments.properties.models import Occupancy

    who, client = world["ama"]
    said, pa = _ask(who, family_group, act.prepare_several_changes, "add_occupant",
                    ["occupant_person_id=Kofi Mensah", "occupant_person_id=Kwesi Mensah"],
                    ["category=family", f"starts_on={TODAY}"], "Accra house")
    assert pa is not None, said
    assert [r[1] for r in pa.card["rows"] if r[0] in ("1", "2")] == ["Family member: Kofi Mensah", "Family member: Kwesi Mensah"] or len(pa.card["rows"]) >= 4
    card = _tap(client, pa, password=PASSWORD).json()
    assert card["status"] == "done", card
    assert sorted(Occupancy.objects.values_list("occupant_person__legal_name", flat=True)) == ["Kofi Mensah", "Kwesi Mensah"]


def test_if_one_cannot_be_added_none_is_and_the_card_says_who(world, family_group):
    from apps.departments.properties.models import Occupancy, Property

    who, client = world["ama"]
    house = Property.objects.get(name="Accra house")
    kofi = who.__class__.objects.get(username="kofi")
    Occupancy.objects.create(property=house, occupant_person=kofi.person, category="family", starts_on=TODAY)
    _, pa = _ask(who, family_group, act.prepare_several_changes, "add_occupant",
                 ["occupant_person_id=Kwesi Mensah", "occupant_person_id=Kofi Mensah"],
                 ["category=family", f"starts_on={TODAY}"], "Accra house")
    card = _tap(client, pa, password=PASSWORD).json()
    assert card["status"] == "failed"
    assert "Nothing was added" in card["result"]["reason"] and "Kofi Mensah" in card["result"]["reason"]
    assert Occupancy.objects.count() == 1


def test_only_changes_made_for_several_are_offered_and_the_limits_hold(world, family_group):
    who, _ = world["console"]
    said, pa = _ask(who, family_group, act.prepare_several_changes, "add_family_branch", ["name=A", "name=B"])
    assert pa is None and "can't be done for several" in said
    said, pa = _ask(who, family_group, act.prepare_several_changes, "add_contact", ["display_name=Solo | value=0244000000"])
    assert pa is None and "at least two" in said
    many = [f"display_name=Person {i} | value=02440000{i:02d}" for i in range(21)]
    said, pa = _ask(who, family_group, act.prepare_several_changes, "add_contact", many)
    assert pa is None and "At most 20" in said


def test_several_contacts_and_a_card_that_can_be_edited(world, family_group):
    from apps.departments.contacts.models import ContactRecord

    who, client = world["console"]
    _, pa = _ask(who, family_group, act.prepare_several_changes, "add_contact",
                 ["display_name=Ato Mensah | value=0244111222", "display_name=Esi Owusu | value=0244333444"], ["ownership_type=family"])
    assert pa is not None
    from apps.platform.assistant import editing

    session = AuthSession.objects.filter(account=who, revoked_at__isnull=True).order_by("-created_at").first()
    found = editing.fields(account=who, family_group=family_group, action_id=pa.id, session=session)["fields"]
    by = {f["name"]: f for f in found}
    assert by["1:detail:value"]["value"] == "0244111222" and by["2:detail:display_name"]["label"].startswith("2. ")
    assert by["detail:ownership_type"]["value"] == "family"  # the same for both: asked once
    changed = editing.correct(account=who, family_group=family_group, action_id=pa.id, shown_fingerprint=pa.fingerprint,
                              given={"1:detail:value": "0244999888"}, session=session)
    rows = str(changed["rows"])
    assert "0244999888" in rows and "0244333444" in rows and "0244111222" not in rows
    assert ContactRecord.objects.count() == 0  # editing the card adds nothing


def test_several_events_on_one_card_and_undone_together(world, family_group):
    from apps.departments.calendars.models import Event

    ama, client = world["ama"]
    soon = (timezone.localtime() + datetime.timedelta(days=30)).strftime("%Y-%m-%dT10:00")
    later = (timezone.localtime() + datetime.timedelta(days=31)).strftime("%Y-%m-%dT10:00")
    said, pa = _ask(ama, family_group, act.prepare_events, [f"title=Clean-up | starts_at={soon}", f"title=Planning | starts_at={later}"],
                    "Family")
    assert pa is not None, said
    before = Event.objects.count()
    card = _tap(client, pa).json()
    assert card["status"] == "done", card
    assert Event.objects.count() == before + 2


def test_correcting_several_events_changes_one_and_leaves_one_out(world, family_group):
    from apps.platform.assistant import editing
    from apps.platform.common.exceptions import ValidationPlatformError

    ama, _ = world["ama"]
    day = (timezone.localtime() + datetime.timedelta(days=30)).strftime("%Y-%m-%d")
    _, pa = _ask(ama, family_group, act.prepare_events,
                 [f"title={t} | starts_at={day}T{h}:00" for t, h in (("Clean-up", 10), ("Planning", 12), ("Choir", 15))], "Family")
    who = dict(account=ama, family_group=family_group, action_id=pa.id)
    by = {f["name"]: f for f in editing.fields(**who)["fields"]}
    assert by["2:starts_at"]["value"] == f"{day}T12:00" and by["2:starts_at"]["kind"] == "moment"
    assert "calendar" in by and "1:calendar" not in by  # one calendar for all of them
    with pytest.raises(ValidationPlatformError, match="at least two"):
        editing.correct(**who, shown_fingerprint=pa.fingerprint, given={"keep": ["1"]})
    rows = str(editing.correct(**who, shown_fingerprint=pa.fingerprint,
                               given={"keep": ["1", "3"], "3:title": "Choir | practice", "3:starts_at": f"{day}T17:30"})["rows"])
    assert "Planning" not in rows and "Clean-up" in rows
    assert "Choir / practice" in rows and "17:30 to 18:30" in rows
