"""Identity duplicate *candidates* only.

Similar names/dates must never trigger automatic merging (D02).
"""

from __future__ import annotations

from django.db.models import Q

from .models import Person


def find_duplicate_candidates(*, legal_name: str, limit: int = 20) -> list[dict]:
    name = (legal_name or "").strip()
    if len(name) < 3:
        return []
    qs = Person.objects.filter(is_archived=False).filter(
        Q(legal_name__icontains=name) | Q(preferred_name__icontains=name)
    )[:limit]
    return [
        {
            "id": str(p.id),
            "public_id": p.public_id,
            "display_name": p.display_name,
            "legal_name": p.legal_name,
            "note": "Candidate only, never auto-merged.",
        }
        for p in qs
    ]
