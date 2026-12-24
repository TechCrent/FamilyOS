"""Family Circle and family businesses: a Circle person sees a
business only while they're in its workspace, and only the modules they were given."""

import datetime

import pytest
from django.test import RequestFactory
from django.utils import timezone
from rest_framework.test import APIClient

from apps.departments.businesses import services as bs
from apps.departments.businesses.tests.test_business_stage1 import _shop
from apps.departments.businesses.tests.test_business_stage2 import ppl  # noqa: F401 (fixture)
from apps.departments.circle import services
from apps.platform.common.exceptions import ValidationPlatformError
from apps.platform.identity.models import ConsoleOffice, Person, UserAccount
from apps.platform.notifications.models import Notification

PASSWORD = "CorrectHorseBattery1!"


def _login(username, password, fingerprint, surface):
    from apps.platform.authn.services import login_with_password

    request = RequestFactory().post("/api/v1/auth/login/")
    request.request_id = "t"
    request.META["REMOTE_ADDR"] = "127.0.0.1"
    _, token = login_with_password(request=request, username=username, password=password, device_fingerprint=fingerprint, surface=surface)
    c = APIClient(SERVER_NAME="localhost")
    c.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
    return c


@pytest.fixture
def circle(family_group, ppl):  # noqa: F811
    person = Person.objects.create(legal_name="Console Admin", date_of_birth=datetime.date(1975, 1, 1))
    console = UserAccount.objects.create_user(username="console", password=PASSWORD, person=person, is_staff=True, is_console_holder=True)
    ConsoleOffice.objects.create(holder=console)
    types = [t.id for t in services.member_types(family_group) if t.name == "Worker"]
    kwame, _ = services.invite(actor=console, family_group=family_group, username="kwame.w", legal_name="Kwame Worker",
                               date_of_birth="1990-02-02", type_ids=types, connected_ids=[ppl["kofi"].person_id])
    kwame.set_password(PASSWORD)
    kwame.save()
    return console, kwame


@pytest.mark.django_db
@pytest.mark.phones_already_approved
def test_a_circle_worker_sees_only_the_business_and_modules_they_were_given(family_group, ppl, circle):  # noqa: F811
    console, kwame = circle
    shop, farm = _shop(ppl, family_group), _shop(ppl, family_group, "Ama Farms")
    contract = bs.add_contract(account=ppl["kofi"], business=shop, title="Shop lease", kind="other", value_reference="GHS 800")
    app = _login("kwame.w", PASSWORD, "kwame-phone", "outsider")
    assert app.get("/api/v1/businesses/").json() == []  # nothing until shared
    # The workspace manager adds him by username, as staff. Outsiders who aren't in the circle can't be staff.
    bs.add_member(account=ppl["kofi"], business=shop, member=kwame, role="staff", modules=["contracts"])
    assert any(n.app == "circle" and "Kofi Hardware" in n.title for n in Notification.objects.filter(recipient=kwame))
    rows = app.get("/api/v1/businesses/").json()
    assert [r["name"] for r in rows] == ["Kofi Hardware"]
    d = app.get(f"/api/v1/businesses/{shop.id}/").json()
    assert d["my_membership"]["role"] == "staff" and "contracts" in d
    assert "members" not in d and "events" not in d  # the registry module wasn't given
    assert app.get(f"/api/v1/businesses/{shop.id}/contracts/{contract.id}/").status_code == 200
    assert app.get(f"/api/v1/businesses/{shop.id}/projects/").status_code == 404
    assert app.get(f"/api/v1/businesses/{farm.id}/").status_code in (403, 404)
    # Never manage or own.
    assert not {"manage", "owner"} & bs.actions_for(kwame, shop)
    # Taken back: gone, and he's told.
    m = shop.members.get(account=kwame)
    bs.end_member(account=ppl["kofi"], business=shop, member_row=m, reason="Contract finished")
    assert app.get("/api/v1/businesses/").json() == []
    assert app.get(f"/api/v1/businesses/{shop.id}/").status_code in (403, 404)
    assert Notification.objects.filter(recipient=kwame, title__startswith="You no longer have access").exists()


@pytest.mark.django_db
@pytest.mark.phones_already_approved
def test_the_console_shares_and_takes_back_a_business(family_group, ppl, circle):  # noqa: F811
    console, kwame = circle
    shop = _shop(ppl, family_group)
    cc = _login("console", PASSWORD, "console-laptop", "console")
    cc.credentials(HTTP_AUTHORIZATION=cc._credentials["HTTP_AUTHORIZATION"], HTTP_X_FAMILY_GROUP_ID=str(family_group.id))
    assert [b["name"] for b in cc.get("/api/v1/circle/businesses/").json()] == ["Kofi Hardware"]
    # An external professional needs an expiry, modules, profession and purpose.
    r = cc.post(f"/api/v1/circle/people/{kwame.id}/share-business/", {"business_id": str(shop.id), "role": "professional"}, format="json")
    assert r.status_code == 400
    r = cc.post(f"/api/v1/circle/people/{kwame.id}/share-business/", {
        "business_id": str(shop.id), "role": "professional", "modules": ["documents"], "profession": "Accountant",
        "purpose": "Year-end accounts", "expires_on": str(timezone.localdate() + datetime.timedelta(days=30))}, format="json")
    assert r.status_code == 201, r.content
    share = r.json()["shared"][0]
    app = _login("kwame.w", PASSWORD, "kwame-phone", "outsider")
    assert [b["name"] for b in app.get("/api/v1/businesses/").json()] == ["Kofi Hardware"]
    r = cc.delete(f"/api/v1/circle/shared/business/{share['id']}/?reason=Done")
    assert r.status_code == 204, r.content
    assert app.get("/api/v1/businesses/").json() == []
    # A family member can't be "shared" from here.
    with pytest.raises(ValidationPlatformError):
        services.share_business(actor=console, family_group=family_group, account=ppl["ama"], business_id=shop.id, role="staff")
