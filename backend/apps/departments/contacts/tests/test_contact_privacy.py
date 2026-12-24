import pytest
from django.test import RequestFactory
from rest_framework.test import APIClient

from apps.platform.authn.services import login_with_password
from apps.departments.contacts.models import ContactChannel, ContactIdentity, ContactRecord


@pytest.mark.django_db
def test_personal_contacts_are_private(
    account, other_account, membership, family_group, role_assignment
):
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
    # other_account may not have membership/password setup from fixture name "other"
    from apps.departments.families.models import FamilyMembership

    FamilyMembership.objects.get_or_create(
        family_group=family_group,
        person=other_account.person,
        defaults={"status": FamilyMembership.MembershipStatus.ACTIVE},
    )
    other = client_for("other")

    created = ada.post(
        "/api/v1/contacts/",
        {
            "ownership_type": "personal",
            "display_name": "Private Doctor",
            "channel_type": "phone",
            "value": "+233000000000",
        },
        format="json",
    )
    assert created.status_code == 201

    ada_list = ada.get("/api/v1/contacts/")
    assert any(item["display_name"] == "Private Doctor" for item in ada_list.json())

    other_list = other.get("/api/v1/contacts/")
    assert all(item["display_name"] != "Private Doctor" for item in other_list.json())


@pytest.mark.django_db
def test_sensitive_family_channel_hidden_without_permission(
    account, membership, family_group, role_assignment
):
    identity = ContactIdentity.objects.create(display_name="Family Lawyer")
    record = ContactRecord.objects.create(
        identity=identity,
        ownership_type=ContactRecord.OwnershipType.FAMILY,
        family_group=family_group,
    )
    ContactChannel.objects.create(
        record=record,
        channel_type="phone",
        value="+233111111111",
        is_sensitive=True,
        is_primary=True,
    )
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
    listed = client.get("/api/v1/contacts/")
    item = next(i for i in listed.json() if i["display_name"] == "Family Lawyer")
    assert item["channels"] == []
