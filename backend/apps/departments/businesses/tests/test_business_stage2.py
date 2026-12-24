"""D06 Stage 2: commercial parties, contracts and projects inside one workspace.

A contract record is not a signed instrument. Nothing here posts to finance.
"""

import datetime
import uuid

import pytest
from django.utils import timezone

from apps.departments.businesses import services as bs
from apps.departments.businesses.models import Appointment, BusinessProject, CommercialContract, CommercialParty, ProjectMilestone
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.departments.finance.models import PaymentRequest, Transaction
from apps.platform.notifications.models import Notification
from apps.departments.properties.tests.test_property_stage1 import _client, _grant, _member
from apps.departments.tasks.models import Task
from apps.departments.tasks.services import create_task

from .test_business_stage1 import _shop


@pytest.fixture
def ppl(family_group):
    people = {n: _member(n, family_group) for n in ("kofi", "ama", "esi", "yaw", "admin", "verifier")}
    _grant(people["admin"], family_group, bs.PERM_ADMIN, "d01.admin", "d07.finance.view_all")
    _grant(people["verifier"], family_group, bs.PERM_VERIFY)
    return people


def _counts():
    return Transaction.objects.count(), PaymentRequest.objects.count()


@pytest.mark.django_db
def test_outsiders_cannot_read_contracts_and_families_stay_apart(family_group, other_family, ppl):
    shop = _shop(ppl, family_group)
    farm = _shop(ppl, family_group, "Ama Farms")
    bs.add_member(account=ppl["kofi"], business=shop, member=ppl["esi"], role="operations_manager")
    contract = bs.add_contract(account=ppl["kofi"], business=shop, title="Shop lease", kind="other", value_reference="GHS 800 a month")
    path = f"/api/v1/businesses/{shop.id}/contracts/"
    ama = _client("ama", family_group)
    assert ama.get(path).status_code == 404
    assert ama.get(f"{path}{contract.id}/").status_code == 404
    basics = ama.get(f"/api/v1/businesses/{shop.id}/").json()
    assert basics["name"] == "Kofi Hardware" and "contracts" not in basics and "parties" not in basics
    assert _client("esi", family_group).get(f"/api/v1/businesses/{farm.id}/contracts/").status_code == 404
    _member("nana", other_family)
    nana = _client("nana", other_family)
    assert nana.get(path).status_code == 404
    assert nana.get(f"/api/v1/businesses/{shop.id}/parties/").status_code == 404
    assert nana.get(f"/api/v1/businesses/{shop.id}/projects/").status_code == 404
    assert nana.get(f"{path}{contract.id}/").status_code == 404


@pytest.mark.django_db
def test_read_only_roles_cannot_create_and_unknown_party_fields_are_stripped(family_group, ppl):
    shop = _shop(ppl, family_group)
    auditor = _member("kwame", family_group)
    bs.add_member(account=ppl["kofi"], business=shop, member=auditor, role="auditor")
    bs.add_member(account=ppl["kofi"], business=shop, member=ppl["yaw"], role="staff")
    payload = {"title": "Should not exist", "kind": "customer", "value_reference": "GHS 1"}
    contracts = f"/api/v1/businesses/{shop.id}/contracts/"
    assert _client("yaw", family_group).post(contracts, payload, format="json").status_code == 404
    assert _client("kwame", family_group).post(contracts, payload, format="json").status_code == 403
    assert _client("kwame", family_group).get(contracts).status_code == 200
    with pytest.raises(PermissionDeniedError):
        bs.add_contract(account=ppl["yaw"], business=shop, title="Nope")
    with pytest.raises(PermissionDeniedError):
        bs.add_contract(account=auditor, business=shop, title="Nope")
    before = _counts()
    phone = "0244111222"
    created = _client("kofi", family_group).post(
        f"/api/v1/businesses/{shop.id}/parties/",
        {"name": "Ama Stores", "kind": "supplier", "phone": phone, "mobile": phone, "email": "ama@example.com"},
        format="json",
    )
    assert created.status_code == 201
    body = created.json()
    assert "phone" not in body and "email" not in body and phone not in created.content.decode()
    party = CommercialParty.objects.get(id=body["id"])
    stored = " ".join(str(getattr(party, field.attname) or "") for field in party._meta.concrete_fields)
    assert phone not in stored and party.contact_id == "" and party.private_notes == ""
    assert _counts() == before
    noted = bs.add_party(account=ppl["kofi"], business=shop, name="Key account", kind="customer", private_notes="margin 40")
    assert noted.private_notes == "margin 40"
    seen = _client("kofi", family_group).get(f"/api/v1/businesses/{shop.id}/parties/").json()
    assert next(row["private_notes"] for row in seen if row["id"] == str(noted.id)) == "margin 40"
    hidden = _client("kwame", family_group).get(f"/api/v1/businesses/{shop.id}/parties/{noted.id}/").json()
    assert "private_notes" not in hidden and "margin 40" not in str(hidden)
    bs.add_member(account=ppl["kofi"], business=shop, member=ppl["esi"], role="staff", modules=["contracts"])
    stripped = bs.add_party(account=ppl["esi"], business=shop, name="Counter", kind="customer", private_notes="till float")
    assert stripped.private_notes == ""


@pytest.mark.django_db
def test_contract_record_is_not_posted_signed_or_deleted(family_group, ppl):
    shop = _shop(ppl, family_group)
    before = _counts()
    appointments = Appointment.objects.count()
    created = _client("kofi", family_group).post(
        f"/api/v1/businesses/{shop.id}/contracts/",
        {"title": "Annual supply", "kind": "supplier", "value_reference": "GHS 12000", "status": "active",
         "posted_to_finance": True, "phone": "0244000000"},
        format="json",
    )
    assert created.status_code == 201
    body = created.json()
    assert body["posted_to_finance"] is False and body["value_reference"] == "GHS 12000"
    assert _counts() == before
    contract = CommercialContract.objects.get(id=body["id"])
    assert contract.posted_to_finance is False
    path = f"/api/v1/businesses/{shop.id}/contracts/{contract.id}/"
    disputed = _client("kofi", family_group).patch(path, {"status": "disputed", "note": "Short delivery"}, format="json")
    assert disputed.status_code == 200 and disputed.json()["status"] == "disputed" and disputed.json()["posted_to_finance"] is False
    assert Appointment.objects.count() == appointments
    assert _client("kofi", family_group).delete(path).status_code == 405
    contract.refresh_from_db()
    assert contract.status == "disputed"
    ended = _client("kofi", family_group).patch(path, {"status": "ended"}, format="json")
    assert ended.status_code == 200 and CommercialContract.objects.filter(id=contract.id, status="ended").exists()


@pytest.mark.django_db
def test_switching_the_module_off_keeps_contracts_readable(family_group, ppl):
    shop = _shop(ppl, family_group)
    bs.add_contract(account=ppl["kofi"], business=shop, title="Existing lease", kind="other")
    bs.set_modules(account=ppl["kofi"], business=shop, modules=["registry", "projects"])
    body = _client("kofi", family_group).get(f"/api/v1/businesses/{shop.id}/contracts/").json()
    assert [row["title"] for row in body] == ["Existing lease"]
    assert _client("kofi", family_group).post(
        f"/api/v1/businesses/{shop.id}/contracts/", {"title": "New lease"}, format="json",
    ).status_code == 403
    with pytest.raises(PermissionDeniedError):
        bs.add_contract(account=ppl["kofi"], business=shop, title="New lease")
    assert CommercialContract.objects.filter(business=shop).count() == 1


@pytest.mark.django_db
def test_projects_reject_outsiders_and_keep_their_own_history(family_group, ppl):
    shop = _shop(ppl, family_group)
    bs.add_member(account=ppl["kofi"], business=shop, member=ppl["esi"], role="operations_manager")
    with pytest.raises(ValidationPlatformError, match="workspace"):
        bs.add_project(account=ppl["kofi"], business=shop, name="Fit out", members=[ppl["ama"]])
    with pytest.raises(ValidationPlatformError, match="workspace"):
        bs.add_project(account=ppl["kofi"], business=shop, name="Fit out", lead=ppl["ama"])
    refused = _client("kofi", family_group).post(
        f"/api/v1/businesses/{shop.id}/projects/", {"name": "Fit out", "members": ["ama"]}, format="json",
    )
    assert refused.status_code == 400
    before = Task.objects.count()
    task = create_task(account=ppl["kofi"], family_group=family_group, title="Fit the shelves")
    created = _client("kofi", family_group).post(
        f"/api/v1/businesses/{shop.id}/projects/",
        {"name": "Fit out", "members": ["esi"], "task_id": str(task.id), "history": [{"action": "tampered"}]},
        format="json",
    )
    assert created.status_code == 201
    body = created.json()
    assert body["members"] == ["esi"] and body["task_id"] == str(task.id)
    assert body["history"][0]["action"] == "opened" and "tampered" not in str(body["history"])
    assert Task.objects.count() == before + 1
    with pytest.raises(ValidationPlatformError, match="Task"):
        bs.add_project(account=ppl["esi"], business=shop, name="Esi's copy", task_id=str(task.id))
    with pytest.raises(ValidationPlatformError, match="Task"):
        bs.add_project(account=ppl["kofi"], business=shop, name="Missing", task_id=str(uuid.uuid4()))
    assert Task.objects.count() == before + 1
    project = BusinessProject.objects.get(id=body["id"])
    milestone = bs.add_milestone(account=ppl["kofi"], project=project, name="Shelves delivered", due_on="2026-12-01")
    with pytest.raises(ValidationPlatformError, match="note"):
        bs.update_project(account=ppl["kofi"], project=project, changes={"status": "completed"})
    bs.update_project(account=ppl["kofi"], project=project, changes={"status": "completed", "note": "Shelves are in"})
    milestone.refresh_from_db()
    project.refresh_from_db()
    assert project.status == "completed" and milestone.status == "open"
    other = bs.add_project(account=ppl["kofi"], business=shop, name="Side counter")
    with pytest.raises(ValidationPlatformError, match="reason"):
        bs.update_project(account=ppl["kofi"], project=other, changes={"status": "cancelled"})
    bs.update_project(account=ppl["kofi"], project=other, changes={"status": "cancelled", "reason": "Supplier withdrew"})
    other.refresh_from_db()
    assert other.status == "cancelled" and BusinessProject.objects.filter(id=other.id).exists()
    assert [entry["action"] for entry in other.history][-1] == "cancelled"
    assert ProjectMilestone.objects.filter(id=milestone.id, status="open").exists()
    assert _client("kofi", family_group).delete(f"/api/v1/businesses/{shop.id}/projects/{project.id}/").status_code == 405


@pytest.mark.django_db
def test_contract_end_is_reminded_once_and_not_renewed(family_group, ppl):
    shop = _shop(ppl, family_group)
    bs.add_member(account=ppl["kofi"], business=shop, member=ppl["esi"], role="operations_manager")
    contract = bs.add_contract(
        account=ppl["kofi"], business=shop, title="Short hire", kind="supplier", status="active",
        ends_on=timezone.localdate() + datetime.timedelta(days=10),
    )
    assert bs.business_daily()["contract_reminders"] == 1
    note = Notification.objects.get(recipient=ppl["esi"], title__contains="Short hire")
    assert "does not renew" in note.title
    contract.refresh_from_db()
    assert contract.status == "active" and contract.reminded_on == timezone.localdate()
    assert bs.business_daily()["contract_reminders"] == 0
    assert CommercialContract.objects.filter(business=shop).count() == 1
