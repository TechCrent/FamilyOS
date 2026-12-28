"""Finance phase 2: money requests."""

import pytest
from django.utils import timezone

from apps.departments.finance import services as fin
from apps.departments.finance.models import FinancialAccessGrant, PaymentRequest, Transaction
from apps.platform.audit.models import AuditRecord
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.platform.notifications.models import Notification

from .test_finance_phase2 import _client, _grant_perm, _member
from .test_finance_roles import _child

G = FinancialAccessGrant.AccessLevel
R = PaymentRequest.Status
TODAY = timezone.localdate()


@pytest.fixture
def fund(family_group):
    """kofi keeps both accounts and manages the fund; esi only sees it; yaw and ama are family-wide approvers;
    nana is a linked member; abena (12) is linked too."""
    p = {n: _member(n, family_group) for n in ("admin", "kofi", "esi", "yaw", "ama", "nana")}
    p["abena"] = _child("abena", family_group)
    _grant_perm(p["admin"], family_group, fin.PERM_CREATE_COLLECTIVE)
    e = fin.create_financial_entity(account=p["admin"], family_group=family_group, name="Reunion fund", entity_type="family_fund")
    bank = fin.add_account(actor=p["admin"], entity=e, name="Bank", currency="GHS", opening_balance="5000", keeper=p["kofi"])
    cash = fin.add_account(actor=p["admin"], entity=e, name="Cash box", account_type="cash", currency="GHS", opening_balance="300",
                           keeper=p["kofi"])
    fin.add_family_approver(actor=p["admin"], family_group=family_group, account=p["yaw"])
    fin.add_family_approver(actor=p["admin"], family_group=family_group, account=p["ama"])
    fin.set_default_account(actor=p["admin"], entity=e, account_id=str(bank.id))
    fin.grant_access(account=p["admin"], entity=e, grantee=p["kofi"], level=G.MANAGE)
    fin.grant_access(account=p["admin"], entity=e, grantee=p["esi"], level=G.VIEW)
    fin.grant_access(account=p["admin"], entity=e, grantee=p["nana"], level=G.MEMBER)
    fin.grant_access(account=p["admin"], entity=e, grantee=p["abena"], level=G.MEMBER)
    e.refresh_from_db()
    return p, e, bank, cash


def _ask(p, who, e, amount="200"):
    return fin.request_money(actor=p[who], entity=e, amount=amount, description="School fees")


@pytest.mark.django_db
def test_a_member_asks_an_approver_says_yes_and_the_keeper_releases(fund):
    p, e, bank, _ = fund
    req = _ask(p, "nana", e)
    assert req.status == R.REQUESTED and req.from_account == bank  # the default account
    assert Notification.objects.filter(recipient=p["yaw"], title__contains="Money request").exists()
    assert Notification.objects.filter(recipient=p["kofi"], title__contains="Money request").exists()
    with pytest.raises(PermissionDeniedError):
        fin.decide_request(actor=p["kofi"], req=req, decision="approve")  # keepers hold, approvers approve
    with pytest.raises(ValidationPlatformError):
        fin.decide_request(actor=p["yaw"], req=req, decision="reject")  # a reason is needed
    fin.decide_request(actor=p["yaw"], req=req, decision="approve")
    req.refresh_from_db()
    assert req.status == R.APPROVED
    assert Notification.objects.filter(recipient=p["ama"], title__contains="yaw approved").exists()  # the other approver hears
    with pytest.raises(ValidationPlatformError):
        fin.decide_request(actor=p["ama"], req=req, decision="approve")  # one approval is enough
    with pytest.raises(PermissionDeniedError):
        fin.release_request(actor=p["yaw"], req=req)  # approvers don't hold the money
    fin.release_request(actor=p["kofi"], req=req, reference="MoMo 1234")
    req.refresh_from_db()
    assert req.status == R.RELEASED and not req.released_early and not req.self_requested
    tx = req.transaction
    assert tx.status == Transaction.Status.SETTLED and tx.amount == 200 and tx.account == bank
    assert tx.category.name == "Distributions to beneficiaries"
    assert Notification.objects.filter(recipient=p["nana"], title__contains="was released").exists()


@pytest.mark.django_db
def test_early_release_is_acknowledged_or_questioned(fund):
    p, e, _, cash = fund
    req = _ask(p, "nana", e, "80")
    with pytest.raises(ValidationPlatformError):
        fin.change_request_account(actor=p["kofi"], req=req, account_id=cash.id, reason="")
    fin.change_request_account(actor=p["kofi"], req=req, account_id=cash.id, reason="Bank is closed today")
    fin.release_request(actor=p["kofi"], req=req)
    req.refresh_from_db()
    assert req.status == R.RELEASED and req.released_early and req.from_account == cash
    d = fin.request_dict(req, p["yaw"])
    assert d["waiting_acknowledgement"] and d["actions"]["acknowledge"] and d["actions"]["concern"]
    with pytest.raises(ValidationPlatformError):
        fin.decide_request(actor=p["yaw"], req=req, decision="approve")  # it's released: acknowledge instead
    fin.acknowledge_release(actor=p["yaw"], req=req)
    req.refresh_from_db()
    assert req.status == R.ACKNOWLEDGED and req.acknowledged_by == p["yaw"]
    # Another one: a concern goes to the family log and nothing is reversed.
    req2 = _ask(p, "nana", e, "90")
    with pytest.raises(PermissionDeniedError):
        fin.release_request(actor=p["admin"], req=req2)  # a manager doesn't hold the money
    fin.release_request(actor=p["kofi"], req=req2)
    with pytest.raises(ValidationPlatformError):
        fin.raise_concern(actor=p["ama"], req=req2, reason="")
    fin.raise_concern(actor=p["ama"], req=req2, reason="We agreed to wait for the end of month")
    req2.refresh_from_db()
    assert req2.status == R.DISPUTED and req2.transaction.status == Transaction.Status.SETTLED
    assert AuditRecord.objects.filter(action="finance.request_concern").exists()


@pytest.mark.django_db
def test_who_may_act_on_whose_request(fund):
    p, e, _, _ = fund
    # An approver's request: another approver decides; never themselves.
    a = _ask(p, "yaw", e)
    with pytest.raises(PermissionDeniedError):
        fin.decide_request(actor=p["yaw"], req=a, decision="approve")
    fin.decide_request(actor=p["ama"], req=a, decision="approve")
    fin.release_request(actor=p["kofi"], req=a)
    a.refresh_from_db()
    assert a.status == R.RELEASED and not a.self_requested
    # A keeper's request: needs approval first, no early release; may then release it to themselves.
    k = _ask(p, "kofi", e)
    assert not fin.request_actions(p["kofi"], k)["release"]
    with pytest.raises(ValidationPlatformError):
        fin.release_request(actor=p["kofi"], req=k)
    fin.decide_request(actor=p["yaw"], req=k, decision="approve")
    fin.release_request(actor=p["kofi"], req=k)
    k.refresh_from_db()
    assert k.status == R.RELEASED and k.self_requested


@pytest.mark.django_db
def test_an_approver_with_nobody_else_to_ask_is_marked_self_requested(family_group, fund):
    p, e, _, _ = fund
    from apps.departments.finance.models import FamilyFinanceApprover

    FamilyFinanceApprover.objects.filter(account=p["ama"]).delete()  # yaw is now the only approver
    req = _ask(p, "yaw", e)
    assert fin.request_actions(p["kofi"], req)["release"]
    fin.release_request(actor=p["kofi"], req=req)
    req.refresh_from_db()
    assert req.self_requested and not req.released_early  # nobody else could acknowledge it


@pytest.mark.django_db
def test_a_keeper_who_is_the_only_approver_doesnt_leave_a_release_waiting_forever(family_group, fund):
    """Review fix: nobody else could acknowledge it, so it's flagged self-requested instead."""
    p, e, _, _ = fund
    from apps.departments.finance.models import FamilyFinanceApprover

    FamilyFinanceApprover.objects.filter(family_group=family_group).delete()
    fin.grant_access(account=p["admin"], entity=e, grantee=p["kofi"], level=G.APPROVE)  # the keeper is the only approver
    req = _ask(p, "nana", e)
    fin.release_request(actor=p["kofi"], req=req)
    req.refresh_from_db()
    assert not req.released_early and req.self_requested
    assert not fin.request_dict(req, p["kofi"])["waiting_acknowledgement"]


@pytest.mark.django_db
def test_an_acknowledgement_reads_as_one(fund):
    p, e, _, _ = fund
    req = _ask(p, "nana", e)
    fin.release_request(actor=p["kofi"], req=req)
    fin.acknowledge_release(actor=p["yaw"], req=req)
    req.refresh_from_db()
    assert [d["decision"] for d in fin.request_dict(req, p["yaw"])["decisions"]] == ["acknowledged"]


@pytest.mark.django_db
def test_cancel_and_decline_need_reasons_and_only_before_release(fund):
    p, e, _, _ = fund
    req = _ask(p, "nana", e)
    with pytest.raises(PermissionDeniedError):
        fin.cancel_request(actor=p["kofi"], req=req, reason="x")
    with pytest.raises(ValidationPlatformError):
        fin.cancel_request(actor=p["nana"], req=req, reason="")
    fin.cancel_request(actor=p["nana"], req=req, reason="Found the money elsewhere")
    req.refresh_from_db()
    assert req.status == R.CANCELLED
    req = _ask(p, "nana", e)
    fin.decline_release(actor=p["kofi"], req=req, reason="The fund is saving for the roof")
    req.refresh_from_db()
    assert req.status == R.NOT_RELEASED
    with pytest.raises(ValidationPlatformError):
        fin.cancel_request(actor=p["nana"], req=req, reason="too late")


@pytest.mark.django_db
def test_only_linked_people_ask_and_children_see_only_their_own(family_group, fund):
    p, e, _, _ = fund
    outsider = _member("kwesi", family_group)
    with pytest.raises(PermissionDeniedError):
        fin.request_money(actor=outsider, entity=e, amount="10", description="x")
    mine = _ask(p, "abena", e, "20")  # children can ask
    _ask(p, "nana", e, "500")
    c = _client("abena", family_group)
    rows = c.get(f"/api/v1/finance/entities/{e.id}/requests/").json()
    assert [r["id"] for r in rows] == [str(mine.id)] and rows[0]["amount"] == "20.00"
    me = c.get("/api/v1/finance/me/").json()
    assert [r["id"] for r in me["requests"]] == [str(mine.id)]
    assert [f["name"] for f in me["requestable"]] == ["Reunion fund"]
    # Keepers and approvers see every request, and what's waiting for them.
    k = _client("kofi", family_group).get("/api/v1/finance/me/").json()
    assert len(k["requests_to_act"]) == 2
    # Money requests stay out of the payments list.
    assert all(x["kind"] != "member_request" for x in _client("kofi", family_group).get(f"/api/v1/finance/entities/{e.id}/payments/").json())


@pytest.mark.django_db
def test_the_api_runs_the_whole_flow(family_group, fund):
    p, e, bank, _ = fund
    nana, yaw, kofi = (_client(n, family_group) for n in ("nana", "yaw", "kofi"))
    r = nana.post(f"/api/v1/finance/entities/{e.id}/requests/", {"amount": "150", "description": "Transport", "needed_by": str(TODAY)}, format="json")
    assert r.status_code == 201 and r.json()["actions"]["cancel"]
    rid = r.json()["id"]
    assert yaw.post(f"/api/v1/finance/requests/{rid}/", {"action": "approve"}, format="json").json()["status"] == "approved"
    done = kofi.post(f"/api/v1/finance/requests/{rid}/", {"action": "release", "reference": "Cash"}, format="json")
    assert done.status_code == 200 and done.json()["status"] == "released" and done.json()["released_by"]
    assert nana.post(f"/api/v1/finance/requests/{rid}/", {"action": "cancel", "reason": "x"}, format="json").status_code == 400
