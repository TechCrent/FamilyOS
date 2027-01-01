"""At 18 what a guardian held for a young person's private book passes to them: the deleted items they can restore. Roles pass by
themselves (a guardian's role ends at 18, services.end_guardianships). Safe to repeat."""

from __future__ import annotations

from apps.platform.authz.authority import is_minor

from .models import FinancialEntity
from .models_changes import FinanceChange


def pass_to_adults() -> int:
    from apps.departments.places.successors import account_of

    n = 0
    rows = FinanceChange.objects.filter(private_book=True, kind="delete", status=FinanceChange.Status.DONE).select_related("requester")
    for c in rows:
        entity = FinancialEntity.all_objects.filter(id=c.entity_ref).select_related("owner_person").first() if c.entity_ref else None
        owner = entity.owner_person if entity is not None else None
        if owner is None or is_minor(owner) or (c.requester is not None and c.requester.person_id == owner.id):
            continue
        account = account_of(owner)
        if account is not None:
            c.requester = account
            c.save(update_fields=["requester", "updated_at"])
            n += 1
    return n
