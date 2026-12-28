"""D07 financial entity visibility: grant-based (creator, owner, or an
explicit access grant), the reference implementation of apps.platform.authz's grant
mode (ADR 0001)."""

from apps.platform.authz.audience import register_audience
from apps.platform.authz.record_visibility import register, valid_uuids

from .models import FinancialEntity
from .services import user_can_view_entity


@register("FinancialEntity")
def visible_financial_entities(*, account, family_group, object_ids):
    entities = FinancialEntity.objects.filter(
        id__in=valid_uuids(object_ids), family_group=family_group, is_archived=False
    )
    return [e.id for e in entities if user_can_view_entity(account=account, entity=e)]


@register("Investment")
def visible_investment_records(*, account, family_group, object_ids):
    from .investments import rights
    from .models import Investment

    rows = Investment.objects.filter(id__in=valid_uuids(object_ids), entity__family_group=family_group, entity__is_archived=False).select_related("entity")
    return [i.id for i in rows if rights(account, i)["see"]]


def _book_reason(a) -> str:
    if a.owner:
        reason = "Owner"
    elif a.guardian:
        reason = "Looks after their money"
    elif a.keeper:
        reason = "Keeps or records some of its money"
    elif a.approve:
        reason = "Approves releases"
    elif a.manage:
        reason = "Manages it"
    elif a.minor:
        reason = "Sees that records exist, not amounts"
    elif a.view:
        reason = "Sees the records"
    elif a.member:
        reason = "Linked member: sees their own part"
    else:
        reason = "Sees totals only"
    return reason + (" (emergency access)" if a.via_emergency else "")


@register_audience("FinancialEntity")
def book_audience(*, account, family_group, object_id):
    from apps.platform.authz.audience import family_accounts
    from apps.platform.common.exceptions import PermissionDeniedError

    from .services import access_of, get_entity

    entity, mine = get_entity(account, family_group, object_id)
    if not (mine.owner or mine.keeper or mine.manage):
        raise PermissionDeniedError("Not found.")
    rows = []
    for who in family_accounts(family_group):
        a = access_of(who, entity)
        if a.summary:
            rows.append((who, _book_reason(a)))
    return rows
