"""People change their own username once a month and nothing that knew the old one breaks; a new
account's one-time code is emailed when the console fills in an email."""

import datetime

import pytest
from django.core import mail
from django.utils import timezone

from apps.platform.authn.services import reveal_enrolment
from apps.platform.identity.models import UserAccount, UsernameChange

from .test_console_office import _client, _holder, _login
from .test_recovery_and_delivery import PASSWORD, _member

URL = "/api/v1/auth/username/change/"


@pytest.fixture
def console(family_group):
    _holder()
    return _client(_login("holder", device="holder-laptop")[1])


def _me(family_group, username="kofi"):
    from rest_framework.test import APIClient

    who = _member(username, family_group)
    c = APIClient()
    c.force_authenticate(who)
    return who, c


def _change(c, username, password=PASSWORD):
    c.handler._force_user.refresh_from_db()  # as a real request would load them
    return c.post(URL, {"username": username, "password": password}, format="json")


@pytest.mark.django_db
def test_the_new_name_replaces_the_old_one(family_group, client):
    who, c = _me(family_group)
    assert _change(c, "kofi.b", password="wrong").status_code == 400 or not UsernameChange.objects.exists()
    r = _change(c, "kofi.b")
    assert r.status_code == 200, r.content
    assert r.json()["username"] == "kofi.b" and r.json()["former_usernames"] == ["kofi"] and r.json()["username_change_from"]
    # Something still holding the old name finds the same person; signing in needs the new one.
    assert UserAccount.objects.filter(username="kofi").get() == who
    assert UserAccount.objects.filter(username__in=["kofi", "nobody"]).get() == who
    assert UserAccount.objects.filter(username="kofi.b").count() == 1
    with pytest.raises(UserAccount.DoesNotExist):
        UserAccount.objects.get_by_natural_key("kofi")
    assert UserAccount.objects.get_by_natural_key("kofi.b") == who


@pytest.mark.django_db
def test_once_a_month(family_group):
    who, c = _me(family_group)
    assert _change(c, "kofi.b").status_code == 200
    again = _change(c, "kofi.c")
    assert again.status_code == 400 and "once a month" in again.json()["error"]["message"]
    UsernameChange.objects.update(created_at=timezone.now() - datetime.timedelta(days=31))
    r = _change(c, "kofi")  # their own old name may come back
    assert r.status_code == 200, r.content
    assert r.json()["former_usernames"] == ["kofi.b"]
    assert UserAccount.objects.filter(username="kofi").get() == who


@pytest.mark.django_db
@pytest.mark.parametrize("name", ["", "ab", "has space", "@ama", "-ama", "ama.", "x" * 31, "everyone", "ko\nfi", "AMA", "ama"])
def test_names_that_are_refused(family_group, name):
    _member("ama", family_group)
    who, c = _me(family_group)
    assert _change(c, name).status_code == 400
    who.refresh_from_db()
    assert who.username == "kofi"


@pytest.mark.django_db
def test_an_old_name_is_never_given_to_someone_else(family_group, console):
    _, c = _me(family_group)
    _change(c, "kofi.b")
    _, other = _me(family_group, "esi")
    assert _change(other, "KOFI").status_code == 400
    r = console.post("/api/v1/auth/console/accounts/", {"username": "Kofi", "legal_name": "New Kofi", "date_of_birth": "1990-01-01",
                                                        "realm": "family", "family_group_id": str(family_group.id)}, format="json")
    assert r.status_code == 400 and "in use" in r.json()["error"]["message"]


@pytest.mark.django_db
def test_mentions_and_record_histories_follow(family_group):
    from apps.departments.finance.models import AccountingPeriod, FinancialEntity
    from apps.departments.messaging.models import Conversation, Message

    who, c = _me(family_group)
    ama = _member("ama", family_group)
    chat = Conversation.objects.create(family_group=family_group, kind="group", title="Us", created_by=ama)
    m = Message.objects.create(conversation=chat, author=ama, body="@kofi and @kofi.b2, mail a@kofi. Thanks @Kofi.", mentions=["ama", "kofi"])
    p = AccountingPeriod.objects.create(entity=FinancialEntity.objects.create(family_group=family_group, name="Fund", entity_type="family_fund"), starts_on="2026-01-01", ends_on="2026-01-31",
                                        history=[{"action": "closed", "by": "kofi"}, {"action": "reopened", "by": "ama", "reason": "kofi"}])
    assert _change(c, "kofi.b").status_code == 200
    m.refresh_from_db()
    p.refresh_from_db()
    assert m.mentions == ["ama", "kofi.b"]
    assert m.body == "@kofi.b and @kofi.b2, mail a@kofi. Thanks @kofi.b."
    assert p.history == [{"action": "closed", "by": "kofi.b"}, {"action": "reopened", "by": "ama", "reason": "kofi"}]


@pytest.mark.django_db
def test_the_one_time_code_is_emailed_when_an_email_is_given(console, family_group, monkeypatch):
    body = {"username": "new.one", "legal_name": "New One", "date_of_birth": "1990-01-01", "realm": "family",
            "family_group_id": str(family_group.id), "email": "new.one@example.org"}
    r = console.post("/api/v1/auth/console/accounts/", body, format="json")
    assert r.status_code == 201 and r.json()["emailed"] is True
    code = r.json()["handoff_code"]
    sent = [m for m in mail.outbox if code in m.body]
    assert len(sent) == 1 and sent[0].to == ["new.one@example.org"] and "new.one" in sent[0].body
    password = reveal_enrolment(username="new.one", handoff_code=code)
    assert password and str(password) not in sent[0].body

    from apps.platform.notifications import channels

    def broken(*a, **k):
        raise channels.ChannelError("SMTPException")

    monkeypatch.setattr(channels, "send_email", broken)
    r = console.post("/api/v1/auth/console/accounts/", {**body, "username": "new.two", "legal_name": "New Two", "email": "two@example.org"}, format="json")
    assert r.status_code == 201 and r.json()["emailed"] is False and r.json()["handoff_code"]
    r = console.post("/api/v1/auth/console/accounts/", {**body, "username": "new.three", "legal_name": "New Three", "email": ""}, format="json")
    assert r.status_code == 201 and "emailed" not in r.json()
