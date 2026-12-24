"""The assistant's fixed rules (FamilyAI stage 0: moved here from services.py unchanged).

What it must never read, whoever is asking, and its limits. These apply whatever engine or provider answers; the
engine (agent.py) and the providers never decide any of them."""

from __future__ import annotations

from decimal import Decimal

KEEP_DAYS = 30
QUESTIONS_PER_DAY = 80
MAX_SOURCES = 8
MAX_QUESTION = 1000
MAX_ANSWER_UNITS = 1500
MAX_OFFER = 200  # the question that offers a detailed breakdown
HISTORY_TURNS = 3
CAP_LIMIT = Decimal("1000")
RESERVE_USD = Decimal("0.10")  # held against the cap while a question is out

# Never read, whoever is asking (plan, Batch 11).
EXCLUDED_TYPES = frozenset({"WelfareCase", "Incident", "Vault", "Secret", "VaultItem"})
_EXCLUDED_LOWER = frozenset(t.lower() for t in EXCLUDED_TYPES)
HEALTH_CATEGORIES = frozenset({"health-welfare"})
EXCLUDED_CLASSIFICATIONS = frozenset({"highly_confidential", "legally_restricted"})


def _never_read(entries):
    """Drop what the assistant must never read, even for someone who can see it."""
    entries = [e for e in entries if e.object_type.lower() not in _EXCLUDED_LOWER]
    doc_ids = [e.object_id for e in entries if e.object_type == "Document"]
    rel_ids = [e.object_id for e in entries if e.object_type == "SocialRelationship"]
    task_ids = [e.object_id for e in entries if e.object_type == "Task"]
    blocked: set[tuple[str, str]] = set()
    if task_ids:
        # A task raised from an excluded record (e.g. a welfare emergency's responder task) is excluded too.
        from apps.departments.tasks.models import Task

        for t in Task.objects.filter(id__in=[i for i in task_ids if _uuid(i)]).values("id", "source_object_type"):
            if (t["source_object_type"] or "").lower() in _EXCLUDED_LOWER:
                blocked.add(("Task", str(t["id"])))
    if doc_ids:
        from apps.departments.documents.models import Document, DocumentLink

        valid = [i for i in doc_ids if _uuid(i)]
        for d in Document.objects.filter(id__in=valid).select_related("category"):
            if (d.category and d.category.code in HEALTH_CATEGORIES) or d.classification in EXCLUDED_CLASSIFICATIONS:
                blocked.add(("Document", str(d.id)))
        for link in DocumentLink.objects.filter(document_id__in=valid, record_type__in=EXCLUDED_TYPES):
            blocked.add(("Document", str(link.document_id)))
    if rel_ids:
        from apps.departments.social.models import SocialRelationship

        for r in SocialRelationship.objects.filter(id__in=[i for i in rel_ids if _uuid(i)]).exclude(sensitivity="normal"):
            blocked.add(("SocialRelationship", str(r.id)))
    return [e for e in entries if (e.object_type, e.object_id) not in blocked]


def _uuid(value) -> bool:
    import uuid

    try:
        uuid.UUID(str(value))
        return True
    except ValueError:
        return False
