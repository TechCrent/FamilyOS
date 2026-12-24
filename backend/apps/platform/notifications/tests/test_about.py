"""What a notice is about: its reader sees it and it opens the right place."""

import datetime
import uuid
import re
from pathlib import Path

import pytest
from django.apps import apps as django_apps
from django.utils import timezone
from rest_framework.test import APIClient

from apps.platform.authz.record_visibility import is_registered
from apps.platform.notifications.about import RULES, look, visible_ids
from apps.platform.notifications.models import Notification
from apps.platform.notifications.services import create_notification

pytestmark = pytest.mark.django_db


@pytest.fixture
def client_for(family_group):
    def make(account):
        from apps.platform.authn.models import AuthSession, RegisteredDevice, hash_token

        raw = uuid.uuid4().hex
        device = RegisteredDevice.objects.create(account=account, device_label="Phone", device_fingerprint_hash=raw, status="authorised")
        AuthSession.objects.create(account=account, device=device, family_group=family_group, token_hash=hash_token(raw), surface="family",
                                   expires_at=timezone.now() + datetime.timedelta(hours=1))
        client = APIClient()
        account.details_confirmed_at = timezone.now()
        account.save(update_fields=["details_confirmed_at"])
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {raw}", HTTP_X_FAMILY_GROUP_ID=str(family_group.id))
        return client
    return make


@pytest.fixture
def member(account, membership):
    return account


@pytest.fixture
def other_member(other_account, family_group):
    from apps.departments.families.models import FamilyMembership

    FamilyMembership.objects.create(family_group=family_group, person=other_account.person, status="active")
    return other_account
ROOT = Path(__file__).resolve().parents[5]
SENT = re.compile(r'source_object_type\s*=\s*(?:\n\s*)?"([A-Za-z]+)"')
# Never tied to a family group, or only on tasks and activity: nothing hides them.
NOT_NOTICES = {"ConsoleOffice", "SuccessionRelease", "Resolution", "SocialInteraction", "PropertyInterest"}


def _sent() -> set[str]:
    found = set()
    for path in (ROOT / "backend" / "apps").rglob("*.py"):
        if "tests" in path.parts or "migrations" in path.parts:
            continue
        text = path.read_text(encoding="utf-8")
        for at in re.finditer(r"create_notification\(", text):
            found |= set(SENT.findall(text[at.start():at.start() + 900]))
    return found


def test_every_kind_of_notice_we_send_has_a_rule():
    assert not {k for k in _sent() if not is_registered(k) and k not in RULES} - NOT_NOTICES
    for kind, (model, _) in RULES.items():
        assert django_apps.get_model(model), kind


def _briefing(account, family_group):
    from apps.platform.assistant.models import AssistantBriefing

    return AssistantBriefing.objects.create(account=account, family_group=family_group, on=timezone.localdate(), summary="Quiet day",
                                            sections=[])


def _notice(account, family_group, kind, object_id, **more):
    return create_notification(recipient=account, department="D01", title="Your briefing is ready", family_group=family_group,
                               source_object_type=kind, source_object_id=str(object_id), **more)


def test_a_briefing_notice_shows_and_says_what_it_is(client_for, member, family_group):
    b = _briefing(member, family_group)
    n = _notice(member, family_group, "AssistantBriefing", b.id)
    got = client_for(member).get(f"/api/v1/notifications/{n.id}/").json()
    assert (got["restricted"], got["source_object_type"], got["source_object_id"], got["look"]) == (False, "AssistantBriefing", str(b.id), "briefing")
    row = client_for(member).get("/api/v1/notifications/").json()[0]
    assert row["title"] == "Your briefing is ready" and row["look"] == "briefing"


def test_someone_elses_own_things_stay_hidden(member, other_member, family_group):
    b = _briefing(member, family_group)
    assert visible_ids(account=member, family_group=family_group, kind="AssistantBriefing", ids=[str(b.id)]) == {str(b.id)}
    assert visible_ids(account=other_member, family_group=family_group, kind="AssistantBriefing", ids=[str(b.id)]) == set()
    assert visible_ids(account=member, family_group=family_group, kind="NoSuchRecordType", ids=[str(b.id)]) == set()


def test_a_fund_someone_cannot_see_stays_hidden_and_opens_nothing(client_for, member, other_member, family_group):
    from apps.departments.finance.models import FinancialEntity, Loan

    fund = FinancialEntity.objects.create(family_group=family_group, name="Private", entity_type="personal", created_by=member,
                                          owner_person=member.person)
    loan = Loan.objects.create(entity=fund, reference="L-1", direction="borrowed", counterparty="Bank", principal=5, currency="GHS",
                               created_by=member)
    n = _notice(other_member, family_group, "Loan", loan.id)
    got = client_for(other_member).get(f"/api/v1/notifications/{n.id}/").json()
    assert got["restricted"] is True and got["opens"] is None and got["source_object_id"] == ""
    mine = _notice(member, family_group, "Loan", loan.id)
    got = client_for(member).get(f"/api/v1/notifications/{mine.id}/").json()
    assert got["opens"] == {"type": "FinancialEntity", "id": str(fund.id)}


def test_a_change_by_the_family_office_has_its_own_picture(member, family_group):
    assert look(_notice(member, family_group, "Household", "x", metadata={"console_change": True})) == "office"
    assert look(Notification(source_object_type="Task", metadata={})) == ""


def test_the_briefing_history_is_your_own_last_30_days(client_for, member, other_member, family_group):
    from apps.platform.assistant.models import AssistantBriefing

    b = _briefing(member, family_group)
    _briefing(other_member, family_group)
    old = AssistantBriefing.objects.create(account=member, family_group=family_group, on=timezone.localdate() - datetime.timedelta(days=31),
                                           summary="Old", sections=[])
    AssistantBriefing.objects.filter(id=old.id).update(created_at=timezone.now() - datetime.timedelta(days=31))
    got = client_for(member).get("/api/v1/assistant/briefing/?all=1").json()["briefings"]
    assert [g["id"] for g in got] == [str(b.id)] and got[0]["summary"] == "Quiet day"
