"""Building work: projects, stages, and the limit on what the whole project is agreed for."""

import pytest

from apps.departments.places import requests as pr
from apps.departments.places.models import PlaceRequest
from apps.departments.properties import building as b
from apps.departments.properties import parts
from apps.departments.properties import services as ps
from apps.departments.properties.models_building import BuildCost
from apps.platform.approvals.services import record_decision
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.platform.notifications.models import Notification

from .building_setup import agreed_cost, build_family, console, cost, family_house, give, project, stage

pytestmark = pytest.mark.django_db


@pytest.fixture
def w(family_group):
    p = build_family(family_group)
    prop = family_house(p, family_group)
    give(p, prop, "kofi", ["edit", "view"])
    proj = project(p, prop)  # the limit is the property's own: 1000
    return {"p": p, "prop": prop, "proj": proj, "st": stage(p, prop, proj), "fg": family_group}


def _answer(req, who, decision="approve"):
    return record_decision(request=req.approval, actor=who, decision=decision)


def test_a_cost_under_the_limit_is_agreed_at_once_and_one_over_waits_for_another_adult(w):
    p, prop, st = w["p"], w["prop"], w["st"]
    small = cost(p, prop, st, amount="400")
    assert small.status == "agreed" and small.over_limit is False and not PlaceRequest.objects.filter(kind__in=("build_cost", "build_limit")).exists()
    big = cost(p, prop, st, amount="500", contractor_name="Yaw Builders")  # 900 in all
    assert big.status == "agreed"
    over = cost(p, prop, st, amount="1500", contractor_name="Ama Roofing")
    assert over.status == "waiting" and over.over_limit
    req = PlaceRequest.objects.get(kind="build_cost", target_id=over.id)
    assert req.requester_id == p["kofi"].id and req.status == "waiting"
    asked = {a.assignee.username for a in req.approval.assignments.all()}
    assert "kofi" not in asked and {"ama", "esi", "yaw", "boss"} <= asked  # any other adult; never the one who proposed it
    # the person asked reads what it is, with no access to the property or its book
    assert all(x in req.approval.summary for x in ("New wing", "Foundation", "Ama Roofing", "1,500.00", "1,000.00", "Digging"))


def test_splitting_one_job_over_stages_and_contractors_is_caught(w):
    p, prop, proj, st = w["p"], w["prop"], w["proj"], w["st"]
    roof = stage(p, prop, proj, name="Roof")
    assert cost(p, prop, st, amount="500").status == "agreed"
    assert cost(p, prop, roof, amount="500", contractor_name="Someone Else").status == "agreed"  # 1000: at the limit, not over it
    third = cost(p, prop, roof, amount="1", contractor_name="")
    assert third.status == "waiting"
    summary = PlaceRequest.objects.get(target_id=third.id).approval.summary
    assert "whole project" in summary and "1,001.00" in summary and "1,000.00" in summary


def test_another_projects_costs_are_its_own(w):
    p, prop, st = w["p"], w["prop"], w["st"]
    agreed_cost(p, prop, st, amount="900")
    gate = project(p, prop, name="Gate")
    assert cost(p, prop, stage(p, prop, gate), amount="900").status == "agreed"


def test_raising_the_limit_once_stops_the_asking(w):
    p, prop, proj, st = w["p"], w["prop"], w["proj"], w["st"]
    agreed_cost(p, prop, st, amount="1000")
    assert cost(p, prop, st, amount="10").status == "waiting"
    _, asked = b.update_project(account=p["boss"], prop=prop, project=proj, d={"limit": "20000"})
    _answer(asked, p["ama"])
    assert [cost(p, prop, st, amount="3000", contractor_name=n).status for n in ("A", "B", "C")] == ["agreed"] * 3


def test_withdrawn_or_turned_down_costs_do_not_count(w):
    p, prop, st = w["p"], w["prop"], w["st"]
    a = cost(p, prop, st, amount="600", contractor_name="")
    second = cost(p, prop, st, amount="600", contractor_name="")
    assert second.status == "waiting"
    record_decision(request=PlaceRequest.objects.get(target_id=second.id).approval, actor=p["ama"], decision="reject", reason="No")
    assert cost(p, prop, st, amount="400").status == "agreed"
    b.withdraw_cost(account=p["kofi"], prop=prop, cost=a)
    assert BuildCost.objects.get(pk=a.id).status == "withdrawn"
    assert cost(p, prop, st, amount="600").status == "agreed"


def test_the_others_who_run_the_property_hear_of_a_new_project(w):
    p, prop = w["p"], w["prop"]
    Notification.objects.all().delete()
    project(p, prop, name="Second wing")
    told = Notification.objects.filter(title__contains="Second wing")
    assert {n.recipient_id for n in told} >= {p["boss"].id} and p["kofi"].id not in {n.recipient_id for n in told}


def test_a_closed_cost_still_counts_towards_the_limit(w):
    p, prop, st = w["p"], w["prop"], w["st"]
    a = agreed_cost(p, prop, st, amount="900")
    b.close_cost(account=p["kofi"], prop=prop, cost=a)
    assert cost(p, prop, st, amount="200").status == "waiting"


def test_another_adult_agrees_it_and_the_proposer_never_can(w):
    p, prop, st = w["p"], w["prop"], w["st"]
    over = cost(p, prop, st, amount="1500")
    req = PlaceRequest.objects.get(target_id=over.id)
    with pytest.raises((PermissionDeniedError, ValidationPlatformError)):
        _answer(req, p["kofi"])
    assert BuildCost.objects.get(pk=over.id).status == "waiting"
    _answer(req, p["ama"])
    over.refresh_from_db()
    assert over.status == "agreed" and over.agreed_by_id == p["ama"].id
    assert Notification.objects.filter(recipient=p["kofi"], title__icontains="agreed").exists()


def test_two_people_agreeing_at_the_same_moment_agree_it_once(w):
    p, prop, st = w["p"], w["prop"], w["st"]
    over = cost(p, prop, st, amount="1500")
    req = PlaceRequest.objects.get(target_id=over.id)
    _answer(req, p["ama"])
    try:
        _answer(req, p["esi"])
    except (PermissionDeniedError, ValidationPlatformError):
        pass
    over.refresh_from_db()
    assert over.status == "agreed" and over.agreed_by_id == p["ama"].id
    assert PlaceRequest.objects.filter(target_id=over.id, kind="build_cost", status="done").count() == 1
    # the handler itself refuses a second yes
    with pytest.raises(ValidationPlatformError, match="waiting"):
        pr.handler_for("build_cost", "property_cost")(req, "approve", p["esi"], "")


def test_a_turned_down_cost_pays_nothing_and_says_why(w):
    p, prop, st = w["p"], w["prop"], w["st"]
    over = cost(p, prop, st, amount="1500")
    req = PlaceRequest.objects.get(target_id=over.id)
    record_decision(request=req.approval, actor=p["ama"], decision="reject", reason="Too dear")
    over.refresh_from_db()
    assert over.status == "refused" and "Too dear" in over.reason


def test_the_proposer_cannot_approve_from_the_console(w, family_group):
    p, prop, st = w["p"], w["prop"], w["st"]
    con = console(p["kofi"])  # the console is held by the one who proposes
    over = cost(p, prop, st, amount="1500")
    req = PlaceRequest.objects.get(target_id=over.id)
    asked = {a.assignee.id for a in req.approval.assignments.all()}
    assert con.id not in asked and p["kofi"].id not in asked
    with pytest.raises((PermissionDeniedError, ValidationPlatformError)):
        _answer(req, con)
    assert BuildCost.objects.get(pk=over.id).status == "waiting"


def test_a_cost_proposed_from_the_console_is_answered_by_a_member_not_by_the_console_holder(family_group):
    p = build_family(family_group, others=("kofi", "ama"))
    prop = family_house(p, family_group)
    proj = project(p, prop, who="boss")
    st = stage(p, prop, proj, who="boss")
    con = console(p["ama"])  # ama holds the console
    p["con"] = con
    over = cost(p, prop, st, who="con", amount="1500")
    req = PlaceRequest.objects.get(target_id=over.id)
    asked = {a.assignee.id for a in req.approval.assignments.all()}
    assert p["ama"].id not in asked and con.id not in asked  # the same person, twice
    assert {p["boss"].id, p["kofi"].id} <= asked


def test_a_family_with_one_adult_is_never_stuck(family_group):
    p = build_family(family_group, others=())
    prop = ps.propose_property(account=p["boss"], family_group=family_group, name="Plot", city="Accra", ownership="collective")
    prop.review_status = "approved"
    prop.save(update_fields=["review_status"])
    proj, st = project(p, prop, who="boss"), None
    st = stage(p, prop, proj, who="boss")
    big = cost(p, prop, st, who="boss", amount="5000")
    assert big.status == "agreed" and "no other adult" in big.reason and not PlaceRequest.objects.filter(kind__in=("build_cost", "build_limit")).exists()


def test_the_console_is_asked_when_no_other_adult_is_left_and_the_contractors_own_login_never_answers(family_group):
    p = build_family(family_group, others=("kofi",))
    prop = family_house(p, family_group)
    row = ps.register_contractor(account=p["boss"], family_group=family_group, name="Kofi Build", trade="mason", username="kofi")
    con = console(p["boss"])
    p["con"] = con
    proj = project(p, prop, who="boss")
    st = stage(p, prop, proj, who="boss")
    # boss proposes, the only other adult is the contractor himself, and the console is boss's own. Naming the one person who could
    # say no as the contractor never takes the second yes away.
    with pytest.raises(ValidationPlatformError, match="is its contractor"):
        cost(p, prop, st, who="boss", amount="5000", contractor_id=str(row.id))
    assert not BuildCost.objects.exists()
    # boss proposes for someone else; kofi is the other adult and may answer
    c2 = cost(p, prop, st, who="boss", amount="5000", contractor_name="Other Man")
    req = PlaceRequest.objects.get(target_id=c2.id)
    assert {a.assignee.username for a in req.approval.assignments.all()} >= {"kofi"}


def test_raising_the_limit_needs_one_other_adult_and_lowering_is_free(w):
    p, prop, proj, st = w["p"], w["prop"], w["proj"], w["st"]
    with pytest.raises(PermissionDeniedError):
        b.update_project(account=p["kofi"], prop=prop, project=proj, d={"limit": "5000"})  # only the owner's authority raises it
    proj2, asked = b.update_project(account=p["boss"], prop=prop, project=proj, d={"limit": "5000"})
    assert asked is not None and asked.kind == "build_limit" and proj2.limit == 1000  # not raised yet
    assert cost(p, prop, st, amount="3000").status == "waiting"  # the old limit still rules
    _answer(asked, p["ama"])
    proj.refresh_from_db()
    assert str(proj.limit) == "5000.00"
    assert cost(p, prop, st, amount="2000", contractor_name="Other").status == "agreed"
    # the owner can't answer their own request, and lowering is at once
    proj3, none = b.update_project(account=p["kofi"], prop=prop, project=proj, d={"limit": "100"})
    assert none is None and str(proj3.limit) == "100.00"


def test_a_pending_raise_is_dropped_when_the_limit_is_lowered(w):
    p, prop, proj = w["p"], w["prop"], w["proj"]
    _, asked = b.update_project(account=p["boss"], prop=prop, project=proj, d={"limit": "9000"})
    b.update_project(account=p["boss"], prop=prop, project=proj, d={"limit": "500"})
    asked.refresh_from_db()
    assert asked.status == "withdrawn"


def test_only_the_owners_authority_sets_the_limit_when_the_project_is_made(w):
    p, prop = w["p"], w["prop"]
    with pytest.raises(PermissionDeniedError, match="owner"):
        project(p, prop, name="Other", limit="50000")
    assert str(project(p, prop, who="boss", name="Tight", limit="400").limit) == "400.00"
    mine = project(p, prop, who="boss", name="Mine", limit="50000")
    mine.refresh_from_db()
    assert str(mine.limit) == "1000.00", "a new project is no way round the second yes"
    asked = PlaceRequest.objects.get(target_type="property_build", target_id=mine.id)
    assert asked.status == "waiting" and asked.kind == "build_limit"
    assert str(project(p, prop, name="Default").limit) == "1000.00"


def test_the_proposer_withdraws_a_waiting_cost_and_its_request_closes(w):
    p, prop, st = w["p"], w["prop"], w["st"]
    over = cost(p, prop, st, amount="1500")
    b.withdraw_cost(account=p["kofi"], prop=prop, cost=over)
    over.refresh_from_db()
    assert over.status == "withdrawn"
    assert PlaceRequest.objects.get(target_id=over.id).status == "withdrawn"
    with pytest.raises(PermissionDeniedError):
        b.withdraw_cost(account=p["ama"], prop=prop, cost=cost(p, prop, st, amount="10"))  # not theirs, and no access


def test_changing_an_amount_is_withdraw_and_propose_again_with_the_limit_checked_again(w):
    p, prop, st = w["p"], w["prop"], w["st"]
    a = agreed_cost(p, prop, st, amount="900")
    b.withdraw_cost(account=p["kofi"], prop=prop, cost=a)
    assert cost(p, prop, st, amount="1100").status == "waiting"


def test_a_project_that_is_stopped_takes_no_more_costs_and_waiting_ones_block_finishing(w):
    p, prop, proj, st = w["p"], w["prop"], w["proj"], w["st"]
    cost(p, prop, st, amount="1500")
    with pytest.raises(ValidationPlatformError, match="waiting"):
        b.update_project(account=p["kofi"], prop=prop, project=proj, d={"status": "stopped"})
    b.update_project(account=p["kofi"], prop=prop, project=proj, d={"status": "going"})
    for c in BuildCost.objects.filter(status="waiting"):
        b.withdraw_cost(account=p["kofi"], prop=prop, cost=c)
    b.update_project(account=p["kofi"], prop=prop, project=proj, d={"status": "stopped"})
    with pytest.raises(ValidationPlatformError, match="stopped"):
        cost(p, prop, st, amount="10")


def test_a_part_holds_while_building_work_is_planned_there(w, family_group):
    p, prop = w["p"], w["prop"]
    wing = parts.add(account=p["boss"], prop=prop, name="East wing", component_type="building")
    room = parts.add(account=p["boss"], prop=prop, name="Room 1", component_type="room", parent_id=wing.id)
    project(p, prop, name="Wing works", component_id=str(wing.id))
    with pytest.raises(ValidationPlatformError, match="Building work"):
        parts.close(account=p["boss"], prop=prop, component=wing)
    parts.close(account=p["boss"], prop=prop, component=room)  # work in the wing doesn't hold a room inside it
    other = parts.add(account=p["boss"], prop=prop, name="West wing", component_type="building")
    parts.close(account=p["boss"], prop=prop, component=other)  # no work there


def test_what_the_family_was_asked_is_called_off_when_the_property_goes_private(w):
    c = cost(w["p"], w["prop"], w["st"], amount="5000")
    b.call_off(w["prop"], "The property was made private.")
    c.refresh_from_db()
    assert c.status == "withdrawn" and not PlaceRequest.objects.filter(target_id=c.id, status="waiting").exists()


def test_making_a_property_a_family_one_says_what_its_building_limits_are(w):
    assert "New wing" in b.family_note(w["prop"]) and "1,000.00" in b.family_note(w["prop"])


def test_a_raise_by_someone_who_lost_the_owners_authority_is_not_given(w):
    p, prop = w["p"], w["prop"]
    _, req = b.update_project(account=p["boss"], prop=prop, project=w["proj"], d={"limit": "9000"})
    req.requester = p["kofi"]  # plans the work, but does not decide for the property
    req.save(update_fields=["requester"])
    with pytest.raises(ValidationPlatformError, match="can't change this limit"):
        b._limit_answered(req, "approve", p["ama"], "")


def test_someone_who_may_not_see_payments_is_not_told_what_is_left(w):
    from apps.departments.properties import building_money as bm

    c = agreed_cost(w["p"], w["prop"], w["st"], amount="800")
    with pytest.raises(ValidationPlatformError) as said:
        bm.pay_cost(account=w["p"]["kofi"], prop=w["prop"], cost=c, d={"amount": "900"})
    assert "800" not in str(said.value)
