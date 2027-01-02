"""Raising a family property's upkeep limit needs one other adult; lowering it, or a private property, does not."""

from decimal import Decimal

import pytest

from apps.departments.places.models import PlaceRequest
from apps.departments.properties import services as ps
from apps.departments.properties.models import Property
from apps.departments.properties.upkeep_limit import _who_answers, call_off, family_note
from apps.platform.approvals.services import record_decision
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError

from .building_setup import build_family, console, family_house, give, project

pytestmark = pytest.mark.django_db


@pytest.fixture
def w(family_group):
    p = build_family(family_group)
    return {"p": p, "prop": family_house(p, family_group), "fg": family_group}


def _set(w, who, value, **more):
    account = who if not isinstance(who, str) else w["p"][who]
    ps.update_property(account=account, prop=Property.objects.get(pk=w["prop"].pk), changes={"maintenance_limit": value, **more})
    return Property.objects.get(pk=w["prop"].pk).maintenance_limit


def _request():
    return PlaceRequest.objects.get(kind="upkeep_limit", status="waiting")


def test_a_raise_waits_for_another_adult_and_the_rest_is_saved(w):
    assert _set(w, "boss", "50000", city="Tema") == Decimal("1000")
    assert Property.objects.get(pk=w["prop"].pk).city == "Tema"
    req = _request()
    assert "1,000.00" in req.approval.summary and "50,000.00" in req.approval.summary
    assert "boss" not in {a.assignee.username for a in req.approval.assignments.all()}
    give(w["p"], w["prop"], "kofi", ["edit", "view"])
    assert project(w["p"], w["prop"], name="Meanwhile").limit == Decimal("1000")  # no way round it while it waits
    record_decision(request=req.approval, actor=w["p"]["ama"], decision="approve")
    assert Property.objects.get(pk=w["prop"].pk).maintenance_limit == Decimal("50000")


def test_the_one_who_asked_cannot_answer_and_a_no_changes_nothing(w):
    _set(w, "boss", "50000")
    req = _request()
    with pytest.raises((PermissionDeniedError, ValidationPlatformError)):
        record_decision(request=req.approval, actor=w["p"]["boss"], decision="approve")
    record_decision(request=req.approval, actor=w["p"]["ama"], decision="reject", reason="Too much")
    assert Property.objects.get(pk=w["prop"].pk).maintenance_limit == Decimal("1000")


def test_the_console_asks_the_family_too(w):
    assert _set(w, console(w["p"]["boss"]), "50000") == Decimal("1000")
    assert _request()


def test_saving_the_form_again_neither_asks_twice_nor_drops_the_request(w):
    _set(w, "boss", "50000")
    assert _set(w, "boss", "1000.00", city="Accra") == Decimal("1000")
    assert _request()


def test_lowering_is_free_and_drops_a_raise_still_waiting(w):
    _set(w, "boss", "50000")
    assert _set(w, "boss", "500") == Decimal("500")
    assert not PlaceRequest.objects.filter(kind="upkeep_limit", status="waiting").exists()


def test_a_private_property_asks_nobody(w):
    w["prop"] = ps.propose_property(account=w["p"]["kofi"], family_group=w["fg"], name="My flat", ownership_choice="private")
    assert _set(w, "kofi", "50000") == Decimal("50000")
    assert not PlaceRequest.objects.filter(kind="upkeep_limit").exists()


def test_an_edit_from_an_old_copy_never_puts_an_old_limit_back(w):
    old = Property.objects.get(pk=w["prop"].pk)
    Property.objects.filter(pk=old.pk).update(maintenance_limit=Decimal("200"))
    ps.update_property(account=w["p"]["boss"], prop=old, changes={"city": "Tema"})
    now = Property.objects.get(pk=old.pk)
    assert (now.city, now.maintenance_limit) == ("Tema", Decimal("200"))


def test_asking_for_a_different_figure_replaces_the_first_request(w):
    _set(w, "boss", "50000")
    first = _request()
    _set(w, "boss", "50000")
    assert _request().id == first.id
    _set(w, "boss", "20000")
    assert _request().id != first.id and _request().details["limit"] == "20000.00"


@pytest.mark.parametrize("change", [{"ownership": "individual"}, {"status": "disposed"}])
def test_a_yes_does_not_count_once_the_property_is_private_or_sold(w, change):
    _set(w, "boss", "50000")
    req = _request()
    more = {"owner_person": w["p"]["kofi"].person} if "ownership" in change else {}
    Property.objects.filter(pk=w["prop"].pk).update(**change, **more)
    record_decision(request=req.approval, actor=w["p"]["ama"], decision="approve")
    assert PlaceRequest.objects.get(pk=req.pk).status != "done"
    assert Property.objects.get(pk=w["prop"].pk).maintenance_limit == Decimal("1000")
    if more:
        assert _who_answers(req) == []  # nobody new is shown it


def test_going_private_calls_off_raises_still_waiting(w):
    _set(w, "boss", "50000")
    call_off(w["prop"], "The property was made private.")
    assert not PlaceRequest.objects.filter(kind="upkeep_limit", status="waiting").exists()


def test_a_yes_does_not_count_when_the_asker_lost_the_right(w, monkeypatch):
    _set(w, "boss", "50000")
    monkeypatch.setattr("apps.departments.properties.upkeep_limit.actions_for", lambda a, p: {"basic"})
    record_decision(request=_request().approval, actor=w["p"]["ama"], decision="approve")
    assert PlaceRequest.objects.get(kind="upkeep_limit").status != "done"
    assert Property.objects.get(pk=w["prop"].pk).maintenance_limit == Decimal("1000")


@pytest.mark.parametrize("bad", ["NaN", "Infinity", "10000000000000", "-1", ""])
def test_a_limit_that_is_no_amount_is_refused(w, bad):
    with pytest.raises(ValidationPlatformError):
        _set(w, "boss", bad)


def test_the_request_to_make_it_a_family_one_says_the_limit(w):
    assert "1,000.00" in family_note(w["prop"])
