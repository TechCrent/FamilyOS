"""D14 stage 3: weighted and proxy voting, ranked elections, disputes, succession."""

import datetime

import pytest
from django.test import RequestFactory
from django.utils import timezone
from rest_framework.test import APIClient

from apps.platform.authn.services import login_with_password
from apps.platform.authz.models import RoleAssignment
from apps.platform.authz.services import has_permission
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.departments.governance import proceedings as pr
from apps.departments.governance import services as gov
from apps.departments.governance.models import (
    Appointment,
    Ballot,
    ElectionBallot,
    ElectionVoteRecord,
    VoteRecord,
    WeightedElectorate,
)

PASSWORD = "CorrectHorseBattery1!"
SOON = lambda: timezone.now() + datetime.timedelta(days=3)  # noqa: E731
WINDOW = lambda: (timezone.now() - datetime.timedelta(hours=1), timezone.now() + datetime.timedelta(days=10))  # noqa: E731


def _member(username, family_group):
    from apps.departments.families.models import FamilyMembership
    from apps.platform.identity.models import Person, UserAccount

    person = Person.objects.create(legal_name=username.title(), date_of_birth=datetime.date(1970, 1, 1))
    account = UserAccount.objects.create_user(username=username, password=PASSWORD, person=person)
    FamilyMembership.objects.create(family_group=family_group, person=person, status=FamilyMembership.MembershipStatus.ACTIVE)
    return account


def _grant(account, family_group, *codes):
    from apps.platform.authz.models import Permission, Role

    role = Role.objects.create(family_group=family_group, code=f"r-{account.username}-{Role.objects.count()}", name="r", department="D14")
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


def _links_voter_to_choice(obj) -> bool:
    """True when one object carries both a voter identity and that voter's choice."""
    if isinstance(obj, dict):
        choice = obj.get("choice")
        ranking = obj.get("ranking")
        selected = (isinstance(choice, str) and choice) or (isinstance(ranking, list) and len(ranking) > 0)
        identified = any(obj.get(key) for key in ("person_id", "voter_id", "person"))
        if selected and identified:
            return True
        return any(_links_voter_to_choice(value) for value in obj.values())
    if isinstance(obj, list):
        return any(_links_voter_to_choice(item) for item in obj)
    return False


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


def _weights(people, proposal, **by_name):
    pr.set_weights(
        account=people["chair"], proposal=proposal,
        weights=[{"person_id": str(people[name].person_id), "weight": weight} for name, weight in by_name.items()],
    )


def _ids(people):
    return {name: str(people[name].person_id) for name in people}


# --- weights ------------------------------------------------------------------------------------


@pytest.mark.django_db
def test_unweighted_vote_is_still_one_person_one_vote(people, council):
    plain = _proposal(people, council, title="Plain")
    pr.open_voting(account=people["chair"], proposal=plain, method="simple_majority", closes_at=SOON())
    pr.cast_vote(account=people["chair"], proposal=plain, choice="for")
    pr.cast_vote(account=people["kofi"], proposal=plain, choice="for")
    pr.cast_vote(account=people["esi"], proposal=plain, choice="against")
    pr.close_voting(proposal=plain)
    plain.refresh_from_db()
    assert (plain.result["for"], plain.result["against"], plain.result["valid_votes"], plain.result["participating"]) == (2, 1, 3, 3)
    assert "weighted" not in plain.result

    heavy = _proposal(people, council, title="Weights ignored")
    _weights(people, heavy, chair=5, kofi=5, esi=5, yaw=5)
    pr.open_voting(account=people["chair"], proposal=heavy, method="simple_majority", closes_at=SOON())
    assert heavy.rule_snapshot["weighted"] is False
    pr.cast_vote(account=people["chair"], proposal=heavy, choice="for")
    pr.cast_vote(account=people["kofi"], proposal=heavy, choice="for")
    pr.cast_vote(account=people["esi"], proposal=heavy, choice="against")
    pr.close_voting(proposal=heavy)
    heavy.refresh_from_db()
    assert (heavy.result["for"], heavy.result["against"]) == (2, 1)

    untouched = _proposal(people, council, title="No rows")
    pr.open_voting(account=people["chair"], proposal=untouched, method="simple_majority", closes_at=SOON(), weighted=True)
    assert untouched.rule_snapshot["weighted"] is False
    pr.cast_vote(account=people["chair"], proposal=untouched, choice="for")
    pr.cast_vote(account=people["esi"], proposal=untouched, choice="against")
    pr.close_voting(proposal=untouched)
    untouched.refresh_from_db()
    assert (untouched.result["for"], untouched.result["against"]) == (1, 1)


@pytest.mark.django_db
def test_weights_are_frozen_and_quorum_still_counts_people(people, council):
    p = _proposal(people, council, title="Weighted")
    _weights(people, p, chair=3, kofi=1, esi=1, yaw=1)
    pr.open_voting(account=people["chair"], proposal=p, method="simple_majority", closes_at=SOON(), weighted=True)
    assert p.rule_snapshot["weights"][str(people["chair"].person_id)] == 3
    with pytest.raises(ValidationPlatformError):
        _weights(people, p, chair=9, kofi=9, esi=9, yaw=9)
    WeightedElectorate.objects.filter(proposal=p).update(weight=100)
    pr.cast_vote(account=people["chair"], proposal=p, choice="against")
    pr.cast_vote(account=people["kofi"], proposal=p, choice="for")
    pr.cast_vote(account=people["esi"], proposal=p, choice="for")
    pr.cast_vote(account=people["yaw"], proposal=p, choice="for")
    p.refresh_from_db()
    assert p.result["weighted"] is True
    assert (p.result["for"], p.result["against"], p.result["participating"]) == (3, 3, 4)
    assert p.result["for_people"] == 3 and p.status == "rejected"

    incomplete = _proposal(people, council, title="Incomplete")
    pr.set_weights(account=people["chair"], proposal=incomplete, weights=[
        {"person_id": str(people["chair"].person_id), "weight": 2},
        {"person_id": str(people["kofi"].person_id), "weight": 2},
    ])
    with pytest.raises(ValidationPlatformError):
        pr.open_voting(account=people["chair"], proposal=incomplete, method="simple_majority", closes_at=SOON(), weighted=True)
    incomplete.refresh_from_db()
    assert incomplete.status == "draft"

    heads = _proposal(people, council, title="Quorum is people")
    _weights(people, heads, chair=10, kofi=1, esi=1, yaw=1)
    pr.open_voting(account=people["chair"], proposal=heads, method="simple_majority", closes_at=SOON(), quorum_percent=75, weighted=True)
    pr.cast_vote(account=people["chair"], proposal=heads, choice="for")
    pr.cast_vote(account=people["kofi"], proposal=heads, choice="for")
    pr.close_voting(proposal=heads)
    heads.refresh_from_db()
    # Two people voted. Their weight is 11, which would clear a weight-based quorum; it does not.
    assert heads.result["for"] == 11 and heads.result["participating"] == 2
    assert heads.result["quorum_needed"] == 3 and heads.status == "no_quorum"


# --- proxies ------------------------------------------------------------------------------------


@pytest.mark.django_db
def test_proxy_chains_are_rejected(people, council):
    start, end = WINDOW()
    first = _proposal(people, council, title="Chain")
    with pytest.raises(ValidationPlatformError):
        pr.appoint_proxy(account=people["kofi"], proposal=first, proxy=people["kofi"].person, starts_at=start, ends_at=end)
    pr.appoint_proxy(account=people["kofi"], proposal=first, proxy=people["esi"].person, starts_at=start, ends_at=end)
    with pytest.raises(ValidationPlatformError):
        pr.appoint_proxy(account=people["esi"], proposal=first, proxy=people["yaw"].person, starts_at=start, ends_at=end)
    with pytest.raises(ValidationPlatformError):
        pr.appoint_proxy(account=people["yaw"], proposal=first, proxy=people["kofi"].person, starts_at=start, ends_at=end)
    pr.open_voting(account=people["chair"], proposal=first, method="simple_majority", closes_at=SOON())
    with pytest.raises(ValidationPlatformError):
        pr.appoint_proxy(account=people["yaw"], proposal=first, proxy=people["chair"].person, starts_at=start, ends_at=end)

    second = _proposal(people, council, title="Other order")
    pr.appoint_proxy(account=people["esi"], proposal=second, proxy=people["yaw"].person, starts_at=start, ends_at=end)
    with pytest.raises(ValidationPlatformError):
        pr.appoint_proxy(account=people["kofi"], proposal=second, proxy=people["esi"].person, starts_at=start, ends_at=end)


@pytest.mark.django_db
def test_a_proxy_cannot_vote_twice(people, council, family_group):
    start, end = WINDOW()
    p = _proposal(people, council, title="Proxy ballot")
    roles_before = RoleAssignment.objects.count()
    pr.appoint_proxy(account=people["kofi"], proposal=p, proxy=people["esi"].person, starts_at=start, ends_at=end)
    pr.open_voting(account=people["chair"], proposal=p, method="simple_majority", closes_at=SOON())
    pr.cast_vote(account=people["esi"], proposal=p, choice="for", principal_id=people["kofi"].person_id)
    assert not VoteRecord.objects.filter(proposal=p, person=people["esi"].person).exists()
    assert VoteRecord.objects.get(proposal=p, person=people["kofi"].person).via_proxy is True
    pr.cast_vote(account=people["esi"], proposal=p, choice="against")
    with pytest.raises(ValidationPlatformError):
        pr.cast_vote(account=people["esi"], proposal=p, choice="for")
    with pytest.raises(ValidationPlatformError):
        pr.cast_vote(account=people["esi"], proposal=p, choice="against", principal_id=people["kofi"].person_id)
    with pytest.raises(ValidationPlatformError):
        pr.cast_vote(account=people["kofi"], proposal=p, choice="against")
    assert VoteRecord.objects.filter(proposal=p, person=people["esi"].person).count() == 1
    pr.close_voting(proposal=p)
    p.refresh_from_db()
    assert (p.result["for"], p.result["against"]) == (1, 1)
    assert RoleAssignment.objects.count() == roles_before
    assert not has_permission(account=people["esi"], family_group=family_group, permission_code=gov.PERM_ADMIN)
    listed = _client("chair", family_group).get("/api/v1/governance/proposals/").json()
    item = next(row for row in listed if row["id"] == str(p.id))
    assert len(item["votes"]) == 2
    assert sum(1 for vote in item["votes"] if vote.get("proxy")) == 1
    assert [vote["person"] for vote in item["votes"]].count(str(people["esi"].person)) == 1


# --- ranked elections ---------------------------------------------------------------------------


def _ranked(people, council, family_group, title):
    office = gov.create_office(account=people["admin"], family_group=family_group, body=council,
                               data={"title": title, "selection_method": "election", "seats": 1})
    election = pr.create_election(account=people["admin"], office=office, electorate_body=council, method="ranked", secret_ballot=True)
    candidates = {
        name: pr.nominate(account=people[name], election=election, person=people[name].person)
        for name in ("kofi", "esi", "yaw")
    }
    return office, election, candidates


@pytest.mark.django_db
def test_a_ranked_tie_does_not_appoint(people, council, family_group):
    office, election, candidates = _ranked(people, council, family_group, "Steward")
    pr.open_election(account=people["admin"], election=election, closes_at=SOON())
    with pytest.raises(ValidationPlatformError):
        pr.cast_election_vote(account=people["chair"], election=election, ranking=[str(candidates["kofi"].id), str(candidates["kofi"].id)])
    pr.cast_election_vote(account=people["chair"], election=election, ranking=[str(candidates["kofi"].id), str(candidates["esi"].id)])
    pr.cast_election_vote(account=people["kofi"], election=election, ranking=[str(candidates["kofi"].id)])
    pr.cast_election_vote(account=people["esi"], election=election, ranking=[str(candidates["esi"].id)])
    pr.cast_election_vote(account=people["yaw"], election=election, ranking=[str(candidates["yaw"].id)])
    election.refresh_from_db()
    assert election.result["tie"] is True and election.result["status"] == "tied" and election.result["winners"] == []
    assert election.result["exhausted"] == 0
    assert all(record.ranking == [] and record.candidate_id is None for record in ElectionVoteRecord.objects.filter(election=election))
    assert all(ballot.candidate_id is None and ballot.ranking for ballot in ElectionBallot.objects.filter(election=election))
    assert not Appointment.objects.filter(office=office).exists()
    with pytest.raises(ValidationPlatformError):
        pr.certify_election(account=people["admin"], election=election)
    assert not Appointment.objects.filter(office=office).exists()


@pytest.mark.django_db
def test_a_ranked_majority_still_uses_certification(people, council, family_group):
    office, election, candidates = _ranked(people, council, family_group, "Clerk")
    pr.open_election(account=people["admin"], election=election, closes_at=SOON())
    kofi = str(candidates["kofi"].id)
    for voter in ("chair", "kofi", "esi"):
        pr.cast_election_vote(account=people[voter], election=election, ranking=[kofi, str(candidates["esi"].id)])
    pr.cast_election_vote(account=people["yaw"], election=election, ranking=[str(candidates["yaw"].id)])
    election.refresh_from_db()
    assert election.result["tie"] is False and election.result["winners"] == [kofi]
    pr.certify_election(account=people["admin"], election=election)
    assert Appointment.objects.get(office=office).person_id == people["kofi"].person_id


# --- disputes -----------------------------------------------------------------------------------


@pytest.mark.django_db
def test_an_upheld_dispute_does_not_change_the_winner(people, council, family_group):
    office = gov.create_office(account=people["admin"], family_group=family_group, body=council,
                               data={"title": "Messenger", "selection_method": "election"})
    election = pr.create_election(account=people["admin"], office=office, electorate_body=council, secret_ballot=False)
    esi = pr.nominate(account=people["esi"], election=election, person=people["esi"].person)
    yaw = pr.nominate(account=people["yaw"], election=election, person=people["yaw"].person)
    pr.open_election(account=people["admin"], election=election, closes_at=SOON())
    for voter in ("chair", "kofi", "esi"):
        pr.cast_election_vote(account=people[voter], election=election, candidate=esi)
    pr.cast_election_vote(account=people["yaw"], election=election, candidate=yaw)
    election.refresh_from_db()
    pr.certify_election(account=people["admin"], election=election)
    election.refresh_from_db()
    winners = list(election.result["winners"])
    appointments = list(Appointment.objects.filter(office=office).values_list("id", "person_id", "status"))
    dispute = pr.raise_dispute(account=people["kofi"], election=election, reason="The count was read out wrongly.")
    with pytest.raises(PermissionDeniedError):
        pr.review_dispute(account=people["admin"], dispute=dispute, action="under_review")
    _grant(people["chair"], family_group, gov.PERM_ADMIN)
    with pytest.raises(PermissionDeniedError):
        pr.review_dispute(account=people["chair"], dispute=dispute, action="under_review")
    reviewer = _member("reviewer", family_group)
    _grant(reviewer, family_group, gov.PERM_ADMIN)
    pr.review_dispute(account=reviewer, dispute=dispute, action="under_review")
    pr.review_dispute(account=reviewer, dispute=dispute, action="uphold")
    election.refresh_from_db()
    dispute.refresh_from_db()
    assert election.result["winners"] == winners
    assert election.status == "certified" and election.outcome_disputed is True
    assert election.result["disputed"] is True and election.result["settled"] is False
    assert list(Appointment.objects.filter(office=office).values_list("id", "person_id", "status")) == appointments
    other = pr.raise_dispute(account=people["yaw"], election=election, reason="I disagree with the procedure.")
    pr.review_dispute(account=reviewer, dispute=other, action="under_review")
    pr.review_dispute(account=reviewer, dispute=other, action="dismiss", reason="The count matches the ballots.")
    other.refresh_from_db()
    election.refresh_from_db()
    assert other.status == "dismissed" and other.review_reason == "The count matches the ballots."
    assert election.result["winners"] == winners
    assert not hasattr(dispute, "misconduct")


# --- succession ---------------------------------------------------------------------------------


@pytest.mark.django_db
def test_activating_a_succession_plan_does_not_appoint(people, council, family_group):
    office = gov.create_office(account=people["admin"], family_group=family_group, body=council,
                               data={"title": "Keeper", "selection_method": "succession"})
    holding = gov.appoint(account=people["admin"], office=office, person=people["chair"].person, basis="Appointed by the council, 2026")
    plan = pr.create_succession_plan(
        account=people["admin"], office=office, basis="Named in the March minute, still to be appointed if the seat is vacant",
        successor_ids=[str(people["kofi"].person_id), str(people["esi"].person_id)],
    )
    assert "not by itself a legally binding" in plan.text
    assert list(plan.successors.order_by("position").values_list("person_id", flat=True)) == [people["kofi"].person_id, people["esi"].person_id]
    pr.activate_succession_plan(account=people["admin"], plan=plan)
    plan.refresh_from_db()
    holding.refresh_from_db()
    assert plan.status == "active"
    assert Appointment.objects.filter(office=office).count() == 1
    assert holding.status == "active" and holding.person_id == people["chair"].person_id
    later = pr.create_succession_plan(
        account=people["admin"], office=office, basis="Revised list", successor_ids=[str(people["yaw"].person_id)],
    )
    pr.activate_succession_plan(account=people["admin"], plan=later)
    plan.refresh_from_db()
    assert plan.status == "superseded" and later.status == "active"
    assert Appointment.objects.filter(office=office).count() == 1
    note = pr.record_incapacity(
        account=people["admin"], office=office, person=people["chair"].person, noted_on=datetime.date(2026, 11, 1),
        kind="temporary_absence", note="Away this month and not convening meetings.",
    )
    holding.refresh_from_db()
    assert note.recorded_by_id == people["admin"].id
    assert "not by itself a legally binding" in note.note
    assert holding.status == "active"
    assert Appointment.objects.filter(office=office).count() == 1


# --- access and secrecy -------------------------------------------------------------------------


@pytest.mark.django_db
def test_a_non_member_is_forbidden(people, council, family_group):
    proposal = _proposal(people, council)
    office = gov.create_office(account=people["admin"], family_group=family_group, body=council,
                               data={"title": "Scribe", "selection_method": "appointment"})
    outsider = _client("outsider_member", family_group)
    assert outsider.post(f"/api/v1/governance/proposals/{proposal.id}/weights/",
                         {"weights": [{"person_id": str(people["kofi"].person_id), "weight": 2}]}, format="json").status_code == 403
    start, end = WINDOW()
    assert outsider.post(f"/api/v1/governance/proposals/{proposal.id}/proxies/",
                         {"proxy_person_id": str(people["esi"].person_id), "starts_at": start.isoformat(), "ends_at": end.isoformat()},
                         format="json").status_code == 403
    assert outsider.post("/api/v1/governance/disputes/", {"proposal_id": str(proposal.id), "reason": "I object"}, format="json").status_code == 403
    assert outsider.post("/api/v1/governance/succession-plans/",
                         {"office_id": str(office.id), "basis": "Because I said so", "successors": [str(people["kofi"].person_id)]},
                         format="json").status_code == 403


@pytest.mark.django_db
def test_a_secret_ballot_response_does_not_put_a_voter_beside_a_choice(people, council, family_group):
    start, end = WINDOW()
    proposal = _proposal(people, council, title="Secret weights")
    _weights(people, proposal, chair=1, kofi=4, esi=1, yaw=1)
    pr.appoint_proxy(account=people["kofi"], proposal=proposal, proxy=people["esi"].person, starts_at=start, ends_at=end)
    pr.open_voting(account=people["chair"], proposal=proposal, method="simple_majority", closes_at=SOON(), secret_ballot=True, weighted=True)
    cast = _client("esi", family_group).post(
        f"/api/v1/governance/proposals/{proposal.id}/",
        {"action": "vote", "choice": "against", "principal_id": str(people["kofi"].person_id)}, format="json",
    )
    body = cast.json()
    assert cast.status_code == 200 and body["receipt"] and body["proxy"] is True
    assert not _links_voter_to_choice(body)
    assert "votes" not in body
    checked = _client("esi", family_group).post(
        f"/api/v1/governance/proposals/{proposal.id}/",
        {"action": "verify", "receipt": body["receipt"]}, format="json",
    ).json()
    assert checked == {"counted": True, "choice": "against", "proxy": True, "weight": 4}
    assert "person" not in checked and "person_id" not in checked
    record = VoteRecord.objects.get(proposal=proposal, person=people["kofi"].person)
    ballot = Ballot.objects.get(proposal=proposal, choice="against")
    assert record.choice == "" and record.weight == 1 and record.via_proxy is False
    assert ballot.weight == 4 and ballot.via_proxy is True
    listed = _client("chair", family_group).get("/api/v1/governance/proposals/").json()
    item = next(row for row in listed if row["id"] == str(proposal.id))
    assert not _links_voter_to_choice(item)
    assert "votes" not in item
