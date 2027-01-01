"""Successors and handovers of a private place, using a stand-in kind so nothing here depends on what businesses or properties do."""

import datetime
from dataclasses import dataclass, field
from uuid import uuid4

import pytest
from django.utils import timezone

from apps.departments.families import life_status
from apps.departments.families.models import FamilyMembership
from apps.departments.places import handover, registry, successors
from apps.departments.places.models import Handover, PlaceSuccessor
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.platform.identity.models import ConsoleOffice, Person
from apps.platform.notifications.models import Notification

H = Handover.Status
HOURS = datetime.timedelta(hours=1)
DAY = datetime.timedelta(days=1)


@dataclass
class Thing:
    family_group: object
    owner: object
    name: str = "Stand-in"
    private: bool = True
    id: object = field(default_factory=uuid4)
    finance_entity_id: object = None


THINGS: dict = {}


def _kind():
    def find(fg, rid, deleted=False):
        return THINGS.get(str(rid))

    def set_owner(record, person, actor):
        record.owner = person

    return registry.Kind(name="stand_in", label="business", source_type="StandIn", find=find, is_private=lambda r: r.private,
                         owner_person=lambda r: r.owner, managers=lambda r: [], may_manage=lambda a, r: False, blockers=lambda r, a: [],
                         fingerprint=lambda r: "", hide=lambda r, a, why: {}, unhide=lambda r, a, c: None, has_history=lambda r: False,
                         set_owner=set_owner)


@pytest.fixture(autouse=True)
def stand_in():
    THINGS.clear()
    registry.register(_kind())
    successors.register_lister("stand_in", lambda fg, person: [t for t in THINGS.values() if t.owner.id == person.id and t.family_group == fg])
    yield
    registry._KINDS.pop("stand_in", None)
    successors._LISTERS.pop("stand_in", None)
    THINGS.clear()


def _place(family_group, owner):
    t = Thing(family_group=family_group, owner=owner.person)
    THINGS[str(t.id)] = t
    return t


def _line(p, family_group, thing, *names, answer=None):
    successors.set_line(account=p["ada"], family_group=family_group, person_ids=[str(p[n].person_id) for n in names], target_type="stand_in", target_id=thing.id)
    if answer:
        for n in names:
            row = PlaceSuccessor.objects.get(person=p[n].person)
            successors.answer(account=p[n], row_id=row.id, yes=answer == "yes")


def _go(h_id, **fields):
    Handover.objects.filter(id=h_id).update(**fields)
    handover.advance()
    return Handover.objects.get(id=h_id)


# --- successors ------------------------------------------------------------------------------------------------------


@pytest.mark.django_db
def test_successors_are_asked_and_answer(folks, family_group):
    thing = _place(family_group, folks["ada"])
    view = successors.set_line(account=folks["ada"], family_group=family_group, target_type="stand_in", target_id=thing.id,
                               person_ids=[str(folks["kofi"].person_id), str(folks["esi"].person_id)])
    assert [r["name"] for r in view["rows"]] == ["Kofi", "Esi"] and {r["answer"] for r in view["rows"]} == {"asked"} and not view["for_all"]
    assert Notification.objects.filter(recipient=folks["kofi"], title__contains="take over").exists()
    asked = successors.asked_of(account=folks["kofi"], family_group=family_group)
    assert asked[0]["owner"] == "Ada" and "Stand-in" not in str(asked)
    done = successors.answer(account=folks["kofi"], row_id=asked[0]["id"], yes=True)
    assert done["answer_label"] == "Agreed" and Notification.objects.filter(recipient=folks["ada"], title__contains="said yes").exists()
    with pytest.raises(PermissionDeniedError):  # only the person named answers
        successors.answer(account=folks["yaw"], row_id=asked[0]["id"], yes=False)
    # Changing the line keeps an answer already given, and never lets in a child, yourself or a stranger.
    again = successors.set_line(account=folks["ada"], family_group=family_group, target_type="stand_in", target_id=thing.id,
                                person_ids=[str(folks["esi"].person_id), str(folks["kofi"].person_id)])
    assert [(r["name"], r["answer"]) for r in again["rows"]] == [("Esi", "asked"), ("Kofi", "yes")]
    for bad in (folks["kid"], folks["ada"]):
        with pytest.raises(ValidationPlatformError):
            successors.set_line(account=folks["ada"], family_group=family_group, person_ids=[str(bad.person_id)], target_type="stand_in", target_id=thing.id)
    with pytest.raises(ValidationPlatformError):
        successors.set_line(account=folks["ada"], family_group=family_group, person_ids=[str(folks[n].person_id) for n in ("kofi", "esi", "yaw", "ama")])
    with pytest.raises(PermissionDeniedError):  # not theirs
        successors.set_line(account=folks["kofi"], family_group=family_group, person_ids=[], target_type="stand_in", target_id=thing.id)


@pytest.mark.django_db
def test_one_line_for_every_private_place_unless_a_place_has_its_own(folks, family_group):
    thing = _place(family_group, folks["ada"])
    successors.set_line(account=folks["ada"], family_group=family_group, person_ids=[str(folks["kofi"].person_id)])
    assert successors.view(account=folks["ada"], family_group=family_group, target_type="stand_in", target_id=thing.id)["for_all"]
    h = handover.begin(family_group, folks["ada"].person, "death")[0]
    handover.advance()
    assert Handover.objects.get(id=h.id).status == H.WAITING  # still the 72 hours
    h = _go(h.id, starts_at=timezone.now() - HOURS)
    assert h.status == H.OFFERED and h.offered_to == folks["kofi"].person


# --- death and leaving ------------------------------------------------------------------------------------------------


@pytest.mark.django_db
def test_a_death_freezes_the_place_then_offers_it_after_72_hours_to_the_first_who_still_qualifies(folks, family_group):
    thing = _place(family_group, folks["ada"])
    _line(folks, family_group, thing, "kofi", "esi", "yaw")
    h = handover.begin(family_group, folks["ada"].person, "death")[0]
    assert (h.starts_at - timezone.now()) > datetime.timedelta(hours=71)
    assert handover.frozen_state("stand_in", thing) == {"cause_label": "Its owner has died", "caretaker_name": None}
    assert "on hold" in handover.blocks("stand_in", thing, "edit") and handover.blocks("stand_in", thing, "view") is None
    assert handover.caretaker_of("stand_in", thing) is None
    # Kofi left the family in the meantime: he no longer qualifies, so Esi is offered it.
    FamilyMembership.objects.filter(person=folks["kofi"].person).update(status="inactive")
    h = _go(h.id, starts_at=timezone.now() - HOURS)
    assert h.status == H.OFFERED and h.offered_to == folks["esi"].person and (h.offer_ends_at - timezone.now()) > datetime.timedelta(days=13)
    assert Notification.objects.filter(recipient=folks["esi"], title__contains="Stand-in").exists()
    assert not Notification.objects.filter(recipient=folks["yaw"], title__contains="Stand-in").exists()
    # Fourteen days with no answer: the next one.
    h = _go(h.id, offer_ends_at=timezone.now() - HOURS)
    assert h.status == H.OFFERED and h.offered_to == folks["yaw"].person
    # Yaw says no: nobody is left, so the console and one other adult choose.
    h = handover.decline(account=folks["yaw"], handover_id=h.id)
    assert h.status == H.CHOOSING and h.offered_to is None


@pytest.mark.django_db
def test_accepting_hands_over_the_place_and_ends_the_line(folks, family_group):
    thing = _place(family_group, folks["ada"])
    _line(folks, family_group, thing, "kofi", "esi", answer="yes")
    h = handover.begin(family_group, folks["ada"].person, "left")[0]
    h = _go(h.id, starts_at=timezone.now() - HOURS)
    with pytest.raises(PermissionDeniedError):
        handover.accept(account=folks["esi"], handover_id=h.id)  # not offered to her
    handover.accept(account=folks["kofi"], handover_id=h.id)
    h.refresh_from_db()
    assert h.status == H.DONE and h.to_person == folks["kofi"].person and thing.owner == folks["kofi"].person
    assert handover.frozen_state("stand_in", thing) is None and not PlaceSuccessor.objects.filter(owner=folks["ada"].person).exists()
    assert handover.advance() == 0  # nothing more to do, and safe to run again


@pytest.mark.django_db
def test_nobody_named_the_console_and_another_adult_choose_together(folks, family_group):
    thing = _place(family_group, folks["ada"])
    h = handover.begin(family_group, folks["ada"].person, "death")[0]
    h = _go(h.id, starts_at=timezone.now() - HOURS)
    assert h.status == H.CHOOSING
    assert {r["id"] for r in handover.for_account(account=folks["console"], family_group=family_group)} == {str(h.id)}
    assert handover.for_account(account=folks["console"], family_group=family_group)[0]["name"] == "A private business"
    assert handover.for_account(account=folks["kofi"], family_group=family_group)
    assert handover.for_account(account=folks["kid"], family_group=family_group) == []
    # The console's own holder (nana) can't be the other adult, and a child can't be chosen.
    with pytest.raises(PermissionDeniedError):
        handover.choose(account=folks["nana"], handover_id=h.id, person_id=folks["kofi"].person_id)
    with pytest.raises(ValidationPlatformError):
        handover.choose(account=folks["console"], handover_id=h.id, person_id=folks["kid"].person_id)
    handover.choose(account=folks["console"], handover_id=h.id, person_id=folks["kofi"].person_id)
    h = handover.choose(account=folks["esi"], handover_id=h.id, person_id=folks["yaw"].person_id)
    assert h.status == H.CHOOSING and thing.owner == folks["ada"].person  # they disagree: nothing moves
    h = handover.choose(account=folks["esi"], handover_id=h.id, person_id=folks["kofi"].person_id)
    assert h.status == H.DONE and thing.owner == folks["kofi"].person


@pytest.mark.django_db
def test_when_the_console_holder_died_choosing_waits_for_the_new_one(folks, family_group):
    thing = _place(family_group, folks["ada"])
    h = handover.begin(family_group, folks["ada"].person, "death")[0]
    folks["nana"].person.is_deceased = True
    folks["nana"].person.save()
    h = _go(h.id, starts_at=timezone.now() - HOURS)
    assert h.status == H.WAITING and handover.for_account(account=folks["console"], family_group=family_group) == []
    ConsoleOffice.objects.filter(holder=folks["console"]).update(steward=folks["ama"].person)  # the new holder
    handover.advance()
    assert Handover.objects.get(id=h.id).status == H.CHOOSING


@pytest.mark.django_db
def test_a_corrected_death_or_a_return_cancels_it_and_gives_the_place_back(folks, family_group):
    thing = _place(family_group, folks["ada"])
    _line(folks, family_group, thing, "kofi", answer="yes")
    h = handover.begin(family_group, folks["ada"].person, "death")[0]
    assert handover.end(family_group, folks["ada"].person, ["death", "left"]) == 1
    h.refresh_from_db()
    assert h.status == H.CANCELLED and handover.frozen_state("stand_in", thing) is None
    # Handed over already, then the death turns out to be a mistake: it goes back.
    h = handover.begin(family_group, folks["ada"].person, "death")[0]
    h = _go(h.id, starts_at=timezone.now() - HOURS)
    handover.accept(account=folks["kofi"], handover_id=h.id)
    assert thing.owner == folks["kofi"].person
    assert handover.end(family_group, folks["ada"].person, ["death", "left"]) == 1
    assert thing.owner == folks["ada"].person and Handover.objects.get(id=h.id).status == H.CANCELLED


@pytest.mark.django_db
def test_a_confirmed_death_and_its_correction_drive_it_through_the_life_status_hook(folks, family_group):
    thing = _place(family_group, folks["ada"])
    row = life_status.report(account=folks["kofi"], family_group=family_group, person=folks["ada"].person, kind="deceased", details="Seen")
    assert handover.frozen_state("stand_in", thing) is None  # not confirmed yet
    life_status.confirm(account=folks["esi"], row=row)
    assert handover.frozen_state("stand_in", thing)["cause_label"] == "Its owner has died"
    fix = life_status.report(account=folks["ada"], family_group=family_group, person=Person.objects.get(id=folks["ada"].person_id), kind="alive", details="")
    assert handover.frozen_state("stand_in", thing) is None and fix.status == "confirmed"


@pytest.mark.django_db
def test_leaving_the_family_and_coming_back_through_the_membership_hook(folks, family_group):
    from apps.departments.families import services as fams

    thing = _place(family_group, folks["ada"])
    m = FamilyMembership.objects.get(person=folks["ada"].person, family_group=family_group)
    fams.move_membership(account=folks["nana"], fg=family_group, membership=m, status="inactive", reason="Moved abroad")
    assert handover.frozen_state("stand_in", thing)["cause_label"] == "Its owner has left the family"
    m.refresh_from_db()
    fams.move_membership(account=folks["nana"], fg=family_group, membership=m, status="active")
    assert handover.frozen_state("stand_in", thing) is None


# --- illness and suspension -------------------------------------------------------------------------------------------


@pytest.mark.django_db
def test_a_serious_illness_makes_the_successor_a_caretaker_for_day_to_day_only_until_recovery(folks, family_group):
    thing = _place(family_group, folks["ada"])
    _line(folks, family_group, thing, "kofi", answer="yes")
    h = handover.begin(family_group, folks["ada"].person, "illness")[0]
    assert h.status == H.OFFERED and h.offered_to == folks["kofi"].person  # no 72 hours: someone must run it now
    assert handover.for_account(account=folks["kofi"], family_group=family_group)[0]["caretaker"]
    handover.accept(account=folks["kofi"], handover_id=h.id)
    assert thing.owner == folks["ada"].person  # never a new owner
    assert handover.caretaker_of("stand_in", thing) == folks["kofi"]
    assert handover.frozen_state("stand_in", thing) == {"cause_label": "Its owner is seriously ill", "caretaker_name": "Kofi"}
    assert handover.blocks("stand_in", thing, "edit") is None
    for action in ("delete", "sell", "share", "set_owner", "to_family"):
        assert "day to day" in handover.blocks("stand_in", thing, action)
    handover.advance()
    assert Handover.objects.get(id=h.id).status == H.CARETAKER
    handover.end(family_group, folks["ada"].person, ["illness"])
    assert handover.caretaker_of("stand_in", thing) is None and handover.blocks("stand_in", thing, "delete") is None


@pytest.mark.django_db
def test_a_caretaker_who_can_no_longer_do_it_is_replaced(folks, family_group):
    thing = _place(family_group, folks["ada"])
    _line(folks, family_group, thing, "kofi", "esi", answer="yes")
    h = handover.begin(family_group, folks["ada"].person, "illness")[0]
    handover.accept(account=folks["kofi"], handover_id=h.id)
    folks["kofi"].person.is_deceased = True
    folks["kofi"].person.save()
    handover.advance()
    h.refresh_from_db()
    assert h.status == H.OFFERED and h.offered_to == folks["esi"].person and handover.caretaker_of("stand_in", thing) is None


@pytest.mark.django_db
def test_a_temporary_suspension_only_freezes_it(folks, family_group):
    thing = _place(family_group, folks["ada"])
    _line(folks, family_group, thing, "kofi", answer="yes")
    h = handover.begin(family_group, folks["ada"].person, "suspended")[0]
    h = _go(h.id, starts_at=timezone.now() - 100 * DAY)
    assert h.status == H.WAITING and h.offered_to is None
    assert handover.frozen_state("stand_in", thing)["cause_label"] == "Its owner is suspended for now"
    assert "on hold" in handover.blocks("stand_in", thing, "delete")
    handover.end(family_group, folks["ada"].person, ["suspended"])
    assert handover.frozen_state("stand_in", thing) is None


@pytest.mark.django_db
def test_a_suspension_that_turns_into_a_death_goes_on_as_one(folks, family_group):
    thing = _place(family_group, folks["ada"])
    first = handover.begin(family_group, folks["ada"].person, "suspended")[0]
    again = handover.begin(family_group, folks["ada"].person, "death")[0]
    assert again.id == first.id and again.cause == "death" and again.starts_at > timezone.now() + datetime.timedelta(hours=71)
    assert handover.begin(family_group, folks["ada"].person, "suspended") == []  # nothing new, nothing weaker


@pytest.mark.django_db
def test_a_place_that_is_not_private_or_not_theirs_is_never_frozen(folks, family_group):
    thing = _place(family_group, folks["ada"])
    thing.private = False
    other = _place(family_group, folks["kofi"])
    assert handover.begin(family_group, folks["ada"].person, "death") == []
    assert handover.begin(family_group, folks["ada"].person, "death") == []
    assert handover.frozen_state("stand_in", other) is None


@pytest.mark.django_db
def test_requests_about_a_private_place_pass_to_the_young_person_at_18(folks, family_group):
    from apps.departments.places.models import PlaceRequest

    kid = folks["kid"]
    thing = _place(family_group, kid)
    r = PlaceRequest.objects.create(family_group=family_group, kind="delete", target_type="stand_in", target_id=thing.id, target_name="x", private=True,
                                    requester=folks["esi"], status="done")
    assert handover.advance() == 0
    kid.person.date_of_birth = datetime.date.today() - datetime.timedelta(days=365 * 19)
    kid.person.save()
    assert handover.advance() == 1 and handover.advance() == 0
    r.refresh_from_db()
    assert r.requester == kid
