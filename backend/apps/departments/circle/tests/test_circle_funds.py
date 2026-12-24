"""Family Circle and family funds: only what a fund grants, at
summary, linked member or view; never manage, approve or keep. A linked member may ask for money."""

import datetime

import pytest
from django.test import RequestFactory
from rest_framework.test import APIClient

from apps.departments.circle import services
from apps.departments.families.models import FamilyMembership
from apps.departments.finance import services as fin
from apps.departments.finance.models import FinancialEntity
from apps.platform.common.exceptions import ValidationPlatformError
from apps.platform.identity.models import ConsoleOffice, Person, UserAccount

PASSWORD = "CorrectHorseBattery1!"


def _client(username, fingerprint, surface, family_group=None):
    from apps.platform.authn.services import login_with_password

    request = RequestFactory().post("/api/v1/auth/login/")
    request.request_id = "t"
    request.META["REMOTE_ADDR"] = "127.0.0.1"
    _, token = login_with_password(request=request, username=username, password=PASSWORD, device_fingerprint=fingerprint, surface=surface)
    c = APIClient(SERVER_NAME="localhost")
    extra = {"HTTP_X_FAMILY_GROUP_ID": str(family_group.id)} if family_group else {}
    c.credentials(HTTP_AUTHORIZATION=f"Bearer {token}", **extra)
    return c


@pytest.fixture
def world(family_group, membership, account):
    person = Person.objects.create(legal_name="Console Admin", date_of_birth=datetime.date(1975, 1, 1))
    console = UserAccount.objects.create_user(username="console", password=PASSWORD, person=person, is_staff=True, is_console_holder=True)
    ConsoleOffice.objects.create(holder=console, steward=account.person)
    types = [t.id for t in services.member_types(family_group) if t.name == "Relative"]
    kofi, _ = services.invite(actor=console, family_group=family_group, username="kofi.r", legal_name="Kofi Relative",
                              date_of_birth="1980-03-03", type_ids=types, connected_ids=[account.person_id])
    kofi.set_password(PASSWORD)
    kofi.save()
    fund = FinancialEntity.objects.create(family_group=family_group, name="Education fund", entity_type=FinancialEntity.EntityType.FAMILY_FUND, status="active")
    other = FinancialEntity.objects.create(family_group=family_group, name="Building fund", entity_type=FinancialEntity.EntityType.FAMILY_FUND, status="active")
    fin.add_account(actor=console, entity=fund, name="MoMo", account_type="cash", currency="GHS")
    return console, kofi, fund, other


@pytest.mark.django_db
@pytest.mark.phones_already_approved
def test_circle_fund_access_is_granted_capped_and_taken_back(family_group, account, world):
    console, kofi, fund, other = world
    app = _client("kofi.r", "kofi-phone", "outsider")
    assert app.get("/api/v1/finance/entities/").json() == []
    # Never manage, approve or keep.
    for level in ("manage", "approve"):
        with pytest.raises(ValidationPlatformError):
            services.share_fund(actor=console, family_group=family_group, account=kofi, entity_id=fund.id, level=level, reason="x")
    with pytest.raises(ValidationPlatformError):
        services.share_fund(actor=console, family_group=family_group, account=kofi, entity_id=fund.id, level="member", reason="")
    cc = _client("console", "console-laptop", "console", family_group)
    assert {f["name"] for f in cc.get("/api/v1/circle/funds/").json()} == {"Education fund", "Building fund"}
    r = cc.post(f"/api/v1/circle/people/{kofi.id}/share-fund/", {"entity_id": str(fund.id), "level": "member", "reason": "Helps with fees"},
                format="json")
    assert r.status_code == 201, r.content
    share = next(s for s in r.json()["shared"] if s["kind"] == "fund")
    assert share["access"] == "Linked member"
    # He sees that fund only.
    assert [e["name"] for e in app.get("/api/v1/finance/entities/").json()] == ["Education fund"]
    assert app.get(f"/api/v1/finance/entities/{other.id}/").status_code in (403, 404)
    d = app.get(f"/api/v1/finance/entities/{fund.id}/").json()
    assert d["accounts"] == [] and d["totals"] == [{"currency": "GHS", "amount": "0.00"}] or d["totals"][0]["currency"] == "GHS"
    assert app.get(f"/api/v1/finance/entities/{fund.id}/transactions/").status_code == 403  # records need view access
    me = app.get("/api/v1/finance/me/").json()
    assert [f["name"] for f in me["requestable"]] == ["Education fund"]
    # A linked member asks for money; family members handling it see his card.
    r = app.post(f"/api/v1/finance/entities/{fund.id}/requests/", {"amount": "200", "description": "School books"}, format="json")
    assert r.status_code == 201, r.content
    assert r.json()["requester_card"] is None  # not shown to himself
    req = fin.requests_for(account=console, entity=fund)[0]
    card = fin.request_dict(req, console)["requester_card"]
    assert card and card["name"] == "Kofi Relative" and card["types"] == ["Relative"]
    # Taken back: gone, and he's told.
    r = cc.delete(f"/api/v1/circle/shared/fund/{share['id']}/?reason=Term ended")
    assert r.status_code == 204, r.content
    assert app.get("/api/v1/finance/entities/").json() == []


@pytest.mark.django_db
@pytest.mark.phones_already_approved
def test_summary_access_cannot_ask_for_money(family_group, world):
    console, kofi, fund, _ = world
    services.share_fund(actor=console, family_group=family_group, account=kofi, entity_id=fund.id, level="summary", reason="Sees the total")
    app = _client("kofi.r", "kofi-phone", "outsider")
    assert [e["name"] for e in app.get("/api/v1/finance/entities/").json()] == ["Education fund"]
    assert app.get("/api/v1/finance/me/").json()["requestable"] == []
    r = app.post(f"/api/v1/finance/entities/{fund.id}/requests/", {"amount": "50", "description": "x"}, format="json")
    assert r.status_code == 403
    # Not the family's: a family member can't be "shared" a fund from the circle.
    ama = FamilyMembership.objects.filter(family_group=family_group).first().person.account
    with pytest.raises(ValidationPlatformError):
        services.share_fund(actor=console, family_group=family_group, account=ama, entity_id=fund.id, level="view", reason="x")
