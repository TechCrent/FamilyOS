import pytest
from django.test import RequestFactory
from rest_framework.test import APIClient

from apps.platform.authn.services import login_with_password
from apps.departments.businesses.models import BusinessOwnershipInterest


@pytest.mark.django_db
def test_business_proposal_does_not_verify_ownership(
    account, membership, family_group, role_assignment
):
    factory = RequestFactory()
    request = factory.post("/api/v1/auth/login/")
    request.request_id = "test"
    request.META["REMOTE_ADDR"] = "127.0.0.1"
    _, token = login_with_password(device_fingerprint="pytest-device", 
        request=request,
        username="ada",
        password="CorrectHorseBattery1!",
        family_group_id=str(family_group.id),
    )
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
    client.defaults["HTTP_X_FAMILY_GROUP_ID"] = str(family_group.id)

    created = client.post(
        "/api/v1/businesses/",
        {"name": "Dev Trading Co", "industry": "retail", "country": "Ghana"},
        format="json",
    )
    assert created.status_code == 201
    assert created.json()["status"] == "proposed"
    business_id = created.json()["id"]

    interest = client.post(
        f"/api/v1/businesses/{business_id}/interests/",
        {"holder_person_id": str(account.person_id), "share_percentage": "50.000"},
        format="json",
    )
    assert interest.status_code == 201
    assert interest.json()["verification_status"] == BusinessOwnershipInterest.VerificationStatus.REPORTED
