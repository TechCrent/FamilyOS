import pytest
from django.test import RequestFactory
from rest_framework.test import APIClient

from apps.platform.approvals.models import ApprovalAssignment, ApprovalRequest
from apps.platform.authn.services import login_with_password


@pytest.fixture
def dual_clients(account, other_account, membership, family_group, role_assignment):
    from apps.departments.families.models import FamilyMembership

    FamilyMembership.objects.create(
        family_group=family_group,
        person=other_account.person,
        status=FamilyMembership.MembershipStatus.ACTIVE,
    )
    factory = RequestFactory()

    def login(username):
        request = factory.post("/api/v1/auth/login/")
        request.request_id = "test"
        request.META["REMOTE_ADDR"] = "127.0.0.1"
        _, token = login_with_password(device_fingerprint="pytest-device", 
            request=request,
            username=username,
            password="CorrectHorseBattery1!",
            family_group_id=str(family_group.id),
        )
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
        client.defaults["HTTP_X_FAMILY_GROUP_ID"] = str(family_group.id)
        return client

    return login("ada"), login("other")


@pytest.mark.django_db
def test_approval_queue_and_sod_via_api(dual_clients, account, other_account, family_group):
    ada_client, other_client = dual_clients
    created = ada_client.post(
        "/api/v1/approvals/requests/",
        {
            "title": "Add archive item",
            "department": "D02",
            "summary": "Please approve",
            "submit": True,
        },
        format="json",
    )
    assert created.status_code == 201
    assert created.json()["status"] == "in_review"
    request_id = created.json()["id"]
    req = ApprovalRequest.objects.get(id=request_id)
    ApprovalAssignment.objects.create(request=req, assignee=other_account)

    denied = ada_client.post(
        f"/api/v1/approvals/requests/{request_id}/decide/",
        {"decision": "approve", "reason": "self"},
        format="json",
    )
    assert denied.status_code == 403

    queue = other_client.get("/api/v1/approvals/queue/")
    assert queue.status_code == 200
    assert any(item["id"] == request_id for item in queue.json())

    ok = other_client.post(
        f"/api/v1/approvals/requests/{request_id}/decide/",
        {"decision": "approve", "reason": "Looks good"},
        format="json",
    )
    assert ok.status_code == 201
    assert ok.json()["content_hash"]
    assert ok.json()["request_status"] == "approved"


@pytest.mark.django_db
def test_reject_requires_reason(dual_clients, other_account, family_group):
    ada_client, other_client = dual_clients
    created = ada_client.post(
        "/api/v1/approvals/requests/",
        {"title": "Needs reject", "department": "D02", "submit": True},
        format="json",
    )
    request_id = created.json()["id"]
    ApprovalAssignment.objects.create(
        request=ApprovalRequest.objects.get(id=request_id), assignee=other_account
    )

    missing = other_client.post(
        f"/api/v1/approvals/requests/{request_id}/decide/",
        {"decision": "reject"},
        format="json",
    )
    assert missing.status_code == 400

    rejected = other_client.post(
        f"/api/v1/approvals/requests/{request_id}/decide/",
        {"decision": "reject", "reason": "Incomplete evidence"},
        format="json",
    )
    assert rejected.status_code == 201
    assert rejected.json()["request_status"] == "rejected"


@pytest.mark.django_db
def test_withdraw_and_discussion_visibility(dual_clients, other_account, family_group):
    ada_client, other_client = dual_clients
    created = ada_client.post(
        "/api/v1/approvals/requests/",
        {"title": "Clarify me", "department": "D02", "submit": True},
        format="json",
    )
    request_id = created.json()["id"]
    ApprovalAssignment.objects.create(
        request=ApprovalRequest.objects.get(id=request_id), assignee=other_account
    )

    private = other_client.post(
        f"/api/v1/approvals/requests/{request_id}/discussions/",
        {"body": "Approver-only note", "visibility": "approver"},
        format="json",
    )
    assert private.status_code == 201

    public = other_client.post(
        f"/api/v1/approvals/requests/{request_id}/discussions/",
        {"body": "Please add evidence", "visibility": "requester"},
        format="json",
    )
    assert public.status_code == 201
    assert public.json()["request_status"] == "clarification"

    requester_view = ada_client.get(f"/api/v1/approvals/requests/{request_id}/")
    assert requester_view.status_code == 200
    bodies = [d["body"] for d in requester_view.json()["discussions"]]
    assert "Please add evidence" in bodies
    assert "Approver-only note" not in bodies

    assignee_view = other_client.get(
        f"/api/v1/approvals/requests/{request_id}/discussions/"
    )
    assert len(assignee_view.json()) == 2

    withdrawn = ada_client.post(
        f"/api/v1/approvals/requests/{request_id}/withdraw/",
        {"reason": "No longer needed"},
        format="json",
    )
    assert withdrawn.status_code == 200
    assert withdrawn.json()["status"] == "withdrawn"


@pytest.mark.django_db
def test_emergency_requires_justification(dual_clients):
    ada_client, _ = dual_clients
    bad = ada_client.post(
        "/api/v1/approvals/requests/",
        {"title": "Urgent", "department": "D02", "is_emergency": True},
        format="json",
    )
    assert bad.status_code == 400

    # A9: emergency approvals are for welfare only.
    not_welfare = ada_client.post(
        "/api/v1/approvals/requests/",
        {"title": "Urgent", "department": "D02", "is_emergency": True, "emergency_justification": "Safety"},
        format="json",
    )
    assert not_welfare.status_code == 400

    ok = ada_client.post(
        "/api/v1/approvals/requests/",
        {
            "title": "Urgent",
            "department": "D15",
            "is_emergency": True,
            "emergency_justification": "Safety incident response",
        },
        format="json",
    )
    assert ok.status_code == 201
