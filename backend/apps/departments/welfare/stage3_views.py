"""D15 Stage 3 API. Every view asks visibility before it reads or writes."""

from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.platform.common.api.family_context import resolve_family_group
from apps.platform.common.exceptions import ValidationPlatformError

from . import stage3, visibility


def _body(request) -> dict:
    return request.data.dict() if hasattr(request.data, "dict") else dict(request.data)


class MyPermissionsView(APIView):
    def get(self, request):
        family = resolve_family_group(request)
        visibility.require_member(request.user, family)
        return Response(visibility.my_permissions(request.user, family))


class TemplateListCreateView(APIView):
    def get(self, request):
        family = resolve_family_group(request)
        visibility.require_officer(request.user, family)
        return Response([stage3.serialize_template(row) for row in stage3.list_templates(account=request.user, family_group=family)])

    def post(self, request):
        family = resolve_family_group(request)
        visibility.require_officer(request.user, family)
        row = stage3.create_template(
            account=request.user, family_group=family, name=request.data.get("name") or "",
            questions=request.data.get("questions") or [],
        )
        return Response(stage3.serialize_template(row), status=status.HTTP_201_CREATED)


class TemplateDetailView(APIView):
    def get(self, request, template_id):
        family = resolve_family_group(request)
        row = visibility.require_template(request.user, family, template_id)
        return Response(stage3.serialize_template(row))


class AssessmentListCreateView(APIView):
    def get(self, request, case_id):
        family = resolve_family_group(request)
        case, _acc = visibility.require_case(request.user, family, case_id, minimum="general")
        rows = stage3.list_assessments(account=request.user, case=case)
        return Response({
            "can_write": visibility.can_write_situation(request.user, case),
            "can_read_answers": visibility.can_read_assessment_answers(request.user, case),
            "results": [stage3.serialize_assessment(row, request.user) for row in rows],
        })

    def post(self, request, case_id):
        family = resolve_family_group(request)
        case, _acc = visibility.require_case(request.user, family, case_id, minimum="full")
        if not visibility.can_write_situation(request.user, case):
            raise visibility.RecordHidden("Not found.")
        row = stage3.create_assessment(
            account=request.user, case=case, template_id=request.data.get("template_id"),
            answers=request.data.get("answers") or {}, submit=bool(request.data.get("submit")),
        )
        return Response(stage3.serialize_assessment(row, request.user), status=status.HTTP_201_CREATED)


class AssessmentDetailView(APIView):
    def patch(self, request, case_id, assessment_id):
        family = resolve_family_group(request)
        visibility.require_case(request.user, family, case_id, minimum="full")
        row = visibility.require_assessment(request.user, family, assessment_id)
        if str(row.case_id) != str(case_id):
            raise visibility.RecordHidden("Not found.")
        row = stage3.update_assessment(account=request.user, assessment=row, answers=request.data.get("answers") or {})
        return Response(stage3.serialize_assessment(row, request.user))


class AssessmentSubmitView(APIView):
    def post(self, request, case_id, assessment_id):
        family = resolve_family_group(request)
        visibility.require_case(request.user, family, case_id, minimum="full")
        row = visibility.require_assessment(request.user, family, assessment_id)
        if str(row.case_id) != str(case_id):
            raise visibility.RecordHidden("Not found.")
        answers = request.data.get("answers") if "answers" in request.data else None
        row = stage3.submit_assessment(account=request.user, assessment=row, answers=answers)
        return Response(stage3.serialize_assessment(row, request.user))


class AssessmentCorrectionView(APIView):
    def post(self, request, case_id, assessment_id):
        family = resolve_family_group(request)
        visibility.require_case(request.user, family, case_id, minimum="full")
        row = visibility.require_assessment(request.user, family, assessment_id)
        if str(row.case_id) != str(case_id):
            raise visibility.RecordHidden("Not found.")
        stage3.correct_assessment(
            account=request.user, assessment=row, answers=request.data.get("answers") or {},
            note=request.data.get("note") or "",
        )
        row.refresh_from_db()
        return Response(stage3.serialize_assessment(row, request.user), status=status.HTTP_201_CREATED)


class RuleListCreateView(APIView):
    def get(self, request):
        family = resolve_family_group(request)
        visibility.require_officer(request.user, family)
        return Response([stage3.serialize_rule(row) for row in stage3.list_rules(account=request.user, family_group=family)])

    def post(self, request):
        family = resolve_family_group(request)
        visibility.require_officer(request.user, family)
        row = stage3.create_rule(
            account=request.user, family_group=family, name=request.data.get("name") or "",
            description=request.data.get("description") or "", conditions=request.data.get("conditions") or "",
        )
        return Response(stage3.serialize_rule(row), status=status.HTTP_201_CREATED)


class EligibilityListCreateView(APIView):
    def get(self, request, case_id):
        family = resolve_family_group(request)
        case, _acc = visibility.require_case(request.user, family, case_id, minimum="full")
        rows = stage3.list_decisions(account=request.user, case=case)
        return Response({
            "can_record": visibility.can_record_eligibility(request.user, case),
            "results": [stage3.serialize_decision(row) for row in rows],
        })

    def post(self, request, case_id):
        family = resolve_family_group(request)
        case, _acc = visibility.require_case(request.user, family, case_id, minimum="full")
        row = stage3.record_decision(
            account=request.user, case=case, rule_id=request.data.get("rule_id"),
            outcome=request.data.get("outcome") or "", reason=request.data.get("reason") or "",
        )
        return Response(stage3.serialize_decision(row), status=status.HTTP_201_CREATED)


class CareListCreateView(APIView):
    def get(self, request, case_id):
        family = resolve_family_group(request)
        case, _acc = visibility.require_case(request.user, family, case_id, minimum="full")
        rows = stage3.list_care_for_case(account=request.user, case=case)
        return Response({
            "can_arrange": visibility.can_write_situation(request.user, case),
            "results": [stage3.serialize_care(row) for row in rows],
        })

    def post(self, request, case_id):
        family = resolve_family_group(request)
        case, _acc = visibility.require_case(request.user, family, case_id, minimum="full")
        if not visibility.can_write_situation(request.user, case):
            raise visibility.RecordHidden("Not found.")
        row = stage3.arrange_care(
            account=request.user, case=case, caregiver_username=request.data.get("caregiver_username") or "",
            schedule=request.data.get("schedule") or "", tasks=request.data.get("tasks") or "",
            start=request.data.get("start"), end=request.data.get("end"),
            status=request.data.get("status") or "proposed",
            consented_by=request.data.get("consented_by") or "", consented_at=request.data.get("consented_at"),
        )
        return Response(stage3.serialize_care(row), status=status.HTTP_201_CREATED)


class CareEndView(APIView):
    def post(self, request, case_id, arrangement_id):
        family = resolve_family_group(request)
        visibility.require_case(request.user, family, case_id, minimum="full")
        row = visibility.require_care(request.user, family, arrangement_id)
        if str(row.case_id) != str(case_id):
            raise visibility.RecordHidden("Not found.")
        row = stage3.end_care(account=request.user, arrangement=row, end=request.data.get("end"))
        return Response(stage3.serialize_care(row))


class MyCareView(APIView):
    def get(self, request):
        family = resolve_family_group(request)
        visibility.require_member(request.user, family)
        rows = stage3.list_my_care(account=request.user, family_group=family)
        return Response([stage3.serialize_care(row) for row in rows if visibility.can_see_care(request.user, row)])


class SafeguardingListCreateView(APIView):
    def get(self, request):
        family = resolve_family_group(request)
        visibility.require_member(request.user, family)
        rows = stage3.list_concerns(account=request.user, family_group=family)
        return Response([stage3.serialize_concern(row, request.user) for row in rows])

    def post(self, request):
        family = resolve_family_group(request)
        if not visibility.can_record_concern(request.user, family):
            raise visibility.RecordHidden("Not found.")
        case = None
        if request.data.get("case_id"):
            case, _acc = visibility.require_case(request.user, family, request.data.get("case_id"), minimum="metadata")
        row = stage3.record_concern(
            account=request.user, family_group=family, summary=request.data.get("summary") or "",
            case=case, person_username=request.data.get("person_username") or "",
        )
        return Response(stage3.serialize_concern(row, request.user), status=status.HTTP_201_CREATED)


class SafeguardingDetailView(APIView):
    def get(self, request, concern_id):
        family = resolve_family_group(request)
        row = visibility.require_concern(request.user, family, concern_id)
        return Response(stage3.serialize_concern(row, request.user))


class SafeguardingCloseView(APIView):
    def post(self, request, concern_id):
        family = resolve_family_group(request)
        row = visibility.require_concern(request.user, family, concern_id)
        row = stage3.close_concern(account=request.user, concern=row, note=request.data.get("note") or "")
        return Response(stage3.serialize_concern(row, request.user))


class BereavementListCreateView(APIView):
    def get(self, request, case_id):
        family = resolve_family_group(request)
        case, _acc = visibility.require_case(request.user, family, case_id, minimum="full")
        rows = stage3.list_bereavement(account=request.user, case=case)
        return Response({
            "can_record": visibility.is_officer(request.user, family) and visibility.can_write_situation(request.user, case),
            "results": [stage3.serialize_bereavement(row, request.user) for row in rows],
        })

    def post(self, request, case_id):
        family = resolve_family_group(request)
        case, _acc = visibility.require_case(request.user, family, case_id, minimum="full")
        visibility.require_officer(request.user, family)
        row = stage3.record_bereavement(
            account=request.user, case=case, membership_id=request.data.get("membership_id"),
            kind=request.data.get("kind") or "", coordinator_username=request.data.get("coordinator_username") or "",
            notes=request.data.get("notes") or "",
        )
        return Response(stage3.serialize_bereavement(row, request.user), status=status.HTTP_201_CREATED)


class VolunteerListCreateView(APIView):
    def get(self, request):
        family = resolve_family_group(request)
        visibility.require_member(request.user, family)
        return Response([stage3.serialize_volunteer(row) for row in stage3.list_volunteers(account=request.user, family_group=family)])

    def post(self, request):
        family = resolve_family_group(request)
        visibility.require_officer(request.user, family)
        row = stage3.register_volunteer(
            account=request.user, family_group=family, username=request.data.get("username") or "",
            roles=request.data.get("roles") or "", availability=request.data.get("availability") or "",
            skills=request.data.get("skills") or "", status=request.data.get("status") or "active",
        )
        return Response(stage3.serialize_volunteer(row), status=status.HTTP_201_CREATED)


class VolunteerDetailView(APIView):
    def get(self, request, volunteer_id):
        family = resolve_family_group(request)
        row = visibility.require_volunteer(request.user, family, volunteer_id)
        return Response(stage3.serialize_volunteer(row))

    def patch(self, request, volunteer_id):
        family = resolve_family_group(request)
        row = visibility.require_volunteer(request.user, family, volunteer_id)
        row = stage3.update_volunteer(account=request.user, volunteer=row, changes=_body(request))
        return Response(stage3.serialize_volunteer(row))


class AssignmentListView(APIView):
    def get(self, request):
        family = resolve_family_group(request)
        visibility.require_member(request.user, family)
        rows = stage3.list_assignments(account=request.user, family_group=family)
        return Response([stage3.serialize_assignment(row) for row in rows])


class CaseVolunteerView(APIView):
    def get(self, request, case_id):
        family = resolve_family_group(request)
        case, _acc = visibility.require_case(request.user, family, case_id, minimum="general")
        rows = stage3.list_assignments(account=request.user, family_group=family, case=case)
        return Response({
            "can_assign": visibility.is_officer(request.user, family) and visibility.can_write_situation(request.user, case) and not case.confidential,
            "results": [stage3.serialize_assignment(row) for row in rows],
        })

    def post(self, request, case_id):
        family = resolve_family_group(request)
        case, _acc = visibility.require_case(request.user, family, case_id, minimum="full")
        visibility.require_officer(request.user, family)
        if not request.data.get("volunteer_id"):
            raise ValidationPlatformError("Choose a volunteer.")
        row = stage3.assign_volunteer(
            account=request.user, case=case, volunteer_id=request.data.get("volunteer_id"),
            role=request.data.get("role") or "",
        )
        return Response(stage3.serialize_assignment(row), status=status.HTTP_201_CREATED)
