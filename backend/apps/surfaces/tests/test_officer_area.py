"""Audit batch P5: officers work in the family app; the console reads welfare but never runs it."""
import pytest
from rest_framework.test import APIClient

from apps.departments.governance import proceedings as pr
from apps.departments.governance.tests.test_governance_stage3 import SOON, _proposal, council, people  # noqa: F401
from apps.departments.properties import services as ps
from apps.departments.properties.tests.test_admin_view import _console, _member
from apps.departments.welfare import response as rs
from apps.departments.welfare.tests.test_welfare import _cat


def _api(account, family_group):
    c = APIClient(SERVER_NAME="localhost")
    c.force_authenticate(account)
    c.defaults["HTTP_X_FAMILY_GROUP_ID"] = str(family_group.id)
    return c


@pytest.mark.django_db
def test_the_console_opens_every_emergency_read_only_and_raises_no_case(membership, family_group):
    console = _console(membership.person)
    kofi = _member(family_group, "kofi")
    inc = rs.report_incident(account=kofi, family_group=family_group, kind="medical", priority="low", description="A fall at home")
    assert inc.priority == "low"  
    c = _api(console, family_group)
    assert c.get(f"/api/v1/welfare/incidents/{inc.id}/").status_code == 200
    assert c.post(f"/api/v1/welfare/incidents/{inc.id}/update/", {"text": "From the console"}, format="json").status_code == 403
    assert c.post(f"/api/v1/welfare/incidents/{inc.id}/resolve/", {"confirmation": "Done"}, format="json").status_code == 403
    r = c.post("/api/v1/welfare/cases/", {"category_id": str(_cat()), "summary": "From the console", "urgency": "routine"}, format="json")
    assert r.status_code == 403  
    # A member who isn't involved still can't open it.
    ama = _member(family_group, "ama")
    assert _api(ama, family_group).get(f"/api/v1/welfare/incidents/{inc.id}/").status_code == 403


@pytest.mark.django_db
def test_review_goes_to_someone_else_and_the_submitter_resubmits(membership, family_group):
    console = _console(membership.person)
    kofi = _member(family_group, "kofi")
    plot = ps.propose_property(account=console, family_group=family_group, name="Aburi plot", city="Aburi", property_type="land")
    mine = _api(console, family_group).get(f"/api/v1/properties/{plot.id}/").json()
    assert mine["can_review"] is False  # never the submitter
    ps.review_registration(account=console, prop=ps.propose_property(account=kofi, family_group=family_group, name="Kofi plot"),
                           decision="approve")
    theirs = ps.propose_property(account=kofi, family_group=family_group, name="Another plot", city="Accra", property_type="land")
    assert _api(console, family_group).get(f"/api/v1/properties/{theirs.id}/").json()["can_review"] is True
    ps.review_registration(account=console, prop=theirs, decision="needs_information", note="Add the site plan")
    assert _api(kofi, family_group).get(f"/api/v1/properties/{theirs.id}/").json()["can_resubmit"] is True


@pytest.mark.django_db
def test_a_vote_waits_in_approvals_until_cast(people, council, family_group):
    p = _proposal(people, council)
    pr.open_voting(account=people["chair"], proposal=p, method="simple_majority", closes_at=SOON())
    kofi = _api(people["kofi"], family_group)
    waiting = kofi.get("/api/v1/governance/my-votes/").json()
    assert [w["id"] for w in waiting] == [str(p.id)] and waiting[0]["mine"] is True
    assert _api(people["observer"], family_group).get("/api/v1/governance/my-votes/").json() == []
    assert kofi.post(f"/api/v1/governance/proposals/{p.id}/", {"action": "vote", "choice": "for"}, format="json").status_code == 200
    assert kofi.get("/api/v1/governance/my-votes/").json() == []
