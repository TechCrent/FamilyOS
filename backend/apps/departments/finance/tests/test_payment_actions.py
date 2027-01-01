"""Stage 0: a payment from an account someone keeps can be sent by its keeper, from the list the server sends; one person
(the console and its holder's own account) never approves their own payment."""

import pytest

from apps.departments.finance import services as fin
from apps.departments.finance.models import PaymentRequest
from apps.platform.common.exceptions import PermissionDeniedError
from apps.platform.identity.models import ConsoleOffice, UserAccount
from apps.platform.notifications.models import Notification

from .test_finance_phase2 import _assert_books_balance, _client
from .test_keepers import _bal, _category, kept  # noqa: F401

S = PaymentRequest.Status


def _prepared(p, e, bank, who="mary", amount="60"):
    return fin.prepare_payment(actor=p[who], entity=e, kind="vendor", amount=amount, from_account_id=bank.id, payee="Caterer",
                               description="Lunch", category_id=_category(e, "expense").id)


def _acts(p, who, pay):
    pay.refresh_from_db()
    return fin.payment_rules.allowed_actions(p[who], pay)


@pytest.mark.django_db
def test_the_server_lists_what_each_person_may_do_with_a_payment(kept):
    p, e, bank, _ = kept
    pay = _prepared(p, e, bank)
    assert _acts(p, "yaw", pay) == ["approve", "reject", "cancel"]
    assert _acts(p, "mary", pay) == ["cancel"]
    assert _acts(p, "kofi", pay) == [] and _acts(p, "nana", pay) == []
    fin.decide_payment(actor=p["yaw"], payment=pay, decision="approved")
    assert _acts(p, "kofi", pay) == ["initiate", "settle"]
    assert _acts(p, "esi", pay) == [] and _acts(p, "yaw", pay) == ["cancel"] and _acts(p, "mary", pay) == ["cancel"]
    fin.change_payment(actor=p["kofi"], payment=pay, action="initiate")
    assert _acts(p, "kofi", pay) == ["settle", "fail"] and _acts(p, "yaw", pay) == []
    fin.change_payment(actor=p["kofi"], payment=pay, action="settle")
    assert _acts(p, "kofi", pay) == []
    assert _bal(bank) == 4940
    _assert_books_balance(e)


@pytest.mark.django_db
def test_every_listed_action_is_accepted_and_every_other_is_refused(kept, family_group):
    p, e, bank, _ = kept
    pay = _prepared(p, e, bank)
    fin.decide_payment(actor=p["yaw"], payment=pay, decision="approved")
    for who in ("mary", "esi", "yaw", "nana"):
        with pytest.raises(PermissionDeniedError):
            fin.change_payment(actor=p[who], payment=pay, action="initiate")
    row = next(r for r in _client("kofi", family_group).get(f"/api/v1/finance/entities/{e.id}/payments/").json() if r["id"] == str(pay.id))
    assert row["actions"] == ["initiate", "settle"]
    out = _client("kofi", family_group).post(f"/api/v1/finance/entities/{e.id}/payments/{pay.id}/", {"action": "initiate"}, format="json")
    assert out.status_code == 200 and out.json()["status"] == "initiated" and out.json()["actions"] == ["settle", "fail"]


@pytest.mark.django_db
def test_the_keeper_is_told_when_a_payment_from_their_account_is_ready(kept):
    p, e, bank, cash = kept
    pay = _prepared(p, e, bank)
    assert not Notification.objects.filter(recipient=p["kofi"], title__startswith="Ready to send").exists()
    fin.decide_payment(actor=p["yaw"], payment=pay, decision="approved")
    note = Notification.objects.get(recipient=p["kofi"], title__startswith="Ready to send")
    assert note.source_object_type == "PaymentRequest" and note.source_object_id == str(pay.id)
    assert not Notification.objects.filter(recipient=p["esi"], title__startswith="Ready to send").exists()


@pytest.mark.django_db
def test_the_console_and_its_holders_own_account_are_one_voice_on_a_payment(kept, family_group):
    p, e, bank, _ = kept
    from apps.platform.identity.models import Person

    person = Person.objects.create(legal_name="Console Office", date_of_birth=p["mary"].person.date_of_birth)
    console = UserAccount.objects.create_user(username="console", password="CorrectHorseBattery1!", person=person, is_staff=True,
                                              is_console_holder=True)
    ConsoleOffice.objects.create(holder=console, steward=p["mary"].person)
    pay = _prepared(p, e, bank)  # prepared by Mary
    assert fin.payment_rules.allowed_actions(console, pay) in ([], ["cancel"])
    assert "approve" not in fin.payment_rules.allowed_actions(console, pay)
    with pytest.raises(PermissionDeniedError):
        fin.decide_payment(actor=console, payment=pay, decision="approved")
    # And the other way: prepared by the console, Mary can't approve it, and the approvers' notice skips her.
    pay2 = fin.prepare_payment(actor=console, entity=e, kind="vendor", amount="10", from_account_id=bank.id, payee="X", description="Y",
                               category_id=_category(e, "expense").id)
    with pytest.raises(PermissionDeniedError):
        fin.decide_payment(actor=p["mary"], payment=pay2, decision="approved")
    assert p["mary"] not in fin.approvers(e, exclude=[console])
