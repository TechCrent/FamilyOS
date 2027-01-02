"""Money sent to be recorded (finance/submissions.py): who may send, who confirms, and that it is recorded once and through the usual rules."""

import datetime

import pytest
from django.utils import timezone

from apps.departments.businesses import services as bs
from apps.departments.finance import marks, place_books, submissions, submissions_view
from apps.departments.finance import services as fin
from apps.departments.finance.models import FinancialAccessGrant, FinancialEntity, Transaction
from apps.departments.finance.models_submissions import MoneySubmission
from apps.departments.finance.tests.shop_with_book import BODY, w  # noqa: F401
from apps.departments.places.tests.helpers import client, console, member
from apps.departments.properties import services as ps
from apps.departments.properties.tests.test_property_stage1 import _grant
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError

TODAY = timezone.localdate()
def _send(w, who="sam", place="shop", direction="in", amount="150.00", **extra):
    d = {"target_type": "business", "target_id": str(w[place].id), "direction": direction, "amount": amount, "date": str(TODAY),
         "description": "Sold sacks of cement", **extra}
    return submissions.send(actor=w["p"][who], family=w["family"], d=d)


def _confirm(w, sub, who="kofi", **extra):
    book = sub.entity
    cat = book.ledger_accounts.filter(kind="income" if sub.direction == "in" else "expense", is_archived=False).first()
    d = {"account_id": str(w["till"].id), "category_id": str(cat.id), **extra}
    return submissions.confirm(actor=w["p"][who], family=w["family"], sub_id=sub.id, d=d)


@pytest.mark.django_db
def test_the_sender_has_no_access_to_the_book_and_sees_only_their_own_sending(w):
    sam = w["p"]["sam"]
    assert not fin.access_of(sam, w["book"]).summary
    sub = _send(w)
    shown = submissions_view.mine_dict(sub, sam)
    assert shown["status"] == "waiting" and shown["place"]["name"] == "Corner Shop" and shown["can"]["withdraw"]
    text = str(shown)
    assert "Shop money" not in text and "Till" not in text and "book" not in shown and "accounts" not in shown
    assert marks.marks_of(sub)[0].amount == sub.amount  # the sending is marked for the place already
    assert submissions_view.mine(sam, w["family"])[0]["id"] == str(sub.id)
    assert submissions_view.mine(w["p"]["lee"], w["family"]) == []


@pytest.mark.django_db
def test_the_keeper_confirms_and_it_is_recorded_once_through_record_transaction_with_its_mark(w):
    sub = _send(w, amount="150.00")
    assert [s["id"] for s in submissions_view.waiting_for(w["p"]["kofi"], w["family"])] == [str(sub.id)]
    row = submissions_view.waiting_for(w["p"]["kofi"], w["family"])[0]
    assert row["book"]["name"] == "Shop money" and row["accounts"][0]["name"] == "Till" and row["categories"] and row["can"]["confirm"]
    done = _confirm(w, sub)
    tx = Transaction.objects.get(id=done.transaction_id)
    assert done.status == "recorded" and tx.status == Transaction.Status.SETTLED and tx.kind == "income" and tx.amount == sub.amount
    assert [(m.target_type, m.target_id, m.amount) for m in marks.marks_of(tx)] == [("business", w["shop"].id, sub.amount)]
    assert marks.figures("business", w["shop"].id, w["p"]["nana"], {"period": "all"})["currencies"][0]["in"] == "150.00"
    again = _confirm(w, sub)  # the answer was lost: asking again records nothing more
    assert again.transaction_id == tx.id and Transaction.objects.filter(entity=w["book"], kind="income").count() == 1
    with pytest.raises(ValidationPlatformError, match="already recorded"):
        _confirm(w, sub, who="nana")


@pytest.mark.django_db
def test_a_cost_goes_out_and_a_manager_may_confirm_into_an_account_someone_else_keeps(w):
    sub = _send(w, direction="out", amount="40.00")
    done = _confirm(w, sub, who="nana")  # a manager, not the keeper: the keeper still has to say yes
    tx = Transaction.objects.get(id=done.transaction_id)
    assert tx.kind == "expense" and done.status == "recorded"


@pytest.mark.django_db
def test_nobody_sends_and_confirms_the_same_one_unless_they_keep_the_account_alone(w):
    sub = _send(w, who="nana")  # nana manages the book, kofi keeps the till
    with pytest.raises(ValidationPlatformError, match="Someone else has to confirm"):
        _confirm(w, sub, who="nana")
    assert submissions_view.waiting_for(w["p"]["nana"], w["family"]) == []  # her own is never in her list
    with pytest.raises(PermissionDeniedError):
        _confirm(w, sub, who="lee")  # a stranger can't even know it is there
    w["till"].keeper = w["p"]["nana"]
    w["till"].save()
    done = _confirm(w, sub, who="nana")  # she keeps it alone now
    assert done.status == "recorded"


@pytest.mark.django_db
def test_people_are_compared_not_accounts_so_the_console_holder_cannot_answer_their_own_sending(w):
    c = console(w["p"]["admin"])
    from apps.departments.places import people

    assert people.same(c, w["p"]["admin"])
    w["till"].keeper = None
    w["till"].save()
    FinancialAccessGrant.objects.filter(entity=w["book"]).update(is_archived=True)
    FinancialAccessGrant.objects.create(entity=w["book"], account=w["p"]["admin"], access_level="manage", granted_by=w["p"]["nana"])
    with pytest.raises(ValidationPlatformError, match="Nobody can confirm"):
        _send(w, who="admin")  # the one manager is the sender: nobody else could answer


@pytest.mark.django_db
def test_if_nobody_can_answer_it_is_refused_before_anything_is_saved(w):
    FinancialAccessGrant.objects.filter(entity=w["book"]).update(is_archived=True)
    w["till"].keeper = None
    w["till"].save()
    with pytest.raises(ValidationPlatformError, match="Nobody can confirm"):
        _send(w)
    from apps.departments.finance.models_marks import MoneyMark

    assert MoneySubmission.objects.count() == 0 and not MoneyMark.objects.filter(carrier_type="submission").exists()


@pytest.mark.django_db
def test_decline_needs_a_reason_the_sender_takes_theirs_back_and_a_closed_one_cannot_be_confirmed(w):
    a, b = _send(w), _send(w, amount="20.00")
    with pytest.raises(ValidationPlatformError, match="Say why"):
        submissions.decline(actor=w["p"]["kofi"], family=w["family"], sub_id=a.id, reason=" ")
    with pytest.raises(PermissionDeniedError):
        submissions.decline(actor=w["p"]["lee"], family=w["family"], sub_id=a.id, reason="no")
    with pytest.raises(ValidationPlatformError, match="Take back"):
        submissions.decline(actor=w["p"]["sam"], family=w["family"], sub_id=a.id, reason="my mistake")
    done = submissions.decline(actor=w["p"]["kofi"], family=w["family"], sub_id=a.id, reason="Wrong date")
    assert done.status == "declined" and done.decline_reason == "Wrong date"
    assert submissions_view.mine_dict(done, w["p"]["sam"])["reason"] == "Wrong date"
    with pytest.raises(PermissionDeniedError):
        submissions.withdraw(actor=w["p"]["kofi"], family=w["family"], sub_id=b.id)
    assert submissions.withdraw(actor=w["p"]["sam"], family=w["family"], sub_id=b.id).status == "withdrawn"
    with pytest.raises(ValidationPlatformError, match="taken back"):
        _confirm(w, b)
    assert not Transaction.objects.filter(entity=w["book"], kind="income").exists()


@pytest.mark.django_db
def test_every_existing_rule_applies_duplicates_closed_months_and_the_account_currency(w):
    cat = w["book"].ledger_accounts.filter(kind="income").first()
    fin.record_transaction(actor=w["p"]["kofi"], entity=w["book"], kind="income", amount="150.00", date=TODAY, description="Earlier",
                           account_id=w["till"].id, category_id=cat.id)
    sub = _send(w, amount="150.00")
    with pytest.raises(ValidationPlatformError, match="duplicate"):
        _confirm(w, sub)
    assert MoneySubmission.objects.get(id=sub.id).status == "waiting"
    assert _confirm(w, sub, allow_duplicate=True).status == "recorded"
    other = _send(w, amount="12.00", currency="USD")
    with pytest.raises(ValidationPlatformError, match="USD"):
        _confirm(w, other)
    old = TODAY.replace(day=1) - datetime.timedelta(days=40)
    fin.close_period(actor=w["p"]["nana"], entity=w["book"], year=old.year, month=old.month)
    late = _send(w, amount="9.00", date=str(old))
    with pytest.raises(ValidationPlatformError, match="closed"):
        _confirm(w, late)
    assert MoneySubmission.objects.get(id=late.id).status == "waiting"


@pytest.mark.django_db
def test_someone_who_may_not_send_is_refused_and_so_is_a_child(w, family_group):
    with pytest.raises(PermissionDeniedError):
        _send(w, who="lee")
    kid = member("kid", family_group, born=2015)
    w["p"]["kid"] = kid
    with pytest.raises(PermissionDeniedError, match="under 18"):
        _send(w, who="kid")
    with pytest.raises(ValidationPlatformError, match="future"):
        _send(w, date=str(TODAY + datetime.timedelta(days=3)))
    with pytest.raises(ValidationPlatformError, match="Say what"):
        _send(w, description=" ")
    assert MoneySubmission.objects.count() == 0


@pytest.mark.django_db
def test_a_private_places_money_goes_only_to_its_owners_book_and_never_through_the_console(w, family_group):
    c = console(w["p"]["admin"])
    d = {"target_type": "business", "target_id": str(w["secret"].id), "direction": "in", "amount": "5", "date": str(TODAY), "description": "x"}
    with pytest.raises(PermissionDeniedError):
        submissions.send(actor=c, family=family_group, d=d)
    sub = submissions.send(actor=w["p"]["ada"], family=family_group, d={**d, "description": "Private sale"})  # the owner needs no second person
    w["secret"].refresh_from_db()
    assert w["secret"].finance_entity_id == sub.entity_id
    w["secret"].finance_entity_id = w["book"].id  # a family book: not hers
    w["secret"].save()
    with pytest.raises(ValidationPlatformError, match="owner.s own book"):
        submissions.send(actor=w["p"]["ada"], family=family_group, d=d)
    w["secret"].finance_entity_id = w["ada_book"].id
    w["secret"].save()
    till = w["ada_book"].accounts.get()
    cat = w["ada_book"].ledger_accounts.filter(kind="income").first()
    done = submissions.confirm(actor=w["p"]["ada"], family=family_group, sub_id=sub.id, d={"account_id": str(till.id), "category_id": str(cat.id)})
    assert done.status == "recorded"
    with pytest.raises(PermissionDeniedError):  # nobody else even knows it exists
        submissions_view.one(w["p"]["nana"], family_group, sub.id)


@pytest.mark.django_db
def test_the_console_may_send_for_a_family_place(w, family_group):
    c = console(w["p"]["admin"])
    d = {"target_type": "business", "target_id": str(w["shop"].id), "direction": "in", "amount": "5", "date": str(TODAY), "description": "Sold"}
    sub = submissions.send(actor=c, family=family_group, d=d)
    assert sub.status == "waiting" and sub.sender_id == c.id


@pytest.mark.django_db
def test_a_private_places_name_never_reaches_someone_who_cannot_see_it(w):
    sub = _send(w, description="Cash for Ada Secret Shop stock")
    shown = submissions_view.answer_dict(MoneySubmission.objects.get(id=sub.id), w["p"]["kofi"])
    assert "Ada Secret" not in str(shown) and "a private business" in shown["description"]
    assert "Ada Secret" not in str(submissions_view.mine_dict(sub, w["p"]["sam"]))


@pytest.mark.django_db
def test_my_finance_lists_what_waits_for_me_and_what_i_sent(w):
    sub = _send(w)
    assert [r["id"] for r in fin.my_finance(account=w["p"]["kofi"], family_group=w["family"])["submissions_to_confirm"]] == [str(sub.id)]
    mine = fin.my_finance(account=w["p"]["sam"], family_group=w["family"])
    assert [r["id"] for r in mine["submissions_sent"]] == [str(sub.id)] and mine["submissions_to_confirm"] == []
    assert "claims" in mine and "payments_to_send" in mine  # nothing old went away


@pytest.mark.django_db
def test_a_waiting_one_stops_its_book_being_deleted_and_a_deleted_place_closes_it(w):
    from apps.departments.finance import changes_checks

    sub = _send(w)
    assert any("sent to be recorded" in b for b in changes_checks.blockers("book", w["book"]))
    assert submissions.close_for_place("business", w["shop"].id) == 1
    assert MoneySubmission.objects.get(id=sub.id).status == "declined"
    assert not any("sent to be recorded" in b for b in changes_checks.blockers("book", w["book"]))


@pytest.mark.django_db
def test_waiting_ones_are_reminded_after_a_few_days_not_before(w):
    sub = _send(w)
    assert submissions.remind() == 0
    MoneySubmission.objects.filter(id=sub.id).update(created_at=timezone.now() - datetime.timedelta(days=4))
    assert submissions.remind() == 1 and submissions.remind() == 0


@pytest.mark.django_db
def test_the_endpoints_send_list_confirm_decline_and_withdraw(w):
    sam, kofi = client("sam", w["family"]), client("kofi", w["family"])
    body = {"target_type": "business", "target_id": str(w["shop"].id), "direction": "in", "amount": "75.00", "date": str(TODAY), "description": "Sold"}
    r = sam.post("/api/v1/finance/submissions/", body, format="json")
    assert r.status_code == 201 and r.json()["can"]["withdraw"] is True and "book" not in r.json()
    sid = r.json()["id"]
    assert [x["id"] for x in sam.get("/api/v1/finance/submissions/").json()] == [sid]
    assert sam.get("/api/v1/finance/submissions/waiting/").json() == []
    waiting = kofi.get("/api/v1/finance/submissions/waiting/").json()
    assert waiting[0]["id"] == sid and waiting[0]["accounts"]
    assert sam.get("/api/v1/finance/submissions/places/").json() == [{"kind": "business", "id": str(w["shop"].id), "name": "Corner Shop", "has_book": True, "can_set_up": False}]
    cat = waiting[0]["categories"][0]["id"]
    assert kofi.post(f"/api/v1/finance/submissions/{sid}/decline/", {"reason": ""}, format="json").status_code == 400
    ok = kofi.post(f"/api/v1/finance/submissions/{sid}/confirm/", {"account_id": waiting[0]["accounts"][0]["id"], "category_id": cat}, format="json")
    assert ok.status_code == 200 and ok.json()["status"] == "recorded"
    assert sam.get(f"/api/v1/finance/submissions/{sid}/").json()["status"] == "recorded"
    two = sam.post("/api/v1/finance/submissions/", {**body, "amount": "1.00"}, format="json").json()["id"]
    assert sam.post(f"/api/v1/finance/submissions/{two}/withdraw/", {}, format="json").json()["status"] == "withdrawn"
    assert client("lee", w["family"]).get(f"/api/v1/finance/submissions/{sid}/").status_code == 403


def test_money_sent_to_be_recorded_is_on_every_list_a_new_record_type_must_be_on():
    from apps.departments.documents import links
    from apps.platform.assistant.tools import PRIVATE_TYPES
    from apps.platform.notifications import about

    assert "MoneySubmission" in about.RULES  # notices: who may still read them, and what they open
    assert links.RECORD_LABELS["MoneySubmission"] and "moneysubmission" in links._REGISTRY  # documents
    assert "MoneySubmission" in PRIVATE_TYPES  # FamilyAI: locked while the phone is


@pytest.mark.django_db
def test_an_answered_one_stays_on_the_senders_list_for_two_weeks(w):
    import datetime

    from django.utils import timezone

    sub = _send(w)

    def listed():
        return [r["status"] for r in fin.my_finance(account=w["p"]["sam"], family_group=w["family"])["submissions_sent"]]

    submissions.decline(actor=w["p"]["kofi"], family=w["family"], sub_id=sub.id, reason="Not ours")
    assert listed() == ["declined"]
    MoneySubmission.objects.filter(id=sub.id).update(decided_at=timezone.now() - datetime.timedelta(days=15))
    assert listed() == []


@pytest.mark.django_db
def test_trying_to_confirm_their_own_tells_the_sender_nothing_about_the_book(w):
    sub = _send(w)
    answer = client("sam", w["family"]).post(f"/api/v1/finance/submissions/{sub.id}/confirm/", {}, format="json")
    assert answer.status_code == 400 and "Someone else has to confirm" in str(answer.json())
    assert w["book"].name not in str(answer.json()) and w["till"].name not in str(answer.json())


@pytest.mark.django_db
def test_the_sender_is_not_told_who_keeps_the_money_and_hears_when_the_keeper_says_no(w):
    from apps.platform.notifications.models import Notification

    sub = _confirm(w, _send(w, direction="in"), who="nana")  # into the till kofi keeps
    assert sub.transaction.status == "awaiting"
    told = [f"{n.title} {n.body}" for n in Notification.objects.filter(recipient=w["p"]["sam"])]
    assert any("waits to be confirmed" in t for t in told) and not any("kofi" in t.lower() for t in told)
    fin.refuse_waiting(actor=w["p"]["kofi"], tx=sub.transaction, reason="It never arrived")
    sub.refresh_from_db()
    assert sub.status == "declined" and sub.decline_reason == "It never arrived"
    assert Notification.objects.filter(recipient=w["p"]["sam"], title__contains="was not recorded").exists()


@pytest.mark.django_db
def test_a_place_put_on_hold_after_it_was_sent_stops_it_being_recorded(w, monkeypatch):
    from apps.departments.places import handover

    sub = _send(w)
    monkeypatch.setattr(handover, "blocks", lambda kind, record, action: "This business is on hold.")
    with pytest.raises(ValidationPlatformError, match="on hold"):
        _confirm(w, sub)


@pytest.mark.django_db
def test_the_console_is_not_asked_while_someone_in_the_family_can_answer_even_when_it_manages_the_book(w):
    office = console(w["p"]["admin"])
    FinancialAccessGrant.objects.create(entity=w["book"], account=office, access_level="manage", granted_by=w["p"]["nana"])
    assert office.id not in {a.id for a in submissions.answerers(w["book"], w["p"]["sam"])}


@pytest.mark.django_db
def test_odd_answers_and_unknown_actions_are_refused_plainly(w):
    sam = client("sam", w["family"])
    body = {"target_type": "business", "target_id": str(w["shop"].id), "direction": "in", "amount": "5", "date": str(TODAY)}
    assert sam.post("/api/v1/finance/submissions/", {**body, "description": 5}, format="json").status_code == 201
    assert sam.post("/api/v1/finance/submissions/", {**body, "description": "x", "currency": 5}, format="json").status_code == 400
    sub = _send(w, amount="9")
    assert sam.post(f"/api/v1/finance/submissions/{sub.id}/confrim/", {}, format="json").status_code == 404
    sub.refresh_from_db()
    assert sub.status == "waiting"
