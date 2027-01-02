"""D15 Stage 2: assistance (Â§8-9), emergencies (Â§10-12, Â§21), emergency contacts."""

import datetime

import pytest
from django.utils import timezone

from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.departments.finance import services as fin
from apps.departments.finance.models import FinancialAccessGrant, PaymentRequest
from apps.platform.notifications.models import Notification
from apps.departments.tasks.models import Task
from apps.departments.welfare import response as rs
from apps.departments.welfare import services as wf
from apps.departments.welfare.models import Assistance, EmergencyContact, Incident

from .test_welfare import _cat, _client, _grant, _member

G = FinancialAccessGrant.AccessLevel


@pytest.fixture
def team(family_group):
    ama = _member("ama", family_group)  # beneficiary
    officer = _member("officer", family_group)
    _grant(officer, family_group, wf.PERM_OFFICER)
    approver = _member("approver", family_group)
    _grant(approver, family_group, wf.PERM_APPROVE)
    approver2 = _member("approver2", family_group)
    _grant(approver2, family_group, wf.PERM_APPROVE)
    kofi = _member("kofi", family_group)
    return {"ama": ama, "officer": officer, "approver": approver, "approver2": approver2, "kofi": kofi}


def _approved_case(team, family_group, **kw):
    ama, officer, approver = team["ama"], team["officer"], team["approver"]
    case = wf.create_case(account=ama, family_group=family_group, category_id=_cat(), summary="Rent arrears",
                          beneficiary_person=ama.person, **kw)
    wf.assign_owner(account=officer, case=case, owner=officer)
    for s in ("under_assessment", "eligible", "awaiting_approval"):
        wf.change_status(account=officer, case=case, status=s)
    wf.change_status(account=approver, case=case, status="approved")
    return case


@pytest.mark.django_db
def test_assistance_needs_an_approved_case_and_a_different_approver(family_group, team):
    case = wf.create_case(account=team["ama"], family_group=family_group, category_id=_cat(), summary="Rent",
                          beneficiary_person=team["ama"].person)
    wf.assign_owner(account=team["officer"], case=case, owner=team["officer"])
    with pytest.raises(ValidationPlatformError, match="approved case"):
        rs.request_assistance(account=team["officer"], case=case, kind="financial", description="Rent", amount="500")
    case = _approved_case(team, family_group)
    with pytest.raises(PermissionDeniedError):  # the beneficiary doesn't request on their own case
        rs.request_assistance(account=team["ama"], case=case, kind="financial", description="Rent", amount="500")
    with pytest.raises(ValidationPlatformError, match="more than zero"):
        rs.request_assistance(account=team["officer"], case=case, kind="financial", description="Rent", amount="-1")
    a = rs.request_assistance(account=team["officer"], case=case, kind="financial", description="Two months' rent", amount="500")
    assert a.status == "requested" and a.currency == "GHS"
    assert Notification.objects.filter(recipient=team["approver"], title__contains="awaiting approval").exists()
    _grant(team["officer"], family_group, wf.PERM_APPROVE)
    with pytest.raises(PermissionDeniedError, match="other than the requester"):
        rs.decide_assistance(account=team["officer"], assistance=a, approve=True)
    with pytest.raises(PermissionDeniedError):  # not an approver
        rs.decide_assistance(account=team["kofi"], assistance=a, approve=True)
    with pytest.raises(ValidationPlatformError, match="reason"):
        rs.decide_assistance(account=team["approver"], assistance=a, approve=False)
    rs.decide_assistance(account=team["approver"], assistance=a, approve=True, reason="Within policy")
    case.refresh_from_db()
    assert a.status == "approved" and a.approved_by == team["approver"] and case.status == "assistance_in_progress"
    with pytest.raises(ValidationPlatformError, match="already"):
        rs.decide_assistance(account=team["approver2"], assistance=a, approve=False, reason="x")
    assert [h["action"] for h in a.history] == ["requested", "approved"]


@pytest.mark.django_db
def test_approvers_can_see_cases_awaiting_their_decision_but_not_confidential_ones(family_group, team):
    case = _approved_case(team, family_group)
    assert wf.access(wf.Ctx(team["approver2"], family_group), case).level is None
    a = rs.request_assistance(account=team["officer"], case=case, kind="material", description="Food parcel")
    assert wf.access(wf.Ctx(team["approver2"], family_group), case).level == "full"
    rs.decide_assistance(account=team["approver2"], assistance=a, approve=True)
    assert wf.access(wf.Ctx(team["approver2"], family_group), case).level is None  # decided: access ends


@pytest.mark.django_db
def test_emergency_route_approves_at_once_but_is_reviewed_by_someone_else(family_group, team):
    case = wf.create_case(account=team["ama"], family_group=family_group, category_id=_cat("domestic-emergency"),
                          summary="House fire", urgency="emergency", beneficiary_person=team["ama"].person)
    wf.assign_owner(account=team["officer"], case=case, owner=team["officer"])
    a = rs.request_assistance(account=team["officer"], case=case, kind="material", description="Blankets and food",
                              emergency_reason="Family homeless tonight")
    assert a.status == "approved" and a.emergency_route and a.approved_by == team["officer"]
    assert Notification.objects.filter(recipient=team["approver"], title__contains="needs review").exists()
    with pytest.raises(ValidationPlatformError, match="conclusion"):
        rs.review_emergency(account=team["approver"], assistance=a, note="")
    rs.review_emergency(account=team["approver"], assistance=a, note="Justified: fire confirmed")
    assert a.reviewed_by == team["approver"]
    with pytest.raises(ValidationPlatformError):
        rs.review_emergency(account=team["approver2"], assistance=a, note="again")


@pytest.mark.django_db
def test_goods_go_through_delivery_and_the_approver_cant_confirm_receipt(family_group, team):
    case = _approved_case(team, family_group)
    a = rs.request_assistance(account=team["officer"], case=case, kind="material", description="School uniform")
    rs.decide_assistance(account=team["approver"], assistance=a, approve=True)
    for expected in ("prepared", "dispatched", "delivered"):
        rs.advance_delivery(account=team["officer"], assistance=a)
        assert a.status == expected
    with pytest.raises(PermissionDeniedError):  # not the beneficiary nor case team
        rs.advance_delivery(account=team["kofi"], assistance=a)
    rs.advance_delivery(account=team["ama"], assistance=a, note="Received, thank you")
    assert a.status == "confirmed" and a.confirmed_by == team["ama"]
    with pytest.raises(ValidationPlatformError):
        rs.advance_delivery(account=team["officer"], assistance=a)
    with pytest.raises(ValidationPlatformError):
        rs.cancel_assistance(account=team["officer"], assistance=a, reason="x")


@pytest.mark.django_db
def test_money_moves_only_through_finance_and_shows_paid_once_settled(family_group, team, django_capture_on_commit_callbacks):
    officer, approver = team["officer"], team["approver"]
    from apps.departments.finance.tests.test_finance_phase2 import _grant_perm

    _grant_perm(officer, family_group, fin.PERM_CREATE_COLLECTIVE)
    entity = fin.create_financial_entity(account=officer, family_group=family_group, name="Welfare Fund", entity_type="family_fund")
    fin.grant_access(account=officer, entity=entity, grantee=team["approver2"], level=G.APPROVE)
    bank = fin.add_account(actor=officer, entity=entity, name="Bank", currency="GHS", opening_balance="5000", keeper=officer)
    case = _approved_case(team, family_group)
    a = rs.request_assistance(account=officer, case=case, kind="financial", description="Rent", amount="800")
    with pytest.raises(ValidationPlatformError, match="approved"):
        rs.request_payment(account=officer, assistance=a, entity_id=entity.id, from_account_id=bank.id)
    rs.decide_assistance(account=approver, assistance=a, approve=True)
    with pytest.raises(PermissionDeniedError):  # kofi can't spend the fund
        rs.request_payment(account=team["kofi"], assistance=a, entity_id=entity.id, from_account_id=bank.id)
    rs.request_payment(account=officer, assistance=a, entity_id=entity.id, from_account_id=bank.id)
    payment = PaymentRequest.objects.get(id=a.payment_id)
    assert a.status == "payment_requested" and payment.kind == "assistance"
    assert payment.description == f"Welfare assistance {case.reference}"  # no welfare details in Finance
    assert "Rent" not in payment.description and payment.category.name == "Welfare and assistance given"
    fin.decide_payment(actor=team["approver2"], payment=payment, decision="approved")
    rs.sync_payment(a)
    assert a.status == "payment_requested"  # approved isn't paid
    with django_capture_on_commit_callbacks(execute=True):
        fin.change_payment(actor=_manager(entity, officer, team), payment=payment, action="settle")
    a.refresh_from_db()
    assert a.status == "paid" and a.history[-1]["action"] == "paid"


def _manager(entity, officer, team):
    """Someone other than the preparer keeps the account, and sends the money."""
    entity.accounts.update(keeper=team["kofi"])
    fin.grant_access(account=officer, entity=entity, grantee=team["kofi"], level=G.MANAGE)
    return team["kofi"]


@pytest.mark.django_db
def test_a_rejected_payment_returns_assistance_to_approved(family_group, team, django_capture_on_commit_callbacks):
    officer = team["officer"]
    from apps.departments.finance.tests.test_finance_phase2 import _grant_perm

    _grant_perm(officer, family_group, fin.PERM_CREATE_COLLECTIVE)
    entity = fin.create_financial_entity(account=officer, family_group=family_group, name="Fund", entity_type="family_fund")
    fin.grant_access(account=officer, entity=entity, grantee=team["approver2"], level=G.APPROVE)
    bank = fin.add_account(actor=officer, entity=entity, name="Bank", opening_balance="5000", keeper=officer)
    case = _approved_case(team, family_group)
    a = rs.request_assistance(account=officer, case=case, kind="financial", description="Rent", amount="100")
    rs.decide_assistance(account=team["approver"], assistance=a, approve=True)
    rs.request_payment(account=officer, assistance=a, entity_id=entity.id, from_account_id=bank.id)
    with django_capture_on_commit_callbacks(execute=True):
        fin.decide_payment(actor=team["approver2"], payment=PaymentRequest.objects.get(id=a.payment_id), decision="rejected", reason="Wrong fund")
    a.refresh_from_db()
    assert a.status == "approved" and a.payment_id is None


# --- emergencies ------------------------------------------------------------------------------


@pytest.fixture
def responders(family_group):
    r1 = _member("resp1", family_group)
    _grant(r1, family_group, rs.PERM_RESPOND)
    r2 = _member("resp2", family_group)
    _grant(r2, family_group, rs.PERM_RESPOND)
    admin = _member("wadmin", family_group)
    _grant(admin, family_group, wf.PERM_ADMIN)
    return r1, r2, admin


@pytest.mark.django_db
def test_reporting_alerts_responders_without_details(family_group, team, responders):
    _ = responders
    inc = rs.report_incident(account=team["kofi"], family_group=family_group, kind="medical", priority="critical",
                             description="Grandma collapsed at home, conscious", affected=[team["ama"].person])
    assert inc.reference.startswith(f"INC-{timezone.localdate().year}-") and inc.status == "reported"
    alerts = Notification.objects.filter(source_object_id=str(inc.id))
    recipients = {n.recipient.username for n in alerts}
    assert {"resp1", "resp2", "officer"} <= recipients and "kofi" not in recipients
    for n in alerts:
        assert n.locked_preview == "Emergency alert" and "collapsed" not in n.title and n.priority == "urgent"
    with pytest.raises(ValidationPlatformError):
        rs.report_incident(account=team["kofi"], family_group=family_group, kind="nonsense")
    outsider_inc = rs.report_incident(account=team["kofi"], family_group=family_group, kind="other")  # minimal details are fine
    assert outsider_inc.description == ""


@pytest.mark.django_db
def test_who_can_see_an_incident(family_group, team, responders):
    r1, _, _ = responders
    inc = rs.report_incident(account=team["kofi"], family_group=family_group, kind="accident", affected=[team["ama"].person])
    assert rs.can_see_incident(team["kofi"], inc) and rs.can_see_incident(team["ama"], inc)
    assert rs.can_see_incident(r1, inc) and rs.can_see_incident(team["officer"], inc)
    assert not rs.can_see_incident(team["approver"], inc)
    with pytest.raises(PermissionDeniedError):
        rs.acknowledge(account=team["ama"], incident=inc)  # affected people don't acknowledge
    with pytest.raises(PermissionDeniedError):
        rs.add_update(account=team["approver"], incident=inc, text="x")


@pytest.mark.django_db
def test_acknowledge_assign_and_resolve_are_separate_steps(family_group, team, responders):
    r1, r2, _ = responders
    inc = rs.report_incident(account=team["kofi"], family_group=family_group, kind="medical", affected=[team["ama"].person])
    rs.acknowledge(account=r1, incident=inc)
    assert inc.status == "acknowledged" and inc.coordinator == r1 and inc.acknowledged_by == r1
    resp = rs.assign_responder(account=r1, incident=inc, responder=r2, role="Drive her to the hospital")
    task = Task.objects.get(id=resp.task_id)
    assert task.originating_department == "D15" and inc.status == "responding"
    rs.set_status(account=r1, incident=inc, status="stabilised", note="Admitted to ward 3")
    with pytest.raises(ValidationPlatformError, match="resolve"):
        rs.set_status(account=r1, incident=inc, status="resolved")
    with pytest.raises(ValidationPlatformError, match="seen isn't a resolution"):
        rs.resolve(account=r1, incident=inc, confirmation="ok")
    with pytest.raises(PermissionDeniedError):
        rs.resolve(account=team["kofi"], incident=inc, confirmation="She is home and well, confirmed by Ama")
    rs.resolve(account=r1, incident=inc, confirmation="Discharged and home; confirmed by phone with Ama")
    assert inc.status == "resolved" and inc.resolved_by == r1
    with pytest.raises(ValidationPlatformError):
        rs.set_status(account=r1, incident=inc, status="responding")
    rs.close_or_reopen(account=r1, incident=inc, action="close", reason="Follow-up done")
    rs.close_or_reopen(account=r1, incident=inc, action="reopen", reason="Readmitted")
    assert inc.status == "responding"
    kinds = list(inc.updates.values_list("kind", flat=True))
    assert kinds.count("status") >= 5 and "assignment" in kinds


@pytest.mark.django_db
def test_unacknowledged_emergencies_escalate_once(family_group, team, responders):
    _, _, admin = responders
    inc = rs.report_incident(account=team["kofi"], family_group=family_group, kind="fire", priority="critical")
    assert rs.escalate_unacknowledged() == 0  # not yet late
    later = timezone.now() + datetime.timedelta(minutes=11)
    assert rs.escalate_unacknowledged(now=later) == 1
    assert Notification.objects.filter(recipient=admin, title__contains="UNANSWERED").exists()
    assert rs.escalate_unacknowledged(now=later + datetime.timedelta(hours=1)) == 0
    low = rs.report_incident(account=team["kofi"], family_group=family_group, kind="housing", priority="elevated")
    assert rs.escalate_unacknowledged(now=timezone.now() + datetime.timedelta(minutes=60)) == 0
    rs.acknowledge(account=responders[0], incident=low)
    assert rs.escalate_unacknowledged(now=timezone.now() + datetime.timedelta(hours=3)) == 0
    inc.refresh_from_db()
    assert inc.updates.filter(kind="escalation").count() == 1


@pytest.mark.django_db
def test_incident_can_become_a_welfare_case(family_group, team, responders):
    r1 = responders[0]
    inc = rs.report_incident(account=team["kofi"], family_group=family_group, kind="flood", priority="critical",
                             affected=[team["ama"].person])
    case = rs.open_case_from(account=r1, incident=inc, category_id=_cat("domestic-emergency"))
    assert inc.case == case and case.urgency == "emergency" and case.beneficiary_person == team["ama"].person
    with pytest.raises(ValidationPlatformError):
        rs.open_case_from(account=r1, incident=inc, category_id=_cat("domestic-emergency"))


# --- emergency contacts --------------------------------------------------------------------------


@pytest.mark.django_db
def test_contacts_are_private_until_an_incident_is_open(family_group, team, responders):
    r1 = responders[0]
    ama = team["ama"]
    with pytest.raises(ValidationPlatformError, match="phone"):
        rs.save_contact(account=ama, data={"name": "Yaw"})
    with pytest.raises(ValidationPlatformError, match="own emergency contact"):
        rs.save_contact(account=ama, data={"name": "Me", "username": "ama"})
    c = rs.save_contact(account=ama, data={"name": "Kofi", "username": "kofi", "relationship": "brother",
                                           "may_receive_information": True, "consent_given": "true"})
    rs.save_contact(account=ama, data={"name": "Dr Mensah", "phone": "+233 20 000 0000", "purpose": "medical"})
    with pytest.raises(PermissionDeniedError):
        rs.save_contact(account=team["kofi"], data={"name": "x"}, contact=c)
    assert c.consent_given and c.account == team["kofi"]
    with pytest.raises(PermissionDeniedError):
        rs.contacts_visible_to(account=r1, person=ama.person, family_group=family_group)
    inc = rs.report_incident(account=team["officer"], family_group=family_group, kind="medical", affected=[ama.person])
    assert Notification.objects.filter(recipient=team["kofi"], title__contains="Emergency involving").exists()
    assert len(rs.contacts_visible_to(account=r1, person=ama.person, family_group=family_group)) == 2
    with pytest.raises(PermissionDeniedError):  # a plain member, not a responder
        rs.contacts_visible_to(account=team["approver"], person=ama.person, family_group=family_group)
    rs.resolve(account=r1, incident=inc, confirmation="All well, confirmed with Ama in person")
    with pytest.raises(PermissionDeniedError):
        rs.contacts_visible_to(account=r1, person=ama.person, family_group=family_group)
    assert EmergencyContact.objects.filter(person=ama.person).count() == 2


@pytest.mark.django_db
def test_api_round_trip(family_group, team, responders):
    r1 = responders[0]
    kofi = _client("kofi", family_group)
    res = kofi.post("/api/v1/welfare/incidents/", {"kind": "medical", "priority": "high", "description": "Fell down the stairs",
                                                  "affected": [str(team["ama"].person.id)]}, format="json")
    assert res.status_code == 201, res.content
    inc_id = res.json()["id"]
    listing = kofi.get("/api/v1/welfare/incidents/").json()
    assert "112" in listing["notice"] and listing["can_respond"] is False and listing["incidents"][0]["id"] == inc_id
    assert "description" not in listing["incidents"][0]  # list rows stay brief
    other = _client("approver", family_group)
    assert other.get(f"/api/v1/welfare/incidents/{inc_id}/").status_code == 403
    assert all(i["id"] != inc_id for i in other.get("/api/v1/welfare/incidents/").json()["incidents"])
    resp = _client("resp1", family_group)
    body = resp.post(f"/api/v1/welfare/incidents/{inc_id}/acknowledge/").json()
    assert body["status"] == "acknowledged" and body["coordinator"] == "resp1"
    body = resp.post(f"/api/v1/welfare/incidents/{inc_id}/assign/", {"username": "resp2", "role": "Call the clinic"}, format="json").json()
    assert body["responders"][0]["username"] == "resp2" and body["responders"][0]["task_id"]
    assert resp.post(f"/api/v1/welfare/incidents/{inc_id}/resolve/", {"confirmation": "short"}, format="json").status_code == 400
    ama = _client("ama", family_group)
    assert ama.post("/api/v1/welfare/emergency-contacts/", {"name": "Kofi", "username": "kofi"}, format="json").status_code == 201
    contacts = resp.get(f"/api/v1/welfare/incidents/{inc_id}/contacts/{team['ama'].person.id}/").json()
    assert contacts[0]["name"] == "Kofi"
    mine = ama.get("/api/v1/welfare/emergency-contacts/").json()
    assert ama.patch(f"/api/v1/welfare/emergency-contacts/{mine[0]['id']}/", {"phone": "+233 1"}, format="json").json()["phone"] == "+233 1"
    assert kofi.delete(f"/api/v1/welfare/emergency-contacts/{mine[0]['id']}/").status_code == 403
    # Assistance through the API.
    case = _approved_case(team, family_group)
    off = _client("officer", family_group)
    res = off.post(f"/api/v1/welfare/cases/{case.id}/assistance/", {"kind": "service", "description": "Lift to the clinic"}, format="json")
    assert res.status_code == 201, res.content
    aid = res.json()["id"]
    app = _client("approver", family_group)
    rows = app.get(f"/api/v1/welfare/cases/{case.id}/assistance/").json()
    assert rows[0]["can_decide"] is True
    assert app.post(f"/api/v1/welfare/assistance/{aid}/decide/", {"approve": True}, format="json").json()["status"] == "approved"
    assert Assistance.objects.get(id=aid).approved_by == team["approver"]
    assert Incident.objects.get(id=inc_id).acknowledged_by == r1
