"""Payments due: the person's own contribution dues (finance's `my_finance`, the "Mine" view), regular payments still to
go out of the books they may look into (`recurring.upcoming`: wages, rent), and unpaid rent on the
properties whose tenancies they may see (properties' own `presenters.tenancy_dict`, under the same access rule as the property screen)."""

from __future__ import annotations
from apps.platform.common.text import money_text

from decimal import Decimal

from django.utils import timezone

from . import Row, respond

AREA = "Money"


def payments_due(ctx, offset: int = 0) -> str:
    """Money due: this person's unpaid contribution dues to family funds, regular payments a book still has to make
    (workers' wages, rent and so on, and whether an approver has acknowledged them), and unpaid or overdue rent on properties
    whose tenancies this person manages or may see. A contribution due is what a member owes a family fund; a payment
    due is money a book has to pay out.

    Args:
        offset: Where the list continues, when an earlier answer said it was cut.
    """
    from apps.departments.finance import recurring
    from apps.departments.finance.services import _day, my_finance
    from apps.departments.properties.presenters import tenancy_dict
    from apps.departments.properties.services import visible_properties
    from apps.platform.common.exceptions import PermissionDeniedError

    deps = ctx.deps
    rows = []
    try:
        mine = my_finance(account=deps.account, family_group=deps.family_group)
    except PermissionDeniedError:
        mine = {"dues": []}
    for d in mine.get("dues") or []:
        text = (f"Contribution to {d['fund']} ({d['plan']}) | due {d['due_on']} | outstanding {d['outstanding']} "
                f"{d['currency']} of {d['amount_due']} | {'overdue' if d['overdue'] else d['status']}")
        # Your own dues are always yours to see, even without access to the fund itself: no record to re-check.
        rows.append(Row(type="ContributionDue", id="", title=f"Contribution to {d['fund']}", text=text))
    today = timezone.localdate()
    for d in recurring.upcoming(account=deps.account, family_group=deps.family_group):
        book = d.plan.entity
        state = "waiting for an approver to acknowledge" if d.waiting else "overdue" if d.due_on < today else "to be paid"
        text = (f"{d.plan.name}: {book.name} pays {d.plan.payee} | due {_day(d.due_on)} | {money_text(d.plan.currency, d.amount_due)}, "
                f"{d.amount_paid} paid | {d.get_status_display()}, {state}" + (f" | reason: {d.reason}" if d.reason else ""))
        rows.append(Row(type="FinancialEntity", id=str(book.id), title=f"{d.plan.name}, {_day(d.due_on)}, {book.name}", text=text))
    for prop, acts in visible_properties(account=deps.account, family_group=deps.family_group):
        if not {"tenants", "finance"} & acts:  # the same rule the property screen uses to show tenancies
            continue
        for tenancy in prop.tenancies.all():
            t = tenancy_dict(tenancy)
            unpaid = [c for c in t["charges"] if not c["waived"] and c["status"] in ("unpaid", "payment_requested")]
            if not unpaid:
                continue
            late = [c for c in unpaid if c["due_on"] < today]
            total = sum((Decimal(c["amount"]) for c in unpaid), Decimal(0))
            first = min(c["due_on"] for c in unpaid)
            text = (f"Rent at {prop.name} from {t['tenant_name']} (owed by the tenant) | {len(unpaid)} unpaid "
                    f"charge(s), {len(late)} overdue | total {total} {t['currency'] or prop.currency} | "
                    f"oldest due {first:%d %b %Y}")
            rows.append(Row(type="Property", id=str(prop.id), title=f"Rent at {prop.name}", text=text))
    return respond(ctx, tool="payments_due", area=AREA, rows=rows, offset=offset, empty="No payments are due that this person can see.")
