"""Regular payments and the dates they fall due (recurring.py)."""

from __future__ import annotations

from django.utils import timezone
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError

from .charges import charged
from . import marks_api, recurring, services
from .models import PaymentDue, RegularPayment
from .views import _ctx, _data, _get, _name, _no_child, resolve_family_group

RELATED = ("plan__entity", "plan__account", "marked_by", "acknowledged_by")


def plan_dict(p: RegularPayment) -> dict:
    return {"id": str(p.id), "name": p.name, "payee": p.payee, "amount": str(p.amount), "currency": p.currency,
            "frequency": p.frequency, "frequency_label": p.get_frequency_display(), "starts_on": str(p.starts_on),
            "ends_on": str(p.ends_on) if p.ends_on else None, "account_id": str(p.account_id), "account": p.account.name,
            "category_id": str(p.category_id), "category": p.category.name, "note": p.note, "is_active": p.is_active,
            "stopped_reason": p.stopped_reason}


def due_dict(d: PaymentDue, account) -> dict:
    return {"id": str(d.id), "plan_id": str(d.plan_id), "name": d.plan.name, "payee": d.plan.payee, "currency": d.plan.currency,
            "entity_id": str(d.plan.entity_id), "fund": d.plan.entity.name, "account_id": str(d.plan.account_id),
            "due_on": str(d.due_on), "amount_due": str(d.amount_due), "amount_paid": str(d.amount_paid),
            "outstanding": str(d.outstanding), "status": d.status, "status_label": d.get_status_display(),
            "overdue": d.status in recurring.OPEN and d.due_on < timezone.localdate(), "reason": d.reason,
            "marked_by": _name(d.marked_by) if d.marked_by_id else None, "marked_at": d.marked_at, "waiting": d.waiting,
            "acknowledged_by": _name(d.acknowledged_by) if d.acknowledged_by_id else None, "acknowledged_at": d.acknowledged_at,
            "concern": d.concern, "actions": recurring.actions(account, d)}


class RegularPaymentListView(APIView):
    """A book's regular payments, what's still to pay, and what's been marked (newest first)."""

    def get(self, request, entity_id):
        _, entity, access = _ctx(request, entity_id, "view")
        _no_child(access)
        rows = PaymentDue.objects.filter(plan__entity=entity).select_related(*RELATED)
        open_ = rows.filter(status__in=recurring.OPEN).order_by("due_on")[:200]
        marked = rows.filter(marked_at__isnull=False).exclude(status__in=recurring.OPEN).order_by("-marked_at")[:100]
        plans = list(entity.regular_payments.select_related("account", "category").order_by("-is_active", "name"))
        shown = marks_api.rows_by_id("regular_payment", [p.id for p in plans], request.user)
        return Response({
            "plans": [{**plan_dict(p), "marks": shown[str(p.id)]} for p in plans],
            "dues": [due_dict(d, request.user) for d in open_],
            "marked": [due_dict(d, request.user) for d in marked],
            "may_manage": access.manage and not access.via_emergency,
        })

    def post(self, request, entity_id):
        _, entity, _ = _ctx(request, entity_id, "manage")
        d = _data(request)
        plan = recurring.create(
            actor=request.user, entity=entity, name=d.get("name"), payee=d.get("payee"), amount=d.get("amount"),
            frequency=d.get("frequency") or "", starts_on=d.get("starts_on"), ends_on=d.get("ends_on") or None,
            account_id=d.get("account_id") or None, category_id=d.get("category_id") or None, note=d.get("note") or "",
            marks_rows=marks_api.parse(d.get("marks")))
        return Response(marks_api.add_marks(plan_dict(plan), plan, request.user), status=status.HTTP_201_CREATED)


class RegularPaymentView(APIView):
    """{action: change | stop, reason, ...}"""

    def post(self, request, entity_id, plan_id):
        _, entity, _ = _ctx(request, entity_id, "manage")
        plan = _get(RegularPayment.objects.select_related("entity"), id=plan_id, entity=entity)
        d = _data(request)
        if d.get("action") == "stop":
            plan = recurring.stop(actor=request.user, plan=plan, reason=d.get("reason") or "")
        elif d.get("action") == "change":
            plan = recurring.change(actor=request.user, plan=plan, reason=d.get("reason") or "",
                                    changes={k: d[k] for k in recurring.CHANGEABLE if k in d})
        else:
            raise ValidationPlatformError("Unknown action.")
        return Response(marks_api.add_marks(plan_dict(plan), plan, request.user))


class PaymentsToActView(APIView):
    """What waits for me across my books: to mark, or to acknowledge."""

    def get(self, request):
        family = resolve_family_group(request)
        return Response([due_dict(d, request.user) for d in recurring.to_act(account=request.user, family_group=family)])


class PaymentDueView(APIView):
    """{action: paid | not_paid | acknowledge | concern}"""

    @charged
    def post(self, request, due_id):
        family = resolve_family_group(request)
        due = _get(PaymentDue.objects.select_related(*RELATED), id=due_id, plan__entity__family_group=family)
        if not services.access_of(request.user, due.plan.entity).view:
            raise PermissionDeniedError("Not found, or you don't have access to it.")
        d = _data(request)
        who = {"actor": request.user, "due": due}
        action = d.get("action")
        if action == "paid":
            due = recurring.mark_paid(**who, amount=d.get("amount"), date=d.get("date"), account_id=d.get("account_id") or None,
                                      reference=d.get("reference") or "", reason=d.get("reason") or "")
        elif action == "not_paid":
            due = recurring.mark_not_paid(**who, reason=d.get("reason") or "")
        elif action == "acknowledge":
            due = recurring.acknowledge(**who)
        elif action == "concern":
            due = recurring.raise_concern(**who, reason=d.get("reason") or "")
        else:
            raise ValidationPlatformError("Unknown action.")
        return Response(due_dict(due, request.user))
