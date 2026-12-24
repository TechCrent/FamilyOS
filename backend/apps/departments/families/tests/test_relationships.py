import pytest
from django.test import RequestFactory
from rest_framework.test import APIClient

from apps.platform.authn.services import login_with_password
from apps.platform.identity.models import Person


@pytest.mark.django_db
def test_create_and_list_relationships(
    account, membership, family_group, role_assignment, person
):
    other = Person.objects.create(legal_name="Ama Appiah", preferred_name="Ama")
    # Relationships are recorded between people in the family (D02 Stage 2).
    from apps.departments.families.models import FamilyMembership

    FamilyMembership.objects.create(family_group=family_group, person=other, status="active")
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
        "/api/v1/families/relationships/",
        {
            "from_person_id": str(person.id),
            "to_person_id": str(other.id),
            "relationship_type": "sibling",
        },
        format="json",
    )
    assert created.status_code == 201

    listed = client.get("/api/v1/families/relationships/")
    assert listed.status_code == 200
    assert any(item["relationship_type"] == "sibling" for item in listed.json())

    self_rel = client.post(
        "/api/v1/families/relationships/",
        {
            "from_person_id": str(person.id),
            "to_person_id": str(person.id),
            "relationship_type": "sibling",
        },
        format="json",
    )
    assert self_rel.status_code == 400
