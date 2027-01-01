"""Answering requests: who counts, one answer, sending back, lapse."""

import datetime

import pytest
from django.utils import timezone

from apps.platform.approvals.models import ApprovalAssignment, ApprovalRequest
from apps.platform.approvals.services import record_decision
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.platform.notifications.models import Notification

from .. import daily
from .. import requests as pr_
from ..models import PlaceRequest
from .helpers import CALLS, Thing, ask_open, console, member, record_calls

S = PlaceRequest.Status


@pytest.fixture
def ppl(family_group):
    return {n: member(n, family_group) for n in ("steward", "kofi", "ama", "esi")}


def _told(account, text):
    return Notification.objects.filter(recipient=account, title__contains=text).count()


@pytest.mark.django_db
def test_a_forged_approval_naming_a_request_does_nothing(family_group, ppl):
    record_calls("claim")
    thing = Thing(family_group, ppl["kofi"].person)
    pr = ask_open(ppl["kofi"], family_group, thing, [ppl["ama"]])
    # Anyone can create an approval request that names any record, and be its approver.
    fake = ApprovalRequest.objects.create(
        family_group=family_group, department="D06", title="Forged", requester=ppl["esi"], status="in_review",
        source_object_type="PlaceRequest", source_object_id=str(pr.id), metadata={"submitted_at": timezone.now().isoformat()})
    ApprovalAssignment.objects.create(request=fake, assignee=ppl["ama"], assigned_by=ppl["esi"])
    record_decision(request=fake, actor=ppl["ama"], decision="approve")
    pr.refresh_from_db()
    assert pr.status == S.WAITING and CALLS == []
    # The real approval still works.
    record_decision(request=pr.approval, actor=ppl["ama"], decision="approve")
    pr.refresh_from_db()
    assert pr.status == S.DONE and CALLS == [("claim", "approve", "")]


@pytest.mark.django_db
def test_the_console_and_its_holder_never_count_as_two(family_group, ppl):
    record_calls("claim")
    c = console(ppl["steward"])
    thing = Thing(family_group, ppl["kofi"].person)
    with pytest.raises(ValidationPlatformError, match="two different people"):
        ask_open(ppl["kofi"], family_group, thing, [c, ppl["steward"]], need="all")
    # Even if both were put on it some other way, their two yeses don't make two people.
    pr = ask_open(ppl["kofi"], family_group, thing, [c, ppl["ama"]], need="all")
    a = ApprovalAssignment.objects.get(request=pr.approval, assignee=ppl["ama"])
    a.is_active = False
    a.save()
    ApprovalAssignment.objects.create(request=pr.approval, assignee=ppl["steward"], assigned_by=ppl["kofi"])
    record_decision(request=pr.approval, actor=c, decision="approve")
    record_decision(request=pr.approval, actor=ppl["steward"], decision="approve")
    pr.refresh_from_db()
    assert pr.status == S.LAPSED and "two different people" in pr.note and all(c[1] != "approve" for c in CALLS)


@pytest.mark.django_db
def test_the_asker_never_answers_their_own_request_by_switching_accounts(family_group, ppl):
    c = console(ppl["steward"])
    thing = Thing(family_group, ppl["kofi"].person)
    with pytest.raises(ValidationPlatformError, match="no one who can answer"):
        ask_open(ppl["steward"], family_group, thing, [c, ppl["steward"]])


@pytest.mark.django_db
def test_a_second_answer_gets_already_decided(family_group, ppl):
    thing = Thing(family_group, ppl["kofi"].person)
    pr = ask_open(ppl["kofi"], family_group, thing, [ppl["ama"], ppl["esi"]])
    pr_.decide(request=pr, actor=ppl["ama"], decision="approve")
    with pytest.raises(ValidationPlatformError, match="Already decided."):
        pr_.decide(request=pr, actor=ppl["esi"], decision="reject", note="no thanks")
    with pytest.raises(ValidationPlatformError, match="Already decided."):
        record_decision(request=pr.approval, actor=ppl["esi"], decision="reject", reason="no thanks")


@pytest.mark.django_db
def test_only_the_answers_the_request_allows_are_accepted(family_group, ppl):
    thing = Thing(family_group, ppl["kofi"].person)
    pr = ask_open(ppl["kofi"], family_group, thing, [ppl["ama"]])  # approve or turn down only
    for wrong in ("conditional", "partial", "return", "abstain"):
        with pytest.raises(ValidationPlatformError, match="isn't available"):
            record_decision(request=pr.approval, actor=ppl["ama"], decision=wrong, reason="x", conditions=["a"], approved_components=["a"])
    pr.refresh_from_db()
    assert pr.status == S.WAITING


@pytest.mark.django_db
def test_send_back_and_resubmit_reopen_the_same_approval(family_group, ppl):
    record_calls("register")
    thing = Thing(family_group, ppl["kofi"].person)
    pr = ask_open(ppl["kofi"], family_group, thing, [ppl["ama"]], kind="register", decisions=("approve", "reject", "return"),
                  fingerprint="1")
    approval_id = pr.approval_id
    with pytest.raises(ValidationPlatformError, match="why"):
        pr_.decide(request=pr, actor=ppl["ama"], decision="send_back")
    pr_.decide(request=pr, actor=ppl["ama"], decision="send_back", note="Add the title number")
    pr.refresh_from_db()
    assert pr.status == S.SENT_BACK and pr.note == "Add the title number" and CALLS[-1] == ("register", "send_back", "Add the title number")
    assert _told(ppl["kofi"], "Sent back") == 1
    b = pr_.brief(pr, ppl["kofi"])
    assert b["can_resubmit"] and b["can_withdraw"] and b["decisions"] == []
    with pytest.raises(ValidationPlatformError, match="waits for the person"):
        pr_.decide(request=pr, actor=ppl["ama"], decision="approve")
    with pytest.raises(PermissionDeniedError):
        pr_.resubmit(request=pr, actor=ppl["ama"], note="Added it")
    with pytest.raises(ValidationPlatformError, match="what you changed"):
        pr_.resubmit(request=pr, actor=ppl["kofi"], note="")
    thing.version = 2  # the owner edited it to answer the question
    pr_.resubmit(request=pr, actor=ppl["kofi"], note="Added the title number")
    pr.refresh_from_db()
    assert pr.status == S.WAITING and pr.approval_id == approval_id and pr.fingerprint == "2"
    assert pr.approval.status == "in_review" and _told(ppl["ama"], "Sent again") == 1
    assert pr_.brief(pr, ppl["ama"])["decisions"] == ["approve", "reject", "return"]  # the old send-back doesn't count any more
    pr_.decide(request=pr, actor=ppl["ama"], decision="approve")
    pr.refresh_from_db()
    assert pr.status == S.DONE and CALLS[-1][1] == "approve"


@pytest.mark.django_db
def test_an_older_screen_can_send_it_again_through_the_approvals_engine(family_group, ppl):
    from apps.platform.approvals.services import submit_request

    thing = Thing(family_group, ppl["kofi"].person)
    pr = ask_open(ppl["kofi"], family_group, thing, [ppl["ama"]], decisions=("approve", "reject", "return"))
    record_decision(request=pr.approval, actor=ppl["ama"], decision="return", reason="More please")
    submit_request(request=pr.approval, actor=ppl["kofi"])
    pr.refresh_from_db()
    assert pr.status == S.WAITING


@pytest.mark.django_db
def test_it_changing_after_it_was_asked_stops_it(family_group, ppl):
    record_calls("claim")
    thing = Thing(family_group, ppl["kofi"].person)
    pr = ask_open(ppl["kofi"], family_group, thing, [ppl["ama"]], fingerprint="1")
    thing.version = 2
    pr_.decide(request=pr, actor=ppl["ama"], decision="approve")
    pr.refresh_from_db()
    assert pr.status == S.LAPSED and "changed after it was asked" in pr.note and CALLS[-1][1] == "lapse"
    assert _told(ppl["kofi"], "can't go ahead") == 1


@pytest.mark.django_db
def test_nobody_answering_in_14_days_closes_it_and_tells_them(family_group, ppl):
    record_calls("claim")
    thing = Thing(family_group, ppl["kofi"].person)
    pr = ask_open(ppl["kofi"], family_group, thing, [ppl["ama"]])
    assert daily.lapse_stale() == 0
    meta = dict(pr.approval.metadata)
    meta["submitted_at"] = (timezone.now() - datetime.timedelta(days=15)).isoformat()
    ApprovalRequest.objects.filter(pk=pr.approval_id).update(metadata=meta)
    assert daily.lapse_stale() == 1
    pr.refresh_from_db()
    assert pr.status == S.LAPSED and pr.note == "Nobody answered in 14 days." and pr.approval.status == "closed"
    assert CALLS[-1][1] == "lapse" and _told(ppl["kofi"], "can't go ahead") == 1
    with pytest.raises(ValidationPlatformError, match="Already decided."):
        pr_.decide(request=pr, actor=ppl["ama"], decision="approve")


@pytest.mark.django_db
def test_an_approver_who_left_is_replaced_and_nobody_left_is_told(family_group, ppl):
    from apps.departments.families.models import FamilyMembership

    @pr_.approvers_for("claim", "fake")
    def _who(request):
        return [a for a in (ppl["ama"], ppl["esi"]) if FamilyMembership.objects.filter(family_group=family_group, person=a.person, status="active").exists()]

    thing = Thing(family_group, ppl["kofi"].person)
    pr = ask_open(ppl["kofi"], family_group, thing, [ppl["ama"]])
    FamilyMembership.objects.filter(person=ppl["ama"].person).update(status="inactive")
    assert pr_.reassign(pr) is True
    assert [a.assignee_id for a in pr.approval.assignments.filter(is_active=True)] == [ppl["esi"].id]
    assert _told(ppl["esi"], "Ask: Thing") == 1 and _told(ppl["ama"], "No longer needs") == 1
    FamilyMembership.objects.filter(person=ppl["esi"].person).update(status="inactive")
    pr_.reassign(pr)
    pr_.reassign(pr)
    assert _told(ppl["kofi"], "Nobody is left to answer") == 1  # told once
    assert pr.approval.assignments.filter(is_active=True).count() == 0


@pytest.mark.django_db
def test_withdrawing_calls_it_off_for_the_approvers(family_group, ppl):
    record_calls("claim")
    thing = Thing(family_group, ppl["kofi"].person)
    pr = ask_open(ppl["kofi"], family_group, thing, [ppl["ama"]])
    with pytest.raises(PermissionDeniedError):
        pr_.withdraw(request=pr, actor=ppl["ama"])
    pr_.withdraw(request=pr, actor=ppl["kofi"])
    pr.refresh_from_db()
    assert pr.status == S.WITHDRAWN and pr.approval.status == "withdrawn" and CALLS[-1][1] == "withdraw"
    assert _told(ppl["ama"], "Withdrawn") == 1
    with pytest.raises(ValidationPlatformError, match="Already decided."):
        pr_.withdraw(request=pr, actor=ppl["kofi"])


@pytest.mark.django_db
def test_need_all_wants_every_approver_and_any_no_turns_it_down(family_group, ppl):
    record_calls("claim")
    thing = Thing(family_group, ppl["kofi"].person)
    pr = ask_open(ppl["kofi"], family_group, thing, [ppl["ama"], ppl["esi"]], need="all")
    pr_.decide(request=pr, actor=ppl["ama"], decision="approve")
    pr.refresh_from_db()
    assert pr.status == S.WAITING and pr_.status_label(pr) == "Waiting for Esi"
    pr_.decide(request=pr, actor=ppl["esi"], decision="approve")
    pr.refresh_from_db()
    assert pr.status == S.DONE
    other = Thing(family_group, ppl["kofi"].person, name="Other")
    pr2 = ask_open(ppl["kofi"], family_group, other, [ppl["ama"], ppl["esi"]], need="all")
    pr_.decide(request=pr2, actor=ppl["ama"], decision="approve")
    pr_.decide(request=pr2, actor=ppl["esi"], decision="reject", note="No")
    pr2.refresh_from_db()
    assert pr2.status == S.REJECTED and pr2.note == "No"


@pytest.mark.django_db
def test_a_request_with_no_one_to_answer_is_refused_plainly(family_group, ppl):
    thing = Thing(family_group, ppl["kofi"].person)
    with pytest.raises(ValidationPlatformError, match="no one who can answer"):
        ask_open(ppl["kofi"], family_group, thing, [])
    ask_open(ppl["kofi"], family_group, thing, [ppl["ama"]])
    with pytest.raises(ValidationPlatformError, match="already a request"):
        ask_open(ppl["kofi"], family_group, thing, [ppl["ama"]])
