"""Batch 8 workflows: written templates, steps in order or side by side,
a step that waits on an approval, stop on refusal, cancel with a reason, restricted steps."""

import pytest

from apps.departments.finance import services as fin
from apps.departments.finance.tests.test_finance_phase2 import _client, fund, people  # noqa: F401  (fixtures)
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.platform.notifications.models import Notification
from apps.platform.workflows import services as wf
from apps.platform.workflows.models import WorkflowInstance, WorkflowStep

S = WorkflowStep.Status


def _linked(people, entity, who="kofi"):
    from apps.departments.finance.models import FinancialAccessGrant

    fin.grant_access(account=people["ama"], entity=entity, grantee=people[who], level=FinancialAccessGrant.AccessLevel.MEMBER)


def _status(w):
    return {s["key"]: s["status"] for s in wf.present(w.created_by, w)["steps"]}


@pytest.mark.django_db
def test_steps_follow_their_order_and_side_by_side_steps_are_ready_together(family_group, people):
    kofi = people["kofi"]
    w = wf.start(account=kofi, family_group=family_group, template="family_event", title="Grandma's 80th")
    assert _status(w) == {"event": "ready", "tasks": "waiting", "money": "waiting", "announce": "waiting"}
    with pytest.raises(ValidationPlatformError):
        wf.complete(account=kofi, w=w, key="tasks")  # earlier steps first
    wf.complete(account=kofi, w=w, key="event", note="Sat 12 Dec")
    assert _status(w) == {"event": "done", "tasks": "ready", "money": "ready", "announce": "ready"}
    with pytest.raises(ValidationPlatformError):
        wf.complete(account=kofi, w=w, key="money")  # a gated step is done by its approval, not by a tap


@pytest.mark.django_db
def test_a_gated_step_waits_for_approval_and_a_refusal_stops_the_workflow(family_group, people, fund):
    entity, _ = fund
    kofi, esi = people["kofi"], people["esi"]
    w = wf.start(account=kofi, family_group=family_group, template="family_event")
    wf.complete(account=kofi, w=w, key="event")
    _linked(people, entity)
    req = fin.request_money(actor=kofi, entity=entity, amount="300", description="Food for the party")
    assert [c["id"] for c in wf.candidates(account=kofi, w=w, key="money")] == [str(req.id)]
    with pytest.raises((ValidationPlatformError, PermissionDeniedError)):
        wf.link(account=esi, w=w, key="money", linked_id=str(req.id))  # not hers to link (she isn't in it)
    wf.link(account=kofi, w=w, key="money", linked_id=str(req.id))
    assert _status(w)["money"] == "waiting_approval"
    fin.decide_request(actor=esi, req=req, decision="reject", reason="Not this month")
    w.refresh_from_db()
    assert _status(w)["money"] == "refused"
    w.refresh_from_db()
    assert w.status == WorkflowInstance.Status.STOPPED
    assert Notification.objects.filter(recipient=kofi, title__startswith="Stopped:").exists()
    with pytest.raises(ValidationPlatformError):
        wf.complete(account=kofi, w=w, key="tasks")  # nothing carries on silently


@pytest.mark.django_db
def test_an_approved_request_completes_its_step(family_group, people, fund):
    entity, _ = fund
    kofi, esi = people["kofi"], people["esi"]
    w = wf.start(account=kofi, family_group=family_group, template="family_event")
    wf.complete(account=kofi, w=w, key="event")
    _linked(people, entity)
    req = fin.request_money(actor=kofi, entity=entity, amount="300", description="Food")
    wf.link(account=kofi, w=w, key="money", linked_id=str(req.id))
    fin.decide_request(actor=esi, req=req, decision="approve")
    assert _status(w)["money"] == "done"


@pytest.mark.django_db
def test_an_event_that_needs_no_money_can_finish(family_group, people):
    kofi = people["kofi"]
    w = wf.start(account=kofi, family_group=family_group, template="family_event")
    with pytest.raises(ValidationPlatformError):
        wf.skip(account=kofi, w=w, key="money")  # earlier steps first
    wf.complete(account=kofi, w=w, key="event")
    with pytest.raises(ValidationPlatformError):
        wf.skip(account=kofi, w=w, key="tasks")  # only a step that may not be needed
    r = _client("kofi", family_group).post(f"/api/v1/workflows/runs/{w.id}/steps/money/skip/", {}, format="json")
    step = next(s for s in r.json()["steps"] if s["key"] == "money")
    assert step["status"] == "skipped" and step["status_label"] == "Not needed" and step["optional"] and r.json()["done"] == 2
    with pytest.raises(ValidationPlatformError):
        wf.skip(account=kofi, w=w, key="money")
    wf.complete(account=kofi, w=w, key="tasks")
    wf.complete(account=kofi, w=w, key="announce")
    w.refresh_from_db()
    assert w.status == WorkflowInstance.Status.DONE


@pytest.mark.django_db
def test_where_the_money_is_the_point_it_cant_be_left_out(family_group, people):
    kofi = people["kofi"]
    w = wf.start(account=kofi, family_group=family_group, template="property_maintenance")
    for key in ("report", "quote"):
        wf.complete(account=kofi, w=w, key=key)
    with pytest.raises(ValidationPlatformError):
        wf.skip(account=kofi, w=w, key="money")


@pytest.mark.django_db
def test_a_step_waiting_for_its_request_cant_be_left_out(family_group, people, fund):
    entity, _ = fund
    kofi = people["kofi"]
    w = wf.start(account=kofi, family_group=family_group, template="family_event")
    wf.complete(account=kofi, w=w, key="event")
    _linked(people, entity)
    req = fin.request_money(actor=kofi, entity=entity, amount="300", description="Food")
    wf.link(account=kofi, w=w, key="money", linked_id=str(req.id))
    with pytest.raises(ValidationPlatformError):
        wf.skip(account=kofi, w=w, key="money")


@pytest.mark.django_db
def test_cancelling_needs_a_reason_and_lists_what_was_done(family_group, people):
    kofi = people["kofi"]
    w = wf.start(account=kofi, family_group=family_group, template="welcome_household")
    wf.complete(account=kofi, w=w, key="household")
    with pytest.raises(ValidationPlatformError):
        wf.cancel(account=kofi, w=w, reason=" ")
    done = wf.cancel(account=kofi, w=w, reason="They moved abroad")
    assert done == ["Create the household"]
    w.refresh_from_db()
    assert w.status == WorkflowInstance.Status.CANCELLED and set(_status(w).values()) == {"done", "cancelled"}


@pytest.mark.django_db
def test_only_the_people_in_it_see_it_and_others_records_show_as_restricted(family_group, people, fund):
    entity, _ = fund
    kofi, nana, ama = people["kofi"], people["nana"], people["ama"]
    w = wf.start(account=kofi, family_group=family_group, template="family_event", participants=["nana"])
    with pytest.raises(PermissionDeniedError):
        wf.get(account=people["yaw"], family_group=family_group, workflow_id=w.id)
    assert wf.get(account=nana, family_group=family_group, workflow_id=w.id).id == w.id
    wf.complete(account=kofi, w=w, key="event")
    _linked(people, entity)
    req = fin.request_money(actor=kofi, entity=entity, amount="300", description="Food")
    wf.link(account=kofi, w=w, key="money", linked_id=str(req.id))
    seen_by_nana = {s["key"]: s for s in wf.present(nana, w)["steps"]}
    seen_by_kofi = {s["key"]: s for s in wf.present(kofi, w)["steps"]}
    if not fin.access_of(nana, entity).summary:
        assert seen_by_nana["money"]["restricted"] and seen_by_nana["money"]["title"] == "Restricted step"
    assert not seen_by_kofi["money"]["restricted"] or not fin.access_of(kofi, entity).summary
    assert ama  # the fund's manager is not in this workflow and does not see it
    with pytest.raises(PermissionDeniedError):
        wf.get(account=ama, family_group=family_group, workflow_id=w.id)


@pytest.mark.django_db
def test_the_api_starts_lists_and_completes(family_group, people):
    app = _client("kofi", family_group)
    assert len(app.get("/api/v1/workflows/templates/").json()) == 4
    r = app.post("/api/v1/workflows/runs/", {"template": "property_maintenance"}, format="json")
    assert r.status_code == 201, r.content
    wid = r.json()["id"]
    r = app.post(f"/api/v1/workflows/runs/{wid}/steps/report/done/", {"note": "Roof leak"}, format="json")
    assert r.status_code == 200 and r.json()["done"] == 1
    assert [x["id"] for x in app.get("/api/v1/workflows/runs/").json()] == [wid]
    assert _client("yaw", family_group).get(f"/api/v1/workflows/runs/{wid}/").status_code in (403, 404)


@pytest.mark.django_db
def test_the_people_chosen_at_the_start_are_told_once_and_can_open_it(family_group, people):
    kofi, esi, ama = people["kofi"], people["esi"], people["ama"]
    w = wf.start(account=kofi, family_group=family_group, template="family_event", participants=["esi", "esi", "kofi"])
    assert wf.may_see(esi, w) and w.metadata["participants"] == [str(esi.id)]  # once each, and never the starter
    title = "added you to"
    assert Notification.objects.filter(recipient=esi, title__contains=title).count() == 1
    assert not Notification.objects.filter(recipient__in=[kofi, ama], title__contains=title).exists()
    assert len(wf.present(esi, w)["people"]) == 1
    assert wf.present(kofi, wf.start(account=kofi, family_group=family_group, template="family_event"))["people"] == []


@pytest.mark.django_db
def test_people_must_be_a_list_of_family_members(family_group, people):
    for wrong in ("esi", ["nobody-here"], [{"id": 1}]):
        with pytest.raises(ValidationPlatformError):
            wf.start(account=people["kofi"], family_group=family_group, template="family_event", participants=wrong)
    assert not WorkflowInstance.objects.filter(family_group=family_group).exists()


@pytest.mark.django_db
def test_the_console_is_never_added(family_group, people, monkeypatch):
    monkeypatch.setattr("apps.surfaces.console.is_console_office", lambda a: a.username == "esi")
    with pytest.raises(ValidationPlatformError):
        wf.start(account=people["kofi"], family_group=family_group, template="family_event", participants=["esi"])
