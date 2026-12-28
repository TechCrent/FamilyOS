"""D14 Phase 2: proposals and voting, secret ballots, conflicts, resolutions,
meetings and minutes, elections (spec §5.2, §7-§9, §12; rules 2, 7-10, 18)."""

import datetime

import pytest
from django.test import RequestFactory
from django.utils import timezone
from rest_framework.test import APIClient

from apps.platform.authn.services import login_with_password
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.departments.governance import proceedings as pr
from apps.departments.governance import services as gov
from apps.departments.governance.models import Appointment, Ballot, VoteRecord

PASSWORD = "CorrectHorseBattery1!"
SOON = lambda: timezone.now() + datetime.timedelta(days=3)  # noqa: E731


def _member(username, family_group):
    from apps.departments.families.models import FamilyMembership
    from apps.platform.identity.models import Person, UserAccount

    person = Person.objects.create(legal_name=username.title(), date_of_birth=datetime.date(1970, 1, 1))
    account = UserAccount.objects.create_user(username=username, password=PASSWORD, person=person)
    FamilyMembership.objects.create(family_group=family_group, person=person, status=FamilyMembership.MembershipStatus.ACTIVE)
    return account


def _grant(account, family_group, *codes):
    from apps.platform.authz.models import Permission, Role, RoleAssignment

    role = Role.objects.create(family_group=family_group, code=f"r-{account.username}", name="r", department="D14")
    for code in codes:
        role.permissions.add(Permission.objects.get_or_create(code=code, defaults={"name": code, "department": "D14"})[0])
    RoleAssignment.objects.create(account=account, family_group=family_group, role=role)


def _client(username, family_group):
    request = RequestFactory().post("/api/v1/auth/login/")
    request.request_id = "t"
    request.META["REMOTE_ADDR"] = "127.0.0.1"
    _, token = login_with_password(request=request, username=username, password=PASSWORD,
                                   device_fingerprint=f"{username}-d", family_group_id=str(family_group.id))
    c = APIClient()
    c.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
    c.defaults["HTTP_X_FAMILY_GROUP_ID"] = str(family_group.id)
    return c


@pytest.fixture
def people(family_group):
    p = {n: _member(n, family_group) for n in ("admin", "chair", "kofi", "esi", "yaw", "observer", "outsider_member")}
    _grant(p["admin"], family_group, gov.PERM_ADMIN)
    return p


@pytest.fixture
def council(people, family_group):
    body = gov.create_body(account=people["admin"], family_group=family_group,
                           data={"name": "Family Council", "kind": "family_council", "purpose": "Steer", "jurisdiction": "Family policy"})
    for name, role in (("chair", "chair"), ("kofi", "voting_member"), ("esi", "voting_member"), ("yaw", "voting_member"),
                       ("observer", "observer")):
        gov.add_body_member(account=people["admin"], body=body, person=people[name].person, role=role, basis="Elected 2026")
    return body


def _proposal(people, council, **kw):
    data = {"title": "Build a family house", "purpose": "A place for gatherings", "proposed_action": "Buy land in Aburi"}
    data.update(kw)
    return pr.create_proposal(account=people["kofi"], body=council, data=data)


def _vote(people, p, **choices):
    out = {}
    for name, choice in choices.items():
        out[name] = pr.cast_vote(account=people[name], proposal=p, choice=choice)
    p.refresh_from_db()
    return out


# --- voting rules ------------------------------------------------------------------------------


@pytest.mark.django_db
def test_only_voting_members_vote_and_the_rules_are_frozen(people, council):
    p = _proposal(people, council)
    with pytest.raises(PermissionDeniedError):
        pr.open_voting(account=people["kofi"], proposal=p, method="simple_majority", closes_at=SOON())  # not an officer
    pr.open_voting(account=people["chair"], proposal=p, method="simple_majority", closes_at=SOON(), quorum_percent=50)
    assert len(p.electorate) == 4  # chair + 3 voting members; the observer has no vote (rule 2)
    with pytest.raises(PermissionDeniedError):
        pr.cast_vote(account=people["observer"], proposal=p, choice="for")
    with pytest.raises(PermissionDeniedError):
        pr.cast_vote(account=people["outsider_member"], proposal=p, choice="for")
    # Someone joining the council now doesn't join this vote (rule 8).
    newcomer = _member("newcomer", council.family_group)
    gov.add_body_member(account=people["admin"], body=council, person=newcomer.person, role="voting_member", basis="Co-opted")
    with pytest.raises(PermissionDeniedError):
        pr.cast_vote(account=newcomer, proposal=p, choice="for")
    with pytest.raises(ValidationPlatformError):
        pr.open_voting(account=people["chair"], proposal=p, method="unanimous", closes_at=SOON())


@pytest.mark.django_db
def test_counts_are_kept_apart_and_quorum_decides_validity(people, council):
    p = _proposal(people, council)
    pr.open_voting(account=people["chair"], proposal=p, method="simple_majority", closes_at=SOON(), quorum_percent=75)
    _vote(people, p, kofi="for", esi="abstain")
    pr.close_voting(proposal=p)
    p.refresh_from_db()
    r = p.result
    assert (r["eligible"], r["participating"], r["for"], r["abstain"], r["valid_votes"], r["did_not_vote"]) == (4, 2, 1, 1, 1, 2)
    assert p.status == "no_quorum" and not hasattr(p, "resolution")  # 2 of 4 < 75%: never valid (rule 7)
    assert "not by itself a legally binding" in r["note"]


@pytest.mark.django_db
@pytest.mark.parametrize("method,choices,expected", [
    ("simple_majority", {"chair": "for", "kofi": "for", "esi": "against", "yaw": "against"}, "rejected"),  # tie fails
    ("absolute_majority", {"chair": "for", "kofi": "for", "esi": "abstain", "yaw": "abstain"}, "rejected"),  # 2 of 4 isn't > half
    ("two_thirds", {"chair": "for", "kofi": "for", "esi": "against", "yaw": "abstain"}, "approved"),  # 2 of 3 cast
    ("unanimous", {"chair": "for", "kofi": "for", "esi": "for", "yaw": "abstain"}, "rejected"),
    ("consensus", {"chair": "for", "kofi": "for", "esi": "for", "yaw": "abstain"}, "approved"),
])
def test_decision_methods(people, council, method, choices, expected):
    p = _proposal(people, council)
    pr.open_voting(account=people["chair"], proposal=p, method=method, closes_at=SOON())
    _vote(people, p, **choices)  # everyone voted: closes automatically
    assert p.status == expected


@pytest.mark.django_db
def test_secret_ballots_keep_choices_apart_but_can_be_checked(people, council, family_group):
    p = _proposal(people, council)
    pr.open_voting(account=people["chair"], proposal=p, method="simple_majority", closes_at=SOON(), secret_ballot=True)
    receipts = _vote(people, p, kofi="against", esi="for", yaw="for")
    assert VoteRecord.objects.filter(proposal=p, choice="").count() == 3  # who voted, never how
    assert not any(hasattr(b, "person_id") for b in Ballot.objects.filter(proposal=p))
    assert pr.verify_ballot(proposal=p, receipt=receipts["kofi"]["receipt"]) == {"counted": True, "choice": "against"}
    assert pr.verify_ballot(proposal=p, receipt="guess") == {"counted": False}
    with pytest.raises(ValidationPlatformError):
        pr.cast_vote(account=people["kofi"], proposal=p, choice="for")  # final
    pr.cast_vote(account=people["chair"], proposal=p, choice="for")
    p.refresh_from_db()
    assert p.status == "approved" and "votes" not in _client("esi", family_group).get("/api/v1/governance/proposals/").json()[0]


@pytest.mark.django_db
def test_recusal_removes_a_conflicted_member_from_the_vote(people, council):
    p = _proposal(people, council, title="Buy Esi's land", proposed_action="Buy the plot from Esi")
    pr.declare_conflict(account=people["esi"], proposal=p, nature="I own the land being bought")
    pr.open_voting(account=people["chair"], proposal=p, method="simple_majority", closes_at=SOON())
    assert str(people["esi"].person.id) not in p.electorate and p.rule_snapshot["recused"] == 1
    with pytest.raises(PermissionDeniedError):
        pr.cast_vote(account=people["esi"], proposal=p, choice="for")
    with pytest.raises(ValidationPlatformError):
        pr.declare_conflict(account=people["yaw"], proposal=p, nature="late")  # after opening, the electorate is fixed


# --- resolutions ---------------------------------------------------------------------------------


@pytest.mark.django_db
def test_approved_proposals_become_resolutions_carried_out_elsewhere(people, council):
    from apps.departments.tasks.models import Task

    p = _proposal(people, council)
    pr.open_voting(account=people["chair"], proposal=p, method="simple_majority", closes_at=SOON())
    _vote(people, p, chair="for", kofi="for", esi="for", yaw="against")
    res = p.resolution
    assert res.reference.startswith("RES-") and res.text == "Buy land in Aburi"
    with pytest.raises(PermissionDeniedError):
        pr.update_resolution(account=people["kofi"], resolution=res, responsible=people["yaw"])
    pr.update_resolution(account=people["chair"], resolution=res, responsible=people["yaw"], create_task=True)
    task = Task.objects.get(id=res.task_id)
    assert task.assignee == people["yaw"] and task.originating_department == "D14"


@pytest.mark.django_db
def test_withdraw_and_defer(people, council):
    p = _proposal(people, council)
    with pytest.raises(PermissionDeniedError):
        pr.change_status(account=people["esi"], proposal=p, action="withdraw", reason="not mine")
    pr.open_voting(account=people["chair"], proposal=p, method="simple_majority", closes_at=SOON())
    _vote(people, p, kofi="for")
    with pytest.raises(ValidationPlatformError):
        pr.change_status(account=people["kofi"], proposal=p, action="withdraw", reason="changed my mind")
    with pytest.raises(PermissionDeniedError):  # the chair alone can't bin an open vote
        pr.change_status(account=people["chair"], proposal=p, action="defer", reason="Need a valuation first")
    pr.change_status(account=people["admin"], proposal=p, action="defer", reason="Need a valuation first")
    p.refresh_from_db()
    assert p.status == "deferred" and p.result == {"deferred_after_votes": 1} and not p.vote_records.exists()


# --- meetings ------------------------------------------------------------------------------------


@pytest.mark.django_db
def test_meetings_quorum_and_minutes_with_independent_approval(people, council, family_group):
    m = pr.schedule_meeting(account=people["chair"], body=council, title="Q4 council", starts_at=timezone.now() - datetime.timedelta(hours=2),
                            agenda=["Budget", "House project"], quorum_percent=60)
    people_ids = {n: str(people[n].person.id) for n in ("chair", "kofi", "esi", "yaw", "observer")}
    q = pr.record_attendance(account=people["chair"], meeting=m, entries=[
        {"person_id": people_ids["chair"], "status": "present"}, {"person_id": people_ids["kofi"], "status": "remote"},
        {"person_id": people_ids["observer"], "status": "present"}, {"person_id": people_ids["esi"], "status": "apologies"}])
    assert q == {"voting_members": 4, "voting_present": 2, "needed": 3, "quorate": False}  # the observer doesn't count
    pr.save_minutes(account=people["chair"], meeting=m, text="Budget approved in principle.")
    with pytest.raises(PermissionDeniedError):
        pr.approve_minutes(account=people["chair"], meeting=m)  # not the author
    with pytest.raises(PermissionDeniedError):
        pr.approve_minutes(account=people["kofi"], meeting=m)  # not an officer
    pr.approve_minutes(account=people["admin"], meeting=m)
    pr.save_minutes(account=people["chair"], meeting=m, text="Budget approved in principle. Kofi objected.")
    m.refresh_from_db()
    assert m.minutes_status == "draft" and m.minutes_versions.count() == 2  # corrections keep history
    assert m.minutes_versions.order_by("-created_at").first().note == "Correction to approved minutes"


@pytest.mark.django_db
def test_confidential_meetings_are_for_the_body_only(people, council, family_group):
    m = pr.schedule_meeting(account=people["chair"], body=council, title="Disciplinary matter", starts_at=SOON(), confidential=True)
    assert pr.can_see_meeting(gov.Ctx(people["kofi"], family_group), m)
    assert not pr.can_see_meeting(gov.Ctx(people["outsider_member"], family_group), m)


# --- elections -----------------------------------------------------------------------------------


@pytest.mark.django_db
def test_elections_need_consenting_nominees_and_independent_certification(people, council, family_group):
    office = gov.create_office(account=people["admin"], family_group=family_group, body=council,
                               data={"title": "Treasurer", "selection_method": "election", "term_months": 24})
    e = pr.create_election(account=people["admin"], office=office, electorate_body=council)
    pr.nominate(account=people["kofi"], election=e, person=people["esi"].person)
    pr.nominate(account=people["yaw"], election=e, person=people["yaw"].person)  # self-nomination counts as accepted
    with pytest.raises(PermissionDeniedError):
        pr.nominate(account=people["outsider_member"], election=e, person=people["kofi"].person)
    with pytest.raises(ValidationPlatformError):
        pr.open_election(account=people["admin"], election=e, closes_at=timezone.now() - datetime.timedelta(minutes=1))
    esi_c = e.candidates.get(person=people["esi"].person)
    pr.respond_nomination(account=people["esi"], candidate=esi_c, accept=True, statement="I keep good books")
    pr.open_election(account=people["admin"], election=e, closes_at=SOON())
    for voter, cand in (("chair", esi_c), ("kofi", esi_c), ("esi", esi_c)):
        pr.cast_election_vote(account=people[voter], election=e, candidate=cand)
    yaw_c = e.candidates.get(person=people["yaw"].person)
    pr.cast_election_vote(account=people["yaw"], election=e, candidate=yaw_c)  # last vote closes it
    e.refresh_from_db()
    assert e.status == "closed" and e.result["winners"] == [str(esi_c.id)] and e.result["counts"][0]["votes"] == 3
    with pytest.raises(PermissionDeniedError):
        pr.certify_election(account=people["kofi"], election=e)
    pr.certify_election(account=people["admin"], election=e)
    appt = Appointment.objects.get(office=office)
    assert appt.person == people["esi"].person and "3 of 4 votes" in appt.basis


@pytest.mark.django_db
def test_a_tied_election_is_not_decided_by_the_system(people, council, family_group):
    office = gov.create_office(account=people["admin"], family_group=family_group, body=council,
                               data={"title": "Secretary", "selection_method": "election"})
    e = pr.create_election(account=people["admin"], office=office, electorate_body=council, secret_ballot=False)
    a = pr.nominate(account=people["kofi"], election=e, person=people["kofi"].person)
    b = pr.nominate(account=people["yaw"], election=e, person=people["yaw"].person)
    pr.open_election(account=people["admin"], election=e, closes_at=SOON())
    for voter, cand in (("chair", a), ("kofi", a), ("esi", b), ("yaw", b)):
        pr.cast_election_vote(account=people[voter], election=e, candidate=cand)
    e.refresh_from_db()
    assert e.result["tie"] and e.result["winners"] == []
    with pytest.raises(ValidationPlatformError):
        pr.certify_election(account=people["admin"], election=e)


@pytest.mark.django_db
def test_api_flow(people, council, family_group):
    kofi = _client("kofi", family_group)
    created = kofi.post("/api/v1/governance/proposals/", {"body_id": str(council.id), "title": "Annual reunion", "purpose": "Unity",
                                                          "proposed_action": "Hold it in Kumasi"}, format="json").json()
    chair = _client("chair", family_group)
    opened = chair.post(f"/api/v1/governance/proposals/{created['id']}/", {"action": "open", "method": "simple_majority",
                                                                          "closes_at": SOON().isoformat(), "secret_ballot": True}, format="json").json()
    assert opened["status"] == "voting" and opened["electorate_size"] == 4
    voted = kofi.post(f"/api/v1/governance/proposals/{created['id']}/", {"action": "vote", "choice": "for"}, format="json").json()
    assert voted["receipt"] and voted["i_voted"] and voted["my_choice"] is None
    assert _client("outsider_member", family_group).post(f"/api/v1/governance/proposals/{created['id']}/",
                                                         {"action": "vote", "choice": "for"}, format="json").status_code == 403



@pytest.mark.django_db
def test_votes_cannot_be_closed_early(people, council, family_group):
    """Outsider-review finding: closing early would change the rules mid-vote."""
    p = _proposal(people, council)
    pr.open_voting(account=people["chair"], proposal=p, method="simple_majority", closes_at=SOON())
    _vote(people, p, kofi="for")
    r = _client("chair", family_group).post(f"/api/v1/governance/proposals/{p.id}/", {"action": "close"}, format="json")
    assert r.status_code == 400 and p.status == "voting"


# --- answering whether you will come ---------------------------------------------------


@pytest.mark.django_db
def test_a_member_answers_for_themselves_before_the_meeting(people, council, family_group):
    m = pr.schedule_meeting(account=people["chair"], body=council, title="Reunion planning", starts_at=SOON())
    kofi = _client("kofi", family_group)
    seen = kofi.get("/api/v1/governance/meetings/").json()[0]
    assert seen["can_rsvp"] is True and seen["my_status"] is None
    out = kofi.post(f"/api/v1/governance/meetings/{m.id}/", {"action": "rsvp", "coming": True}, format="json").json()
    assert out["my_status"] == "coming" and out["quorum"]["voting_present"] == 0  # saying so isn't being there
    with pytest.raises(ValidationPlatformError):
        pr.record_attendance(account=people["chair"], meeting=m, entries=[{"person_id": str(people["kofi"].person.id), "status": "coming"}])
    out = kofi.post(f"/api/v1/governance/meetings/{m.id}/", {"action": "rsvp", "coming": False}, format="json").json()
    assert out["my_status"] == "apologies"
    rows = list(m.attendance.all())
    assert len(rows) == 1 and str(rows[0].person_id) == str(people["kofi"].person.id)  # only their own row


@pytest.mark.django_db
def test_nobody_answers_for_a_body_they_are_not_in_or_after_the_start(people, council, family_group):
    m = pr.schedule_meeting(account=people["chair"], body=council, title="Reunion planning", starts_at=SOON())
    outsider = _client("outsider_member", family_group)
    # Not in the body: the meeting is visible (the body is), but they cannot answer for it.
    seen = outsider.get("/api/v1/governance/meetings/").json()
    assert all(row["can_rsvp"] is False for row in seen)
    assert outsider.post(f"/api/v1/governance/meetings/{m.id}/", {"action": "rsvp", "coming": True}, format="json").status_code == 403
    past = pr.schedule_meeting(account=people["chair"], body=council, title="Last month", starts_at=timezone.now() - datetime.timedelta(days=1))
    kofi = _client("kofi", family_group)
    assert kofi.post(f"/api/v1/governance/meetings/{past.id}/", {"action": "rsvp", "coming": True}, format="json").status_code == 400
    assert not past.attendance.exists()


@pytest.mark.django_db
def test_a_cancelled_meeting_takes_no_answers(people, council, family_group):
    m = pr.schedule_meeting(account=people["chair"], body=council, title="Reunion planning", starts_at=SOON())
    pr.cancel_meeting(account=people["chair"], meeting=m, reason="Clash")
    kofi = _client("kofi", family_group)
    assert kofi.post(f"/api/v1/governance/meetings/{m.id}/", {"action": "rsvp", "coming": True}, format="json").status_code == 400


@pytest.mark.django_db
def test_only_voters_are_offered_nominating(people, council, family_group):
    office = gov.create_office(account=people["admin"], family_group=family_group, data={"title": "Treasurer", "selection_method": "election", "term_months": 24}, body=council)
    pr.create_election(account=people["admin"], office=office, electorate_body=council)
    assert _client("kofi", family_group).get("/api/v1/governance/elections/").json()[0]["can_nominate"] is True
    assert _client("observer", family_group).get("/api/v1/governance/elections/").json()[0]["can_nominate"] is False
    assert _client("outsider_member", family_group).get("/api/v1/governance/elections/").json()[0]["can_nominate"] is False
