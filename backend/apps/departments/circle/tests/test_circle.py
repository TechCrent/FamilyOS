"""The console's Circle mode: the wider family's
directory, profiles, member types and invitations, for the console only; and the App filter."""

import datetime

import pytest
from rest_framework.test import APIClient

from apps.departments.circle import services
from apps.departments.circle.models import CircleMemberType, CircleProfile
from apps.departments.families.models import FamilyMembership
from apps.platform.common.exceptions import ValidationPlatformError
from apps.platform.identity.models import ConsoleOffice, Person, UserAccount

PASSWORD = "CorrectHorseBattery1!"


def _member(family_group, username, name):
    person = Person.objects.create(legal_name=name, date_of_birth=datetime.date(1990, 1, 1))
    account = UserAccount.objects.create_user(username=username, password=PASSWORD, person=person)
    FamilyMembership.objects.create(family_group=family_group, person=person, status=FamilyMembership.MembershipStatus.ACTIVE)
    return account


def _client(account, family_group, surface=None):
    """A signed-in client. The console needs a real console session (ConsoleSurfaceOnly), so it signs in."""
    c = APIClient(SERVER_NAME="localhost")
    if getattr(account, "is_console_holder", False):
        from django.test import RequestFactory

        from apps.platform.authn.services import login_with_password

        request = RequestFactory().post("/api/v1/auth/login/")
        request.request_id = "t"
        request.META["REMOTE_ADDR"] = "127.0.0.1"
        _, token = login_with_password(request=request, username=account.username, password=PASSWORD, device_fingerprint="console-laptop")
        c.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
        # Inviting is a risky console action: confirm the password once up front (R1).
        c.defaults["HTTP_X_FAMILY_GROUP_ID"] = str(family_group.id)
        assert c.post("/api/v1/auth/step-up/", {"password": PASSWORD}, format="json").status_code == 200
    else:
        c.force_authenticate(account)
    c.defaults["HTTP_X_FAMILY_GROUP_ID"] = str(family_group.id)
    return c


@pytest.fixture
def setup(membership, family_group):
    person = Person.objects.create(legal_name="Console Admin", date_of_birth=datetime.date(1975, 1, 1))
    console = UserAccount.objects.create_user(username="admin", password=PASSWORD, person=person, is_staff=True, is_console_holder=True)
    ConsoleOffice.objects.create(holder=console, steward=membership.person)
    ama = _member(family_group, "ama", "Ama Appiah")
    return console, ama


def _types(family_group, *names):
    by = {t.name: str(t.id) for t in services.member_types(family_group)}
    return [by[n] for n in names]


@pytest.mark.django_db
def test_the_console_invites_a_circle_person_with_a_type_and_a_connection(setup, family_group):
    console, ama = setup
    c = _client(console, family_group)
    types = c.get("/api/v1/circle/types/").json()
    assert [t["name"] for t in types][:6] == ["Relative", "In-law", "Friend of the family", "Business partner", "Worker", "Professional"]
    base = {"username": "kofi.mensah", "legal_name": "Kofi Mensah", "date_of_birth": "1988-04-02", "phone": "+233 20 000 0000"}
    # A connection to a family member is required, and at least one type.
    r = c.post("/api/v1/circle/invite/", {**base, "types": _types(family_group, "Relative")}, format="json")
    assert r.status_code == 400
    r = c.post("/api/v1/circle/invite/", {**base, "connected_through": [str(ama.person_id)]}, format="json")
    assert r.status_code == 400
    assert not UserAccount.objects.filter(username="kofi.mensah").exists()  # nothing half-made
    r = c.post("/api/v1/circle/invite/", {**base, "types": _types(family_group, "Relative", "Business partner"),
                                          "connected_through": [str(ama.person_id)]}, format="json")
    assert r.status_code == 201, r.content
    body = r.json()
    assert body["handoff_code"] and {t["name"] for t in body["types"]} == {"Relative", "Business partner"}
    assert UserAccount.objects.get(username="kofi.mensah").realm == "outside"
    rows = c.get("/api/v1/circle/people/").json()
    assert [r["name"] for r in rows] == ["Kofi Mensah"] and rows[0]["needs_details"] is False
    assert [r["name"] for r in c.get(f"/api/v1/circle/people/?connected={ama.person_id}").json()] == ["Kofi Mensah"]
    assert c.get(f"/api/v1/circle/people/?type={_types(family_group, 'Worker')[0]}").json() == []


@pytest.mark.django_db
def test_only_the_console_sees_the_circle(setup, family_group):
    _console, ama = setup
    for path in ("/api/v1/circle/people/", "/api/v1/circle/types/", "/api/v1/circle/"):
        assert _client(ama, family_group).get(path).status_code in (403, 404)


@pytest.mark.django_db
def test_an_existing_circle_account_needs_details_until_given_them(setup, family_group):
    console, ama = setup
    person = Person.objects.create(legal_name="Yaw Boateng", date_of_birth=datetime.date(1980, 1, 1))
    yaw = UserAccount.objects.create_user(username="yaw.b", password=PASSWORD, person=person, realm="outside")
    c = _client(console, family_group)
    row = next(r for r in c.get("/api/v1/circle/people/").json() if r["username"] == "yaw.b")
    assert row["needs_details"] is True
    r = c.put(f"/api/v1/circle/people/{yaw.id}/", {"types": _types(family_group, "Worker"), "connected_through": [str(ama.person_id)],
                                                    "email": "yaw@example.com"}, format="json")
    assert r.status_code == 200, r.content
    assert r.json()["needs_details"] is False and r.json()["shared"] == []


@pytest.mark.django_db
def test_member_types_are_editable_and_retiring_keeps_them_on_people(setup, family_group):
    console, ama = setup
    person = Person.objects.create(legal_name="Esi Ofori", date_of_birth=datetime.date(1985, 1, 1))
    esi = UserAccount.objects.create_user(username="esi.o", password=PASSWORD, person=person, realm="outside")
    c = _client(console, family_group)
    driver = c.post("/api/v1/circle/types/", {"name": "Driver"}, format="json").json()
    assert c.post("/api/v1/circle/types/", {"name": "driver"}, format="json").status_code == 400
    services.save_profile(actor=console, family_group=family_group, account=esi, type_ids=[driver["id"]], connected_ids=[ama.person_id])
    assert c.patch(f"/api/v1/circle/types/{driver['id']}/", {"name": "Family driver"}, format="json").json()["name"] == "Family driver"
    assert c.patch(f"/api/v1/circle/types/{driver['id']}/", {"retired": True}, format="json").json()["retired"] is True
    profile = CircleProfile.objects.get(account=esi)
    assert [t.name for t in profile.types.all()] == ["Family driver"]  # still on the person
    with pytest.raises(ValidationPlatformError):
        services.save_profile(actor=console, family_group=family_group, account=esi, type_ids=[], connected_ids=[ama.person_id])


@pytest.mark.django_db
def test_the_person_card_shows_basic_details_only(setup, family_group):
    console, ama = setup
    person = Person.objects.create(legal_name="Kwesi Arthur", date_of_birth=datetime.date(1985, 1, 1))
    kwesi = UserAccount.objects.create_user(username="kwesi.a", password=PASSWORD, person=person, realm="outside")
    services.save_profile(actor=console, family_group=family_group, account=kwesi, type_ids=_types(family_group, "In-law"),
                          connected_ids=[ama.person_id], phone="024 000 0000", notes="Console-only note")
    card = services.circle_person_card(kwesi)
    assert card == {"username": "kwesi.a", "name": "Kwesi Arthur", "types": ["In-law"], "connected_through": ["Ama Appiah"],
                    "phone": "024 000 0000", "email": "", "circle": True}
    assert services.circle_person_card(ama) is None  # family members aren't Circle people


@pytest.mark.django_db
def test_the_app_filter_narrows_console_device_lists(setup, family_group):
    from apps.platform.authn.models import RegisteredDevice

    console, ama = setup
    person = Person.objects.create(legal_name="Kofi Mensah", date_of_birth=datetime.date(1985, 1, 1))
    kofi = UserAccount.objects.create_user(username="kofi.m", password=PASSWORD, person=person, realm="outside")
    for acct in (ama, kofi):
        RegisteredDevice.objects.create(account=acct, device_label="Phone", device_fingerprint_hash=f"h-{acct.username}",
                                        status=RegisteredDevice.Status.AUTHORISED)
    c = _client(console, family_group)
    names = lambda app: sorted(p["username"] for p in c.get(f"/api/v1/auth/console/devices/?app={app}").json()["people"])  # noqa: E731
    assert names("circle") == ["kofi.m"]
    assert "kofi.m" not in names("family") and "ama" in names("family")


@pytest.mark.django_db
def test_family_mode_member_type_filter(setup, family_group, membership):
    """Family-mode people lists filter by Family member (living adults), Under 18, Steward and Deceased."""
    from apps.departments.families.services import directory

    _, ama = setup
    child = Person.objects.create(legal_name="Yaw Appiah", date_of_birth=datetime.date.today() - datetime.timedelta(days=365 * 10))
    gone = Person.objects.create(legal_name="Nana Appiah", date_of_birth=datetime.date(1930, 1, 1), is_deceased=True)
    for p in (child, gone):
        FamilyMembership.objects.create(family_group=family_group, person=p, status=FamilyMembership.MembershipStatus.ACTIVE)

    def names(kind):
        return {r["display_name"] for r in directory(ama, family_group, {"kind": kind})}

    assert names("minor") == {"Yaw Appiah"}
    assert names("deceased") == {"Nana Appiah"}
    assert names("steward") == {membership.person.display_name}
    assert "Ama Appiah" in names("family") and not names("family") & {"Yaw Appiah", "Nana Appiah"}


@pytest.mark.django_db
@pytest.mark.phones_already_approved
def test_a_circle_account_signs_in_to_its_family_and_sees_its_notices(setup, family_group):
    """A Circle account has no family membership: it works in its Circle profile's family."""
    from django.test import RequestFactory

    from apps.platform.authn.services import login_with_password
    from apps.platform.notifications.services import create_notification

    _, ama = setup
    kofi = Person.objects.create(legal_name="Kofi Mensah", date_of_birth=datetime.date(1988, 4, 2))
    guest = UserAccount.objects.create_user(username="kofi.m", password=PASSWORD, person=kofi, realm="outside")
    CircleProfile.objects.create(family_group=family_group, account=guest)
    request = RequestFactory().post("/api/v1/auth/login/")
    request.request_id = "t"
    request.META["REMOTE_ADDR"] = "127.0.0.1"
    session, token = login_with_password(request=request, username="kofi.m", password=PASSWORD, device_fingerprint="kofi-phone", surface="outsider")
    assert session.family_group_id == family_group.id
    create_notification(recipient=guest, department="D13", title="Welcome")
    c = APIClient(SERVER_NAME="localhost")
    c.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
    assert c.get("/api/v1/businesses/").status_code == 200
    assert [n["app"] for n in c.get("/api/v1/notifications/").json()] == ["circle"]
