"""D18 Phase 1 (spec §3-8, §15-16, §24 business rules)."""

import datetime

import pytest
from django.test import RequestFactory
from rest_framework.test import APIClient

from apps.platform.authn.services import login_with_password
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.departments.directory import services as dr
from apps.departments.directory.models import ApplicationListing, DirectoryCategory, ServiceProvider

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


@pytest.fixture
def ama(family_group):
    return _member("ama", family_group)


@pytest.fixture
def kofi(family_group):
    return _member("kofi", family_group)


def _app(account, family_group, **data):
    return dr.create_listing(account=account, family_group=family_group, model=ApplicationListing,
                             data={"name": "Notion", "description": "Notes", **data})


def _sees(account, family_group, listing):
    return dr.can_see(dr.Ctx(account, family_group), listing)


@pytest.mark.django_db
def test_categories_seeded():
    assert DirectoryCategory.objects.filter(family_group=None, kind="application").count() == 15
    assert DirectoryCategory.objects.filter(family_group=None, kind="service").count() == 12


@pytest.mark.django_db
def test_personal_listings_are_private_even_from_directory_admins(family_group, ama, kofi):
    admin = _member("admin", family_group)
    _grant(admin, family_group, dr.PERM_ADMIN)
    mine = _app(ama, family_group, name="My Netflix", scope="personal")
    family = _app(ama, family_group, name="Family Google Workspace", scope="family")
    assert _sees(kofi, family_group, family) and not _sees(kofi, family_group, mine)
    assert not _sees(admin, family_group, mine)  # §15: no one's private subscriptions
    dr.share_listing(account=ama, listing=mine, recipient=kofi)
    assert _sees(kofi, family_group, mine)


@pytest.mark.django_db
def test_scoped_listings(family_group, ama, kofi):
    from apps.departments.businesses.models import Business

    business = Business.objects.create(family_group=family_group, name="Family Farms", review_status="approved", status="active")
    dept = _app(ama, family_group, name="Finance tool", scope="department")
    assert not _sees(kofi, family_group, dept)  # department listings: their own people only
    with pytest.raises(ValidationPlatformError):
        _app(ama, family_group, name="x", scope="business", scope_object_id="00000000-0000-0000-0000-000000000000")
    biz = _app(ama, family_group, name="Farm ledger", scope="business", scope_object_id=str(business.id))
    # A business listing follows D05/D06 business visibility (family members, per D06).
    assert _sees(kofi, family_group, biz)
    business.is_archived = True
    business.save()
    assert not _sees(kofi, family_group, biz)  # the business is no longer visible, so neither is its listing
    assert _sees(ama, family_group, biz)  # the listing's owner still sees it


@pytest.mark.django_db
def test_listings_never_hold_credentials(family_group, ama):
    with pytest.raises(ValidationPlatformError, match="Vault"):
        _app(ama, family_group, name="Router", notes="admin password=Sup3rS3cret!")
    with pytest.raises(ValidationPlatformError, match="Vault"):
        _app(ama, family_group, name="Stripe", description="api_key: sk_live_123456")
    with pytest.raises(ValidationPlatformError):
        _app(ama, family_group, name="Bad link", website="javascript:alert(1)")
    with pytest.raises(ValidationPlatformError):
        _app(ama, family_group, name="Ghost", vault_reference="00000000-0000-0000-0000-000000000000")
    ok = _app(ama, family_group, name="Router", notes="Admin login is in the vault", website="https://192.168.1.1.example.com")
    assert ok.notes


@pytest.mark.django_db
def test_approval_is_separate_and_blocking_is_a_security_decision(family_group, ama, kofi):
    """Rules 1, 9, 18."""
    app = _app(ama, family_group, name="TikTok")
    dr.set_application_status(account=ama, listing=app, status="under_review")  # the owner may ask for review
    with pytest.raises(PermissionDeniedError):
        dr.set_application_status(account=ama, listing=app, status="approved")
    approver = _member("approver", family_group)
    _grant(approver, family_group, dr.PERM_APPROVE)
    with pytest.raises(ValidationPlatformError):
        dr.set_application_status(account=approver, listing=app, status="approved_with_restrictions")  # describe them
    dr.set_application_status(account=approver, listing=app, status="approved_with_restrictions", restrictions="Over-16s only")
    with pytest.raises(PermissionDeniedError):
        dr.set_application_status(account=approver, listing=app, status="blocked", reason="Privacy")
    security = _member("security", family_group)
    _grant(security, family_group, dr.PERM_BLOCK)
    dr.set_application_status(account=security, listing=app, status="blocked", reason="Data sent abroad")
    with pytest.raises(PermissionDeniedError):
        dr.set_application_status(account=approver, listing=app, status="approved")  # can't override a block
    assert app.status == "blocked"


@pytest.mark.django_db
def test_provider_verification_records_what_was_checked(family_group, ama, kofi):
    provider = dr.create_listing(account=ama, family_group=family_group, model=ServiceProvider,
                                 data={"name": "Kwame Plumbing", "provider_type": "contractor"})
    assert provider.verification == "unverified"
    _grant(ama, family_group, dr.PERM_VERIFY)
    with pytest.raises(PermissionDeniedError):
        dr.verify_provider(account=ama, provider=provider, level="independently_verified", what_was_checked="x", evidence="y")
    with pytest.raises(ValidationPlatformError):
        dr.verify_provider(account=ama, provider=provider, level="licence_checked", what_was_checked="", evidence="")
    dr.verify_provider(account=ama, provider=provider, level="licence_checked",
                       what_was_checked="Plumbing trade licence", evidence="Licence no. GH-PL-2231, seen 18 Nov")
    provider.refresh_from_db()
    record = provider.verifications.get()
    assert provider.verification == "licence_checked" and record.checked_by == ama and "GH-PL-2231" in record.evidence
    service = dr.add_service(account=ama, provider=provider, data={"name": "Emergency call-outs", "areas_served": "Accra"})
    assert service.provider == provider


@pytest.mark.django_db
def test_archiving_keeps_history(family_group, ama):
    app = _app(ama, family_group, name="Old app")
    dr.set_archived(account=ama, listing=app, archived=True, reason="Replaced")
    assert ApplicationListing.objects.filter(id=app.id, is_archived=True).exists()
    assert app not in dr.visible(account=ama, family_group=family_group, model=ApplicationListing)
    dr.set_archived(account=ama, listing=app, archived=False)
    assert app in dr.visible(account=ama, family_group=family_group, model=ApplicationListing)


@pytest.mark.django_db
def test_other_families_see_nothing(family_group, other_family, ama):
    app = _app(ama, family_group, name="Shared", scope="family")
    outsider = _member("outsider", other_family)
    assert not _sees(outsider, family_group, app)
    assert not _sees(outsider, other_family, app)


@pytest.mark.django_db
def test_search_respects_scope(family_group, ama, kofi):
    from apps.platform.authz.record_visibility import visible_record_ids

    private = _app(ama, family_group, name="Ama's private app", scope="personal")
    public = _app(ama, family_group, name="Family app", scope="family")
    seen = visible_record_ids(account=kofi, family_group=family_group, object_type="DirectoryApplication",
                              object_ids=[private.id, public.id])
    assert seen == {str(public.id)}


@pytest.mark.django_db
def test_api_flow(family_group, ama, kofi):
    c = _client("ama", family_group)
    cats = c.get("/api/v1/directory/categories/?kind=application").json()
    r = c.post("/api/v1/directory/applications/", {"name": "WhatsApp", "category_id": cats[0]["id"], "platforms": ["ios", "android"],
                                                   "tags": "chat, family"}, format="json")
    assert r.status_code == 201, r.content
    assert r.json()["tags"] == ["chat", "family"] and r.json()["status"] == "proposed"
    k = _client("kofi", family_group)
    assert [a["name"] for a in k.get("/api/v1/directory/applications/?q=whats").json()] == ["WhatsApp"]
    p = c.post("/api/v1/directory/providers/", {"name": "ECG", "provider_type": "utility", "scope": "family"}, format="json").json()
    assert c.post(f"/api/v1/directory/providers/{p['id']}/services/", {"name": "Prepaid meter top-up"}, format="json").status_code == 201
    assert [s["name"] for s in k.get(f"/api/v1/directory/providers/{p['id']}/").json()["services"]] == ["Prepaid meter top-up"]
    assert [e["action"] for e in c.get(f"/api/v1/directory/providers/{p['id']}/history/").json()] == ["created", "service_added"]
