"""Only the two people on a debt ever see it. Everyone else, the console and administrators included, gets "not found"."""

import json
from decimal import Decimal

import pytest
from django.apps import apps as django_apps
from django.contrib import admin

from apps.departments.finance import debts as d
from apps.departments.finance import debts_money as money
from apps.departments.finance.models_debts import PersonDebt
from apps.platform.audit.models import AuditRecord
from apps.platform.notifications.models import Notification

from .debts_helpers import folks, personal_book, signed_in  # noqa: F401

BASE = "/api/v1/finance/people-debts/"
SECRET = "Zorblax surgery"
AMOUNT = "1234.56"


def make(folks, fg):
    """ama lent kofi a distinctive amount for a distinctive reason, kofi agreed and paid some."""
    debt = d.add_debt(actor=folks["ama"], family_group=fg, direction="lent", person_id=str(folks["kofi"].person_id), amount=AMOUNT,
                      currency="GHS", reason=SECRET)
    d.answer(actor=folks["kofi"], family_group=fg, debt_id=debt.id, accept=True)
    money.repay(actor=folks["kofi"], family_group=fg, debt_id=debt.id, amount="10", note="first part")
    return debt


def body_of(response):
    return json.dumps(response.json() if response.content else {}, sort_keys=True)


def shape(response):
    """Status and body, with anything that differs per call (ids of the request) left out."""
    data = response.json() if response.content else {}
    data = data.get("error", data) if isinstance(data, dict) else data
    return response.status_code, {k: v for k, v in data.items() if k not in ("request_id", "correlation_id")} if isinstance(data, dict) else data


@pytest.mark.django_db
def test_a_stranger_asking_for_a_real_id_gets_exactly_what_an_unknown_id_gets(folks, family_group):
    cs = signed_in(folks, family_group)
    assert {"esi", "boss", "yaw"} <= set(cs)
    debt = make(folks, family_group)
    missing = "00000000-0000-0000-0000-000000000000"
    for who in [w for w in ("esi", "boss", "yaw", "zed", "abena") if w in cs]:
        c = cs[who]
        for path, send in ((f"{BASE}{{}}/", None), (f"{BASE}{{}}/", {"action": "dispute", "reason": "x"}),
                           (f"{BASE}{{}}/", {"action": "repay", "amount": "1"}), (f"{BASE}{{}}/", {"action": "add_to_book", "account_id": "x"})):
            real = c.get(path.format(debt.id)) if send is None else c.post(path.format(debt.id), send, format="json")
            none = c.get(path.format(missing)) if send is None else c.post(path.format(missing), send, format="json")
            assert shape(real) == shape(none), (who, send)
            assert real.status_code in (400, 403, 404), (who, send)  # 400: an under-18 is refused before any lookup, for real and unknown ids alike
            assert SECRET not in body_of(real) and AMOUNT not in body_of(real)


@pytest.mark.django_db
def test_lists_totals_and_pickers_show_a_debt_to_its_two_people_only(folks, family_group):
    cs = signed_in(folks, family_group)
    debt = make(folks, family_group)
    for who in ("ama", "kofi"):
        data = cs[who].get(BASE).json()
        assert [x["id"] for x in data["debts"]] == [str(debt.id)]
    for who in [w for w in ("esi", "boss", "yaw", "zed", "abena") if w in cs]:
        r = cs[who].get(BASE)
        assert r.status_code in (200, 403)
        if r.status_code == 200:
            assert r.json()["debts"] == [] and r.json()["owe"] == [] and r.json()["owed"] == []
        assert SECRET not in body_of(r) and AMOUNT not in body_of(r)
    seen = cs["kofi"].get(f"{BASE}{debt.id}/").json()
    assert seen["other"] == "Ama" and seen["left"] == "1234.56" and seen["waiting"] == "10.00"


@pytest.mark.django_db
def test_an_outside_debt_is_private_to_its_writer_and_leaves_no_trace_for_anyone(folks, family_group):
    cs = signed_in(folks, family_group)
    c = cs["ama"]
    r = c.post(BASE, {"direction": "borrowed", "outside_name": "Uncle Joe", "amount": "70", "currency": "GHS", "reason": SECRET}, format="json")
    assert r.status_code == 201 and r.json()["outside"] and r.json()["other"] == "Uncle Joe"
    debt_id = r.json()["id"]
    assert not Notification.objects.exists()
    for who in ("kofi", "boss"):
        assert cs[who].get(f"{BASE}{debt_id}/").status_code in (403, 404)
        assert cs[who].get(BASE).json()["debts"] == []


@pytest.mark.django_db
def test_no_step_writes_to_the_activity_log_or_finances_own_log(folks, family_group):
    from apps.departments.finance.models import FinanceEvent

    cs = signed_in(folks, family_group)
    ama, kofi = cs["ama"], cs["kofi"]
    wallet = personal_book(folks["ama"], family_group)[1]
    before = (AuditRecord.objects.count(), FinanceEvent.objects.count())
    made = ama.post(BASE, {"direction": "lent", "person_id": str(folks["kofi"].person_id), "amount": AMOUNT, "currency": "GHS",
                           "reason": SECRET, "client_key": "k1"}, format="json").json()
    path = f"{BASE}{made['id']}/"
    steps = [(kofi, {"action": "answer", "accept": True}), (kofi, {"action": "repay", "amount": "10", "note": "first part"}),
             (ama, {"action": "answer_repayment", "repayment_id": None, "accept": True}),
             (kofi, {"action": "dispute", "reason": "Dispute words"}), (ama, {"action": "close_dispute"}),
             (ama, {"action": "forgive", "amount": "5"}), (ama, {"action": "remind"}),
             (ama, {"action": "add_to_book", "account_id": str(wallet.id)})]
    for who, body in steps:
        if body["action"] == "answer_repayment":
            body["repayment_id"] = str(PersonDebt.objects.get(id=made["id"]).repayments.get(amount="10.00").id)
        r = who.post(path, body, format="json")
        assert r.status_code == 200, (body, r.content)
    split = ama.post(BASE + "split/", {"total": "90", "currency": "GHS", "reason": SECRET, "client_key": "s1", "sharers": [
        {"person_id": str(folks["kofi"].person_id)}, {"person_id": str(folks["esi"].person_id)}]}, format="json")
    assert split.status_code == 201, split.content
    assert (AuditRecord.objects.count(), FinanceEvent.objects.count()) == before
    assert not Notification.objects.filter(recipient__in=[folks["esi"], folks["boss"], folks["yaw"]], title__contains="Ama").exclude(
        source_object_id__in=[str(x) for x in PersonDebt.objects.filter(borrower=folks["esi"].person).values_list("id", flat=True)]).exists()


@pytest.mark.django_db
def test_a_console_holder_who_is_on_a_debt_tells_the_family_nothing(folks, family_group):
    cs = signed_in(folks, family_group)  # boss now holds the console
    logged = AuditRecord.objects.count()  # signing in is logged; the debt must add nothing
    r = cs["boss"].post(BASE, {"direction": "lent", "person_id": str(folks["kofi"].person_id), "amount": "20", "currency": "GHS",
                               "reason": SECRET}, format="json")
    assert r.status_code == 201
    others = Notification.objects.exclude(recipient__in=[folks["kofi"], folks["boss"]])
    assert not others.exists() and AuditRecord.objects.count() == logged


@pytest.mark.django_db
def test_notifications_name_the_other_person_but_a_locked_screen_says_nothing(folks, family_group):
    debt = make(folks, family_group)
    for n in Notification.objects.filter(source_object_id=str(debt.id)):
        assert n.locked_preview in (d.ASK_PREVIEW, d.NEWS_PREVIEW)
        assert AMOUNT not in n.locked_preview and "Ama" not in n.locked_preview and "Kofi" not in n.locked_preview
        assert n.recipient_id in (folks["ama"].id, folks["kofi"].id)
    assert Notification.objects.filter(recipient=folks["kofi"], title__contains="Ama").exists()
    assert not Notification.objects.filter(recipient__in=[folks["esi"], folks["boss"], folks["yaw"]]).exists()


@pytest.mark.django_db
def test_no_page_that_sweeps_up_records_lists_them(folks, family_group):
    make(folks, family_group)
    names = {m.__name__ for m in (PersonDebt,)}
    assert not [m for m in admin.site._registry if m.__name__ in {"PersonDebt", "DebtRepayment", "DebtChange", "DebtEvent", "CostSplit"}]
    # finance's own lists, searches and exports never read these models: no finance/analytics/search module refers to them
    import pathlib
    root = pathlib.Path(__file__).resolve().parents[3]
    mine = ("finance/debts", "finance/models_debts", "finance/views_debts", "finance/urls_debts", "/tests/")
    offenders = []
    for path in root.rglob("*.py"):
        text, rel = path.read_text(encoding="utf-8", errors="ignore"), path.as_posix()
        if any(x in rel for x in mine) or "migrations" in rel or "/finance/models.py" in rel or rel.endswith(("assistant/tools/__init__.py", "notifications/about.py")):
            continue
        if any(w in text for w in names | {"DebtRepayment", "CostSplit", "models_debts"}):
            offenders.append(rel)
    assert offenders == [], offenders


@pytest.mark.django_db
def test_the_assistant_reading_notifications_never_sees_a_debt(folks, family_group):
    from apps.platform.assistant.tests.test_pages import _ctx
    from apps.platform.assistant.tools import pages
    from apps.platform.notifications.services import create_notification

    make(folks, family_group)
    assert Notification.objects.filter(recipient=folks["kofi"], source_object_type="PersonDebt").exists()
    create_notification(recipient=folks["kofi"], department="D08", title="Lunch on Sunday", body="", family_group=family_group)
    seen = pages.open_page(_ctx(folks["kofi"], family_group), "notifications")
    assert "Lunch on Sunday" in seen and SECRET not in seen and AMOUNT not in seen and "owe" not in seen
