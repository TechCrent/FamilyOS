"""Per-record visibility (ADR 0001): registry rules and the surfaces using them."""

import datetime
import uuid

import pytest
from django.utils import timezone

from apps.platform.authz.record_visibility import (
    can_view_record,
    is_registered,
    register,
    visible_record_ids,
)


def _member(username, family_group, *, dob=datetime.date(1990, 1, 1)):
    from apps.departments.families.models import FamilyMembership
    from apps.platform.identity.models import Person, UserAccount

    person = Person.objects.create(legal_name=username.title(), date_of_birth=dob)
    account = UserAccount.objects.create_user(
        username=username, password="CorrectHorseBattery1!", person=person
    )
    FamilyMembership.objects.create(
        family_group=family_group,
        person=person,
        status=FamilyMembership.MembershipStatus.ACTIVE,
    )
    return account


def _grant(account, family_group, code):
    from apps.platform.authz.models import Permission, Role, RoleAssignment

    perm, _ = Permission.objects.get_or_create(code=code, defaults={"name": code, "department": "D01"})
    role = Role.objects.create(
        family_group=family_group, code=f"r-{account.username}-{code}", name=code, department="D01"
    )
    role.permissions.add(perm)
    RoleAssignment.objects.create(account=account, family_group=family_group, role=role)


# ---- registry -------------------------------------------------------------------


def test_every_existing_department_record_type_has_a_rule():
    for object_type in (
        "ApprovalRequest",
        "Property",
        "Business",
        "LegalEntity",
        "ContactRecord",
        "SocialRelationship",
        "FinancialEntity",
        "Person",
    ):
        assert is_registered(object_type), object_type
    assert is_registered("person")  # case-insensitive


def test_duplicate_registration_is_refused():
    with pytest.raises(ValueError):
        register("ApprovalRequest")(lambda **kw: [])


@pytest.mark.django_db
def test_unknown_record_type_fails_closed(account, family_group, membership):
    assert not can_view_record(
        account=account, family_group=family_group, object_type="Mystery", object_id=str(uuid.uuid4())
    )


@pytest.mark.django_db
def test_non_member_sees_nothing(account, family_group, other_family, membership):
    from apps.departments.properties.models import Property

    prop = Property.objects.create(family_group=family_group, name="House", review_status="approved", status="active")
    outsider = _member("outsider", other_family)
    assert can_view_record(account=account, family_group=family_group, object_type="Property", object_id=prop.id)
    assert not can_view_record(
        account=outsider, family_group=family_group, object_type="Property", object_id=prop.id
    )


@pytest.mark.django_db
def test_invalid_ids_are_ignored(account, family_group, membership):
    assert visible_record_ids(
        account=account, family_group=family_group, object_type="Property", object_ids=["not-a-uuid", ""]
    ) == set()


# ---- department rules ---------------------------------------------------------


@pytest.mark.django_db
def test_approval_request_rule(account, family_group, membership):
    from apps.platform.approvals.models import ApprovalAssignment, ApprovalRequest

    approver = _member("approver", family_group)
    bystander = _member("bystander", family_group)
    req = ApprovalRequest.objects.create(family_group=family_group, department="D07", title="x", requester=account)
    ApprovalAssignment.objects.create(request=req, assignee=approver)
    for user, expected in ((account, True), (approver, True), (bystander, False)):
        assert can_view_record(
            account=user, family_group=family_group, object_type="ApprovalRequest", object_id=req.id
        ) is expected


@pytest.mark.django_db
def test_personal_contact_visible_only_to_owner(account, family_group, membership):
    from apps.departments.contacts.models import ContactIdentity, ContactRecord

    other = _member("other2", family_group)
    identity = ContactIdentity.objects.create(display_name="Dr Mensah")
    personal = ContactRecord.objects.create(
        identity=identity, ownership_type=ContactRecord.OwnershipType.PERSONAL, owner_account=account
    )
    family = ContactRecord.objects.create(
        identity=identity, ownership_type=ContactRecord.OwnershipType.FAMILY, family_group=family_group
    )
    assert can_view_record(account=account, family_group=family_group, object_type="ContactRecord", object_id=personal.id)
    assert not can_view_record(account=other, family_group=family_group, object_type="ContactRecord", object_id=personal.id)
    assert can_view_record(account=other, family_group=family_group, object_type="ContactRecord", object_id=family.id)


@pytest.mark.django_db
def test_relationship_visible_to_owner_and_shared(account, family_group, membership):
    from apps.departments.social.models import RelationshipShare, SocialRelationship

    friend = _member("friend", family_group)
    stranger = _member("stranger", family_group)
    rel = SocialRelationship.objects.create(
        owner_account=account, counterpart_name="Kofi", relationship_category="friend", family_group=family_group
    )
    RelationshipShare.objects.create(relationship=rel, account=friend, granted_by=account)
    for user, expected in ((account, True), (friend, True), (stranger, False)):
        assert can_view_record(
            account=user, family_group=family_group, object_type="SocialRelationship", object_id=rel.id
        ) is expected


@pytest.mark.django_db
def test_financial_entity_is_grant_based(account, family_group, membership):
    from apps.departments.finance.models import FinancialAccessGrant
    from apps.departments.finance.services import create_financial_entity

    from apps.platform.authz.models import Permission, Role, RoleAssignment
    from apps.platform.common.exceptions import PermissionDeniedError

    other = _member("other3", family_group)
    # D07 Phase 2: collective funds are set up by family finance administrators only.
    with pytest.raises(PermissionDeniedError):
        create_financial_entity(account=other, family_group=family_group, name="X", entity_type="family_fund")
    role = Role.objects.create(family_group=family_group, code="fin-admin", name="Finance admin", department="D07")
    role.permissions.add(Permission.objects.get_or_create(code="d07.entities.create", defaults={"name": "x", "department": "D07"})[0])
    RoleAssignment.objects.create(account=account, family_group=family_group, role=role)
    entity = create_financial_entity(
        account=account, family_group=family_group, name="Family fund", entity_type="family_fund"
    )
    assert can_view_record(account=account, family_group=family_group, object_type="FinancialEntity", object_id=entity.id)
    assert not can_view_record(account=other, family_group=family_group, object_type="FinancialEntity", object_id=entity.id)
    FinancialAccessGrant.objects.create(entity=entity, account=other, granted_by=account)
    assert can_view_record(account=other, family_group=family_group, object_type="FinancialEntity", object_id=entity.id)


# ---- surfaces -----------------------------------------------------------------


@pytest.mark.django_db
def test_activity_hides_events_about_records_user_cannot_see(account, family_group, membership):
    from apps.platform.activity.services import authorised_feed, publish_activity_event
    from apps.departments.social.models import SocialRelationship

    stranger = _member("stranger", family_group)
    rel = SocialRelationship.objects.create(
        owner_account=account, counterpart_name="Kofi", relationship_category="friend", family_group=family_group
    )
    publish_activity_event(
        family_group=family_group, department="D03", event_type="relationship.updated",
        title="Relationship with Kofi updated", source_object_type="SocialRelationship",
        source_object_id=str(rel.id),
    )
    publish_activity_event(
        family_group=family_group, department="D01", event_type="announcement", title="Family announcement",
    )
    stranger_titles = [e.title for e in authorised_feed(account=stranger, family_group=family_group)]
    assert stranger_titles == ["Family announcement"]
    owner_titles = {e.title for e in authorised_feed(account=account, family_group=family_group)}
    assert owner_titles == {"Family announcement", "Relationship with Kofi updated"}


@pytest.mark.django_db
def test_activity_page_fills_past_hidden_events(account, family_group, membership):
    from apps.platform.activity.services import authorised_feed, publish_activity_event

    publish_activity_event(family_group=family_group, department="D01", event_type="old", title="Visible old")
    for i in range(5):  # newer events about records the user can't see
        publish_activity_event(
            family_group=family_group, department="D07", event_type="hidden", title=f"Hidden {i}",
            source_object_type="FinancialEntity", source_object_id=str(uuid.uuid4()),
        )
    feed = authorised_feed(account=account, family_group=family_group, limit=1)
    assert [e.title for e in feed] == ["Visible old"]


@pytest.mark.django_db
def test_search_hides_entries_for_unseen_or_unknown_records(account, family_group, membership):
    from apps.platform.search.services import search, upsert_index_entry
    from apps.departments.social.models import SocialRelationship

    stranger = _member("stranger", family_group)
    rel = SocialRelationship.objects.create(
        owner_account=account, counterpart_name="Kofi Boateng", relationship_category="friend", family_group=family_group
    )
    upsert_index_entry(
        family_group=family_group, department="D03", object_type="SocialRelationship",
        object_id=str(rel.id), title="Kofi Boateng",
    )
    upsert_index_entry(
        family_group=family_group, department="D99", object_type="Unregistered",
        object_id=str(uuid.uuid4()), title="Kofi mystery",
    )
    assert [r["title"] for r in search(account=account, family_group=family_group, query="Kofi")] == ["Kofi Boateng"]
    assert search(account=stranger, family_group=family_group, query="Kofi") == []


@pytest.mark.django_db
def test_notification_masked_after_access_revoked(account, family_group, membership):
    from rest_framework.test import APIClient
    from django.test import RequestFactory

    from apps.platform.authn.services import login_with_password
    from apps.platform.notifications.services import create_notification
    from apps.departments.social.models import RelationshipShare, SocialRelationship

    friend = _member("friend", family_group)
    rel = SocialRelationship.objects.create(
        owner_account=account, counterpart_name="Kofi", relationship_category="friend", family_group=family_group
    )
    share = RelationshipShare.objects.create(relationship=rel, account=friend, granted_by=account)
    n = create_notification(
        recipient=friend, department="D03", title="Kofi's birthday", body="Kofi turns 40",
        family_group=family_group, source_object_type="SocialRelationship", source_object_id=str(rel.id),
        locked_preview="Relationship reminder",
    )

    rf = RequestFactory().post("/api/v1/auth/login/")
    rf.request_id = "t"
    rf.META["REMOTE_ADDR"] = "127.0.0.1"
    _, token = login_with_password(device_fingerprint="pytest-device", 
        request=rf, username="friend", password="CorrectHorseBattery1!", family_group_id=str(family_group.id)
    )
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
    client.defaults["HTTP_X_FAMILY_GROUP_ID"] = str(family_group.id)

    before = client.get("/api/v1/notifications/").json()[0]
    assert before["title"] == "Kofi's birthday" and before["restricted"] is False

    share.revoked_at = timezone.now()
    share.save(update_fields=["revoked_at"])

    after = client.get("/api/v1/notifications/").json()[0]
    assert after["restricted"] is True
    assert after["title"] == "Relationship reminder"
    assert after["body"] == ""
    detail = client.get(f"/api/v1/notifications/{n.id}/").json()
    assert detail["restricted"] is True
    assert "Kofi" not in str(detail)


@pytest.mark.django_db
def test_overview_counts_only_records_user_can_see(account, family_group, membership, role_assignment):
    from apps.departments.dashboards.services import build_family_overview
    from apps.departments.social.models import SocialRelationship

    other = _member("other4", family_group)
    _grant(other, family_group, "d02.members.view")
    SocialRelationship.objects.create(
        owner_account=account, counterpart_name="Private", relationship_category="friend", family_group=family_group
    )
    mine = build_family_overview(account=account, family_group=family_group)
    theirs = build_family_overview(account=other, family_group=family_group)
    assert mine.department_summaries["D03"]["relationship_count"] == 1
    assert theirs.department_summaries["D03"]["relationship_count"] == 0


@pytest.mark.django_db
def test_overview_without_member_access_shows_family_only(account, family_group, membership):
    from apps.departments.dashboards.models import FamilyOverviewSnapshot
    from apps.departments.dashboards.services import build_family_overview

    snap = build_family_overview(account=account, family_group=family_group)
    assert snap.hierarchy == {"family": {"id": str(family_group.id), "name": family_group.name}}
    assert snap.department_summaries == {}
    build_family_overview(account=account, family_group=family_group)
    assert FamilyOverviewSnapshot.objects.filter(generated_for=account).count() == 1
