from django.utils.dateparse import parse_date, parse_datetime
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.platform.common.api.family_context import resolve_family_group
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.platform.identity.models import Person, UserAccount

from . import services
from .models import EducationProfile, Enrolment, Institution, Programme

DATES = {"admitted_on", "starts_on", "expected_completion", "completed_on"}


def _data(request) -> dict:
    data = request.data.dict() if hasattr(request.data, "dict") else dict(request.data)
    for f in DATES & set(data):
        if data[f] in (None, ""):
            data[f] = None
            continue
        parsed = parse_date(str(data[f]))
        if parsed is None:
            raise ValidationPlatformError(f"{f} must be a date (YYYY-MM-DD).")
        data[f] = parsed
    return data


def _person(person_id, request):
    if not person_id or person_id == "me":
        return request.user.person
    person = Person.objects.filter(id=person_id).first()
    if person is None:
        raise PermissionDeniedError("Not found.")
    return person


def _institution(i) -> dict:
    return {"id": str(i.id), "name": i.name, "kind": i.kind, "country": i.country, "city": i.city, "website": i.website,
            "accreditation": i.accreditation, "notes": i.notes}


def _programme(p) -> dict:
    return {"id": str(p.id), "name": p.name, "qualification_type": p.qualification_type, "department": p.department,
            "duration_months": p.duration_months, "structure": p.structure}


def _enrolment(e: Enrolment, view: services.View) -> dict:
    data = {
        "id": str(e.id), "institution": {"id": str(e.institution_id), "name": e.institution.name},
        "programme_name": e.programme_name, "qualification_sought": e.qualification_sought, "status": e.status,
        "level": e.level, "study_mode": e.study_mode, "starts_on": e.starts_on, "expected_completion": e.expected_completion,
        "completed_on": e.completed_on, "award": e.award, "verification": e.verification,
        "verified_by": e.verified_by.username if e.verified_by_id else None,
    }
    if view.full:
        data.update(
            department=e.department, campus=e.campus, admitted_on=e.admitted_on, funding_reference=e.funding_reference,
            notes=e.notes, verification_note=e.verification_note,
            supporting_document_id=str(e.supporting_document_id) if e.supporting_document_id else None,
        )
    return data


def _profile(person, view: services.View, family) -> dict:
    profile = services.profile_for(person) if view.edit else EducationProfile.objects.filter(person=person).first()
    data = {
        "person_id": str(person.id),
        "name": person.preferred_name or person.legal_name,
        "visible_sections": sorted(view.sections),
        "full": view.full,
        "can_edit": view.edit,
    }
    if profile is not None and (view.full or "current_study" in view.sections):
        data["current_status"] = profile.current_status
    if profile is not None and view.full:
        data["learning_interests"] = profile.learning_interests
        data["family_visible_sections"] = profile.family_visible_sections
        data["shares"] = [
            {"id": str(s.id), "username": s.account.username, "sections": s.sections, "expires_at": s.expires_at}
            for s in profile.shares.select_related("account")
        ] if view.edit else []
    data["enrolments"] = [_enrolment(e, view) for e in services.visible_enrolments(view=view, person=person, family_group=family)]
    return data


class InstitutionListCreateView(APIView):
    def get(self, request):
        family = resolve_family_group(request)
        if not services.has_active_membership(person=request.user.person, family_group=family):
            return Response([])
        return Response([_institution(i) for i in Institution.objects.filter(family_group=family)])

    def post(self, request):
        family = resolve_family_group(request)
        inst = services.create_institution(account=request.user, family_group=family, data=dict(request.data))
        return Response(_institution(inst), status=status.HTTP_201_CREATED)


class InstitutionDetailView(APIView):
    def patch(self, request, institution_id):
        family = resolve_family_group(request)
        inst = Institution.objects.filter(id=institution_id, family_group=family).first()
        if inst is None:
            raise PermissionDeniedError("Not found.")
        return Response(_institution(services.update_institution(account=request.user, institution=inst, data=dict(request.data))))


class ProgrammeListCreateView(APIView):
    def _inst(self, request, institution_id):
        family = resolve_family_group(request)
        inst = Institution.objects.filter(id=institution_id, family_group=family).first()
        if inst is None or not services.has_active_membership(person=request.user.person, family_group=family):
            raise PermissionDeniedError("Not found.")
        return inst

    def get(self, request, institution_id):
        return Response([_programme(p) for p in self._inst(request, institution_id).programmes.all()])

    def post(self, request, institution_id):
        p = services.create_programme(account=request.user, institution=self._inst(request, institution_id), data=dict(request.data))
        return Response(_programme(p), status=status.HTTP_201_CREATED)


class PeopleView(APIView):
    def get(self, request):
        family = resolve_family_group(request)
        return Response(
            [{"person_id": str(p.id), "name": p.preferred_name or p.legal_name, "sections": sorted(v.sections), "full": v.full}
             for p, v in services.people_i_can_see(account=request.user, family_group=family)]
        )


class ProfileView(APIView):
    def get(self, request, person_id):
        family = resolve_family_group(request)
        person = _person(person_id, request)
        view = services.view_of(account=request.user, person=person, family_group=family)
        if not view.any:
            raise PermissionDeniedError("Not found.")
        return Response(_profile(person, view, family))

    def patch(self, request, person_id):
        family = resolve_family_group(request)
        person = _person(person_id, request)
        services.update_profile(account=request.user, person=person, family_group=family, changes=dict(request.data))
        return Response(_profile(person, services.view_of(account=request.user, person=person, family_group=family), family))


class ShareView(APIView):
    def post(self, request, person_id):
        family = resolve_family_group(request)
        person = _person(person_id, request)
        recipient = UserAccount.objects.filter(username=(request.data.get("username") or "").strip()).first()
        if recipient is None:
            raise ValidationPlatformError("No such user.")
        expires = request.data.get("expires_at")
        share = services.share_profile(
            account=request.user, person=person, family_group=family, recipient=recipient,
            sections=request.data.get("sections") or [], expires_at=parse_datetime(expires) if expires else None,
        )
        return Response({"id": str(share.id), "username": recipient.username, "sections": share.sections}, status=status.HTTP_201_CREATED)


class ShareDeleteView(APIView):
    def delete(self, request, person_id, share_id):
        family = resolve_family_group(request)
        services.revoke_share(account=request.user, person=_person(person_id, request), family_group=family, share_id=share_id)
        return Response(status=status.HTTP_204_NO_CONTENT)


def _get_enrolment(request, enrolment_id):
    family = resolve_family_group(request)
    e = Enrolment.objects.select_related("person", "institution", "family_group").filter(id=enrolment_id, family_group=family).first()
    if e is None:
        raise PermissionDeniedError("Not found.")
    view = services.view_of(account=request.user, person=e.person, family_group=family)
    if not any(x.id == e.id for x in services.visible_enrolments(view=view, person=e.person, family_group=family)):
        raise PermissionDeniedError("Not found.")
    return e, view


class EnrolmentCreateView(APIView):
    def post(self, request, person_id):
        family = resolve_family_group(request)
        person = _person(person_id, request)
        data = _data(request)
        inst = Institution.objects.filter(id=data.get("institution_id"), family_group=family).first()
        if inst is None:
            raise ValidationPlatformError("Choose an institution.")
        programme = Programme.objects.filter(id=data["programme_id"], institution=inst).first() if data.get("programme_id") else None
        e = services.create_enrolment(account=request.user, family_group=family, person=person, institution=inst,
                                      programme=programme, status=data.get("status") or "planned", data=data)
        return Response(_enrolment(e, services.view_of(account=request.user, person=person, family_group=family)), status=status.HTTP_201_CREATED)


class EnrolmentDetailView(APIView):
    def get(self, request, enrolment_id):
        e, view = _get_enrolment(request, enrolment_id)
        return Response(_enrolment(e, view))

    def patch(self, request, enrolment_id):
        e, view = _get_enrolment(request, enrolment_id)
        e = services.update_enrolment(account=request.user, enrolment=e, changes=_data(request))
        return Response(_enrolment(e, view))


class EnrolmentStatusView(APIView):
    def post(self, request, enrolment_id):
        e, view = _get_enrolment(request, enrolment_id)
        on = parse_date(str(request.data.get("on") or "")) if request.data.get("on") else None
        e = services.change_status(account=request.user, enrolment=e, status=request.data.get("status") or "",
                                   reason=request.data.get("reason") or "", on=on)
        return Response(_enrolment(e, view))


class EnrolmentArchiveView(APIView):
    archived = True

    def post(self, request, enrolment_id):
        e, view = _get_enrolment(request, enrolment_id)
        return Response(_enrolment(services.set_archived(account=request.user, enrolment=e, archived=self.archived), view))


class EnrolmentRestoreView(EnrolmentArchiveView):
    archived = False


class EnrolmentDocumentView(APIView):
    def post(self, request, enrolment_id):
        from apps.departments.documents.models import Document

        e, view = _get_enrolment(request, enrolment_id)
        doc = Document.objects.filter(id=request.data.get("document_id"), family_group=e.family_group).first()
        if doc is None:
            raise ValidationPlatformError("Document not found.")
        return Response(_enrolment(services.attach_document(account=request.user, enrolment=e, document=doc), view))


class EnrolmentVerifyView(APIView):
    def post(self, request, enrolment_id):
        e, view = _get_enrolment(request, enrolment_id)
        return Response(_enrolment(services.verify(account=request.user, enrolment=e, note=request.data.get("note") or ""), view))


class EnrolmentHistoryView(APIView):
    def get(self, request, enrolment_id):
        e, view = _get_enrolment(request, enrolment_id)
        if not view.full:
            raise PermissionDeniedError("Only the person and their representatives see the full history.")
        return Response(
            [{"action": h.action, "actor": h.actor.username if h.actor_id else None, "changes": h.changes, "reason": h.reason,
              "at": h.created_at} for h in e.history.select_related("actor")]
        )
