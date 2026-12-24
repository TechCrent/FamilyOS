from django.db.models import Q
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.platform.common.api.family_context import resolve_family_group

from . import services as s
from .models import FamilyRelationship


class RelationshipListCreateView(APIView):
    def get(self, request):
        family = resolve_family_group(request)
        ids = s.family_person_ids(family)
        qs = FamilyRelationship.objects.filter(
            family_group=family, is_archived=False, from_person_id__in=ids, to_person_id__in=ids
        ).select_related("from_person", "to_person", "recorded_by")
        if request.query_params.get("include_history") != "true":
            qs = qs.filter(superseded_by__isnull=True)
        person_id = request.query_params.get("person_id")
        if person_id and s._is_uuid(person_id):
            qs = qs.filter(Q(from_person_id=person_id) | Q(to_person_id=person_id))
        if request.query_params.get("status"):
            qs = qs.filter(verification_status=request.query_params["status"])
        return Response([s.relationship_payload(r) for r in qs[:500]])

    def post(self, request):
        family = resolve_family_group(request)
        rel = s.record_relationship(account=request.user, fg=family, data=request.data)
        return Response(s.relationship_payload(rel), status=status.HTTP_201_CREATED)


class LifeEventListCreateView(APIView):
    def get(self, request):
        family = resolve_family_group(request)
        person = request.query_params.get("person_id")
        if person:
            s.visible_person(request.user, family, person)
        return Response(s.timeline(request.user, family, person_id=person or None))

    def post(self, request):
        family = resolve_family_group(request)
        event = s.record_life_event(account=request.user, fg=family, data=request.data)
        return Response(s.life_event_payload(event), status=status.HTTP_201_CREATED)
