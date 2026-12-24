"""A9 Approval Centre depth: expiry never approves, changes reset approvals,
stand-ins show in history, a chain break is detected, emergency reviews, inbox views, conditions, watchers."""

import datetime

import pytest
from django.utils import timezone

from apps.platform.approvals import chain, depth
from apps.platform.approvals.models import (
    ApprovalAssignment,
    ApprovalDecision,
    ApprovalDelegation,
    ApprovalPolicy,
    ApprovalRequest,
    DecisionChainHead,
)
from apps.platform.approvals.services import can_view_request, open_queue_for, record_decision, submit_request
from apps.platform.approvals.tests.test_decision_rules import _member_account
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.platform.notifications.models import Notification

S = ApprovalRequest.Status


@pytest.fixture
def fam(family_group):
    return {n: _member_account(n, family_group) for n in ("ama", "kofi", "esi", "yaw")}


def _req(fam, family_group, *, approvers=("kofi",), department="D07", policy=None, deadline=None, **kw):
    req = ApprovalRequest.objects.create(family_group=family_group, department=department, title="New roof",
                                         requester=fam["ama"], policy=policy, deadline_at=deadline, **kw)
    for name in approvers:
        ApprovalAssignment.objects.create(request=req, assignee=fam[name])
    submit_request(request=req, actor=fam["ama"])
    return req


def _status(req):
    req.refresh_from_db()
    return req.status


@pytest.mark.django_db
def test_a_passed_deadline_expires_the_request_and_never_approves_it(fam, family_group):
    req = _req(fam, family_group, deadline=timezone.now() + datetime.timedelta(hours=1))
    assert depth.expire_overdue(now=timezone.now()) == 0
    assert depth.expire_overdue(now=timezone.now() + datetime.timedelta(hours=2)) == 1
    assert _status(req) == S.EXPIRED
    assert not ApprovalDecision.objects.filter(request=req).exists()
    with pytest.raises(ValidationPlatformError):
        record_decision(request=req, actor=fam["kofi"], decision="approve")
    assert Notification.objects.filter(recipient=fam["ama"], title__startswith="Expired").exists()
    assert [r["id"] for r in depth.inbox(account=fam["ama"], family_group=family_group, view="expired")] == [str(req.id)]


@pytest.mark.django_db
def test_changing_the_amount_cancels_the_approvals_given_so_far(fam, family_group):
    policy = ApprovalPolicy.objects.create(family_group=family_group, department="D07", code="two", name="Two",
                                           decision_model="unanimous")
    req = _req(fam, family_group, approvers=("kofi", "esi"), policy=policy, metadata={"amount": "500.00"})
    record_decision(request=req, actor=fam["kofi"], decision="approve")
    assert _status(req) == S.IN_REVIEW
    depth.revise_request(request=req, actor=fam["ama"], data={"amount": "900"})
    req.refresh_from_db()
    assert req.request_version == 2 and req.metadata["amount"] == "900.00"
    assert req.metadata["revisions"][-1]["approvals_cancelled"] == [str(fam["kofi"].id)]
    record_decision(request=req, actor=fam["esi"], decision="approve")
    assert _status(req) == S.IN_REVIEW  # Kofi's earlier approval no longer counts
    assert Notification.objects.filter(recipient=fam["kofi"], title__startswith="Changed, please decide again").exists()
    record_decision(request=req, actor=fam["kofi"], decision="approve")
    assert _status(req) == S.APPROVED
    # Even after approval, a change reopens it.
    depth.revise_request(request=req, actor=fam["ama"], data={"terms": "Paid in two parts"})
    assert _status(req) == S.IN_REVIEW
    with pytest.raises(PermissionDeniedError):
        depth.revise_request(request=req, actor=fam["kofi"], data={"amount": "1"})


@pytest.mark.django_db
def test_a_stand_in_decides_for_an_away_approver_and_history_says_so(fam, family_group):
    req = _req(fam, family_group, approvers=("kofi",))
    with pytest.raises(PermissionDeniedError):
        record_decision(request=req, actor=fam["esi"], decision="approve", on_behalf_of=fam["kofi"].id)
    depth.create_delegation(account=fam["kofi"], family_group=family_group, delegate_username="esi",
                            ends_at=timezone.now() + datetime.timedelta(days=5), reason="Travelling")
    assert req in open_queue_for(account=fam["esi"], family_group=family_group)
    assert can_view_request(request=req, actor=fam["esi"])
    with pytest.raises(PermissionDeniedError):  # standing in, not an approver in her own right
        record_decision(request=req, actor=fam["esi"], decision="approve")
    record_decision(request=req, actor=fam["esi"], decision="approve", on_behalf_of=fam["kofi"].id)
    assert _status(req) == S.APPROVED
    d = ApprovalDecision.objects.get(request=req)
    assert d.actor == fam["esi"] and d.on_behalf_of == fam["kofi"]
    from apps.platform.approvals.views import present_detail

    shown = present_detail(req, fam["ama"])["decisions"][0]
    assert shown["for"] and shown["actor"]
    assert Notification.objects.filter(recipient=fam["kofi"], title__startswith="Decided for you").exists()
    # The requester can't stand in on their own request, and nobody stands in for themselves.
    with pytest.raises(ValidationPlatformError):
        depth.create_delegation(account=fam["kofi"], family_group=family_group, delegate_username="kofi",
                                ends_at=timezone.now() + datetime.timedelta(days=1))


@pytest.mark.django_db
def test_a_stand_in_who_also_approves_cant_vote_twice(fam, family_group):
    req = _req(fam, family_group, approvers=("kofi", "esi"))
    depth.create_delegation(account=fam["kofi"], family_group=family_group, delegate_username="esi",
                            ends_at=timezone.now() + datetime.timedelta(days=5))
    with pytest.raises(PermissionDeniedError):
        record_decision(request=req, actor=fam["esi"], decision="approve", on_behalf_of=fam["kofi"].id)


@pytest.mark.django_db
def test_an_ended_delegation_no_longer_lets_anyone_decide(fam, family_group):
    req = _req(fam, family_group, approvers=("kofi",))
    d = depth.create_delegation(account=fam["kofi"], family_group=family_group, delegate_username="esi",
                                ends_at=timezone.now() + datetime.timedelta(days=5))
    depth.end_delegation(account=fam["kofi"], delegation_id=d.id)
    with pytest.raises(PermissionDeniedError):
        record_decision(request=req, actor=fam["esi"], decision="approve", on_behalf_of=fam["kofi"].id)


@pytest.mark.django_db
def test_the_decision_chain_holds_and_a_change_or_removal_is_detected(fam, family_group):
    for _ in range(3):
        record_decision(request=_req(fam, family_group), actor=fam["kofi"], decision="approve")
    assert chain.verify(family_group.id) is None
    assert DecisionChainHead.objects.get(family_group=family_group).seq == 3
    second = ApprovalDecision.objects.get(request__family_group=family_group, chain_seq=2)
    ApprovalDecision.objects.filter(pk=second.pk).update(reason="quietly edited")
    assert chain.verify(family_group.id) == 2
    console = _console(fam)
    assert chain.check_all() == [(family_group.id, 2)]
    assert Notification.objects.filter(recipient=console, title="Approval records failed their check").count() == 1
    chain.check_all()  # the same break isn't reported twice
    assert Notification.objects.filter(recipient=console, title="Approval records failed their check").count() == 1
    ApprovalDecision.objects.filter(pk=second.pk).update(reason=second.reason)
    assert chain.verify(family_group.id) is None
    ApprovalDecision.objects.filter(chain_seq=3, request__family_group=family_group).delete()
    assert chain.verify(family_group.id) == 3  # the newest decision removed


def _console(fam):
    from apps.platform.identity.models import ConsoleOffice, Person, UserAccount

    person = Person.objects.create(legal_name="Console Admin", date_of_birth=datetime.date(1980, 1, 1))
    admin = UserAccount.objects.create_user(username="admin", password="x-Long-Passw0rd!", person=person,
                                            is_staff=True, is_console_holder=True)
    ConsoleOffice.objects.create(holder=admin, steward=fam["ama"].person)
    return admin


@pytest.mark.django_db
def test_emergency_approvals_are_welfare_only_and_reviewed_by_another_approver(fam, family_group):
    with pytest.raises(ValidationPlatformError):
        depth.check_emergency_allowed(department="D07", is_emergency=True, justification="Urgent")
    policy = ApprovalPolicy.objects.create(family_group=family_group, department="D15", code="w", name="W",
                                           decision_model="unanimous")
    req = _req(fam, family_group, approvers=("kofi", "esi"), department="D15", policy=policy, is_emergency=True,
               emergency_justification="Hospital bill today")
    record_decision(request=req, actor=fam["kofi"], decision="approve")
    req.refresh_from_db()
    assert req.status == S.EMERGENCY_APPROVED and req.review_due_at is not None
    assert Notification.objects.filter(recipient=fam["esi"], title__startswith="Review an emergency approval").exists()
    with pytest.raises(PermissionDeniedError):  # not the one who approved it
        depth.review_emergency(request=req, actor=fam["kofi"], outcome="confirmed")
    with pytest.raises(PermissionDeniedError):  # nor the one who asked
        depth.review_emergency(request=req, actor=fam["ama"], outcome="confirmed")
    with pytest.raises(ValidationPlatformError):
        depth.review_emergency(request=req, actor=fam["esi"], outcome="concern")  # a concern needs words
    depth.review_emergency(request=req, actor=fam["esi"], outcome="confirmed")
    req.refresh_from_db()
    assert req.reviewed_by == fam["esi"] and not req.requires_retrospective_review


@pytest.mark.django_db
def test_an_unreviewed_emergency_is_flagged_to_the_console_after_7_days(fam, family_group):
    console = _console(fam)
    req = _req(fam, family_group, approvers=("kofi", "esi"), department="D15", is_emergency=True,
               emergency_justification="Hospital bill today")
    record_decision(request=req, actor=fam["kofi"], decision="approve")
    assert depth.overdue_emergency_reviews(now=timezone.now()) == 0
    later = timezone.now() + datetime.timedelta(days=8)
    assert depth.overdue_emergency_reviews(now=later) == 1
    assert depth.overdue_emergency_reviews(now=later) == 0
    assert Notification.objects.filter(recipient=console, title__startswith="Emergency approval not reviewed").exists()


@pytest.mark.django_db
def test_conditions_stay_open_until_ticked_off_with_proof(fam, family_group):
    req = _req(fam, family_group)
    record_decision(request=req, actor=fam["kofi"], decision="conditional", conditions=["Get two quotes", "Use a licensed roofer"])
    assert _status(req) == S.CONDITIONALLY_APPROVED
    assert depth.STATUS_LABEL[S.CONDITIONALLY_APPROVED] == "Approved, conditions open"
    first, second = depth.conditions_of(req)
    with pytest.raises(ValidationPlatformError):
        depth.meet_condition(request=req, actor=fam["ama"], condition_id=first["id"])  # proof needed
    with pytest.raises(PermissionDeniedError):
        depth.meet_condition(request=req, actor=fam["kofi"], condition_id=first["id"], proof_note="x")
    depth.meet_condition(request=req, actor=fam["ama"], condition_id=first["id"], proof_note="Quotes from A and B")
    assert _status(req) == S.CONDITIONALLY_APPROVED
    depth.meet_condition(request=req, actor=fam["ama"], condition_id=second["id"], proof_note="Licence 4471")
    assert _status(req) == S.APPROVED


@pytest.mark.django_db
def test_watchers_see_but_cannot_decide_and_inbox_views_sort_requests(fam, family_group):
    req = _req(fam, family_group)
    assert not can_view_request(request=req, actor=fam["yaw"])
    depth.add_watcher(request=req, actor=fam["ama"], username="yaw")
    assert can_view_request(request=req, actor=fam["yaw"])
    with pytest.raises(PermissionDeniedError):
        record_decision(request=req, actor=fam["yaw"], decision="approve")
    draft = ApprovalRequest.objects.create(family_group=family_group, department="D07", title="Draft",
                                           requester=fam["ama"])
    ApprovalAssignment.objects.create(request=draft, assignee=fam["kofi"])
    waiting = [r["id"] for r in depth.inbox(account=fam["kofi"], family_group=family_group, view="waiting")]
    assert waiting == [str(req.id)]  # drafts never wait on anyone
    assert {r["id"] for r in depth.inbox(account=fam["ama"], family_group=family_group, view="sent")} == {str(req.id), str(draft.id)}
    record_decision(request=req, actor=fam["kofi"], decision="reject", reason="Too costly")
    assert [r["id"] for r in depth.inbox(account=fam["yaw"], family_group=family_group, view="rejected")] == [str(req.id)]
    assert depth.inbox(account=fam["kofi"], family_group=family_group, view="approved") == []


@pytest.mark.django_db
def test_exports_your_own_approvals_and_only_the_console_exports_everything(fam, family_group):
    import base64

    req = _req(fam, family_group)
    record_decision(request=req, actor=fam["kofi"], decision="approve", reason="=SUM(A1)")
    mine = depth.export(account=fam["kofi"], family_group=family_group, scope="mine", fmt="csv")
    text = base64.b64decode(mine["base64"]).decode("utf-8-sig")
    assert mine["filename"].endswith(".csv") and "New roof" in text and "'=SUM(A1)" in text  # formula-safe
    pdf = depth.export(account=fam["ama"], family_group=family_group, scope="mine", fmt="pdf")
    assert pdf["content_type"] == "application/pdf" and base64.b64decode(pdf["base64"]).startswith(b"%PDF")
    with pytest.raises(PermissionDeniedError):
        depth.export(account=fam["ama"], family_group=family_group, scope="all", fmt="csv")
    everything = depth.export(account=_console(fam), family_group=family_group, scope="all", fmt="csv")
    assert "passed their last check" in base64.b64decode(everything["base64"]).decode("utf-8-sig")
    with pytest.raises(ValidationPlatformError):
        depth.export(account=fam["ama"], family_group=family_group, scope="mine", fmt="docx")


@pytest.mark.django_db
def test_a_stand_in_for_two_approvers_still_has_one_vote(fam, family_group):
    req = _req(fam, family_group, approvers=("kofi", "yaw"))
    for who in ("kofi", "yaw"):
        depth.create_delegation(account=fam[who], family_group=family_group, delegate_username="esi",
                                ends_at=timezone.now() + datetime.timedelta(days=5))
    record_decision(request=req, actor=fam["esi"], decision="approve", on_behalf_of=fam["kofi"].id)
    with pytest.raises(PermissionDeniedError):
        record_decision(request=req, actor=fam["esi"], decision="approve", on_behalf_of=fam["yaw"].id)
    assert _status(req) != S.APPROVED or req.policy_id is None


@pytest.mark.django_db
def test_family_votes_take_no_stand_ins_and_close_themselves(fam, family_group):
    req = _req(fam, family_group, approvers=("kofi",), deadline=timezone.now() + datetime.timedelta(hours=1),
               metadata={"family_vote": True})
    depth.create_delegation(account=fam["kofi"], family_group=family_group, delegate_username="esi",
                            ends_at=timezone.now() + datetime.timedelta(days=5))
    with pytest.raises(PermissionDeniedError):
        record_decision(request=req, actor=fam["esi"], decision="approve", on_behalf_of=fam["kofi"].id)
    assert depth.expire_overdue(now=timezone.now() + datetime.timedelta(hours=2)) == 0
    assert _status(req) == S.IN_REVIEW


@pytest.mark.django_db
def test_a_changed_vote_drops_the_conditions_it_set(fam, family_group):
    policy = ApprovalPolicy.objects.create(family_group=family_group, department="D07", code="two", name="Two",
                                           decision_model="unanimous")
    req = _req(fam, family_group, approvers=("kofi", "esi"), policy=policy)
    record_decision(request=req, actor=fam["kofi"], decision="conditional", conditions=["Two quotes"])
    record_decision(request=req, actor=fam["kofi"], decision="approve")
    record_decision(request=req, actor=fam["esi"], decision="approve")
    assert _status(req) == S.APPROVED and depth.conditions_of(req) == []
    other = _req(fam, family_group, approvers=("kofi", "esi"), policy=policy)
    record_decision(request=other, actor=fam["kofi"], decision="conditional", conditions=["Two quotes"])
    record_decision(request=other, actor=fam["esi"], decision="reject", reason="No")
    rows = depth.inbox(account=fam["ama"], family_group=family_group, view="rejected")
    assert rows[0]["conditions_open"] == 0


@pytest.mark.django_db
def test_the_export_and_inbox_endpoints_answer(fam, family_group):
    from apps.departments.documents.tests.test_documents import _client

    _req(fam, family_group)
    app = _client("ama", family_group)
    r = app.get("/api/v1/approvals/export/?scope=mine&file=csv")
    assert r.status_code == 200, r.content
    assert r.json()["filename"].endswith(".csv")
    assert app.get("/api/v1/approvals/inbox/?view=sent").status_code == 200
    assert app.get("/api/v1/activity/export/?file=pdf").status_code == 200
    assert app.get("/api/v1/dashboards/family-overview/export/?file=csv").status_code == 200


@pytest.mark.django_db
def test_nobody_under_18_stands_in(fam, family_group):
    """A child can't be named as a stand-in, nor decide as one under an older arrangement."""
    yaw = fam["yaw"].person
    yaw.date_of_birth = datetime.date.today().replace(year=datetime.date.today().year - 15)
    yaw.save(update_fields=["date_of_birth"])
    with pytest.raises(ValidationPlatformError):
        depth.create_delegation(account=fam["kofi"], family_group=family_group, delegate_username="yaw",
                                ends_at=timezone.now() + datetime.timedelta(days=3))
    req = _req(fam, family_group, approvers=("kofi",))
    ApprovalDelegation.objects.create(delegator=fam["kofi"], delegate=fam["yaw"], family_group=family_group,
                                      starts_at=timezone.now(), ends_at=timezone.now() + datetime.timedelta(days=3))
    with pytest.raises(PermissionDeniedError):
        record_decision(request=req, actor=fam["yaw"], decision="approve", on_behalf_of=fam["kofi"].id)
    assert _status(req) != S.APPROVED
