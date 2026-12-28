"""A fund added from the console: only the console can use it until people are given access."""
import pytest

from apps.departments.finance.models import FinancialEntity
from apps.departments.finance.services import grant_access
from apps.platform.assistant.tests.test_console_actions import _ask, _confirm, room  # noqa: F401
from apps.platform.assistant.tests.test_pages import setup  # noqa: F401
from apps.platform.identity.models import ConsoleOffice, UserAccount
from apps.platform.notifications.models import Notification

pytestmark = pytest.mark.django_db
FUND = {"name": "Roof fund", "entity_type": "family_fund", "primary_currency": "GHS"}


def _holder(console) -> UserAccount:
    """The family account of whoever holds the console; the fixture gives them none."""
    steward = ConsoleOffice.objects.get(holder=console).steward
    return UserAccount.objects.filter(person=steward, is_console_holder=False).first() \
        or UserAccount.objects.create_user(username="holder", password="CorrectHorseBattery1!", person=steward)


def _notice(account):
    return Notification.objects.filter(recipient=account, metadata__route__in=["finance-entities", "finance-entity-list"]).first() \
        or Notification.objects.filter(recipient=account, department="D07").first()


def test_the_page_offers_access_until_someone_has_it(room, family_group):  # noqa: F811
    console, _, c = room
    holder = _holder(console)
    fund = c.post("/api/v1/finance/entities/", FUND, format="json").json()
    page = c.get(f"/api/v1/finance/entities/{fund['id']}/").json()
    assert page["console_only"]["first"]["username"] == holder.username
    given = c.post(f"/api/v1/finance/entities/{fund['id']}/grants/", {"username": holder.username, "level": "manage", "reason": "New fund"}, format="json")
    assert given.status_code == 201, given.content
    assert c.get(f"/api/v1/finance/entities/{fund['id']}/").json()["console_only"] is None


def test_the_holders_notice_names_the_fund_says_why_and_opens_nothing(room, family_group):  # noqa: F811
    from apps.platform.notifications.services import present, restricted_ids

    console, ama, c = room
    holder = _holder(console)
    Notification.objects.all().delete()
    c.post("/api/v1/finance/entities/", FUND, format="json")
    mine = _notice(holder)
    shown = present(mine, restricted=mine.id in restricted_ids([mine], account=holder))
    assert "Roof fund" in shown["title"] and "can't open it yet" in shown["body"]
    assert shown["restricted"] and not shown["source_object_id"]
    if ama.id != holder.id:  # anyone else learns only the area
        theirs = _notice(ama)
        assert "Roof" not in str(present(theirs, restricted=theirs.id in restricted_ids([theirs], account=ama)))


def test_a_holder_with_access_gets_an_ordinary_notice(room, family_group):  # noqa: F811
    console, _, c = room
    holder = _holder(console)
    fund = FinancialEntity.objects.get(id=c.post("/api/v1/finance/entities/", FUND, format="json").json()["id"])
    grant_access(account=console, entity=fund, grantee=holder, level="manage", reason="New fund")
    Notification.objects.all().delete()
    c.patch(f"/api/v1/finance/entities/{fund.id}/", {"description": "For the roof"}, format="json")
    mine = _notice(holder)
    assert mine.source_object_id == str(fund.id) and "can't open" not in mine.body


def test_a_fund_added_by_familyai_says_the_same(room, family_group):  # noqa: F811
    from apps.departments.circle.tests.test_circle import PASSWORD as SECRET

    console, _, c = room
    card = _ask(c, "Add a roof fund", [("prepare_change", {"change": "add_fund", "details": ["name=Roof fund"]})])["messages"][-1]["cards"][0]
    done = _confirm(c, card, password=SECRET).json()
    assert done["status"] == "done", done
    assert "Only the console can manage it so far" in done["status_label"], done
    assert done["result"]["next"] == "Give access"
    grant_access(account=console, entity=FinancialEntity.objects.get(), grantee=_holder(console), level="manage", reason="New fund")
    again = c.get("/api/v1/assistant/conversations/last/").json()
    assert "Only the console" not in str(again)


def test_ask_about_this_is_named_only_to_people_who_can_see_it(room, family_group):  # noqa: F811
    _, ama, c = room
    fund = c.post("/api/v1/finance/entities/", FUND, format="json").json()
    ask = f"/api/v1/assistant/about/?type=FinancialEntity&id={fund['id']}"
    assert c.get(ask).json() == {"title": "Roof fund"}
    from apps.platform.assistant.services import page_context

    assert page_context(account=ama, family_group=family_group, context={"type": "FinancialEntity", "id": fund["id"]})[1] is None
    assert c.get("/api/v1/assistant/about/?type=Nonsense&id=1").json() == {"title": None}


def test_the_consoles_ai_is_told_whose_notifications_it_has():
    from apps.platform.assistant.services import CONSOLE_INSTRUCTIONS as said

    assert "not for the family account" in said and "Never guess why" in said
