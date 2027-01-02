"""The endpoints, what older phones see on the approvals pages, and what stays private."""

import pytest

from apps.platform.approvals import depth
from apps.platform.approvals.models import ApprovalRequest
from apps.platform.approvals.views import _private_to_others
from apps.platform.family_web import actions

from .. import daily
from .. import requests as pr_
from ..models import PlaceRequest
from .helpers import KIND, Thing, client, console, member, record_calls

S = PlaceRequest.Status
pytestmark = pytest.mark.phones_already_approved


@pytest.fixture
def ppl(family_group):
    return {n: member(n, family_group) for n in ("steward", "kofi", "ama", "esi")}


@pytest.mark.django_db
def test_info_lists_every_text_with_an_example(family_group, ppl):
    rows = client("kofi", family_group).get("/api/v1/places/info/").json()
    assert [r["key"] for r in rows] == ["business_private", "business_family", "property_private", "property_family", "property_business",
                                        "share", "role", "investment", "deal", "deal_private", "deal_family", "deal_split", "deal_money",
                                        "deal_closing", "building_limit", "operated_by"]
    for r in rows:
        assert all(r[k].strip() for k in ("title", "what", "when", "when_not", "example"))
        assert "place" not in (r["what"] + r["when"] + r["when_not"] + r["example"]).lower().replace("property", "")


@pytest.mark.django_db
def test_options_ask_withdraw_through_the_api(family_group, ppl):
    console(ppl["steward"])
    thing = Thing(family_group, ppl["kofi"].person)
    c = client("kofi", family_group)
    opts = c.get(f"/api/v1/places/requests/options/?kind=delete&target_type=fake&target_id={thing.id}").json()
    assert set(opts) == {"allowed", "why_not", "blockers", "adults", "console", "alone", "words"} and opts["allowed"]
    bad = c.post("/api/v1/places/requests/", {"kind": "delete", "target_type": "fake", "target_id": str(thing.id), "reason": "old"}, format="json")
    assert bad.status_code == 400
    ok = c.post("/api/v1/places/requests/", {"kind": "delete", "target_type": "fake", "target_id": str(thing.id), "reason": "old",
                                             "approver_id": str(ppl["ama"].id)}, format="json")
    assert ok.status_code == 201
    brief = ok.json()
    assert set(brief) >= {"id", "kind", "status", "status_label", "note", "approval_id", "by_me", "can_withdraw", "can_resubmit", "decisions"}
    assert brief["status"] == "waiting" and brief["can_withdraw"] and brief["decisions"] == []
    stranger = client("esi", family_group).post(f"/api/v1/places/requests/{brief['id']}/withdraw/")
    assert stranger.status_code == 403
    out = c.post(f"/api/v1/places/requests/{brief['id']}/withdraw/").json()
    assert out["status"] == "withdrawn" and not out["can_withdraw"]


@pytest.mark.django_db
def test_deleted_list_and_restore_through_the_api(family_group, ppl):
    console(ppl["steward"])
    thing = Thing(family_group, ppl["kofi"].person, private=True)
    c = client("kofi", family_group)
    done = c.post("/api/v1/places/requests/", {"kind": "delete", "target_type": "fake", "target_id": str(thing.id), "reason": ""}, format="json")
    assert done.status_code == 201 and done.json()["status"] == "done"
    rows = c.get("/api/v1/places/deleted/").json()
    assert [set(r) for r in rows] == [{"id", "target_type", "name", "deleted_at", "restorable_until"}]
    assert client("ama", family_group).get("/api/v1/places/deleted/").json() == []
    assert client("ama", family_group).post(f"/api/v1/places/deleted/{rows[0]['id']}/restore/").status_code == 403
    assert c.post(f"/api/v1/places/deleted/{rows[0]['id']}/restore/").status_code == 200
    assert not thing.hidden


@pytest.mark.django_db
def test_older_phones_see_the_approval_and_are_refused_answers_it_does_not_take(family_group, ppl):
    record_calls("claim")
    thing = Thing(family_group, ppl["kofi"].person)
    pr = pr_.open_request(actor=ppl["kofi"], family_group=family_group, kind="claim", target_type="fake", record_id=thing.id, name="Thing",
                          approvers=[ppl["ama"]], title="Claim a share", summary="Kofi asks.", decisions=("approve", "reject"))
    ama = client("ama", family_group)
    assert str(pr.approval_id) in [r["id"] for r in ama.get("/api/v1/approvals/queue/").json()]
    detail = ama.get(f"/api/v1/approvals/requests/{pr.approval_id}/").json()
    assert detail["you"]["decisions"] == ["approve", "reject"] and detail["you"]["decide"] is True
    assert detail["record"] == {"type": "fake", "id": str(thing.id), "label": "business", "name": "Thing"}
    assert client("kofi", family_group).get(f"/api/v1/approvals/requests/{pr.approval_id}/").json()["you"]["decisions"] == []
    refused = ama.post(f"/api/v1/approvals/requests/{pr.approval_id}/decide/", {"decision": "conditional", "conditions": ["x"]}, format="json")
    assert refused.status_code == 400 and "isn't available" in str(refused.json()) and "approve it or turn it down" in str(refused.json())
    pr.refresh_from_db()
    assert pr.status == S.WAITING
    ok = ama.post(f"/api/v1/approvals/requests/{pr.approval_id}/decide/", {"decision": "approve"}, format="json")
    assert ok.status_code == 201
    again = ama.post(f"/api/v1/approvals/requests/{pr.approval_id}/decide/", {"decision": "approve"}, format="json")
    assert again.status_code == 400 and "Already decided." in str(again.json())
    pr.refresh_from_db()
    assert pr.status == S.DONE


@pytest.mark.django_db
def test_the_record_is_shown_only_to_someone_who_may_open_it(family_group, ppl):
    c = console(ppl["steward"])
    mine = Thing(family_group, ppl["esi"].person, name="Mine", private=True)
    pr = pr_.open_request(actor=ppl["esi"], family_group=family_group, kind="to_family", target_type="fake", record_id=mine.id, name="Mine",
                          approvers=[ppl["ama"], c], title="Make Mine a family business", summary="Esi asks.", private=True)
    detail = client("ama", family_group).get(f"/api/v1/approvals/requests/{pr.approval_id}/").json()
    assert detail["record"] is None and "Mine" in detail["title"] and detail["you"]["decisions"] == ["approve", "reject"]
    assert client("esi", family_group).get(f"/api/v1/approvals/requests/{pr.approval_id}/").json()["record"]["name"] == "Mine"
    assert client("kofi", family_group).get(f"/api/v1/approvals/requests/{pr.approval_id}/").status_code == 403


@pytest.mark.django_db
def test_a_private_request_is_left_out_of_the_console_lists_unless_it_must_answer(family_group, ppl):
    c = console(ppl["steward"])
    mine = Thing(family_group, ppl["esi"].person, name="Mine", private=True)
    pr = pr_.open_request(actor=ppl["esi"], family_group=family_group, kind="to_family", target_type="fake", record_id=mine.id, name="Mine",
                          approvers=[ppl["ama"]], title="Make Mine a family business", summary="Esi asks.", private=True)
    req = ApprovalRequest.objects.get(pk=pr.approval_id)
    assert _private_to_others(req, c) is True and _private_to_others(req, ppl["ama"]) is False and _private_to_others(req, ppl["esi"]) is False
    exported = depth.export(account=c, family_group=family_group, scope="all", fmt="csv")
    import base64

    text = base64.b64decode(exported["base64"]).decode("utf-8-sig")
    assert "Mine" not in text and "Esi" not in text
    from ..visibility import visible_place_requests

    assert list(visible_place_requests(account=c, family_group=family_group, object_ids=[str(pr.id)])) == []
    assert list(visible_place_requests(account=ppl["ama"], family_group=family_group, object_ids=[str(pr.id)])) == [pr.id]


@pytest.mark.django_db
def test_places_writes_need_the_passkey_on_the_web():
    assert actions.exact_words("POST", "/api/v1/places/requests/") == "Change a business, property or deal"
    assert actions.exact_words("POST", "/api/v1/places/deleted/3f2b8a52-0000-0000-0000-000000000000/restore/")
    assert actions.exact_words("GET", "/api/v1/places/info/") is None


@pytest.mark.django_db
def test_registrations_already_waiting_get_a_request(family_group, ppl):
    from dataclasses import replace

    from .. import registry

    thing = Thing(family_group, ppl["kofi"].person)
    registry.register(replace(KIND, waiting_registrations=lambda: [(thing, ppl["kofi"])]))

    @pr_.approvers_for("register", "fake")
    def _who(request):
        return [ppl["ama"]]

    assert daily.adopt_waiting() == 1
    assert daily.adopt_waiting() == 0  # not twice
    pr = pr_.open_for("fake", thing.id, "register")
    assert pr is not None and pr_.brief(pr, ppl["ama"])["decisions"] == ["approve", "reject", "return"]
