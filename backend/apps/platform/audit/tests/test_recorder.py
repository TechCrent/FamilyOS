"""Every action goes in the log, the log can't be changed, and entries are sealed like
their records."""
import datetime
import json

import pytest
from django.http import JsonResponse
from django.test import RequestFactory
from django.urls import resolve
from rest_framework.test import APIClient

from apps.departments.families.models import FamilyMembership
from apps.departments.tasks.models import Task
from apps.departments.tasks.services import create_task
from apps.platform.audit.models import AppendOnlyError, AuditRecord
from apps.platform.audit.recorder import ActionRecorderMiddleware, _redact
from apps.platform.audit.sealing import readable
from apps.platform.audit.services import record_audit
from apps.platform.identity.models import Person, UserAccount

PASSWORD = "CorrectHorseBattery1!"


def _member(family_group, username):
    person = Person.objects.create(legal_name=username.title(), date_of_birth=datetime.date(1990, 1, 1))
    account = UserAccount.objects.create_user(username=username, password=PASSWORD, person=person)
    FamilyMembership.objects.create(family_group=family_group, person=person, status=FamilyMembership.MembershipStatus.ACTIVE)
    return account


def _client(account, family_group):
    c = APIClient(SERVER_NAME="localhost")
    c.force_authenticate(account)
    c.defaults["HTTP_X_FAMILY_GROUP_ID"] = str(family_group.id)
    return c


@pytest.mark.django_db
def test_entries_cannot_be_changed_or_removed(account, family_group):
    entry = record_audit(department="D09", action="x", summary="x", actor=account, family_group=family_group)
    entry.summary = "rewritten"
    with pytest.raises(AppendOnlyError):
        entry.save()
    with pytest.raises(AppendOnlyError):
        entry.delete()
    with pytest.raises(AppendOnlyError):
        AuditRecord.objects.filter(id=entry.id).update(summary="rewritten")
    with pytest.raises(AppendOnlyError):
        AuditRecord.objects.filter(id=entry.id).delete()
    assert AuditRecord.objects.get(id=entry.id).summary == "x"


def _run(account, family_group, path, body, status=201, audited_by_view=False):
    """Pass one request through the recorder, with a stand-in view."""
    request = RequestFactory().post(path, data=json.dumps(body), content_type="application/json",
                                    HTTP_X_FAMILY_GROUP_ID=str(family_group.id))
    request.user = account
    request.request_id = "req-1"
    request.resolver_match = resolve(path)

    def view(req):
        req.body  # the view can still read what was sent
        if audited_by_view:
            record_audit(department="D09", action="task.done", summary="Done", actor=account, family_group=family_group)
        return JsonResponse({"ok": True}, status=status)

    ActionRecorderMiddleware(view)(request)
    return list(AuditRecord.objects.filter(request_id="req-1"))


@pytest.mark.django_db
def test_an_action_nothing_else_described_is_recorded(account, membership, family_group):
    task_id = "8f7b8e0c-1111-4a4a-9a9a-000000000001"
    rows = _run(account, family_group, f"/api/v1/tasks/{task_id}/", {"title": "Paint", "password": "hunter2"})
    assert len(rows) == 1
    row = rows[0]
    assert row.department == "D09" and row.object_type == "Task" and row.object_id == task_id
    assert row.after == {"title": "Paint", "password": "[hidden]"}
    assert row.actor == account and row.family_group == family_group


@pytest.mark.django_db
def test_no_second_entry_when_the_view_already_logged_it(account, membership, family_group):
    rows = _run(account, family_group, "/api/v1/tasks/", {"title": "Paint"}, audited_by_view=True)
    assert [r.action for r in rows] == ["task.done"]


@pytest.mark.django_db
def test_failed_actions_are_not_recorded(account, membership, family_group):
    assert _run(account, family_group, "/api/v1/tasks/", {"title": ""}, status=400) == []


@pytest.mark.django_db
def test_vault_bodies_are_never_kept(account, membership, family_group):
    rows = _run(account, family_group, "/api/v1/vault/vaults/", {"name": "Bank"})
    assert len(rows) == 1 and rows[0].after is None and rows[0].department == "D12"


def test_secrets_are_hidden_at_any_depth():
    assert _redact({"a": {"new_password": "x", "items": [{"api_key": "k", "n": 1}]}}) == {
        "a": {"new_password": "[hidden]", "items": [{"api_key": "[hidden]", "n": 1}]}
    }


@pytest.mark.django_db
def test_a_real_request_lands_in_the_log(account, membership, family_group):
    r = _client(account, family_group).post("/api/v1/tasks/", {"title": "Fix the gate"}, format="json")
    assert r.status_code in (200, 201), r.content
    assert AuditRecord.objects.filter(request_id=r["X-Request-ID"]).exists()


@pytest.mark.django_db
def test_entries_are_sealed_like_their_records(account, membership, family_group):
    kofi = _member(family_group, "kofi")
    from apps.platform.authz.models import Permission, Role, RoleAssignment

    # Family tasks are open to those who may see the family's tasks.
    perm, _ = Permission.objects.get_or_create(code="d09.tasks.view_collective", defaults={"name": "v", "department": "D09"})
    role = Role.objects.create(family_group=family_group, code="r-kofi", name="v", department="D09")
    role.permissions.add(perm)
    RoleAssignment.objects.create(account=kofi, family_group=family_group, role=role)
    private = create_task(account=account, family_group=family_group, title="Private errand")
    shared = create_task(account=account, family_group=family_group, title="Fix the roof", owner_type=Task.OwnerType.FAMILY)
    for t in (private, shared):
        record_audit(department="D09", action="edit", summary=t.title, actor=account, family_group=family_group,
                     object_type="Task", object_id=str(t.id))
    record_audit(department="D13", action="other", summary="no record", actor=account, family_group=family_group)
    all_rows = AuditRecord.objects.filter(family_group=family_group)
    mine = {r.summary for r in readable(all_rows, account=account, family_group=family_group)}
    theirs = {r.summary for r in readable(all_rows, account=kofi, family_group=family_group)}
    assert {"Private errand", "Fix the roof", "no record"} <= mine
    assert "Fix the roof" in theirs
    assert "Private errand" not in theirs and "no record" not in theirs
    # The list endpoint applies the same seal.
    listed = {r["summary"] for r in _client(kofi, family_group).get("/api/v1/audit/").json()}
    assert "Fix the roof" in listed and "Private errand" not in listed


@pytest.mark.django_db
def test_members_read_plain_words_and_not_the_apps_own_steps(account, membership, family_group):
    """PH-010: no "Did: vault quiet key" in the family log."""
    for department, action, summary in (("D12", "post:vault-quiet-key", "Did: vault quiet key"),
                                        ("D07", "delete:finance-budget", "Removed: finance budget"),
                                        ("D09", "task.done", "Finished Paint the gate")):
        record_audit(department=department, action=action, summary=summary, actor=account, family_group=family_group,
                     metadata={"recorded_by": "action-recorder"} if ":" in action else {})
    shown = [r["summary"] for r in _client(account, family_group).get("/api/v1/audit/").json()]
    assert "Removed something in Finance" in shown and "Finished Paint the gate" in shown
    assert not any("quiet key" in s or "the vault" in s for s in shown)
    assert AuditRecord.objects.filter(action="post:vault-quiet-key").exists()  # still in the log itself


@pytest.mark.django_db
def test_showing_a_photo_leaves_no_address_in_the_log(account, membership, family_group):
    path = "/api/v1/people/8f7b8e0c-1111-4a4a-9a9a-000000000002/photo/"
    assert _run(account, family_group, "/api/v1/auth/file-ticket/", {"path": path}, status=200) == []
