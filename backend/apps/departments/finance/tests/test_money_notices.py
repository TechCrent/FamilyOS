"""Who hears that money was recorded: details for keepers, managers and approvers, a general notice for every other
member, and nobody twice."""

import ast
from pathlib import Path

import pytest
from django.utils import timezone

from apps.departments.finance import charges, money_notices
from apps.departments.finance import services as fin
from apps.departments.finance.models import FinancialAccessGrant, FinancialAccount
from apps.platform.notifications.models import Notification

from .test_claim_release import _claim, _release
from .test_keepers import _record, kept  # noqa: F401

pytestmark = pytest.mark.django_db
G = FinancialAccessGrant.AccessLevel
TODAY = timezone.localdate()


@pytest.fixture
def heard(kept, django_capture_on_commit_callbacks):  # noqa: F811
    """Runs something as if saved, and gives each person's new notices as (title, body, about)."""
    p, e, *_ = kept
    fin.grant_access(account=p["admin"], entity=e, grantee=p["abena"], level=G.VIEW)
    fin.grant_access(account=p["admin"], entity=e, grantee=p["nana"], level=G.MEMBER)

    def run(fn):
        before = set(Notification.objects.values_list("id", flat=True))
        with django_capture_on_commit_callbacks(execute=True):
            fn()
        out = {}
        for n in Notification.objects.exclude(id__in=before).select_related("recipient"):
            out.setdefault(n.recipient.username, []).append((n.title, n.body, n.source_object_type))
        return out
    return run


def _one(got, who):
    assert len(got.get(who, [])) == 1, (who, got.get(who))
    return got[who][0]


GENERAL = {"income": "Money in was recorded in Reunion fund", "expense": "Money out was recorded in Reunion fund",
           "transfer": "Money was moved between accounts in Reunion fund"}


@pytest.mark.parametrize("kind", ["income", "expense", "transfer"])
def test_details_for_those_who_run_it_and_a_general_one_for_the_rest(kept, heard, kind):  # noqa: F811
    p, e, bank, cash = kept
    FinancialAccount.objects.filter(pk=cash.pk).update(keeper=p["kofi"])
    kw = {"to_account_id": cash.id} if kind == "transfer" else {}
    got = heard(lambda: _record(p, "kofi", e, bank, kind, amount="75", **kw))
    assert "kofi" not in got
    for who in ("mary", "yaw"):
        title, body, about = _one(got, who)
        assert "GHS 75.00" in title and str(p["kofi"].person) in title and "Test money" in body and "Bank" in body and about == "Transaction"
    for who in ("nana", "abena"):
        assert _one(got, who) == (GENERAL[kind], "", "FinancialEntity")


def test_a_members_general_notice_opens(kept, heard, family_group):  # noqa: F811
    from apps.platform.notifications.services import restricted_ids

    p, e, bank, _ = kept
    heard(lambda: _record(p, "kofi", e, bank))
    for who in ("nana", "abena", "yaw"):
        mine = list(Notification.objects.filter(recipient=p[who]))
        assert mine and not restricted_ids([n for n in mine if "recorded" in n.title], account=p[who])


def test_a_child_hears_only_the_general_one_whatever_their_part(kept, heard):  # noqa: F811
    p, e, bank, _ = kept
    FinancialAccessGrant.objects.create(entity=e, account=p["abena"], access_level=G.MANAGE)
    got = heard(lambda: _record(p, "kofi", e, bank, amount="75"))
    assert _one(got, "abena")[0] == GENERAL["income"]


def test_waiting_money_tells_only_its_keeper_until_they_say_yes(kept, heard):  # noqa: F811
    p, e, bank, _ = kept
    made = []
    got = heard(lambda: made.append(_record(p, "mary", e, bank, amount="75")))
    assert set(got) == {"kofi"}
    got = heard(lambda: fin.confirm_waiting(actor=p["kofi"], tx=made[0]))
    assert "confirmed" in _one(got, "mary")[0]  # already told, so not twice
    assert "GHS 75.00" in _one(got, "yaw")[0] and _one(got, "nana")[0] == GENERAL["income"]


def test_a_released_claim_is_one_notice_each(kept, heard):  # noqa: F811
    p, e, _, _ = kept
    claim = _claim(p, e)
    got = heard(lambda: _release(p, "esi", claim))
    assert _one(got, "nana")[0].startswith("Reimbursed")
    for who in ("kofi", "mary", "yaw"):
        assert "released GHS 60.00 from Reunion fund" in _one(got, who)[0]
    assert "esi" not in got
    own = _claim(p, e, who="kofi", amount="7")
    got = heard(lambda: _release(p, "kofi", own))
    assert "Paid to themselves" in _one(got, "yaw")[1] and "kofi" not in got


def test_undoing_and_a_charge(kept, heard):  # noqa: F811
    p, e, bank, _ = kept
    tx = _record(p, "kofi", e, bank, "expense", amount="75")
    got = heard(lambda: charges.change(actor=p["kofi"], tx=tx, amount="1"))
    assert "changed the charge" in _one(got, "yaw")[0] and "GHS 1.00" in _one(got, "yaw")[1]
    assert _one(got, "nana")[0] == "A money record was corrected in Reunion fund"
    tx.refresh_from_db()
    got = heard(lambda: fin.change_transaction(actor=p["kofi"], tx=tx, action="reverse", reason="Typed twice"))
    title, body, _about = _one(got, "yaw")
    assert "undid GHS 75.00" in title and "Typed twice" in body
    assert _one(got, "nana")[0] == "A money record was undone in Reunion fund"


def test_a_correction_is_one_notice(kept, heard):  # noqa: F811
    from types import SimpleNamespace

    from apps.departments.finance import changes_correct

    p, e, bank, _ = kept
    tx = _record(p, "kofi", e, bank, "expense", amount="111")
    before, after = changes_correct.plan(p["kofi"], "transaction", tx, e, {"amount": "100"})
    change = SimpleNamespace(target_type="transaction", before=before, after=after, reason="Typed wrong")
    got = heard(lambda: changes_correct.apply(change, p["kofi"], tx, e, p["yaw"]))
    title, body, _about = _one(got, "yaw")
    assert title.endswith("corrected a record in Reunion fund: now GHS 100.00") and "Typed wrong" in body
    assert _one(got, "nana")[0] == "A money record was corrected in Reunion fund"


def test_a_private_book_tells_nobody(kept, heard, family_group):  # noqa: F811
    p, _, _, _ = kept
    book = fin.create_financial_entity(account=p["kofi"], family_group=family_group, name="Mine", entity_type="person")
    fa = fin.add_account(actor=p["kofi"], entity=book, name="Pocket", currency="GHS")
    fin.grant_access(account=p["kofi"], entity=book, grantee=p["esi"], level=G.VIEW)
    assert heard(lambda: _record(p, "kofi", book, fa)) == {}


def test_nothing_is_said_about_what_was_not_saved(kept, heard):  # noqa: F811
    from django.db import transaction

    p, e, bank, _ = kept

    def fails():
        try:
            with transaction.atomic():
                _record(p, "kofi", e, bank)
                raise RuntimeError
        except RuntimeError:
            pass
    assert heard(fails) == {}


def test_the_person_behind_the_console_hears_once(kept, heard, family_group):  # noqa: F811
    from apps.platform.identity.models import ConsoleOffice, Person, UserAccount

    p, e, bank, _ = kept
    person = Person.objects.create(legal_name="Console Office", date_of_birth=p["mary"].person.date_of_birth)
    console = UserAccount.objects.create_user(username="console", password="CorrectHorseBattery1!", person=person, is_staff=True, is_console_holder=True)
    ConsoleOffice.objects.create(holder=console, steward=p["mary"].person)
    FinancialAccessGrant.objects.create(entity=e, account=console, access_level=G.MANAGE)
    got = heard(lambda: _record(p, "kofi", e, bank))
    assert "console" not in got and _one(got, "mary")


# --- no route can be silent -------------------------------------------------------------------------------

# Functions that make a money record without telling anyone, and why.
SILENT = {
    "record_transaction": "tells through _post_tx, or the keeper alone while it waits",
    "set_opening_balance": "what an account held when it was added, not money that moved",
    "attach": "a charge is part of its payment's notice",
    "arrive_expected": "through _post_tx", "_record_due_payment": "through _post_tx", "_apply_transaction": "the correction is told once",
    "mark_paid": "through _post_tx", "_post": "a personal book (debts_book)",
}


def test_every_way_money_is_recorded_tells_the_fund():
    root = Path(money_notices.__file__).resolve().parents[1]
    quiet = []
    for path in root.rglob("*.py"):
        if "tests" in path.parts or "migrations" in path.parts:
            continue
        for fn in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not isinstance(fn, ast.FunctionDef):
                continue
            calls = {ast.unparse(c.func) for c in ast.walk(fn) if isinstance(c, ast.Call)}
            if calls & {"Transaction.objects.create", "T.objects.create", "Transaction.objects.bulk_create", "T.objects.bulk_create"}:
                if not {c.split(".")[-1] for c in calls} & {"posted", "_post_tx"} and fn.name not in SILENT:
                    quiet.append(f"{path.name}:{fn.name}")
    assert quiet == []


