"""D18 phases 2–4: reviews, requests, subscriptions, collections, guides.

A review is not a verified fact. A request decision only records a view.
A subscription record is not a payment, and a reminder does not say one happened.
"""

import datetime

import pytest
from django.test import RequestFactory
from django.utils import timezone
from rest_framework.test import APIClient

from apps.platform.authn.services import login_with_password
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.departments.directory import services as dr
from apps.departments.directory.models import ApplicationListing, Review, ServiceProvider
from apps.departments.directory.tasks import directory_daily_task
from apps.departments.directory.views import _request_payload, _subscription_payload
from apps.departments.finance.models import Transaction
from apps.platform.notifications.models import Notification

PASSWORD = "CorrectHorseBattery1!"


def _member(username, family_group):
    from apps.departments.families.models import FamilyMembership
    from apps.platform.identity.models import Person, UserAccount

    person = Person.objects.create(legal_name=username.title(), date_of_birth=datetime.date(1985, 1, 1))
    account = UserAccount.objects.create_user(username=username, password=PASSWORD, person=person)
    FamilyMembership.objects.create(family_group=family_group, person=person, status=FamilyMembership.MembershipStatus.ACTIVE)
    return account


def _grant(account, family_group, code):
    from apps.platform.authz.models import Permission, Role, RoleAssignment

    role = Role.objects.create(family_group=family_group, code=f"r-{account.username}-{code}", name=code, department="D18")
    role.permissions.add(Permission.objects.get_or_create(code=code, defaults={"name": code, "department": "D18"})[0])
    RoleAssignment.objects.create(account=account, family_group=family_group, role=role)


def _client(username, family_group):
    request = RequestFactory().post("/api/v1/auth/login/")
    request.request_id = "t"
    request.META["REMOTE_ADDR"] = "127.0.0.1"
    _, token = login_with_password(request=request, username=username, password=PASSWORD,
                                   device_fingerprint=f"{username}-d", family_group_id=str(family_group.id))
    c = APIClient()
    c.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
    c.defaults["HTTP_X_FAMILY_GROUP_ID"] = str(family_group.id)
    return c


def _app(account, family_group, **data):
    return dr.create_listing(account=account, family_group=family_group, model=ApplicationListing,
                             data={"name": "Notion", "description": "Notes", **data})


@pytest.fixture
def ama(family_group):
    return _member("ama", family_group)


@pytest.fixture
def kofi(family_group):
    return _member("kofi", family_group)


@pytest.mark.django_db
def test_personal_subscription_hidden_from_directory_admin(family_group, ama, kofi):
    admin = _member("diradmin", family_group)
    _grant(admin, family_group, dr.PERM_ADMIN)
    mine = dr.create_subscription(account=ama, family_group=family_group, data={"name": "My Spotify", "scope": "personal"})
    family = dr.create_subscription(account=ama, family_group=family_group, data={"name": "Family Microsoft 365", "scope": "family"})
    assert dr.can_see_subscription(dr.Ctx(ama, family_group), mine)
    assert not dr.can_see_subscription(dr.Ctx(kofi, family_group), mine)
    assert not dr.can_see_subscription(dr.Ctx(admin, family_group), mine)
    assert dr.can_see_subscription(dr.Ctx(admin, family_group), family)
    dr.share_subscription(account=ama, subscription=mine, recipient=kofi)
    assert dr.can_see_subscription(dr.Ctx(kofi, family_group), mine)
    assert not dr.can_see_subscription(dr.Ctx(admin, family_group), mine)
    assert _subscription_payload(mine, dr.Ctx(ama, family_group))["payment_confirmed"] is False


@pytest.mark.django_db
def test_requester_cannot_decide_own_request(family_group, ama, kofi):
    req = dr.submit_request(account=ama, family_group=family_group, data={
        "request_type": "add_application", "reason": "We need a shared notes app", "estimated_cost": "about GHS 0",
    })
    _grant(ama, family_group, dr.PERM_APPROVE)
    with pytest.raises(PermissionDeniedError):
        dr.decide_request(account=ama, request=req, decision="approved", rationale="I say yes")
    with pytest.raises(PermissionDeniedError):
        dr.decide_request(account=kofi, request=req, decision="approved", rationale="No permission")
    _grant(kofi, family_group, dr.PERM_APPROVE)
    dr.decide_request(account=kofi, request=req, decision="approved", rationale="Worth cataloguing")
    req.refresh_from_db()
    assert req.status == "decided" and req.decision == "approved" and req.decided_by == kofi
    verify = dr.submit_request(account=ama, family_group=family_group, data={"request_type": "verify_provider", "reason": "Please check this provider"})
    with pytest.raises(PermissionDeniedError):
        dr.decide_request(account=kofi, request=verify, decision="approved", rationale="Catalogue approval is not provider verification")
    _grant(ama, family_group, dr.PERM_VERIFY)
    with pytest.raises(PermissionDeniedError):
        dr.decide_request(account=ama, request=verify, decision="approved", rationale="My own request")
    _grant(kofi, family_group, dr.PERM_VERIFY)
    dr.decide_request(account=kofi, request=verify, decision="deferred", rationale="Needs the licence number")
    verify.refresh_from_db()
    assert verify.status == "decided" and verify.decision == "deferred"


@pytest.mark.django_db
def test_decision_does_not_change_application_status(family_group, ama, kofi):
    app = _app(ama, family_group, name="TikTok")
    assert app.status == "proposed"
    before = Transaction.objects.count()
    req = dr.submit_request(account=ama, family_group=family_group, data={
        "request_type": "review_application", "reason": "Should this be listed as approved?",
        "application_id": str(app.id), "estimated_cost": "GHS 0, not a purchase",
    })
    _grant(kofi, family_group, dr.PERM_APPROVE)
    dr.decide_request(account=kofi, request=req, decision="approved", rationale="Catalogue view only")
    app.refresh_from_db()
    req.refresh_from_db()
    assert app.status == "proposed"
    assert Transaction.objects.count() == before
    payload = _request_payload(req)
    assert payload["effect"] == "record_only"
    assert "does not install" in payload["effect_note"]


@pytest.mark.django_db
def test_review_cannot_be_stored_as_independently_verified(family_group, ama):
    app = _app(ama, family_group, name="Signal")
    with pytest.raises(ValidationPlatformError, match="independently verified"):
        dr.create_review(account=ama, application=app, data={"basis": "independently_verified", "body": "I checked the vendor"})
    with pytest.raises(ValidationPlatformError, match="independently verified"):
        dr.create_review(account=ama, application=app, data={"body": "Fine", "official": True})
    review = dr.create_review(account=ama, application=app, data={"basis": "user_review", "body": "Useful for the family chat", "rating": 4})
    app.refresh_from_db()
    assert review.basis == "user_review" and app.status == "proposed"
    assert "not a guarantee" in Review.NOT_A_GUARANTEE
    assert not hasattr(review, "verified") or getattr(review, "verified", None) in (None, False)


@pytest.mark.django_db
def test_author_cannot_self_approve_family_recommendation(family_group, ama, kofi):
    app = _app(ama, family_group, name="LibreOffice")
    review = dr.create_review(account=ama, application=app, data={"basis": "user_review", "body": "I like it for letters"})
    _grant(ama, family_group, dr.PERM_APPROVE)
    with pytest.raises(PermissionDeniedError):
        dr.revise_review(account=ama, review=review, data={"basis": "family_approved"})
    with pytest.raises(PermissionDeniedError):
        dr.endorse_review(account=ama, review=review, basis="family_approved")
    review.refresh_from_db()
    assert review.basis == "user_review"
    _grant(kofi, family_group, dr.PERM_APPROVE)
    dr.endorse_review(account=kofi, review=review, basis="family_approved")
    dr.revise_review(account=ama, review=review, data={"body": "Still good, with the family note"})
    review.refresh_from_db()
    app.refresh_from_db()
    assert review.basis == "family_approved" and review.body.startswith("Still good")
    assert "I like it for letters" in list(review.revisions.values_list("body", flat=True))
    assert app.status == "proposed"
    with pytest.raises(ValidationPlatformError, match="department scope"):
        dr.create_review(account=kofi, application=app, data={"basis": "department_approved", "body": "For finance"})
    dept = dr.create_review(account=kofi, application=app, data={
        "basis": "department_approved", "body": "For finance", "department_scope_note": "Finance department only",
    })
    assert dept.basis == "department_approved" and dept.department_scope_note == "Finance department only"


@pytest.mark.django_db
def test_credential_text_rejected_on_subscription_notes(family_group, ama):
    app = _app(ama, family_group, name="Mail")
    with pytest.raises(ValidationPlatformError, match="Vault"):
        dr.create_subscription(account=ama, family_group=family_group, data={"name": "Mail", "notes": "admin password=Sup3rS3cret!"})
    with pytest.raises(ValidationPlatformError, match="Vault"):
        dr.create_subscription(account=ama, family_group=family_group,
                               data={"name": "Mail", "renewal_instructions": "api_key: sk_live_123456"})
    with pytest.raises(ValidationPlatformError, match="payment confirmed"):
        dr.create_subscription(account=ama, family_group=family_group, data={"name": "Mail", "payment_confirmed": True})
    before = Transaction.objects.count()
    sub = dr.create_subscription(account=ama, family_group=family_group, data={
        "name": "Mail", "notes": "The login is in the vault", "finance_reference": "d07-ref-1", "payment_confirmed": False,
    })
    assert sub.finance_reference == "d07-ref-1" and Transaction.objects.count() == before
    with pytest.raises(ValidationPlatformError, match="Vault"):
        dr.create_guide(account=ama, application=app, data={"kind": "account_setup", "title": "Setup", "body": "password=Sup3rS3cret!"})
    guide = dr.create_guide(account=ama, application=app, data={"kind": "getting_started", "title": "Start here", "body": "Open the app and sign in from the vault."})
    assert guide.version == 1 and guide.author == ama


@pytest.mark.django_db
def test_collection_hides_items_the_viewer_cannot_see(family_group, ama, kofi):
    secret = _app(ama, family_group, name="Ama Secret App", scope="personal")
    shared = _app(ama, family_group, name="Family Notion", scope="family")
    provider = dr.create_listing(account=ama, family_group=family_group, model=ServiceProvider,
                                 data={"name": "ECG", "provider_type": "utility", "scope": "family"})
    col = dr.create_collection(account=ama, family_group=family_group, data={"name": "Tools", "kind": "family"})
    dr.add_collection_item(account=ama, collection=col, application=secret)
    dr.add_collection_item(account=ama, collection=col, application=shared)
    dr.add_collection_item(account=ama, collection=col, provider=provider)
    items = dr.collection_items_for(dr.Ctx(kofi, family_group), col)
    names = [i["name"] for i in items]
    assert names == ["Family Notion", "ECG"]
    assert "Ama Secret App" not in str(items) and str(secret.id) not in str(items)
    personal = dr.create_collection(account=ama, family_group=family_group, data={"name": "Mine", "kind": "personal"})
    assert personal not in dr.visible_collections(account=kofi, family_group=family_group)
    dr.share_collection(account=ama, collection=personal, recipient=kofi)
    assert personal in dr.visible_collections(account=kofi, family_group=family_group)


@pytest.mark.django_db
def test_reminder_does_not_claim_payment_happened(family_group, ama):
    soon = timezone.localdate() + datetime.timedelta(days=7)
    sub = dr.create_subscription(account=ama, family_group=family_group, data={
        "name": "Family cloud", "scope": "family", "status": "active", "renewal_on": soon.isoformat(),
    })
    assert directory_daily_task.run()["reminded"] == 1
    note = Notification.objects.get(recipient=ama, source_object_id=str(sub.id))
    assert note.department == "D18"
    assert "not confirmation that payment happened" in note.body
    assert "was renewed" in note.body
    assert "payment received" not in note.body.lower()
    assert "successfully" not in note.body.lower()
    sub.refresh_from_db()
    assert sub.last_reminded_on == timezone.localdate()
    assert directory_daily_task.run()["reminded"] == 0
    assert Notification.objects.filter(recipient=ama, source_object_id=str(sub.id)).count() == 1


@pytest.mark.django_db
def test_cross_family_isolation(family_group, other_family, ama, kofi):
    app = _app(ama, family_group, name="Shared notes", scope="family")
    review = dr.create_review(account=ama, application=app, data={"body": "Fine for us", "basis": "personal_recommendation"})
    req = dr.submit_request(account=ama, family_group=family_group, data={"request_type": "new_category", "reason": "Gardens"})
    sub = dr.create_subscription(account=ama, family_group=family_group, data={"name": "Family cloud", "scope": "family"})
    col = dr.create_collection(account=ama, family_group=family_group, data={"name": "Tools", "kind": "family"})
    outsider = _member("outsider", other_family)
    assert not dr.can_see_subscription(dr.Ctx(outsider, family_group), sub)
    assert not dr.can_see_subscription(dr.Ctx(outsider, other_family), sub)
    assert dr.visible_requests(account=outsider, family_group=family_group) == []
    assert dr.visible_requests(account=outsider, family_group=other_family) == []
    assert dr.visible_collections(account=outsider, family_group=family_group) == []
    with pytest.raises(PermissionDeniedError):
        dr.visible_reviews(account=outsider, application=app)
    with pytest.raises(PermissionDeniedError):
        dr.revise_review(account=outsider, review=review, data={"body": "nope"})
    assert req not in dr.visible_requests(account=kofi, family_group=family_group)


@pytest.mark.django_db
def test_withdraw_only_before_a_decision_and_only_by_requester(family_group, ama, kofi):
    req = dr.submit_request(account=ama, family_group=family_group, data={"request_type": "retire_listing", "reason": "Unused"})
    with pytest.raises(PermissionDeniedError):
        dr.withdraw_request(account=kofi, request=req)
    _grant(kofi, family_group, dr.PERM_APPROVE)
    dr.mark_request_under_review(account=kofi, request=req)
    dr.withdraw_request(account=ama, request=req)
    req.refresh_from_db()
    assert req.status == "withdrawn"
    with pytest.raises(ValidationPlatformError):
        dr.decide_request(account=kofi, request=req, decision="declined", rationale="Too late")


@pytest.mark.django_db
def test_api_effect_is_record_only(family_group, ama, kofi):
    c = _client("ama", family_group)
    app = c.post("/api/v1/directory/applications/", {"name": "WhatsApp", "scope": "family"}, format="json").json()
    review = c.post(f"/api/v1/directory/applications/{app['id']}/reviews/",
                    {"basis": "user_review", "body": "Good for the family group chat", "rating": 5}, format="json")
    assert review.status_code == 201, review.content
    assert "not a guarantee" in review.json()["not_a_guarantee"]
    assert review.json()["basis"] == "user_review"
    req = c.post("/api/v1/directory/requests/", {"request_type": "review_application", "reason": "Please look", "application_id": app["id"]}, format="json")
    assert req.status_code == 201 and req.json()["effect"] == "record_only"
    _grant(kofi, family_group, dr.PERM_APPROVE)
    decided = _client("kofi", family_group).post(
        f"/api/v1/directory/requests/{req.json()['id']}/decide/",
        {"decision": "deferred", "rationale": "Need a longer look"}, format="json",
    )
    assert decided.status_code == 200, decided.content
    assert decided.json()["effect"] == "record_only" and decided.json()["decision"] == "deferred"
    assert c.get(f"/api/v1/directory/applications/{app['id']}/").json()["status"] == "proposed"
