"""Disputing what one approver decided: the other approver asks, the console (or the family) answers."""

import datetime

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from apps.departments.finance import disputes
from apps.departments.finance import services as fin
from apps.departments.finance.models import DecisionDispute, ExpenseClaim, FinanceEvent, LedgerAccount, PaymentApproval, PaymentRequest
from apps.platform.approvals.models import ApprovalAssignment, ApprovalRequest
from apps.platform.audit.oversight import expire_votes
from apps.platform.authz import family_vote
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.platform.identity.models import ConsoleOffice
from apps.platform.notifications.models import Notification

from .test_changes_delete import console  # noqa: F401  (its holder is nana)
from .test_finance_phase2 import _assert_books_balance, _member
from .test_finance_requests import _ask, fund  # noqa: F401  (kofi keeps both accounts; yaw and ama approve; esi views; nana asks)

pytestmark = pytest.mark.django_db
S = DecisionDispute.Status
P = PaymentRequest.Status
C = ExpenseClaim.Status
WHY = "The fees are due on Friday"


@pytest.fixture
def world(fund, console, family_group):  # noqa: F811
    """The person behind the console is kwame here, who has no part in any of the money."""
    p, e, bank, cash = fund
    p["kwame"] = _member("kwame", family_group)
    ConsoleOffice.objects.filter(holder=console).update(steward=p["kwame"].person)
    p["console"] = console
    return p, e, bank, cash


def _decided(p, e, decision, who="nana"):
    req = _ask(p, who, e)
    return fin.decide_request(actor=p["yaw"], req=req, decision=decision, reason="Too much")


def _dispute(p, obj, who="ama"):
    return disputes.raise_dispute(actor=p[who], obj=obj, reason=WHY)


def _claim(p, e, decision, account=None):
    category = e.ledger_accounts.filter(kind=LedgerAccount.Kind.EXPENSE).first()
    claim = fin.submit_claim(actor=p["nana"], entity=e, category_id=category.id, amount="60", spent_on=timezone.localdate(), description="Taxi")
    return fin.review_claim(actor=p["yaw"], claim=claim, decision=decision, reason="No receipt", pay_from_account_id=account)


def _payment(p, e, bank, decision, by="kofi", **kw):
    category = e.ledger_accounts.filter(kind=LedgerAccount.Kind.EXPENSE).first()
    pay = fin.prepare_payment(actor=p[by], entity=e, kind="vendor", amount="90", from_account_id=bank.id, payee="ECG", description="Light bill",
                              category_id=category.id, **kw)
    return fin.decide_payment(actor=p["yaw"], payment=pay, decision=decision, reason="Not due yet")


def _told(who, text):
    return Notification.objects.filter(recipient=who, title__contains=text).exists()


# --- raising it -------------------------------------------------------------------------------------


def test_the_other_approver_sees_the_outcome_and_disputes_it(world):
    p, e, *_ = world
    req = _decided(p, e, "reject")
    seen = fin.request_dict(req, p["ama"])
    assert not seen["actions"]["approve"] and not seen["actions"]["reject"]
    assert seen["dispute"] == {"can": True, "verdict": "rejected", "by": seen["dispute"]["by"], "reason": "Too much", "current": None}
    d = _dispute(p, req)
    assert d.status == S.OPEN and d.verdict == "rejected" and d.decided_by == p["yaw"]
    after = fin.request_dict(req, p["ama"])["dispute"]
    assert not after["can"] and after["current"]["status"] == "open" and after["current"]["can_withdraw"]
    assert _told(p["console"], "Disputed") and _told(p["yaw"], "Disputed") and _told(p["nana"], "Disputed")
    assert not _told(p["ama"], "Disputed")
    req.refresh_from_db()
    assert req.status == P.REJECTED


@pytest.mark.parametrize("who", ["yaw", "nana", "kofi", "esi", "admin", "abena", "console"])
def test_only_another_approver_disputes(world, who):
    p, e, *_ = world
    req = _decided(p, e, "reject")
    assert not (fin.request_dict(req, p[who])["dispute"] or {"can": False})["can"]
    with pytest.raises((PermissionDeniedError, ValidationPlatformError)):
        _dispute(p, req, who)
    assert not DecisionDispute.objects.exists()


def test_an_approver_cannot_dispute_about_their_own_money(world):
    p, e, bank, _ = world
    own = _decided(p, e, "reject", who="ama")
    with pytest.raises(ValidationPlatformError):
        _dispute(p, own)
    paid_to_her = _payment(p, e, bank, "rejected", payee_person=p["ama"].person)
    with pytest.raises(ValidationPlatformError):
        _dispute(p, paid_to_her)


def test_it_needs_a_decision_a_reason_and_thirty_days(world):
    p, e, *_ = world
    with pytest.raises(ValidationPlatformError):
        _dispute(p, _ask(p, "nana", e))  # not decided yet: she can simply decide it
    req = _decided(p, e, "reject")
    with pytest.raises(ValidationPlatformError):
        disputes.raise_dispute(actor=p["ama"], obj=req, reason="  ")
    PaymentApproval.objects.filter(payment=req).update(created_at=timezone.now() - datetime.timedelta(days=31))
    with pytest.raises(ValidationPlatformError, match="30 days"):
        _dispute(p, req)


def test_one_dispute_for_one_decision(world):
    p, e, *_ = world
    req = _decided(p, e, "reject")
    d = _dispute(p, req)
    with pytest.raises(ValidationPlatformError):
        _dispute(p, req)
    disputes.answer(actor=p["console"], dispute=d, decision="keep", reason="It was too much")
    with pytest.raises(ValidationPlatformError):
        _dispute(p, req)  # kept: the matter is closed


def test_it_can_be_taken_back_and_raised_again(world):
    p, e, *_ = world
    req = _decided(p, e, "reject")
    d = _dispute(p, req)
    with pytest.raises(PermissionDeniedError):
        disputes.withdraw(actor=p["yaw"], dispute=d)
    assert disputes.withdraw(actor=p["ama"], dispute=d).status == S.WITHDRAWN
    with pytest.raises(ValidationPlatformError):
        disputes.answer(actor=p["console"], dispute=d, decision="keep", reason="x")
    assert _dispute(p, req).status == S.OPEN


# --- the console answers -----------------------------------------------------------------------------


def test_only_the_console_answers(world):
    p, e, *_ = world
    d = _dispute(p, _decided(p, e, "reject"))
    for who in ("ama", "yaw", "admin", "nana", "kwame"):
        with pytest.raises(PermissionDeniedError):
            disputes.answer(actor=p[who], dispute=d, decision="change", reason="x")
    with pytest.raises(ValidationPlatformError):
        disputes.answer(actor=p["console"], dispute=d, decision="change", reason="")


def test_the_console_changes_a_rejected_request_and_the_keeper_releases_it(world, django_capture_on_commit_callbacks):
    p, e, *_ = world
    req = _decided(p, e, "reject")
    d = _dispute(p, req)
    with django_capture_on_commit_callbacks(execute=True):
        disputes.answer(actor=p["console"], dispute=d, decision="change", reason="The school confirmed it")
    req.refresh_from_db()
    d.refresh_from_db()
    assert req.status == P.APPROVED and d.status == S.CHANGED and d.answered_by == p["console"]
    for who in ("ama", "yaw", "nana", "kofi"):
        assert _told(p[who], "Decision changed")
    assert not fin.request_dict(req, p["ama"])["dispute"]["can"]  # final
    with pytest.raises(ValidationPlatformError):
        disputes.raise_dispute(actor=p["yaw"], obj=req, reason="No")
    fin.release_request(actor=p["kofi"], req=req)
    req.refresh_from_db()
    assert req.status == P.RELEASED and not req.released_early
    _assert_books_balance(e)


def test_the_console_still_approves_nothing_else(world):
    p, e, *_ = world
    with pytest.raises(PermissionDeniedError):
        fin.decide_request(actor=p["console"], req=_ask(p, "nana", e), decision="approve")


def test_an_approved_request_waits_while_it_is_disputed(world):
    p, e, *_ = world
    req = _decided(p, e, "approve")
    assert fin.request_dict(req, p["kofi"])["actions"]["release"]
    d = _dispute(p, req)
    assert not fin.request_dict(req, p["kofi"])["actions"]["release"]
    with pytest.raises(ValidationPlatformError, match="disputed"):
        fin.release_request(actor=p["kofi"], req=req)
    disputes.answer(actor=p["console"], dispute=d, decision="keep", reason="It's right")
    fin.release_request(actor=p["kofi"], req=req)


def test_changing_an_approval_stops_the_payment(world):
    p, e, *_ = world
    req = _decided(p, e, "approve")
    disputes.answer(actor=p["console"], dispute=_dispute(p, req), decision="change", reason="Asked for twice")
    req.refresh_from_db()
    assert req.status == P.REJECTED and req.status_reason == "Asked for twice"
    with pytest.raises(ValidationPlatformError):
        fin.release_request(actor=p["kofi"], req=req)


def test_money_already_paid_is_left_alone(world):
    p, e, *_ = world
    req = _decided(p, e, "approve")
    fin.release_request(actor=p["kofi"], req=req)
    req.refresh_from_db()
    d = _dispute(p, req)
    disputes.answer(actor=p["console"], dispute=d, decision="change", reason="It was wrong")
    before = req.transaction_id
    req.refresh_from_db()
    d.refresh_from_db()
    assert d.status == S.CHANGED and req.status == P.RELEASED and req.transaction_id == before
    assert FinanceEvent.objects.filter(entity=e, action="decision_changed", summary__contains="by hand").exists()


def test_a_decision_made_again_ends_the_dispute(world):
    p, e, *_ = world
    req = _decided(p, e, "approve")
    d = _dispute(p, req)
    fin.cancel_request(actor=p["nana"], req=req, reason="Paid it myself")
    row = disputes.rows_for(p["console"], e.family_group)[0]
    assert row["status"] == "lapsed" and not row["can_answer"] and not row["can_ask_family"]
    with pytest.raises(ValidationPlatformError):
        disputes.answer(actor=p["console"], dispute=d, decision="change", reason="x")
    req.refresh_from_db()
    assert req.status == P.CANCELLED


# --- payments -----------------------------------------------------------------------------------------


def test_a_rejected_payment_becomes_ready_to_send(world, django_capture_on_commit_callbacks):
    p, e, bank, _ = world
    pay = _payment(p, e, bank, "rejected", by="admin")
    with django_capture_on_commit_callbacks(execute=True):
        disputes.answer(actor=p["console"], dispute=_dispute(p, pay), decision="change", reason="It's due today")
    pay.refresh_from_db()
    assert pay.status == P.APPROVED and _told(p["kofi"], "Ready to send")
    fin.change_payment(actor=p["kofi"], payment=pay, action="settle")
    _assert_books_balance(e)


def test_an_approved_payment_cannot_be_sent_while_disputed(world):
    p, e, bank, _ = world
    pay = _payment(p, e, bank, "approved", by="admin")
    d = _dispute(p, pay)
    for action in ("initiate", "settle"):
        with pytest.raises(ValidationPlatformError, match="disputed"):
            fin.change_payment(actor=p["kofi"], payment=pay, action=action)
    disputes.answer(actor=p["console"], dispute=d, decision="change", reason="Paid last week")
    pay.refresh_from_db()
    assert pay.status == P.REJECTED


def test_a_rejected_welfare_payment_is_asked_for_again_instead(world):
    p, e, bank, _ = world
    pay = _payment(p, e, bank, "rejected")
    PaymentRequest.objects.filter(pk=pay.pk).update(source_type="welfare_assistance", source_id=str(pay.id))
    pay.refresh_from_db()
    with pytest.raises(ValidationPlatformError, match="asked for again"):
        _dispute(p, pay)


# --- claims --------------------------------------------------------------------------------------------


def test_a_rejected_claim_the_console_approves_goes_to_the_keepers(world):
    p, e, bank, _ = world
    claim = _claim(p, e, "reject")
    d = _dispute(p, claim)
    disputes.answer(actor=p["console"], dispute=d, decision="change", reason="Receipt found")
    claim.refresh_from_db()
    assert claim.status == C.AWAITING_PAYMENT and claim.payment.status == P.APPROVED and claim.approved_amount == 60
    fin.change_payment(actor=p["kofi"], payment=claim.payment, action="settle")
    claim.refresh_from_db()
    assert claim.status == C.REIMBURSED
    _assert_books_balance(e)


def test_changing_an_approved_claim_takes_back_what_was_booked(world):
    p, e, bank, _ = world
    claim = _claim(p, e, "approve", bank.id)
    journal = claim.accrual_journal
    d = _dispute(p, claim)
    with pytest.raises(ValidationPlatformError, match="disputed"):
        fin.change_payment(actor=p["kofi"], payment=claim.payment, action="settle")
    disputes.answer(actor=p["console"], dispute=d, decision="change", reason="Not for the family")
    claim.refresh_from_db()
    journal.refresh_from_db()
    assert claim.status == C.REJECTED and claim.payment.status == P.REJECTED and hasattr(journal, "reversed_by")
    _assert_books_balance(e)
    # That's final: it can't be reopened and approved by one approver again.
    with pytest.raises(ValidationPlatformError, match="settled"):
        fin.change_claim(actor=p["nana"], claim=claim, action="dispute", reason="It was")


# --- the family votes instead ---------------------------------------------------------------------------


def _vote(approval, voters, decision="approve"):
    for v in voters:
        now = ApprovalRequest.objects.get(pk=approval.pk)
        if now.status == ApprovalRequest.Status.IN_REVIEW:  # a vote ends as soon as its result can't change
            family_vote.cast(approval=now, actor=v, decision=decision, reason="As discussed")


def _voters(d):
    return list(ApprovalAssignment.objects.filter(request=d.approval_request).values_list("assignee__username", flat=True))


def test_the_family_votes_when_the_consoles_holder_asked(world):
    p, e, *_ = world
    ConsoleOffice.objects.update(steward=p["nana"].person)  # nana runs the console now, and asked for the money
    req = _decided(p, e, "reject")
    d = _dispute(p, req)
    assert d.status == S.VOTE
    with pytest.raises((PermissionDeniedError, ValidationPlatformError)):
        disputes.answer(actor=p["console"], dispute=d, decision="change", reason="Mine")
    assert set(_voters(d)) >= {"ama", "yaw", "kofi"} and "nana" not in _voters(d) and "console" not in _voters(d)
    people = [p[n] for n in _voters(d) if n in p]
    _vote(d.approval_request, people[: len(people) // 2 + 1])
    req.refresh_from_db()
    d.refresh_from_db()
    assert req.status == P.APPROVED and d.status == S.CHANGED and d.answered_by is None


def test_the_family_votes_when_the_consoles_holder_decided(world):
    p, e, *_ = world
    ConsoleOffice.objects.update(steward=p["yaw"].person)
    req = _decided(p, e, "reject")
    d = _dispute(p, req)
    assert d.status == S.VOTE and "yaw" not in _voters(d)
    people = [p[n] for n in _voters(d) if n in p]
    _vote(d.approval_request, people, "reject")
    d.refresh_from_db()
    req.refresh_from_db()
    assert d.status == S.KEPT and req.status == P.REJECTED


def test_the_family_votes_when_the_console_prepared_the_payment(world):
    p, e, bank, _ = world
    d = _dispute(p, _payment(p, e, bank, "rejected", by="console"))
    assert d.status == S.VOTE


def test_the_console_can_hand_it_to_the_family(world):
    p, e, *_ = world
    d = _dispute(p, _decided(p, e, "reject"))
    d = disputes.answer(actor=p["console"], dispute=d, decision="vote")
    assert d.status == S.VOTE and "kwame" not in _voters(d) and "nana" not in _voters(d)


def test_a_vote_nobody_finishes_keeps_the_decision(world):
    p, e, *_ = world
    d = disputes.answer(actor=p["console"], dispute=_dispute(p, _decided(p, e, "reject")), decision="vote")
    ApprovalRequest.objects.filter(pk=d.approval_request_id).update(deadline_at=timezone.now() - datetime.timedelta(minutes=1))
    expire_votes()
    d.refresh_from_db()
    assert d.status == S.KEPT


def test_without_a_console_neither_side_of_the_dispute_votes(world):
    p, e, *_ = world
    type(p["console"]).objects.filter(pk=p["console"].pk).update(is_active=False)
    d = _dispute(p, _decided(p, e, "reject"))
    assert d.status == S.VOTE and not {"ama", "yaw", "nana"} & set(_voters(d))


def test_a_vote_to_approve_ends_even_when_the_account_was_closed_meanwhile(world):
    p, e, bank, _ = world
    pay = _payment(p, e, bank, "rejected", by="admin")
    d = disputes.answer(actor=p["console"], dispute=_dispute(p, pay), decision="vote")
    type(bank).objects.filter(pk=bank.pk).update(status="frozen")
    _vote(d.approval_request, [p[n] for n in _voters(d) if n in p])
    d.refresh_from_db()
    pay.refresh_from_db()
    assert d.status == S.KEPT and "asked for again" in d.answer and pay.status == P.REJECTED


def test_a_made_up_approval_request_changes_nothing(world):
    p, e, *_ = world
    d = disputes.answer(actor=p["console"], dispute=_dispute(p, _decided(p, e, "reject")), decision="vote")
    fake = ApprovalRequest.objects.create(family_group=e.family_group, department="D07", title="x", requester=p["ama"], status="approved",
                                          source_object_type="DecisionDispute", source_object_id=str(d.id))
    disputes._family_decided(fake, family_vote.APPROVED)
    d.refresh_from_db()
    assert d.status == S.VOTE


def test_a_restricted_books_details_stay_out_of_the_vote(world):
    p, e, *_ = world
    type(e).objects.filter(pk=e.pk).update(restricted=True)
    d = disputes.answer(actor=p["console"], dispute=_dispute(p, _decided(p, e, "reject")), decision="vote")
    text = d.approval_request.title + d.approval_request.summary
    for hidden in ("200", "School fees", WHY, "Reunion"):
        assert hidden not in text


def test_a_claim_the_family_approves_can_be_released_by_any_keeper(world):
    p, e, bank, _ = world
    type(bank).objects.filter(pk=bank.pk).update(keeper=p["ama"])
    claim = _claim(p, e, "reject")
    d = disputes.answer(actor=p["console"], dispute=_dispute(p, claim), decision="vote")
    _vote(d.approval_request, [p[n] for n in _voters(d) if n in p])
    claim.refresh_from_db()
    assert claim.status == C.AWAITING_PAYMENT
    assert {n for n in p if fin.payment_rules.may(p[n], claim.payment, "settle")} == {"kofi", "ama"}


def _client(account, family_group):
    client = APIClient()
    client.force_authenticate(user=account)
    client.defaults["HTTP_X_FAMILY_GROUP_ID"] = str(family_group.id)
    return client


# --- it can't be got round, or stuck (review, 31 Dec 2026) -------------------------------------------------


def test_an_approver_cannot_cancel_what_a_dispute_approved(world):
    p, e, bank, _ = world
    pay = _payment(p, e, bank, "rejected", by="admin")
    disputes.answer(actor=p["console"], dispute=_dispute(p, pay), decision="change", reason="It's due today")
    pay.refresh_from_db()
    assert "cancel" not in fin.payment_rules.allowed_actions(p["yaw"], pay)
    with pytest.raises(PermissionDeniedError):
        fin.change_payment(actor=p["yaw"], payment=pay, action="cancel", reason="Still no")
    fin.change_payment(actor=p["admin"], payment=pay, action="cancel", reason="Paid in cash")  # whoever prepared it still can


def test_a_vote_cannot_be_called_off(world):
    from apps.platform.approvals.services import withdraw_request

    p, e, *_ = world
    d = disputes.answer(actor=p["console"], dispute=_dispute(p, _decided(p, e, "approve")), decision="vote")
    with pytest.raises(ValidationPlatformError):
        withdraw_request(request=d.approval_request, actor=p["console"])


def test_a_question_does_not_keep_the_vote_open_for_ever(world):
    p, e, *_ = world
    d = disputes.answer(actor=p["console"], dispute=_dispute(p, _decided(p, e, "approve")), decision="vote")
    ApprovalRequest.objects.filter(pk=d.approval_request_id).update(status="clarification", deadline_at=timezone.now() - datetime.timedelta(minutes=1))
    ApprovalRequest.objects.create(family_group=e.family_group, department="D07", title="x", requester=p["ama"], status="in_review",
                                   source_object_type="DecisionDispute", source_object_id="x", deadline_at=timezone.now() - datetime.timedelta(minutes=5))
    expire_votes()
    d.refresh_from_db()
    assert d.status == S.KEPT


def test_what_was_asked_for_again_is_not_paid_twice(world):
    p, e, *_ = world
    old = _decided(p, e, "reject")
    d = _dispute(p, old)
    again = _decided(p, e, "approve")
    with pytest.raises(ValidationPlatformError, match="twice"):
        disputes.answer(actor=p["console"], dispute=d, decision="change", reason="Fine")
    disputes.withdraw(actor=p["ama"], dispute=d)
    with pytest.raises(ValidationPlatformError, match="asked for again"):
        _dispute(p, old)
    assert _dispute(p, again)


def test_a_child_hears_only_that_it_is_looked_at_again(world):
    p, e, *_ = world
    req = _decided(p, e, "reject", who="abena")
    _dispute(p, req)
    told = Notification.objects.filter(recipient=p["abena"], title__contains="looked at again").get()
    assert WHY not in told.title + told.body
    assert not _told(p["abena"], "Disputed")


# --- over the network -------------------------------------------------------------------------------------


def test_the_screens_steps(world):
    p, e, *_ = world
    req = _decided(p, e, "reject")
    body = {"source_type": "payment", "source_id": str(req.id), "reason": WHY}
    url = "/api/v1/finance/disputes/"
    assert _client(p["esi"], e.family_group).post(url, body, format="json").status_code in (400, 403)
    assert _client(p["ama"], e.family_group).post(url, {**body, "source_id": "nonsense"}, format="json").status_code in (400, 403, 404)
    assert _client(p["ama"], e.family_group).post(url, {**body, "source_type": "loan"}, format="json").status_code == 400
    made = _client(p["ama"], e.family_group).post(url, body, format="json")
    assert made.status_code == 201 and made.json()["current"]["status"] == "open"
    assert _client(p["yaw"], e.family_group).get(url).json() == []  # only the console, and whoever raised it
    row = _client(p["ama"], e.family_group).get(url).json()[0]
    assert row["can_withdraw"] and not row["can_answer"]
    d = DecisionDispute.objects.get()
    assert _client(p["yaw"], e.family_group).post(f"{url}{d.id}/", {"action": "withdraw"}, format="json").status_code in (403, 404)
    assert _client(p["ama"], e.family_group).post(f"{url}{d.id}/", {"action": "change", "reason": "x"}, format="json").status_code == 403
    listed = _client(p["yaw"], e.family_group).get(f"/api/v1/finance/entities/{e.id}/requests/").json()
    assert listed[0]["dispute"]["current"]["by"]
