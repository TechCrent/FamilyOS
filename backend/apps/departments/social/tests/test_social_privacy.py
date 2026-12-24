import pytest
from django.test import RequestFactory
from rest_framework.test import APIClient

from apps.platform.authn.services import login_with_password
from apps.departments.families.models import FamilyMembership


@pytest.mark.django_db
def test_personal_social_relationship_private_by_default(
    account, other_account, membership, family_group, role_assignment
):
    FamilyMembership.objects.get_or_create(
        family_group=family_group,
        person=other_account.person,
        defaults={"status": FamilyMembership.MembershipStatus.ACTIVE},
    )
    factory = RequestFactory()

    def client_for(username):
        request = factory.post("/api/v1/auth/login/")
        request.request_id = "test"
        request.META["REMOTE_ADDR"] = "127.0.0.1"
        _, token = login_with_password(device_fingerprint="pytest-device", 
            request=request,
            username=username,
            password="CorrectHorseBattery1!",
            family_group_id=str(family_group.id),
        )
        c = APIClient()
        c.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
        return c

    ada = client_for("ada")
    other = client_for("other")

    created = ada.post(
        "/api/v1/social/relationships/",
        {
            "counterpart_name": "Childhood Friend",
            "relationship_category": "friend",
            "description": "Private personal relationship",
        },
        format="json",
    )
    assert created.status_code == 201
    relationship_id = created.json()["id"]

    assert any(
        item["id"] == relationship_id for item in ada.get("/api/v1/social/relationships/").json()
    )
    assert all(
        item["id"] != relationship_id
        for item in other.get("/api/v1/social/relationships/").json()
    )

    denied = other.post(
        f"/api/v1/social/relationships/{relationship_id}/interactions/",
        {"summary": "Should fail"},
        format="json",
    )
    assert denied.status_code == 403
