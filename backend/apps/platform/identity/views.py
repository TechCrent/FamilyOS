"""Global person identity API.

Global identity never implies global visibility (D02 §5.1): a person is only
listed or shown to someone who is an active member of a family that person
belongs to (or to the person themselves).
"""

from django.db.models import Q
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.platform.common.api.family_context import resolve_family_group
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError

from .models import Person


def _visible_people(account):
    from apps.departments.families.models import FamilyMembership

    from apps.surfaces.console import is_console_office
    from apps.departments.families.models import FamilyGroup

    if is_console_office(account):
        mine = FamilyGroup.objects.filter(is_archived=False).values("id")
    else:
        mine = FamilyMembership.objects.filter(person=account.person, status="active", is_archived=False).values("family_group_id")
    ids = FamilyMembership.objects.filter(family_group_id__in=mine, is_archived=False).exclude(
        status__in=["archived", "pending"]).values("person_id")
    return Person.objects.filter(Q(id__in=ids) | Q(id=account.person_id), is_archived=False)


def _person(account, person_id) -> Person:
    from apps.departments.families.services import shares_family

    person = Person.objects.filter(id=person_id, is_archived=False).first()
    if person is None or not shares_family(account, person):
        raise PermissionDeniedError("Person not found.")
    return person


class MeView(APIView):
    def get(self, request):
        account = request.user
        person = account.person
        return Response(
            {
                "account_id": str(account.id),
                "username": account.username,
                "email": account.email,
                "person": {
                    "id": str(person.id),
                    "public_id": person.public_id,
                    "legal_name": person.legal_name,
                    "preferred_name": person.preferred_name,
                    "display_name": person.display_name,
                },
            }
        )


class PersonListCreateView(APIView):
    def get(self, request):
        q = (request.query_params.get("q") or "").strip()
        qs = _visible_people(request.user)
        if q:
            qs = qs.filter(Q(legal_name__icontains=q) | Q(preferred_name__icontains=q))
        return Response(
            [{"id": str(p.id), "public_id": p.public_id, "display_name": p.display_name} for p in qs[:50]]
        )

    def post(self, request):
        """Creating a person is a family submission (D02 §6)."""
        from apps.departments.families.services import submit_person

        family = resolve_family_group(request)
        data = dict(request.data)
        if not (data.get("legal_name") or "").strip():
            raise ValidationPlatformError("legal_name is required.")
        m = submit_person(account=request.user, fg=family, data=data)
        person = m.person
        return Response(
            {"id": str(person.id), "public_id": person.public_id, "display_name": person.display_name, "status": m.status},
            status=status.HTTP_201_CREATED,
        )


class PersonDetailView(APIView):
    def get(self, request, person_id):
        person = _person(request.user, person_id)
        return Response(
            {
                "id": str(person.id),
                "public_id": person.public_id,
                "legal_name": person.legal_name,
                "preferred_name": person.preferred_name,
                "display_name": person.display_name,
                "is_deceased": person.is_deceased,
                "name_variations": [
                    {"name": v.name, "name_type": v.name_type} for v in person.name_variations.all()
                ],
            }
        )


class PersonNameVariationCreateView(APIView):
    def post(self, request, person_id):
        from apps.departments.families.services import add_name_variation

        person = _person(request.user, person_id)
        family = resolve_family_group(request, required=False)
        if family is None:
            if person.id != request.user.person_id:
                raise ValidationPlatformError("Family group context is required.")
            from .models import PersonNameVariation

            name = (request.data.get("name") or "").strip()
            if not name:
                raise ValidationPlatformError("name is required.")
            v = PersonNameVariation.objects.create(person=person, name=name, name_type=request.data.get("name_type") or "alias")
        else:
            v = add_name_variation(account=request.user, fg=family, person=person, name=request.data.get("name"),
                                   name_type=request.data.get("name_type") or "alias")
        return Response({"id": str(v.id), "name": v.name, "name_type": v.name_type}, status=status.HTTP_201_CREATED)


class DuplicateCandidateView(APIView):
    """Suggest possible duplicates among people the viewer can see, never merges."""

    def get(self, request):
        q = (request.query_params.get("q") or request.query_params.get("legal_name") or "").strip()
        candidates = []
        if len(q) >= 3:
            for p in _visible_people(request.user).filter(Q(legal_name__icontains=q) | Q(preferred_name__icontains=q))[:20]:
                candidates.append({"id": str(p.id), "public_id": p.public_id, "display_name": p.display_name,
                                   "legal_name": p.legal_name, "note": "Candidate only, never auto-merged."})
        return Response({"query": q, "candidates": candidates, "auto_merge": False})
