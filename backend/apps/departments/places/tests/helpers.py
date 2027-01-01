"""A stand-in kind of record for the tests, so they don't depend on businesses or properties."""

import datetime
import uuid

import pytest
from django.test import RequestFactory
from rest_framework.test import APIClient

from apps.platform.authn.services import login_with_password
from apps.platform.authz.record_visibility import register as register_visibility
from apps.platform.identity.models import ConsoleOffice, Person, UserAccount

from .. import registry
from .. import requests as pr_

PASSWORD = "CorrectHorseBattery1!"
THINGS: dict = {}
CALLS: list = []


class Thing:
    def __init__(self, family_group, owner, name="Thing", private=False, managers=(), history=False, blocks=()):
        self.id = uuid.uuid4()
        self.family_group, self.owner, self.name, self.private = family_group, owner, name, private
        self.managers, self.history, self.blocks = set(managers), history, list(blocks)
        self.hidden, self.version = False, 1
        THINGS[str(self.id)] = self

    def delete(self):
        THINGS.pop(str(self.id), None)


@register_visibility("FakeThing")
def _visible(*, account, family_group, object_ids):
    return [i for i in object_ids if str(i) in THINGS and (not THINGS[str(i)].private or THINGS[str(i)].owner.id == account.person_id)]


def _find(family_group, record_id, deleted=False):
    t = THINGS.get(str(record_id))
    return t if t is not None and t.family_group.id == family_group.id and t.hidden == deleted else None


def _hide(record, actor, reason):
    record.hidden = True
    return {"hidden": str(record.id)}


def _unhide(record, actor, cascaded):
    record.hidden = False


KIND = registry.Kind(
    name="fake", label="business", source_type="FakeThing", find=_find, is_private=lambda r: r.private, owner_person=lambda r: r.owner,
    managers=lambda r: [], may_manage=lambda a, r: a.person_id == r.owner.id or a.id in r.managers,
    blockers=lambda r, action: list(r.blocks), fingerprint=lambda r: str(r.version), hide=_hide, unhide=_unhide,
    has_history=lambda r: r.history, set_owner=lambda r, p, a: None)


@pytest.fixture(autouse=True)
def fake_kind():
    registry.register(KIND)
    saved = (dict(pr_._HANDLERS), dict(pr_._APPROVERS))
    THINGS.clear()
    CALLS.clear()
    yield
    pr_._HANDLERS.clear(), pr_._HANDLERS.update(saved[0])
    pr_._APPROVERS.clear(), pr_._APPROVERS.update(saved[1])
    registry._KINDS.pop("fake", None)
    THINGS.clear()


def record_calls(kind):
    """Handlers for `kind` on the fake type that write down what they were told."""

    @pr_.handles(kind, "fake")
    def _h(request, outcome, decided_by, note):
        CALLS.append((kind, outcome, note))


def member(name, family_group, born=1980):
    person = Person.objects.create(legal_name=name.title(), date_of_birth=datetime.date(born, 1, 1))
    account = UserAccount.objects.create_user(username=name, password=PASSWORD, person=person)
    from apps.departments.families.models import FamilyMembership

    FamilyMembership.objects.create(family_group=family_group, person=person, status=FamilyMembership.MembershipStatus.ACTIVE)
    return account


def console(steward):
    person = Person.objects.create(legal_name="Console Admin", date_of_birth=datetime.date(1975, 1, 1))
    account = UserAccount.objects.create_user(username="console", password=PASSWORD, person=person, is_staff=True, is_console_holder=True)
    ConsoleOffice.objects.create(holder=account, steward=steward.person)
    return account


def client(username, family_group):
    request = RequestFactory().post("/api/v1/auth/login/")
    request.request_id = "t"
    request.META["REMOTE_ADDR"] = "127.0.0.1"
    _, token = login_with_password(request=request, username=username, password=PASSWORD, device_fingerprint=f"{username}-d",
                                   family_group_id=str(family_group.id))
    c = APIClient()
    c.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
    c.defaults["HTTP_X_FAMILY_GROUP_ID"] = str(family_group.id)
    return c


def ask_open(actor, family_group, thing, approvers, kind="claim", **kw):
    """A plain request about the fake thing."""
    return pr_.open_request(actor=actor, family_group=family_group, kind=kind, target_type="fake", record_id=thing.id, name=thing.name,
                            approvers=approvers, title=f"Ask: {thing.name}", summary="Please answer.", **kw)
