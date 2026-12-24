import pytest
from django.test import RequestFactory
from rest_framework.test import APIClient

from apps.platform.authn.services import login_with_password
from apps.departments.families.models import FamilyMembership, FamilyRelationship
from apps.platform.identity.models import Person


@pytest.mark.django_db
def test_genealogy_and_membership_status(
    account, membership, family_group, role_assignment
):
    from apps.platform.authz.models import Permission

    # Changing someone's membership needs d02.members.manage (D02 Stage 2).
    role_assignment.role.permissions.add(
        Permission.objects.get_or_create(code="d02.members.manage", defaults={"name": "Manage members", "department": "D02"})[0]
    )
    child = Person.objects.create(legal_name="Ama Appiah (Dev)", preferred_name="Ama")
    child_membership = FamilyMembership.objects.create(
        family_group=family_group,
        person=child,
        status=FamilyMembership.MembershipStatus.ACTIVE,
    )
    FamilyRelationship.objects.create(
        family_group=family_group,
        from_person=account.person,
        to_person=child,
        relationship_type=FamilyRelationship.RelationshipType.BIOLOGICAL_PARENT,
        recorded_by=account,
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

    tree = client.get(f"/api/v1/families/genealogy/{child.id}/")
    assert tree.status_code == 200
    assert any(
        p["person"]["id"] == str(account.person_id) for p in tree.json()["parents"]
    )

    status_change = client.post(
        f"/api/v1/families/members/{child_membership.id}/status/",
        {"status": "suspended", "reason": "Temporary hold"},
        format="json",
    )
    assert status_change.status_code == 200
    assert status_change.json()["status"] == "suspended"
    child_membership.refresh_from_db()
    assert child_membership.events.filter(event_type="status_changed").exists()
