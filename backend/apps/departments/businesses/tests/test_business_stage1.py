"""D06 Stage 1: registry review, independent workspaces, ownership, governance, compliance."""

import datetime
from decimal import Decimal

import pytest
from django.utils import timezone

from apps.departments.businesses import services as bs
from apps.departments.businesses.models import BusinessEvent, BusinessOwnershipInterest
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.platform.notifications.models import Notification
from apps.departments.properties import services as ps
from apps.departments.properties.tests.test_property_stage1 import _client, _grant, _member


@pytest.fixture
def ppl(family_group):
    people = {n: _member(n, family_group) for n in ("kofi", "ama", "esi", "yaw", "admin", "verifier")}
    _grant(people["admin"], family_group, bs.PERM_ADMIN, "d01.admin", "d07.finance.view_all")
    _grant(people["verifier"], family_group, bs.PERM_VERIFY)
    return people


def _shop(ppl, family_group, name="Kofi Hardware"):
    b = bs.propose_business(account=ppl["kofi"], family_group=family_group, name=name, structure="llc", industry="retail")
    bs.review_registration(account=ppl["admin"], business=b, decision="approve")
    return b


@pytest.mark.django_db
def test_registration_review_and_family_sees_registry_basics_only(family_group, ppl):
    b = bs.propose_business(account=ppl["kofi"], family_group=family_group, name="Kofi Hardware", structure="llc",
                            registration_number="CS-1234")
    assert b.status == "proposed" and "owner" in bs.actions_for(ppl["kofi"], b)  # he runs the workspace…
    assert not b.ownership_interests.exists()  # …which is not ownership
    assert bs.actions_for(ppl["ama"], b) == set()
    with pytest.raises(ValidationPlatformError) as dup:
        bs.propose_business(account=ppl["ama"], family_group=family_group, name="Other", registration_number="cs-1234")
    assert dup.value.code == "possible_duplicate"
    with pytest.raises(PermissionDeniedError):
        bs.review_registration(account=ppl["kofi"], business=b, decision="approve")
    bs.review_registration(account=ppl["verifier"], business=b, decision="approve")
    assert b.status == "active"
    assert bs.actions_for(ppl["ama"], b) == {"basic"}
    assert bs.actions_for(ppl["admin"], b) == {"basic"}  # family administrators get no business-confidential access (§2.1)
    body = _client("ama", family_group).get(f"/api/v1/businesses/{b.id}/").json()
    assert body["name"] == "Kofi Hardware" and "registration_number" not in body and "interests" not in body
    assert "members" not in body
    with pytest.raises(PermissionDeniedError):
        bs.set_status(account=ppl["ama"], business=b, status="dormant")


@pytest.mark.django_db
def test_workspaces_are_independent_and_roles_scope_modules(family_group, ppl):
    shop, farm = _shop(ppl, family_group), _shop(ppl, family_group, "Ama Farms")
    bs.add_member(account=ppl["kofi"], business=shop, member=ppl["esi"], role="finance_admin")
    assert "read:finance" in bs.actions_for(ppl["esi"], shop) and "read:ownership" not in bs.actions_for(ppl["esi"], shop)
    assert "read:finance" not in bs.actions_for(ppl["esi"], farm)  # one workspace never opens another
    with pytest.raises(PermissionDeniedError):
        bs.add_member(account=ppl["esi"], business=shop, member=ppl["yaw"], role="staff")
    bs.add_member(account=ppl["kofi"], business=shop, member=ppl["ama"], role="administrator")
    with pytest.raises(PermissionDeniedError, match="owner"):
        bs.add_member(account=ppl["ama"], business=shop, member=ppl["yaw"], role="owner")
    with pytest.raises(ValidationPlatformError, match="another workspace owner"):
        bs.end_member(account=ppl["kofi"], business=shop, member_row=bs.membership(ppl["kofi"], shop), reason="leaving")
    bs.add_member(account=ppl["kofi"], business=shop, member=ppl["yaw"], role="auditor")
    assert "read:ownership" in bs.actions_for(ppl["yaw"], shop) and "edit:ownership" not in bs.actions_for(ppl["yaw"], shop)
    bs.set_modules(account=ppl["kofi"], business=shop, modules=["registry", "ownership"])
    acts = bs.actions_for(ppl["esi"], shop)
    assert "read:finance" in acts and "edit:finance" not in acts  # disabled: readable, not writable (§2.3)


@pytest.mark.django_db
def test_external_professionals_are_scoped_and_expire(family_group, ppl):
    shop = _shop(ppl, family_group)
    with pytest.raises(ValidationPlatformError, match="expiry"):
        bs.add_member(account=ppl["kofi"], business=shop, member=ppl["yaw"], role="professional", modules=["finance"],
                      profession="Accountant", purpose="Year-end")
    m = bs.add_member(account=ppl["kofi"], business=shop, member=ppl["yaw"], role="professional", modules=["finance"],
                      profession="Accountant", purpose="Year-end accounts", expires_on=timezone.localdate() + datetime.timedelta(days=30))
    acts = bs.actions_for(ppl["yaw"], shop)
    assert "read:finance" in acts and "edit:finance" not in acts and "manage" not in acts and "read:ownership" not in acts
    m.expires_on = timezone.localdate() - datetime.timedelta(days=1)
    m.save()
    assert "read:finance" not in bs.actions_for(ppl["yaw"], shop)


@pytest.mark.django_db
def test_ownership_verification_keeps_voting_and_economic_apart(family_group, ppl):
    shop = _shop(ppl, family_group)
    a = bs.add_reported_interest(account=ppl["kofi"], business=shop, holder_person=ppl["kofi"].person, share_percentage="60",
                                 voting_percentage="80", kind="shareholder")
    c = bs.add_reported_interest(account=ppl["ama"], business=shop, holder_name="Ama", share_percentage="40", voting_percentage="30")
    with pytest.raises(PermissionDeniedError):
        bs.verify_interest(account=ppl["kofi"], interest=a, decision="verified", basis="Register of members")
    with pytest.raises(PermissionDeniedError):
        bs.verify_interest(account=ppl["admin"], interest=a, decision="verified", basis="x")  # registry admin isn't a verifier
    bs.verify_interest(account=ppl["verifier"], interest=a, decision="verified", basis="Register of members, 2026")
    with pytest.raises(ValidationPlatformError, match="100%"):  # 80 + 30 voting
        bs.verify_interest(account=ppl["verifier"], interest=c, decision="verified", basis="Share certificate")
    bs.verify_interest(account=ppl["verifier"], interest=c, decision="disputed", basis="Voting rights conflict with the register")
    assert c.verification_status == "disputed"


@pytest.mark.django_db
def test_ownership_changes_apply_only_when_approved_independently(family_group, ppl):
    shop = _shop(ppl, family_group)
    a = bs.add_reported_interest(account=ppl["ama"], business=shop, holder_person=ppl["kofi"].person, share_percentage="80",
                                 voting_percentage="100")
    bs.verify_interest(account=ppl["verifier"], interest=a, decision="verified", basis="Incorporation documents")
    with pytest.raises(PermissionDeniedError):  # ama isn't in the workspace
        bs.propose_change(account=ppl["ama"], business=shop, from_interest=a, percentage="25", effective_on="2026-11-01", reason="Gift",
                          to_holder_person=ppl["ama"].person)
    with pytest.raises(ValidationPlatformError, match="no more than"):
        bs.propose_change(account=ppl["kofi"], business=shop, from_interest=a, percentage="90", effective_on="2026-11-01",
                          reason="Gift", to_holder_person=ppl["ama"].person)
    ch = bs.propose_change(account=ppl["kofi"], business=shop, from_interest=a, percentage="25", voting_percentage="10",
                           effective_on="2026-11-01", reason="Gift to Ama", to_holder_person=ppl["ama"].person, value="0")
    a.refresh_from_db()
    assert a.share_percentage == Decimal("80.000")  # nothing changes until approved
    _grant(ppl["kofi"], family_group, bs.PERM_VERIFY)
    with pytest.raises(PermissionDeniedError):
        bs.decide_change(account=ppl["kofi"], change=ch, approve=True, note="ok")
    bs.decide_change(account=ppl["verifier"], change=ch, approve=True, note="Signed transfer instrument seen")
    a.refresh_from_db()
    new = ch.resulting_interest
    assert a.share_percentage == Decimal("55.000") and a.voting_percentage == Decimal("90.000")
    assert new.holder_person == ppl["ama"].person and new.share_percentage == Decimal("25.000") and new.verification_status == "verified"
    assert [h["action"] for h in a.history][-1] == "reduced"


@pytest.mark.django_db
def test_appointments_grant_no_workspace_access(family_group, ppl):
    shop = _shop(ppl, family_group)
    with pytest.raises(ValidationPlatformError, match="basis"):
        bs.appoint(account=ppl["kofi"], business=shop, role="director", starts_on="2026-01-01", basis="", person=ppl["ama"].person)
    a = bs.appoint(account=ppl["kofi"], business=shop, role="director", starts_on="2026-01-01", basis="Board resolution 3/2026",
                   person=ppl["ama"].person, authority="Signs cheques with one other director")
    bs.add_reported_interest(account=ppl["kofi"], business=shop, holder_person=ppl["ama"].person, share_percentage="10")
    assert bs.actions_for(ppl["ama"], shop) == {"basic"}  # a director and claimed shareholder is still not a workspace user
    bs.end_appointment(account=ppl["kofi"], appointment=a, reason="Resigned")
    assert a.ends_on == timezone.localdate()


@pytest.mark.django_db
def test_licence_reminders_and_professional_reviews(family_group, ppl):
    shop = _shop(ppl, family_group)
    bs.add_member(account=ppl["kofi"], business=shop, member=ppl["esi"], role="compliance_officer")
    lic = bs.add_licence(account=ppl["esi"], business=shop, kind="licence", name="Trading licence", authority="Accra Metro",
                         expires_on=timezone.localdate() + datetime.timedelta(days=20))
    bs.add_licence(account=ppl["esi"], business=shop, kind="permit", name="Fire permit", expires_on=timezone.localdate() + datetime.timedelta(days=200))
    m = bs.add_member(account=ppl["kofi"], business=shop, member=ppl["yaw"], role="professional", modules=["finance"], profession="Auditor",
                      purpose="Audit", expires_on=timezone.localdate() + datetime.timedelta(days=200))
    assert bs.business_daily(today=timezone.localdate() + datetime.timedelta(days=91)) == {"licence_reminders": 1, "access_reviews": 1, "contract_reminders": 0}
    assert Notification.objects.filter(recipient=ppl["kofi"], title__contains="Trading licence").exists()
    assert bs.business_daily(today=timezone.localdate() + datetime.timedelta(days=92))["licence_reminders"] == 0
    renewal = bs.add_licence(account=ppl["esi"], business=shop, kind="licence", name="Trading licence 2027", renews=lic)
    lic.refresh_from_db()
    assert lic.renewed_by == renewal and m.review_due


@pytest.mark.django_db
def test_shared_services_give_scoped_read_access_to_the_provider(family_group, ppl):
    shop, group = _shop(ppl, family_group), bs.propose_business(account=ppl["esi"], family_group=family_group, name="Family Holdings")
    with pytest.raises(ValidationPlatformError, match="approved"):
        bs.arrange_service(account=ppl["kofi"], client=shop, provider=group, service="Accounting", modules=["finance"], review_on="2027-06-01")
    bs.review_registration(account=ppl["admin"], business=group, decision="approve")
    assert "read:finance" not in bs.actions_for(ppl["esi"], shop)
    s = bs.arrange_service(account=ppl["kofi"], client=shop, provider=group, service="Accounting", modules=["finance"], review_on="2027-06-01")
    acts = bs.actions_for(ppl["esi"], shop)
    assert "read:finance" in acts and "edit:finance" not in acts and "read:ownership" not in acts
    bs.end_service(account=ppl["kofi"], service=s, reason="Hired our own accountant")
    assert "read:finance" not in bs.actions_for(ppl["esi"], shop)


@pytest.mark.django_db
def test_business_owned_property_follows_the_business(family_group, ppl):
    shop = _shop(ppl, family_group)
    with pytest.raises(ValidationPlatformError):
        ps.propose_property(account=ppl["ama"], family_group=family_group, name="Shop premises", ownership="business", business_id=str(shop.id))
    prop = ps.propose_property(account=ppl["kofi"], family_group=family_group, name="Shop premises", ownership="business",
                               business_id=str(shop.id))
    bs.add_member(account=ppl["kofi"], business=shop, member=ppl["esi"], role="administrator")
    assert "owner" in ps.actions_for(ppl["esi"], prop)
    _grant(ppl["ama"], family_group, ps.PERM_ADMIN)
    ps.review_registration(account=ppl["ama"], prop=prop, decision="approve")
    assert "tenants" not in ps.actions_for(ppl["yaw"], prop)


@pytest.mark.django_db
def test_api_round_trip(family_group, ppl):
    kofi = _client("kofi", family_group)
    res = kofi.post("/api/v1/businesses/", {"name": "Tema Bakery", "structure": "sole_proprietorship"}, format="json")
    assert res.status_code == 201 and res.json()["review_status"] == "pending"
    bid = res.json()["id"]
    admin = _client("admin", family_group)
    assert admin.post(f"/api/v1/businesses/{bid}/actions/review/", {"decision": "approve"}, format="json").json()["status"] == "active"
    body = kofi.post(f"/api/v1/businesses/{bid}/actions/member/", {"username": "esi", "role": "operations_manager"}, format="json").json()
    assert any(m["username"] == "esi" for m in body["members"])
    body = kofi.post(f"/api/v1/businesses/{bid}/actions/unit/", {"kind": "branch", "name": "Ashaiman branch"}, format="json").json()
    assert body["units"][0]["name"] == "Ashaiman branch"
    body = kofi.post(f"/api/v1/businesses/{bid}/actions/legal-entity/", {"name": "Tema Bakery Ltd", "registration_number": "CS-9"},
                     format="json").json()
    assert body["relationships"][0]["kind"] == "operates"
    assert admin.get(f"/api/v1/businesses/{bid}/").json().get("members") is None
    assert kofi.post(f"/api/v1/businesses/{bid}/actions/status/", {"status": "dissolved"}, format="json").status_code == 400
    assert BusinessEvent.objects.filter(business_id=bid).count() >= 4
    assert BusinessOwnershipInterest.objects.filter(business_id=bid).count() == 0


@pytest.mark.django_db
def test_a_claim_that_cant_fit_beside_verified_ownership_is_refused(family_group, ppl):
    """a 40% verified and a 100% claim can't both stand."""
    shop = _shop(ppl, family_group)
    a = bs.add_reported_interest(account=ppl["ama"], business=shop, holder_name="Ama", share_percentage="40", voting_percentage="40")
    bs.verify_interest(account=ppl["verifier"], interest=a, decision="verified", basis="Register of members")
    with pytest.raises(ValidationPlatformError, match="past 100%"):
        bs.add_reported_interest(account=ppl["ama"], business=shop, holder_name="Yaw", share_percentage="100")
    assert bs.add_reported_interest(account=ppl["ama"], business=shop, holder_name="Yaw", share_percentage="60").share_percentage == 60
