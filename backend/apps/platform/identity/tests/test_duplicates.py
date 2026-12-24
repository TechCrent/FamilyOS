import pytest
from django.test import RequestFactory
from rest_framework.test import APIClient

from apps.platform.authn.services import login_with_password
from apps.platform.identity.models import Person


@pytest.mark.django_db
def test_duplicate_candidates_do_not_merge(account, membership, family_group):
    Person.objects.create(legal_name="Ada Appiah Twin", preferred_name="Ada")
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

    response = client.get("/api/v1/identity/people/duplicate-candidates/?q=Ada")
    assert response.status_code == 200
    body = response.json()
    assert body["auto_merge"] is False
    assert len(body["candidates"]) >= 1

    variation = client.post(
        f"/api/v1/identity/people/{account.person_id}/name-variations/",
        {"name": "Adwoa", "name_type": "nickname"},
        format="json",
    )
    assert variation.status_code == 201
