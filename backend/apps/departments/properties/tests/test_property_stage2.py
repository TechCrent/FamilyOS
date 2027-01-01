"""D05 Stage 2: inspections, value, utilities, livestock, and rent into Finance."""

import datetime
from decimal import Decimal

import pytest
from django.test import RequestFactory
from django.utils import timezone
from rest_framework.test import APIClient

from apps.platform.authn.services import login_with_password
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.departments.properties import services as ps
from apps.departments.properties.models import PropertyInterest

PASSWORD = "CorrectHorseBattery1!"


def _member(username, family_group):
    from apps.departments.families.models import FamilyMembership
    from apps.platform.identity.models import Person, UserAccount

    person = Person.objects.create(legal_name=username.title(), date_of_birth=datetime.date(1980, 1, 1))
    account = UserAccount.objects.create_user(username=username, password=PASSWORD, person=person)
    FamilyMembership.objects.create(family_group=family_group, person=person, status=FamilyMembership.MembershipStatus.ACTIVE)
    return account


def _grant(account, family_group, *codes):
    from apps.platform.authz.models import Permission, Role, RoleAssignment

    role = Role.objects.create(family_group=family_group, code=f"r-{account.username}-{codes[0]}", name="r", department="D05")
    for code in codes:
        role.permissions.add(Permission.objects.get_or_create(code=code, defaults={"name": code, "department": "D05"})[0])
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
def ppl(family_group):
    people = {n: _member(n, family_group) for n in ("ama", "kofi", "esi", "yaw", "admin", "verifier")}
    _grant(people["admin"], family_group, ps.PERM_ADMIN)
    _grant(people["verifier"], family_group, ps.PERM_VERIFY)
    return people


def _family_house(ppl, family_group, **kw):
    prop = ps.propose_property(account=ppl["kofi"], family_group=family_group, name="East Legon House", city="Accra", **kw)
    if prop.review_status != "approved":  # a private property needs no review
        ps.review_registration(account=ppl["admin"], prop=prop, decision="approve")
    return prop


@pytest.mark.django_db
def test_a_hidden_propertys_inspection_is_invisible_to_a_non_grantee(family_group, ppl):
    prop = ps.propose_property(account=ppl["ama"], family_group=family_group, name="Ama's plot", ownership="individual",
                               property_type="land")
    if prop.review_status != "approved":  # a private property needs no review
        ps.review_registration(account=ppl["verifier"], prop=prop, decision="approve")
    contractor = ps.register_contractor(account=ppl["ama"], family_group=family_group, name="Kofi Build", trade="mason",
                                        username="kofi")
    inspection = ps.schedule_inspection(account=ppl["ama"], prop=prop, purpose="Boundary check", timing="one_off",
                                        contractor_id=contractor.id)
    ps.progress_inspection(account=ppl["ama"], inspection=inspection, action="start")
    ps.grant_access(account=ppl["ama"], prop=prop, grantee=ppl["kofi"], actions=["inspections"], purpose="On site")
    with pytest.raises(PermissionDeniedError, match="contractor"):
        ps.progress_inspection(account=ppl["kofi"], inspection=inspection, action="complete", findings="Walls sound")
    ps.revoke_access(account=ppl["ama"], prop=prop, grant=prop.grants.get(grantee=ppl["kofi"]), reason="Visit over")
    ps.progress_inspection(account=ppl["ama"], inspection=inspection, action="complete", findings="Walls sound")
    inspection.refresh_from_db()
    assert inspection.status == "completed"
    assert [h["action"] for h in inspection.history] == ["scheduled", "start", "complete"]
    assert ps.actions_for(ppl["kofi"], prop) == set()
    assert ps.actions_for(ppl["admin"], prop) == set()
    with pytest.raises(PermissionDeniedError):
        ps.get_property(account=ppl["kofi"], family_group=family_group, property_id=prop.id)
    hidden = _client("kofi", family_group)
    assert hidden.get(f"/api/v1/properties/{prop.id}/").status_code == 403
    assert hidden.post(f"/api/v1/properties/{prop.id}/inspections/", {"purpose": "Snoop", "timing": "one_off"},
                       format="json").status_code == 403
    assert str(prop.id) not in [row["id"] for row in hidden.get("/api/v1/properties/").json()]
    assert _client("admin", family_group).get(f"/api/v1/properties/{prop.id}/").status_code == 403
    seen = _client("ama", family_group).get(f"/api/v1/properties/{prop.id}/").json()
    assert seen["inspections"][0]["findings"] == "Walls sound"
    assert seen["inspections"][0]["purpose"] == "Boundary check"


@pytest.mark.django_db
def test_a_valuation_does_not_change_ownership(family_group, ppl):
    prop = _family_house(ppl, family_group)
    interest = ps.record_interest(account=ppl["kofi"], prop=prop, interest_type="legal_ownership",
                                  holder_person=ppl["kofi"].person, share_percentage="40")
    ps.verify_interest(account=ppl["verifier"], interest=interest, decision="verified", basis="Title deed")
    before = list(PropertyInterest.objects.filter(property=prop).values_list(
        "id", "share_percentage", "verification_status", "holder_person_id"))
    owner = prop.owner_person_id
    row = ps.record_valuation(account=ppl["admin"], prop=prop, amount="250000", as_of=timezone.localdate(),
                              basis="Compared with three sales on the same road", valued_by="Surveyor Mensah")
    prop.refresh_from_db()
    interest.refresh_from_db()
    assert row.currency == "GHS"
    assert prop.owner_person_id == owner
    assert list(PropertyInterest.objects.filter(property=prop).values_list(
        "id", "share_percentage", "verification_status", "holder_person_id")) == before
    assert interest.share_percentage == Decimal("40.000")


@pytest.mark.django_db
def test_utility_notes_reject_a_password(family_group, ppl):
    prop = _family_house(ppl, family_group)
    with pytest.raises(ValidationPlatformError, match="password"):
        ps.add_utility(account=ppl["admin"], prop=prop, kind="electricity", account_reference="ECG-19",
                       provider_name="ECG", notes="password=hunter2")
    with pytest.raises(ValidationPlatformError, match="password"):
        ps.add_utility(account=ppl["admin"], prop=prop, kind="internet", account_reference="api_key sk_live",
                       provider_name="FibreCo", notes="")
    assert prop.utilities.count() == 0
    ps.add_utility(account=ppl["admin"], prop=prop, kind="water", account_reference="GWCL-4", provider_name="GWCL",
                   notes="Meter is by the gate")
    assert prop.utilities.count() == 1


@pytest.mark.django_db
def test_livestock_count_only_changes_through_a_movement(family_group, ppl):
    prop = _family_house(ppl, family_group)
    today = timezone.localdate()
    with pytest.raises(ValidationPlatformError, match="Farm"):
        ps.add_livestock(account=ppl["admin"], prop=prop, species="goat", count=10, as_of=today)
    prop.property_type = "farm"
    prop.save(update_fields=["property_type", "updated_at"])
    unit = ps.add_farm_unit(account=ppl["admin"], prop=prop, name="North paddock", use="grazing")
    group = ps.add_livestock(account=ppl["admin"], prop=prop, species="goat", count=10, as_of=today, farm_unit_id=unit.id)
    group.count = 12
    with pytest.raises(ValidationPlatformError, match="movement"):
        group.save()
    group.refresh_from_db()
    assert group.count == 10
    ps.record_movement(account=ppl["admin"], group=group, kind="born", quantity=2, reason="Two kids")
    group.refresh_from_db()
    assert group.count == 12
    assert list(group.movements.values_list("kind", "quantity", "count_after")) == [("born", 2, 12)]


@pytest.mark.django_db
def test_rent_request_does_not_mark_the_charge_paid_until_finance_settles(family_group, ppl):
    from apps.departments.finance import services as fin
    from apps.departments.finance.models import PaymentRequest, Transaction

    prop = _family_house(ppl, family_group)
    start = timezone.localdate() - datetime.timedelta(days=70)
    tenancy = ps.create_tenancy(account=ppl["admin"], prop=prop, tenant_name="Mr Boateng",
                                tenant_contact="private note: ring only his sister", rent_amount="1500",
                                frequency="monthly", starts_on=start)
    ps.change_tenancy(account=ppl["admin"], tenancy=tenancy, action="activate")
    charges = list(tenancy.charges.order_by("due_on"))
    assert len(charges) >= 2
    entity = fin.create_financial_entity(account=ppl["admin"], family_group=family_group, name="Admin personal",
                                         entity_type="person")
    account = fin.add_account(actor=ppl["admin"], entity=entity, name="Cash", account_type="cash")
    ps.grant_access(account=ppl["admin"], prop=prop, grantee=ppl["esi"], actions=["tenants"], purpose="Letting agent")
    with pytest.raises(PermissionDeniedError):
        ps.request_rent_payment(account=ppl["esi"], charge=charges[0], entity_id=entity.id, from_account_id=account.id)
    ps.request_rent_payment(account=ppl["admin"], charge=charges[0], entity_id=entity.id, from_account_id=account.id)
    charges[0].refresh_from_db()
    assert charges[0].status == "payment_requested"
    payment = PaymentRequest.objects.get(id=charges[0].payment_id)
    assert payment.source_type == "property_rent" and payment.source_id == str(charges[0].id)
    assert payment.description == f"Rent {prop.name} due {charges[0].due_on.isoformat()}"
    assert "Boateng" not in payment.description and "sister" not in payment.description
    assert payment.status != PaymentRequest.Status.SETTLED
    assert not Transaction.objects.filter(source_id=str(payment.id)).exists()
    payment.status = PaymentRequest.Status.SETTLED
    payment.save(update_fields=["status"])
    ps.sync_rent_payment(charges[0])
    charges[0].refresh_from_db()
    assert charges[0].status == "paid"
    ps.request_rent_payment(account=ppl["admin"], charge=charges[1], entity_id=entity.id, from_account_id=account.id)
    charges[1].refresh_from_db()
    rejected = PaymentRequest.objects.get(id=charges[1].payment_id)
    rejected.status = PaymentRequest.Status.REJECTED
    rejected.save(update_fields=["status"])
    ps.sync_rent_payment(charges[1])
    charges[1].refresh_from_db()
    assert charges[1].status == "unpaid" and charges[1].payment_id is None


@pytest.mark.django_db
def test_another_family_gets_404(family_group, other_family, ppl):
    prop = _family_house(ppl, family_group)
    _member("outsider", other_family)
    outsider = _client("outsider", other_family)
    assert outsider.get(f"/api/v1/properties/{prop.id}/").status_code == 404
    assert outsider.post(f"/api/v1/properties/{prop.id}/inspections/", {"purpose": "Look", "timing": "one_off"},
                         format="json").status_code == 404
    assert outsider.get("/api/v1/properties/").json() == []


@pytest.mark.django_db
def test_a_fund_others_approve_never_learns_the_name_of_a_private_property(family_group, ppl):
    from apps.departments.finance import services as fin
    from apps.departments.finance.models import FinancialAccessGrant, PaymentRequest
    from apps.departments.properties.models import Property
    from apps.platform.notifications.models import Notification

    prop = Property.objects.create(family_group=family_group, name="Hidden Flat", ownership="individual", owner_person=ppl["admin"].person,
                                   review_status="approved", status="active")
    tenancy = ps.create_tenancy(account=ppl["admin"], prop=prop, tenant_name="A tenant", rent_amount="1500", frequency="monthly",
                                starts_on=timezone.localdate() - datetime.timedelta(days=40))
    ps.change_tenancy(account=ppl["admin"], tenancy=tenancy, action="activate")
    shared = fin.create_financial_entity(account=ppl["admin"], family_group=family_group, name="Family fund", entity_type="person")
    account = fin.add_account(actor=ppl["admin"], entity=shared, name="Cash", account_type="cash")
    FinancialAccessGrant.objects.create(entity=shared, account=ppl["admin"], access_level="manage")
    FinancialAccessGrant.objects.create(entity=shared, account=ppl["esi"], access_level="approve")
    shared.entity_type, shared.owner_person = "family_fund", None  # a fund the family shares
    shared.save()
    charge = ps.request_rent_payment(account=ppl["admin"], charge=tenancy.charges.order_by("due_on").first(), entity_id=shared.id,
                                     from_account_id=account.id)
    payment = PaymentRequest.objects.get(id=charge.payment_id)
    assert payment.payee == "a private property" and "Hidden Flat" not in payment.description
    told = Notification.objects.filter(recipient=ppl["esi"])
    assert told.exists() and not [n for n in told if "Hidden Flat" in f"{n.title} {n.body}"]
