"""An account held by a relative who doesn't use the app and recorded by others."""

from decimal import Decimal

import pytest

from apps.departments.finance import keepers
from apps.departments.finance import services as fin
from apps.departments.finance.models import AccountHandover, FinancialAccount
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.platform.notifications.models import Notification

from .test_finance_phase2 import _assert_books_balance, _client, _member
from .test_finance_roles import _child
from .test_keepers import S, _bal, _record, _refused, kept  # noqa: F401  (kept is a fixture)


@pytest.fixture
def dad(family_group):
    from apps.departments.families.models import FamilyMembership
    from apps.platform.identity.models import Person

    person = Person.objects.create(legal_name="Kwame Appiah", preferred_name="Dad")
    FamilyMembership.objects.create(person=person, family_group=family_group, status=FamilyMembership.MembershipStatus.ACTIVE)
    return person


@pytest.fixture
def held(kept, dad, family_group):  # noqa: F811
    """Dad holds the savings; ama and kojo record them. Neither has any other part in the fund."""
    p, e, bank, _ = kept
    p |= {n: _member(n, family_group) for n in ("ama", "kojo")}
    fa = fin.add_account(actor=p["admin"], entity=e, name="Dad's savings", currency="GHS", opening_balance="1000", held_by=dad,
                         recorders=[p["ama"], p["kojo"]])
    Notification.objects.all().delete()
    return p, e, fa, bank


def _told(who):
    return list(Notification.objects.filter(recipient=who).values_list("title", flat=True))


@pytest.mark.django_db
def test_recorders_see_the_fund_and_dad_is_named_not_them(held, family_group):
    p, e, fa, _ = held
    for who in ("ama", "kojo"):
        a = fin.access_of(p[who], e)
        assert a.keeper and a.view and not a.manage and not a.approve
        assert e in fin.visible_entities(account=p[who], family_group=family_group)
    row = next(x for x in _client("ama", family_group).get(f"/api/v1/finance/entities/{e.id}/").json()["accounts"] if x["id"] == str(fa.id))
    assert row["held_by"]["name"] == row["keeper"]["name"] == "Dad"
    assert [r["id"] for r in row["recorders"]] == [str(p["ama"].id), str(p["kojo"].id)] and row["may_move"] and row["is_mine"]
    assert "Dad" in {h["name"] for h in keepers.who_holds_what(e)}


@pytest.mark.django_db
def test_any_recorder_records_at_once_and_nobody_else_does(held):
    p, e, fa, bank = held
    assert _record(p, "ama", e, fa).status == S.SETTLED
    assert _record(p, "kojo", e, fa, kind="expense", amount="50").status == S.SETTLED
    assert _bal(fa) == Decimal("1050")
    for who in ("kofi", "yaw", "nana"):
        _refused(_record, p, who, e, fa, amount="7")
    _refused(_record, p, "ama", e, bank, amount="7")
    _assert_books_balance(e)


@pytest.mark.django_db
def test_the_others_and_the_approvers_hear_when_money_goes_out(held):
    p, e, fa, _ = held
    _record(p, "ama", e, fa, amount="10")
    assert not _told(p["kojo"]) and not _told(p["yaw"])
    _record(p, "ama", e, fa, kind="expense", amount="50")
    for who in ("kojo", "yaw"):
        assert len(_told(p[who])) == 1 and "held by Dad" in _told(p[who])[0], who
    assert not _told(p["ama"])


@pytest.mark.django_db
def test_what_a_manager_records_waits_for_any_one_recorder(held, family_group):
    p, e, fa, _ = held
    tx = _record(p, "mary", e, fa, amount="200")
    assert tx.status == S.AWAITING and _bal(fa) == Decimal("1000")
    assert " or " in keepers.waits_on(tx)
    assert _told(p["ama"]) and _told(p["kojo"])
    for who in ("ama", "kojo"):
        assert tx in keepers.waiting_for(p[who], family_group)
    _refused(fin.confirm_waiting, actor=p["kofi"], tx=tx)
    fin.confirm_waiting(actor=p["kojo"], tx=tx)
    assert _bal(fa) == Decimal("1200") and not keepers.waiting_for(p["ama"], family_group)
    with pytest.raises(ValidationPlatformError):
        fin.confirm_waiting(actor=p["ama"], tx=tx)


@pytest.mark.django_db
def test_money_moved_there_waits_too(held):
    p, e, fa, bank = held
    tx = _record(p, "kofi", e, bank, kind="transfer", amount="300", to_account_id=fa.id)
    assert tx.status == S.AWAITING
    fin.confirm_waiting(actor=p["ama"], tx=tx)
    assert _bal(fa) == Decimal("1300") and _bal(bank) == Decimal("4700")


@pytest.mark.django_db
def test_a_request_is_released_by_a_recorder_and_never_approved_by_whoever_asked(held):
    p, e, fa, _ = held
    req = fin.request_money(actor=p["ama"], entity=e, amount="100", description="School fees")
    fin.change_request_account(actor=p["mary"], req=req, account_id=fa.id, reason="Dad pays it")
    with pytest.raises(ValidationPlatformError):
        fin.release_request(actor=p["kojo"], req=req)  # a recorder asked: an approver says yes first
    with pytest.raises(PermissionDeniedError):
        fin.decide_request(actor=p["ama"], req=req, decision="approve")
    fin.decide_request(actor=p["yaw"], req=req, decision="approve")
    _refused(fin.release_request, actor=p["kofi"], req=req)
    fin.release_request(actor=p["kojo"], req=req)
    assert _bal(fa) == Decimal("900")


@pytest.mark.django_db
def test_changing_recorders_needs_a_reason_and_isnt_a_handover(held, dad):
    p, e, fa, _ = held
    _refused(keepers.set_held, actor=p["ama"], fa=fa, person=dad, recorders=[p["nana"]], reason="x")
    for recorders, reason in (([p["ama"]], ""), ([], "Busy"), ([p["ama"], p["kojo"]], "Same")):
        with pytest.raises(ValidationPlatformError):
            keepers.set_held(actor=p["admin"], fa=fa, person=dad, recorders=recorders, reason=reason)
    keepers.set_held(actor=p["admin"], fa=fa, person=dad, recorders=[p["ama"], p["nana"]], reason="Kojo travelled")
    fa = FinancialAccount.objects.get(pk=fa.pk)
    assert keepers.may_move(p["nana"], fa) and keepers.may_move(p["ama"], fa) and not keepers.may_move(p["kojo"], fa)
    assert not fin.access_of(p["kojo"], e).view
    assert not AccountHandover.objects.filter(account=fa).exists()
    assert _told(p["kojo"]) and _told(p["nana"]) and not _told(p["ama"])


@pytest.mark.django_db
def test_an_account_can_go_from_a_keeper_to_dad_and_back(kept, dad, family_group):  # noqa: F811
    p, e, bank, _ = kept
    keepers.set_held(actor=p["admin"], fa=bank, person=dad, recorders=[p["nana"]], reason="Dad has the bank book")
    bank = FinancialAccount.objects.get(pk=bank.pk)
    assert bank.keeper_id is None and not keepers.may_move(p["kofi"], bank) and keepers.may_move(p["nana"], bank)
    with pytest.raises(ValidationPlatformError):
        keepers.hand_over(actor=p["nana"], fa=bank, to=p["esi"], reason="No")
    keepers.change_keeper(actor=p["admin"], fa=bank, to=p["esi"], reason="Esi has it now")
    bank = FinancialAccount.objects.get(pk=bank.pk)
    assert bank.held_by_id is None and not bank.recorders.exists() and not keepers.may_move(p["nana"], bank)
    assert keepers.may_move(p["esi"], bank) and _bal(bank) == Decimal("5000")


@pytest.mark.django_db
def test_places_are_recorded_by_the_same_people(held, dad):
    p, e, fa, _ = held
    top = keepers.make_multi(actor=p["ama"], fa=fa, place_name="Bank")
    cash = keepers.add_place(actor=p["kojo"], fa=top, data={"account_type": "cash", "name": "Cash"})
    first = FinancialAccount.objects.get(pk=fa.pk)
    for place in (first, cash):
        assert place.held_by_id == dad.id and keepers.may_move(p["kojo"], place) and not keepers.may_move(p["esi"], place)
    Notification.objects.all().delete()
    tx = _record(p, "ama", e, first, kind="transfer", amount="100", to_account_id=cash.id)
    assert tx.status == S.SETTLED and not _told(p["kojo"]), "between his own places: nothing left"
    keepers.set_held(actor=p["admin"], fa=top, person=dad, recorders=[p["nana"]], reason="New recorder")
    assert not keepers.may_move(p["kojo"], FinancialAccount.objects.get(pk=cash.pk))


@pytest.mark.django_db
def test_who_can_hold_and_who_can_record(kept, dad, family_group):  # noqa: F811
    p, e, bank, _ = kept
    from apps.platform.identity.models import Person

    stranger = Person.objects.create(legal_name="Someone Else")
    young = _child("junior", family_group)

    def refused(person, recorders):
        with pytest.raises(ValidationPlatformError):
            keepers.set_held(actor=p["admin"], fa=bank, person=person, recorders=recorders, reason="Try")

    refused(stranger, [p["nana"]])
    refused(young.person, [p["nana"]])
    refused(dad, [young])
    refused(p["nana"].person, [p["nana"], p["esi"]])
    dad.is_deceased = True
    dad.save()
    refused(dad, [p["nana"]])


@pytest.mark.django_db
def test_over_the_api(kept, dad, family_group):  # noqa: F811
    p, e, bank, _ = kept
    c, url = _client("admin", family_group), f"/api/v1/finance/entities/{e.id}/accounts/"
    names = c.get(f"/api/v1/finance/entities/{e.id}/roles/").json()["holder_candidates"]
    assert {"id": str(dad.id), "name": "Dad"} in names
    body = {"name": "Dad's cash", "account_type": "cash", "held_by_id": str(dad.id), "recorder_ids": [str(p["nana"].id)]}
    made = c.post(url, body, format="json")
    assert made.status_code == 201 and made.json()["held_by"]["name"] == "Dad", made.content
    assert c.post(url, {**body, "name": "Two", "recorder_ids": []}, format="json").status_code == 400
    assert c.post(url, {**body, "name": "Three", "keeper_id": str(p["esi"].id)}, format="json").status_code == 400
    assert c.post(url, {"name": "Four", "recorder_ids": [str(p["esi"].id)]}, format="json").status_code == 400
    r = c.post(f"/api/v1/finance/accounts/{bank.id}/keeper/", {"held_by_id": str(dad.id), "recorder_ids": [str(p["esi"].id)], "reason": "Dad has it"}, format="json")
    assert r.status_code == 200 and r.json()["recorders"][0]["id"] == str(p["esi"].id), r.content
    assert _client("nana", family_group).post(f"/api/v1/finance/accounts/{bank.id}/keeper/", {
        "held_by_id": str(dad.id), "recorder_ids": [str(p["nana"].id)], "reason": "Me"}, format="json").status_code == 403


@pytest.mark.django_db
def test_an_account_with_no_active_recorder_says_who_to_ask(held):
    p, e, fa, _ = held
    for n in ("ama", "kojo"):
        p[n].is_active = False
        p[n].save()
    fa = FinancialAccount.objects.get(pk=fa.pk)
    assert keepers.answers_for(fa) is None
    with pytest.raises(PermissionDeniedError, match="Nobody records for Dad"):
        keepers.require_move(p["kofi"], fa)
