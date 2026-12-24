import pytest
from django.test import RequestFactory
from rest_framework.test import APIClient

from apps.platform.authn.services import login_with_password
from apps.departments.families.models import FamilyMembership


@pytest.fixture
def dual_finance_clients(account, other_account, membership, family_group, role_assignment):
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
def test_personal_finance_entity_not_visible_without_grant(dual_finance_clients):
    ada, other = dual_finance_clients
    created = ada.post(
        "/api/v1/finance/entities/",
        {
            "name": "Ada personal",
            "entity_type": "person",
            "personal": True,
            "primary_currency": "GHS",
        },
        format="json",
    )
    assert created.status_code == 201
    entity_id = created.json()["id"]

    other_list = other.get("/api/v1/finance/entities/")
    assert other_list.status_code == 200
    assert all(item["id"] != entity_id for item in other_list.json())

    denied = other.get(f"/api/v1/finance/entities/{entity_id}/")
    assert denied.status_code == 403

    account = ada.post(
        f"/api/v1/finance/entities/{entity_id}/accounts/",
        {"name": "Mobile money", "account_type": "mobile_money", "masked_reference": "***1234"},
        format="json",
    )
    assert account.status_code == 201
