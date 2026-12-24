"""Derived genealogy navigation.

Explicit FamilyRelationship rows remain authoritative.
Derived paths never overwrite explicit records. Auto-merge is forbidden.
"""

from __future__ import annotations

from .kinship import SIBLINGS
from .models import FamilyRelationship


PARENT_TYPES = {
    FamilyRelationship.RelationshipType.BIOLOGICAL_PARENT,
    FamilyRelationship.RelationshipType.ADOPTIVE_PARENT,
    FamilyRelationship.RelationshipType.STEP_PARENT,
}


def _person_payload(person) -> dict:
    return {
        "id": str(person.id),
        "public_id": person.public_id,
        "display_name": person.display_name,
    }


def parents_of(*, family_group, person_id):
    rows = FamilyRelationship.objects.filter(
        family_group=family_group,
        to_person_id=person_id,
        relationship_type__in=PARENT_TYPES,
        is_archived=False,
        superseded_by__isnull=True,
    ).exclude(verification_status="rejected").select_related("from_person")
    return [
        {
            "relationship_id": str(r.id),
            "relationship_type": r.relationship_type,
            "verification_status": r.verification_status,
            "person": _person_payload(r.from_person),
            "source": "explicit",
        }
        for r in rows
    ]


def children_of(*, family_group, person_id):
    rows = FamilyRelationship.objects.filter(
        family_group=family_group,
        from_person_id=person_id,
        relationship_type__in=PARENT_TYPES,
        is_archived=False,
        superseded_by__isnull=True,
    ).exclude(verification_status="rejected").select_related("to_person")
    return [
        {
            "relationship_id": str(r.id),
            "relationship_type": r.relationship_type,
            "verification_status": r.verification_status,
            "person": _person_payload(r.to_person),
            "source": "explicit",
        }
        for r in rows
    ]


def siblings_of(*, family_group, person_id):
    rows = FamilyRelationship.objects.filter(
        family_group=family_group,
        relationship_type__in=SIBLINGS,
        is_archived=False,
        superseded_by__isnull=True,
    ).exclude(verification_status="rejected").filter(
        models_q_from_or_to(person_id)
    ).select_related("from_person", "to_person")
    results = []
    for r in rows:
        other = r.to_person if str(r.from_person_id) == str(person_id) else r.from_person
        results.append(
            {
                "relationship_id": str(r.id),
                "relationship_type": r.relationship_type,
                "verification_status": r.verification_status,
                "person": _person_payload(other),
                "source": "explicit",
            }
        )
    return results


def models_q_from_or_to(person_id):
    from django.db.models import Q

    return Q(from_person_id=person_id) | Q(to_person_id=person_id)
