"""D20 phases 2–4: release records, jobs, backups, incidents, changes, access requests."""

import datetime
import json
from decimal import Decimal
from pathlib import Path

import pytest
from django.core.files.base import ContentFile
from django.test import RequestFactory
from django.utils import timezone
from rest_framework.test import APIClient

from apps.platform.authn.services import login_with_password
from apps.departments.documents.models import Document
from apps.platform.files.models import FileAsset
from apps.departments.finance.models import FinancialAccount, FinancialEntity, Transaction
from apps.platform.identity.models import Person
from apps.departments.messaging.models import Conversation, Message
from apps.departments.ops.models import BackupRun, ChangeRecord, JobRun, TechnicalIncident
from apps.departments.welfare.models import WelfareCase, WelfareCategory

PASSWORD = "CorrectHorseBattery1!"
OPS = Path(__file__).resolve().parents[1]
SECRETS = (
    "SECRET-RELATIVE-7781",
    "SECRET-MESSAGE-7781",
    "SECRET-WELFARE-7781",
    "SECRET-TXN-7781",
    "SECRET-DEED-7781",
    "SECRET-ENTITY-7781",
)
FORBIDDEN_KEYS = {
    "legal_name",
    "preferred_name",
    "biography",
    "people",
    "person",
    "transactions",
    "documents",
    "messages",
    "welfare",
    "welfare_cases",
    "beneficiary_person",
    "family_group",
    "amount",
}


def _account(username, family_group, staff=False, superuser=False, holder=None):
    from apps.departments.families.models import FamilyMembership
    from apps.platform.identity.models import UserAccount

    if holder is None:
        holder = staff
    person = Person.objects.create(legal_name=username.title(), date_of_birth=datetime.date(1990, 1, 1))
    account = UserAccount.objects.create_user(
        username=username,
        password=PASSWORD,
        person=person,
        is_staff=staff,
        is_superuser=superuser,
        is_console_holder=holder,
    )
    FamilyMembership.objects.create(family_group=family_group, person=person, status=FamilyMembership.MembershipStatus.ACTIVE)
    return account


def _client(username, family_group):
    request = RequestFactory().post("/api/v1/auth/login/")
    request.request_id = "t"
    request.META["REMOTE_ADDR"] = "127.0.0.1"
    _, token = login_with_password(
        request=request, username=username, password=PASSWORD,
        device_fingerprint=f"{username}-device", family_group_id=str(family_group.id),
    )
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
    client.defaults["HTTP_X_FAMILY_GROUP_ID"] = str(family_group.id)
    return client


def _keys(value, found: set[str]) -> None:
    if isinstance(value, dict):
        found.update(value)
        for item in value.values():
            _keys(item, found)
    elif isinstance(value, list):
        for item in value:
            _keys(item, found)


@pytest.mark.django_db
@pytest.mark.phones_already_approved
def test_non_staff_gets_403_on_releases(family_group):
    _account("ada", family_group)
    _account("tech", family_group, staff=True)
    member = _client("ada", family_group)
    assert member.get("/api/v1/ops/releases/").status_code == 403
    assert member.post("/api/v1/ops/releases/", {"version": "1.0.0"}, format="json").status_code == 403
    for url in (
        "/api/v1/ops/migrations/",
        "/api/v1/ops/jobs/",
        "/api/v1/ops/backups/",
        "/api/v1/ops/incidents/",
        "/api/v1/ops/changes/",
        "/api/v1/ops/privileged-access/",
    ):
        assert member.get(url).status_code == 403
    assert member.post("/api/v1/ops/integrity-check/", {}, format="json").status_code == 403


@pytest.mark.django_db
def test_release_complete_does_not_apply_migrations(family_group):
    from django.db.migrations.recorder import MigrationRecorder

    from apps.platform.audit.models import AuditRecord

    for name in ("records.py", "views_records.py", "signals.py", "services.py"):
        source = (OPS / name).read_text(encoding="utf-8")
        for needle in ("call_command", "subprocess", "pg_dump", ".migrate(", "VACUUM"):
            assert needle not in source
    _account("tech", family_group, staff=True)
    tech = _client("tech", family_group)
    before_rows = MigrationRecorder.Migration.objects.count()
    before_unapplied = tech.get("/api/v1/ops/migrations/").json()["unapplied_count"]
    created = tech.post(
        "/api/v1/ops/releases/",
        {"version": "2026.11.19", "summary": "Record a local release"},
        format="json",
    )
    assert created.status_code == 201, created.content
    assert created.json()["effect"] == "record_only"
    assert created.json()["status"] == "planned"
    release_id = created.json()["id"]
    assert tech.post(f"/api/v1/ops/releases/{release_id}/", {"action": "start"}, format="json").status_code == 200
    completed = tech.post(f"/api/v1/ops/releases/{release_id}/", {"action": "complete"}, format="json")
    assert completed.status_code == 200, completed.content
    assert completed.json()["status"] == "completed"
    assert completed.json()["effect"] == "record_only"
    assert MigrationRecorder.Migration.objects.count() == before_rows
    after = tech.get("/api/v1/ops/migrations/").json()
    assert after["unapplied_count"] == before_unapplied
    assert AuditRecord.objects.filter(action="ops.release.completed").exists()
    check = tech.post("/api/v1/ops/integrity-check/", {}, format="json")
    assert check.status_code == 201, check.content
    body = check.json()
    assert body["effect"] == "record_only"
    assert body["status"] in {"ok", "degraded", "down"}
    assert set(body["detail"]) <= {"connected", "vendor", "pending_migrations", "error"}
    assert "SELECT" not in json.dumps(body["detail"]).upper()


@pytest.mark.django_db
def test_job_recorder_does_not_store_task_kwargs(family_group):
    from apps.departments.ops.records import job_payload
    from apps.departments.ops.signals import on_task_failure, on_task_prerun

    class FakeTask:
        name = "apps.platform.notifications.tasks.send_digest"

        def __init__(self):
            self.request = type("Req", (), {"retries": 1})()

    task = FakeTask()
    on_task_prerun(
        sender=task,
        task_id="task-1",
        task=task,
        args=("Ama", "birthday tomorrow"),
        kwargs={"password": "hunter2", "body": "SECRET-MESSAGE-7781"},
    )
    run = JobRun.objects.get(celery_id="task-1")
    field_names = {field.name for field in JobRun._meta.get_fields()}
    assert "args" not in field_names and "kwargs" not in field_names
    stored = json.dumps(job_payload(run))
    assert "hunter2" not in stored
    assert "SECRET-MESSAGE" not in stored
    assert "birthday" not in stored
    assert "Ama" not in stored
    assert run.task_name == "apps.platform.notifications.tasks.send_digest"
    assert run.retries == 1
    assert run.status == "started"

    on_task_failure(
        sender=task,
        task_id="task-1",
        exception=RuntimeError("password=hunter2 while mailing Ama"),
        args=("Ama",),
        kwargs={"api_key": "sk-secret"},
    )
    run.refresh_from_db()
    assert run.status == "failed"
    assert run.error == "RuntimeError"
    assert "hunter2" not in run.error and "Ama" not in run.error and "sk-secret" not in run.error

    _account("tech", family_group, staff=True)
    tech = _client("tech", family_group)
    listed = tech.get("/api/v1/ops/jobs/")
    assert listed.status_code == 200
    body = listed.json()
    recorded = next(row for row in body if row["celery_id"] == "task-1")
    assert recorded["task_name"] == "apps.platform.notifications.tasks.send_digest"
    assert recorded["error"] == "RuntimeError"
    assert "hunter2" not in json.dumps(body)
    assert tech.post("/api/v1/ops/jobs/", {}, format="json").status_code == 405


@pytest.mark.django_db
def test_unverified_or_old_database_backup_is_flagged(family_group):
    _account("tech", family_group, staff=True)
    tech = _client("tech", family_group)
    empty = tech.get("/api/v1/ops/backups/")
    assert empty.status_code == 200
    assert empty.json()["recovery_not_demonstrated"] is True
    created = tech.post(
        "/api/v1/ops/backups/",
        {
            "kind": "database",
            "location": "disk:/backups/db-1",
            "finished_at": timezone.now().isoformat(),
        },
        format="json",
    )
    assert created.status_code == 201, created.content
    assert created.json()["effect"] == "record_only"
    assert created.json()["status"] == "recorded"
    assert tech.get("/api/v1/ops/backups/").json()["recovery_not_demonstrated"] is True
    checksum = "ab" * 32
    verified = tech.post(f"/api/v1/ops/backups/{created.json()['id']}/verify/", {"checksum": checksum}, format="json")
    assert verified.status_code == 200, verified.content
    assert verified.json()["status"] == "verified"
    assert verified.json()["checksum"] == checksum
    assert tech.get("/api/v1/ops/backups/").json()["recovery_not_demonstrated"] is False
    BackupRun.objects.filter(id=created.json()["id"]).update(finished_at=timezone.now() - datetime.timedelta(days=8))
    aged = tech.get("/api/v1/ops/backups/").json()
    assert aged["recovery_not_demonstrated"] is True
    assert aged["warning"]


@pytest.mark.django_db
def test_change_requester_cannot_approve(family_group):
    _account("owner", family_group, staff=True)
    _account("other", family_group, staff=True)
    owner = _client("owner", family_group)
    other = _client("other", family_group)
    created = owner.post(
        "/api/v1/ops/changes/",
        {"title": "Raise the local connection cap", "reason": "The database is near its connection cap"},
        format="json",
    )
    assert created.status_code == 201, created.content
    change_id = created.json()["id"]
    denied = owner.post(f"/api/v1/ops/changes/{change_id}/", {"action": "approve"}, format="json")
    assert denied.status_code == 400
    assert ChangeRecord.objects.get(id=change_id).status == "proposed"
    approved = other.post(f"/api/v1/ops/changes/{change_id}/", {"action": "approve"}, format="json")
    assert approved.status_code == 200, approved.content
    assert approved.json()["status"] == "approved"
    assert approved.json()["approved_by"] == "other"
    assert approved.json()["effect"] == "record_only"
    done = other.post(f"/api/v1/ops/changes/{change_id}/", {"action": "done"}, format="json")
    assert done.status_code == 200
    assert done.json()["status"] == "done"
    assert done.json()["effect"] == "record_only"


@pytest.mark.django_db
def test_superuser_ops_records_grant_no_family_data(family_group, settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    member = _account("ada", family_group)
    _account("root", family_group, staff=True, superuser=True)
    relative = Person.objects.create(legal_name="SECRET-RELATIVE-7781", date_of_birth=datetime.date(1980, 2, 2))
    conversation = Conversation.objects.create(
        family_group=family_group, kind=Conversation.Kind.GROUP, created_by=member, title="SECRET-CHAT",
    )
    Message.objects.create(conversation=conversation, author=member, body="SECRET-MESSAGE-7781 please call")
    category = WelfareCategory.objects.create(family_group=family_group, code="medical", name="Medical")
    WelfareCase.objects.create(
        family_group=family_group,
        reference="W-7781",
        category=category,
        beneficiary_type=WelfareCase.BeneficiaryType.PERSON,
        beneficiary_person=relative,
        summary="SECRET-WELFARE-7781",
        details="Needs help with medicine",
        reported_by=member,
    )
    entity = FinancialEntity.objects.create(
        family_group=family_group, name="SECRET-ENTITY-7781", entity_type=FinancialEntity.EntityType.PERSON, created_by=member,
    )
    account = FinancialAccount.objects.create(entity=entity, name="Household cash")
    Transaction.objects.create(
        entity=entity,
        kind=Transaction.Kind.EXPENSE,
        date=datetime.date(2026, 11, 1),
        amount=Decimal("42.00"),
        currency="GHS",
        description="SECRET-TXN-7781",
        account=account,
        created_by=member,
    )
    asset = FileAsset(
        family_group=family_group, uploaded_by=member, original_filename="SECRET-DEED-7781.pdf", content_type="application/pdf",
    )
    asset.file.save("SECRET-DEED-7781.pdf", ContentFile(b"deed-bytes"), save=True)
    Document.objects.create(
        family_group=family_group,
        title="SECRET-DEED-7781",
        owner_type=Document.OwnerType.FAMILY,
        uploaded_by=member,
        file=asset,
    )

    root = _client("root", family_group)
    assert root.post(
        "/api/v1/ops/releases/",
        {"version": "2026.11.19", "summary": "Operator record only"},
        format="json",
    ).status_code == 201
    access = root.post("/api/v1/ops/privileged-access/", {"purpose": "Inspect database connectivity"}, format="json")
    assert access.status_code == 201, access.content
    assert access.json()["data_access"] is False
    refused = root.post(f"/api/v1/ops/privileged-access/{access.json()['id']}/", {"action": "approve"}, format="json")
    assert refused.status_code == 400
    assert refused.json()["data_access"] is False

    blobs = [json.dumps(access.json()), json.dumps(refused.json())]
    for url in (
        "/api/v1/ops/releases/",
        "/api/v1/ops/migrations/",
        "/api/v1/ops/jobs/",
        "/api/v1/ops/backups/",
        "/api/v1/ops/incidents/",
        "/api/v1/ops/changes/",
        "/api/v1/ops/privileged-access/",
    ):
        response = root.get(url)
        assert response.status_code == 200, response.content
        blobs.append(json.dumps(response.json()))
    combined = "\n".join(blobs)
    for secret in SECRETS:
        assert secret not in combined
    found: set[str] = set()
    _keys(json.loads("[" + ",".join(blobs) + "]"), found)
    assert FORBIDDEN_KEYS.isdisjoint(found)
    listed = root.get("/api/v1/ops/privileged-access/").json()
    assert listed["data_access"] is False
    assert listed["results"][0]["data_access"] is False


@pytest.mark.django_db
def test_incident_note_with_password_is_rejected(family_group):
    _account("tech", family_group, staff=True)
    tech = _client("tech", family_group)
    created = tech.post(
        "/api/v1/ops/incidents/",
        {"summary": "API gateway returning 502", "severity": "high"},
        format="json",
    )
    assert created.status_code == 201, created.content
    assert created.json()["reference"].startswith("INC-TECH-")
    leaked = tech.post(
        f"/api/v1/ops/incidents/{created.json()['id']}/",
        {"action": "note", "note": "db password=hunter2"},
        format="json",
    )
    assert leaked.status_code == 400
    incident = TechnicalIncident.objects.get(id=created.json()["id"])
    assert "hunter2" not in incident.summary
    assert "hunter2" not in json.dumps(incident.timeline)
    keyed = tech.post(
        "/api/v1/ops/incidents/",
        {"summary": "config has api_key sk-live", "severity": "low"},
        format="json",
    )
    assert keyed.status_code == 400


@pytest.mark.django_db
def test_incident_cannot_skip_to_resolved(family_group):
    _account("tech", family_group, staff=True)
    tech = _client("tech", family_group)
    created = tech.post(
        "/api/v1/ops/incidents/",
        {"summary": "Worker queue stopped consuming", "severity": "medium"},
        format="json",
    )
    incident_id = created.json()["id"]
    skipped = tech.post(
        f"/api/v1/ops/incidents/{incident_id}/",
        {"action": "resolved", "confirmation": "Queue is moving again"},
        format="json",
    )
    assert skipped.status_code == 400
    assert TechnicalIncident.objects.get(id=incident_id).status == "reported"
    stepped = tech.post(f"/api/v1/ops/incidents/{incident_id}/", {"action": "acknowledged"}, format="json")
    assert stepped.status_code == 200
    assert stepped.json()["status"] == "acknowledged"


@pytest.mark.django_db
def test_single_operator_review_is_flagged(family_group):
    _account("tech", family_group, staff=True)
    tech = _client("tech", family_group)
    created = tech.post(
        "/api/v1/ops/incidents/",
        {"summary": "Local disk free space is low", "severity": "low"},
        format="json",
    )
    incident_id = created.json()["id"]
    for action in ("acknowledged", "investigating", "mitigated"):
        response = tech.post(f"/api/v1/ops/incidents/{incident_id}/", {"action": action}, format="json")
        assert response.status_code == 200, response.content
    resolved = tech.post(
        f"/api/v1/ops/incidents/{incident_id}/",
        {"action": "resolved", "confirmation": "Free space is back above the threshold"},
        format="json",
    )
    assert resolved.status_code == 200, resolved.content
    reviewed = tech.post(f"/api/v1/ops/incidents/{incident_id}/", {"action": "reviewed"}, format="json")
    assert reviewed.status_code == 200, reviewed.content
    assert reviewed.json()["status"] == "reviewed"
    assert reviewed.json()["same_operator"] is True
