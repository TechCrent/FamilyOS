"""The successor and handover routes, through the real views."""

import pytest
from django.utils import timezone

from apps.departments.places import handover

from apps.departments.finance.tests.test_finance_phase2 import _client

from .test_handover import HOURS, _go, _place, stand_in  # noqa: F401


@pytest.mark.django_db
def test_naming_answering_and_accepting_over_http(people, family_group):
    folks = people
    thing = _place(family_group, folks["ada"])
    ada, kofi = _client("ada", family_group), _client("kofi", family_group)
    r = ada.put("/api/v1/places/successors/", {"target_type": "stand_in", "target_id": str(thing.id), "person_ids": [str(folks["kofi"].person_id)]}, format="json")
    assert r.status_code == 200, r.content
    assert [x["name"] for x in r.json()["rows"]] == ["Kofi"] and r.json()["for_all"] is False and r.json()["choices"]
    asked = kofi.get("/api/v1/places/successors/asked/").json()
    assert asked[0]["owner"] == "Ada"
    assert kofi.post(f"/api/v1/places/successors/{asked[0]['id']}/answer/", {"yes": True}, format="json").json()["answer"] == "yes"
    assert ada.get("/api/v1/places/successors/", {"target_type": "stand_in", "target_id": str(thing.id)}).json()["rows"][0]["answer_label"] == "Agreed"
    assert kofi.get("/api/v1/places/successors/", {"target_type": "stand_in", "target_id": str(thing.id)}).status_code == 403
    h = handover.begin(family_group, folks["ada"].person, "death")[0]
    _go(h.id, starts_at=timezone.now() - HOURS)
    offered = kofi.get("/api/v1/places/handovers/").json()
    assert offered[0]["status"] == "offered" and offered[0]["name"] == "Stand-in" and offered[0]["caretaker"] is False
    assert ada.get("/api/v1/places/handovers/").json() == []
    done = kofi.post(f"/api/v1/places/handovers/{offered[0]['id']}/accept/", {}, format="json")
    assert done.status_code == 200 and done.json()["status"] == "done"
    assert kofi.post(f"/api/v1/places/handovers/{offered[0]['id']}/frobnicate/", {}, format="json").status_code == 400
