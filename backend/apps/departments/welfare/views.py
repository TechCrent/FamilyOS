from django.db.models import Q
from django.utils.dateparse import parse_date
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.platform.common.api.family_context import resolve_family_group
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.departments.families.models import FamilyBranch
from apps.platform.identity.models import Person, UserAccount

from . import services
from .models import CaseNote, WelfareCategory


def _data(request) -> dict:
    return request.data.dict() if hasattr(request.data, "dict") else dict(request.data)


def _bool(v) -> bool:
    return str(v).lower() in {"1", "true", "yes", "on"}


def _name(person):
    return (person.preferred_name or person.legal_name) if person else None


def _serialize(case, acc: services.Access, request=None) -> dict:
    data = {
        "id": str(case.id),
        "reference": case.reference,
        "category": case.category.name,
        "status": case.status,
        "urgency": case.urgency,
        "confidential": case.confidential,
        "owner": case.owner.username if case.owner_id else None,
        "created_at": case.created_at,
        "my_access": acc.level,
        "can_manage": acc.manage,
        "can_assign": acc.assign,
        "via_emergency_access": acc.via_emergency,
        "can_decide": case.status == "awaiting_approval" and acc.level is not None and request is not None
        and services.can_decide(request.user, case),
    }
    if acc.at_least("general"):
        data.update(
            summary=case.summary,
            beneficiary_type=case.beneficiary_type,
            beneficiary=_name(case.beneficiary_person) or (case.beneficiary_branch.name if case.beneficiary_branch_id else case.beneficiary_description),
            reported_by=case.reported_by.username,
        )
    if acc.at_least("full"):
        data.update(
            details=case.details,
            immediate_needs=case.immediate_needs,
            requested_assistance=case.requested_assistance,
            reporting_basis=case.reporting_basis,
            consent=case.consent,
            consent_note=case.consent_note,
            follow_up_on=case.follow_up_on,
            outcome=case.outcome,
            closure_reason=case.closure_reason,
            notes=[
                {
                    "id": str(n.id), "author": n.author.username, "text": n.text, "source": n.source,
                    "source_detail": n.source_detail, "internal": n.internal,
                    "corrects": str(n.corrects_id) if n.corrects_id else None, "at": n.created_at,
                }
                for n in services.visible_notes(acc=acc, case=case)
            ],
            participants=[
                {"id": str(p.id), "username": p.account.username, "role": p.role, "access": p.access}
                for p in case.participants.filter(removed_at__isnull=True).select_related("account")
            ] if acc.manage else [],
        )
    return data


class CategoryListCreateView(APIView):
    def get(self, request):
        family = resolve_family_group(request)
        qs = WelfareCategory.objects.filter(Q(family_group__isnull=True) | Q(family_group=family), is_archived=False)
        return Response([{"id": str(c.id), "code": c.code, "name": c.name, "is_system": c.is_system} for c in qs])

    def post(self, request):
        """Custom categories (§3), for welfare administrators."""
        from django.utils.text import slugify

        family = resolve_family_group(request)
        ctx = services.Ctx(request.user, family)
        if not ctx.admin:
            from apps.platform.common.exceptions import PermissionDeniedError

            raise PermissionDeniedError("Only welfare administrators can add categories.")
        name = (request.data.get("name") or "").strip()
        if not name:
            raise ValidationPlatformError("Give the category a name.")
        cat, created = WelfareCategory.objects.get_or_create(
            family_group=family, code=slugify(name)[:64], defaults={"name": name[:255]}
        )
        if not created:
            raise ValidationPlatformError("That category already exists.")
        return Response({"id": str(cat.id), "code": cat.code, "name": cat.name, "is_system": False}, status=status.HTTP_201_CREATED)


class CaseListCreateView(APIView):
    def get(self, request):
        family = resolve_family_group(request)
        rows = services.visible_cases(account=request.user, family_group=family, include_archived=_bool(request.query_params.get("archived")))
        return Response([_serialize(c, a) for c, a in rows])

    def post(self, request):
        from apps.surfaces.console import manages_family

        family = resolve_family_group(request)
        # The console sees cases in outline only and never opens one.
        if manages_family(request.user, family):
            raise PermissionDeniedError("Support cases are raised by family members in the family app.")
        data = request.data
        person = branch = None
        if data.get("beneficiary_person_id"):
            person = Person.objects.filter(id=data["beneficiary_person_id"]).first()
            if person is None:
                raise ValidationPlatformError("Beneficiary not found.")
        if data.get("beneficiary_branch_id"):
            branch = FamilyBranch.objects.filter(id=data["beneficiary_branch_id"]).first()
        case = services.create_case(
            account=request.user, family_group=family, category_id=data.get("category_id"),
            summary=data.get("summary") or "", beneficiary_type=data.get("beneficiary_type") or "person",
            beneficiary_person=person, beneficiary_branch=branch,
            beneficiary_description=data.get("beneficiary_description") or "",
            details=data.get("details") or "", immediate_needs=data.get("immediate_needs") or "",
            requested_assistance=data.get("requested_assistance") or "", urgency=data.get("urgency") or "routine",
            confidential=_bool(data.get("confidential")), reporting_basis=data.get("reporting_basis") or "",
            submit=not _bool(data.get("draft")),
        )
        acc = services.access(services.Ctx(request.user, family), case)
        return Response(_serialize(case, acc), status=status.HTTP_201_CREATED)


class CaseDetailView(APIView):
    def get(self, request, case_id):
        family = resolve_family_group(request)
        case, acc = services.get_case(account=request.user, case_id=case_id, family_group=family)
        if acc.via_emergency:
            case, acc = services.get_case(account=request.user, case_id=case_id, family_group=family, minimum="full")
        return Response(_serialize(case, acc, request))

    def patch(self, request, case_id):
        family = resolve_family_group(request)
        case, _ = services.get_case(account=request.user, case_id=case_id, family_group=family)
        changes = _data(request)
        if "follow_up_on" in changes:
            changes["follow_up_on"] = parse_date(str(changes["follow_up_on"] or "")) or None
        if "confidential" in changes:
            changes["confidential"] = _bool(changes["confidential"])
        case = services.update_case(account=request.user, case=case, changes=changes)
        return Response(_serialize(case, services.access(services.Ctx(request.user, family), case), request))


class CaseStatusView(APIView):
    def post(self, request, case_id):
        family = resolve_family_group(request)
        case, _ = services.get_case(account=request.user, case_id=case_id, family_group=family)
        case = services.change_status(
            account=request.user, case=case, status=request.data.get("status") or "",
            reason=request.data.get("reason") or "", outcome=request.data.get("outcome") or "",
        )
        return Response(_serialize(case, services.access(services.Ctx(request.user, family), case)))


class CaseArchiveView(APIView):
    archived = True

    def post(self, request, case_id):
        family = resolve_family_group(request)
        case, _ = services.get_case(account=request.user, case_id=case_id, family_group=family)
        case = services.set_archived(account=request.user, case=case, archived=self.archived)
        return Response(_serialize(case, services.access(services.Ctx(request.user, family), case)))


class CaseRestoreView(CaseArchiveView):
    archived = False


class CaseOwnerView(APIView):
    def post(self, request, case_id):
        family = resolve_family_group(request)
        case, _ = services.get_case(account=request.user, case_id=case_id, family_group=family)
        owner = UserAccount.objects.filter(username=(request.data.get("username") or "").strip()).first()
        if owner is None:
            raise ValidationPlatformError("No such user.")
        case = services.assign_owner(account=request.user, case=case, owner=owner, reason=request.data.get("reason") or "")
        return Response(_serialize(case, services.access(services.Ctx(request.user, family), case)))


class CaseConsentView(APIView):
    def post(self, request, case_id):
        family = resolve_family_group(request)
        case, _ = services.get_case(account=request.user, case_id=case_id, family_group=family, minimum="full")
        case = services.record_consent(account=request.user, case=case, consent=request.data.get("consent") or "", note=request.data.get("note") or "")
        return Response(_serialize(case, services.access(services.Ctx(request.user, family), case)))


class CaseParticipantView(APIView):
    def post(self, request, case_id):
        family = resolve_family_group(request)
        case, _ = services.get_case(account=request.user, case_id=case_id, family_group=family)
        who = UserAccount.objects.filter(username=(request.data.get("username") or "").strip()).first()
        if who is None:
            raise ValidationPlatformError("No such user.")
        row = services.add_participant(
            account=request.user, case=case, participant=who,
            access_level=request.data.get("access") or "general", role=request.data.get("role") or "contributor",
        )
        return Response({"id": str(row.id), "username": who.username, "role": row.role, "access": row.access}, status=status.HTTP_201_CREATED)


class CaseParticipantRemoveView(APIView):
    def delete(self, request, case_id, participant_id):
        family = resolve_family_group(request)
        case, _ = services.get_case(account=request.user, case_id=case_id, family_group=family)
        services.remove_participant(account=request.user, case=case, participant_id=participant_id)
        return Response(status=status.HTTP_204_NO_CONTENT)


class CaseNoteView(APIView):
    def post(self, request, case_id):
        family = resolve_family_group(request)
        case, _ = services.get_case(account=request.user, case_id=case_id, family_group=family, minimum="full")
        corrects = None
        if request.data.get("corrects"):
            corrects = CaseNote.objects.filter(id=request.data["corrects"], case=case).first()
            if corrects is None:
                raise ValidationPlatformError("The note being corrected wasn't found.")
        note = services.add_note(
            account=request.user, case=case, text=request.data.get("text") or "",
            source=request.data.get("source") or "observation", source_detail=request.data.get("source_detail") or "",
            internal=_bool(request.data.get("internal")), corrects=corrects,
        )
        return Response({"id": str(note.id), "source": note.source, "internal": note.internal}, status=status.HTTP_201_CREATED)


class CaseHistoryView(APIView):
    def get(self, request, case_id):
        family = resolve_family_group(request)
        case, acc = services.get_case(account=request.user, case_id=case_id, family_group=family, minimum="general")
        return Response(
            [
                {"action": e.action, "actor": e.actor.username if e.actor_id else None, "from": e.from_status,
                 "to": e.to_status, "reason": e.reason if acc.at_least("full") else "", "emergency_access": e.via_emergency_access,
                 "at": e.created_at}
                for e in case.events.select_related("actor")
            ]
        )
