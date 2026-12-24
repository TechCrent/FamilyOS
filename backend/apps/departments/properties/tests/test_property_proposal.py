import pytest
from django.test import RequestFactory
from rest_framework.test import APIClient

from apps.platform.authn.services import login_with_password
from apps.departments.properties.models import Property, PropertyInterest


@pytest.mark.django_db
def test_property_proposal_does_not_create_verified_ownership(
    account, membership, family_group, role_assignment, person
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
        "/api/v1/properties/",
        {
            "name": "Accra Family House",
            "property_type": "residential",
            "city": "Accra",
            "country": "Ghana",
        },
        format="json",
    )
    assert created.status_code == 201
    assert created.json()["status"] == "proposed"
    prop = Property.objects.get(id=created.json()["id"])
    assert prop.interests.count() == 0

    interest = client.post(
        f"/api/v1/properties/{prop.id}/interests/",
        {
            "interest_type": "legal_ownership",
            "holder_person_id": str(person.id),
            "share_percentage": "100.000",
        },
        format="json",
    )
    assert interest.status_code == 201
    assert interest.json()["verification_status"] == "reported"
    row = PropertyInterest.objects.get(id=interest.json()["id"])
    assert row.verification_status == PropertyInterest.VerificationStatus.REPORTED
