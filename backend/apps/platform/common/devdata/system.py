"""Governance, security metadata, analytics, operations and the console office."""

import datetime

from django.utils import timezone

from apps.platform.activity.models import ActivityEvent
from apps.platform.activity.services import publish_activity_event
from apps.departments.analytics.models import ReportDefinition
from apps.departments.analytics.services import run as run_dataset
from apps.departments.analytics.services import set_enabled
from apps.platform.authn.models import AuthSession, RegisteredDevice, hash_token
from apps.departments.governance.models import GovernanceBody, Meeting, Office, Proposal
from apps.departments.governance.proceedings import create_proposal, schedule_meeting, start_consultation
from apps.departments.governance.services import add_body_member, appoint, create_body, create_office
from apps.departments.ops.models import HealthSnapshot, InfrastructureComponent, Status
from apps.departments.ops.services import add_component

from .staff_accounts import ensure_console_admin


def seed_governance(world) -> None:
    family, ada = world.family, world.ada
    people = world.people
    body = GovernanceBody.objects.filter(family_group=family, name="Appiah family council (Dev)").first()
    if body is None:
        body = create_body(account=ada, family_group=family, data={
            "name": "Appiah family council (Dev)",
            "kind": GovernanceBody.Kind.FAMILY_COUNCIL,
            "purpose": "Synthetic council for local development.",
            "jurisdiction": "The Family development family",
            "visibility": "family",
            "established_on": datetime.date(1995, 1, 1),
        })
    _seat(ada, body, people["kwesi"], "chair", datetime.date(2015, 1, 1))
    _seat(ada, body, people["kojo_uncle"], "deputy", datetime.date(2015, 1, 1))
    _seat(ada, body, people["afia"], "voting_member", datetime.date(2018, 1, 1))
    office = Office.objects.filter(family_group=family, title="Family secretary (Dev)").first()
    if office is None:
        office = create_office(account=ada, family_group=family, body=body, data={
            "title": "Family secretary (Dev)",
            "selection_method": Office.Selection.APPOINTMENT,
            "seats": 1,
            "term_months": 36,
            "description": "Synthetic office.",
        })
    if not office.appointments.filter(person=people["kwesi"]).exists():
        appoint(
            account=ada, office=office, person=people["kwesi"],
            basis="Synthetic appointment for local development.", starts_on=datetime.date(2024, 1, 1),
        )
    if not Meeting.objects.filter(body=body, title="January council (Dev)").exists():
        schedule_meeting(
            account=ada, body=body, title="January council (Dev)",
            starts_at=timezone.now() - datetime.timedelta(days=40),
            location="Accra family house (Dev)", agenda=["Reunion", "House insurance"],
        )
    proposal = Proposal.objects.filter(body=body, title="Hold the reunion in Accra (Dev)").first()
    if proposal is None:
        proposal = create_proposal(account=ada, body=body, data={
            "title": "Hold the reunion in Accra (Dev)",
            "purpose": "Choose a city for the synthetic reunion.",
            "proposed_action": "Meet in Accra next dry season.",
        })
    if proposal.status == Proposal.Status.DRAFT:
        start_consultation(account=ada, proposal=proposal)


def _seat(ada, body, person, role, starts_on):
    if body.memberships.filter(person=person, ended_on__isnull=True).exists():
        return
    add_body_member(account=ada, body=body, person=person, role=role, starts_on=starts_on,
                    basis="Synthetic appointment.")


def seed_personal_and_system(world) -> None:
    family, ada = world.family, world.ada
    device, _ = RegisteredDevice.objects.get_or_create(
        account=ada, device_fingerprint_hash="dev-ada-laptop",
        defaults={"device_label": "Ada's laptop (Dev)", "platform": "web", "status": RegisteredDevice.Status.AUTHORISED,
                  "authorised_at": timezone.now() - datetime.timedelta(days=30), "verification_method": "first_device"},
    )
    token_hash = hash_token("dev-seed-closed-session-ada")
    if not AuthSession.objects.filter(token_hash=token_hash).exists():
        AuthSession.objects.create(
            account=ada, device=device, token_hash=token_hash, family_group=family,
            is_active=False, revoked_at=timezone.now() - datetime.timedelta(days=2),
            user_agent="Dev seed closed session", auth_methods=["password"],
            last_activity_at=timezone.now() - datetime.timedelta(days=3),
        )

    set_enabled(account=ada, family_group=family, code="d09.tasks.by_status", enabled=True)
    set_enabled(account=ada, family_group=family, code="d08.events.next_8_weeks", enabled=True)
    run_dataset(account=ada, family_group=family, code="d09.tasks.by_status")
    ReportDefinition.objects.get_or_create(
        family_group=family, owner=ada, title="Dev family snapshot",
        defaults={"description": "Synthetic report.", "source_codes": ["d09.tasks.by_status", "d08.events.next_8_weeks"]},
    )

    admin = ensure_console_admin()
    world.console = admin
    if not InfrastructureComponent.objects.filter(key="dev-postgres").exists():
        add_component(account=admin, data={
            "key": "dev-postgres", "name": "Development database (Dev)", "kind": InfrastructureComponent.Kind.DATABASE,
            "location": "localhost:5432", "notes": "Synthetic inventory row. Not a live credential.",
        })
    if not HealthSnapshot.objects.filter(component_key="dev-postgres").exists():
        HealthSnapshot.objects.create(
            component_key="dev-postgres", status=Status.OK, latency_ms=4, environment="development",
            detail={"note": "Synthetic snapshot."},
        )
    if not ActivityEvent.objects.filter(family_group=family, event_type="dev.seeded").exists():
        publish_activity_event(
            family_group=family, department="D01", event_type="dev.seeded",
            title="Development family loaded (Dev)",
            summary="Synthetic activity so the feed is not limited to one department.",
            actor=ada, required_permissions=["d02.members.view"],
        )
