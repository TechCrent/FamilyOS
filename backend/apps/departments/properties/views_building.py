"""Building work: projects, stages, costs and payments. Every answer is the project, with what each person may do (`can`) on it and on
every stage, cost and payment. Amounts reach only people who may read them (building.Rights); a hidden amount is null, never 0."""

from __future__ import annotations

from decimal import Decimal

from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.departments.places import handover, people
from apps.departments.places import requests as pr
from apps.platform.common.exceptions import ValidationPlatformError

from apps.departments.finance.charges import charged
from . import building as b
from . import building_money as bm
from . import part_access as pa
from . import services as svc
from .models_building import BuildCost, BuildPayment, BuildProject
from .views import _get

CS, PAY = BuildCost.Status, BuildPayment.Status
PAGE = 10
LOOKING = b.Rights(see=True, edit=False, plan=False, paid=False, pay=False, owner=False)  # opened for reading only (private access)
STATE_LABELS = {"asked": "To be paid", "waiting": "Waiting for the account's keeper", "paid": "Paid", "not_confirmed": "Not confirmed by the keeper",
                "undone": "Undone", "declined": "Not paid", "withdrawn": "Taken back"}


def _waits_on(tx):
    from apps.departments.finance import keepers

    return keepers.waits_on(tx)


def _s(value):
    return None if value is None else str(value)


def _who(account):
    return people.who(account) if account is not None else None


def _sum(values) -> Decimal:
    return sum(values, b.ZERO)


def _frozen(prop) -> bool:
    return bool(handover.blocks("property", prop, "record"))


# --- showing one project ---------------------------------------------------------------------------------------------------------


class Ctx:
    """What is looked up once for one project: who is looking, what they may do, and the rows."""

    def __init__(self, account, prop, project, rights):
        from apps.departments.finance import area_money_records as rec

        self.account, self.prop, self.project, self.rt = account, prop, project, rights
        self.frozen = _frozen(prop)
        self.stages = list(project.stages.all())
        self.costs = list(BuildCost.objects.filter(stage__project=project).select_related("contractor", "proposed_by__person", "agreed_by__person")
                          .order_by("created_at"))
        self.payments = list(BuildPayment.objects.filter(cost__stage__project=project).select_related("asked_by__person", "decided_by__person")
                             .order_by("date", "created_at"))
        self.txs = bm.transactions_of(self.payments)
        self.by_cost: dict = {}
        for p in self.payments:
            self.by_cost.setdefault(p.cost_id, []).append(p)
        self.recordable = rights.pay and rec.may_record(account, prop)

    def state(self, payment) -> str:
        return bm.state_of(payment, self.txs.get(payment.id))

    def sums(self, cost) -> tuple[Decimal, Decimal, Decimal]:
        """(paid, waiting for a keeper, asked) of one cost."""
        out = {"paid": b.ZERO, "waiting": b.ZERO, "asked": b.ZERO}
        for p in self.by_cost.get(cost.id, []):
            if (st := self.state(p)) in out:
                out[st] += p.amount
        return out["paid"], out["waiting"], out["asked"]

    def left(self, cost) -> Decimal:
        if cost.status != CS.AGREED:
            return b.ZERO
        return cost.amount - _sum(self.sums(cost))


def _payment(c: Ctx, p) -> dict | None:
    mine = people.same(c.account, p.asked_by) if p.asked_by_id else False
    if not (c.rt.paid or mine):
        return None
    state = c.state(p)
    tx = c.txs.get(p.id)
    cost = next(x for x in c.costs if x.id == p.cost_id)
    open_ = cost.status == CS.AGREED and not c.frozen
    return {
        "id": str(p.id), "amount": str(p.amount), "date": str(p.date), "state": state, "state_label": STATE_LABELS.get(state, state), "note": p.note,
        "asked_by": _who(p.asked_by), "decided_by": _who(p.decided_by), "reason": p.reason,
        "reference": tx.reference if tx is not None and c.rt.paid else None,
        "waiting_for": _waits_on(tx) if state == "waiting" and c.rt.paid else None,
        "can": {"pay": c.rt.pay and state == "asked" and open_, "decline": c.rt.pay and state == "asked" and not c.frozen,
                "withdraw": mine and state == "asked" and not c.frozen, "undo": c.rt.pay and state in ("waiting", "paid") and not c.frozen},
    }


def _cost(c: Ctx, cost) -> dict:
    paid, waiting, asked = c.sums(cost)
    left = c.left(cost)
    active = not c.frozen and c.project.status not in (BuildProject.Status.DONE, BuildProject.Status.STOPPED)
    mine = people.same(c.account, cost.proposed_by) if cost.proposed_by_id else False
    spoken = any(c.state(p) in bm.SPOKEN_FOR for p in c.by_cost.get(cost.id, []))
    request = pr.brief(b.live_request(cost) or _last_request(cost), c.account) if cost.over_limit else None
    can_pay = cost.status == CS.AGREED and left > 0 and not c.frozen
    return {
        "id": str(cost.id), "stage_id": str(cost.stage_id), "what": cost.what, "amount": str(cost.amount),
        "contractor": {"id": _s(cost.contractor_id), "name": cost.contractor_name}, "status": cost.status, "status_label": cost.get_status_display(),
        "over_limit": cost.over_limit, "document_id": _s(cost.document_id), "proposed_by": _who(cost.proposed_by), "agreed_by": _who(cost.agreed_by),
        "agreed_at": cost.agreed_at, "reason": cost.reason, "created_at": cost.created_at, "request": request,
        "paid": str(paid) if c.rt.paid else None, "waiting_for_keeper": str(waiting) if c.rt.paid else None,
        "asked": str(asked) if c.rt.paid else None, "left": str(left) if c.rt.paid else None,
        "payments": [row for p in c.by_cost.get(cost.id, []) if (row := _payment(c, p)) is not None],
        "can": {"withdraw": (mine or c.rt.owner) and c.rt.edit and active and (cost.status == CS.WAITING or (cost.status == CS.AGREED and not spoken)),
                "close": c.rt.edit and active and cost.status == CS.AGREED and not any(c.state(p) == "asked" for p in c.by_cost.get(cost.id, [])),
                "pay": can_pay and c.recordable, "ask": can_pay and c.rt.edit and not c.recordable and active},
    }


def _last_request(cost):
    from apps.departments.places.models import PlaceRequest

    return PlaceRequest.objects.filter(target_type=b.COST_TYPE, target_id=cost.id, kind="build_cost").order_by("-created_at").first()


def _figures(c: Ctx, stages, costs) -> dict | None:
    if not c.rt.plan:
        return None
    live = [x for x in costs if x.status in (CS.AGREED, CS.CLOSED)]
    budgets = [s.budget for s in stages if s.budget is not None]
    out = {"budget": str(_sum(budgets)) if budgets else None, "agreed": str(_sum(x.amount for x in live)),
           "waiting_for_a_yes": str(_sum(x.amount for x in costs if x.status == CS.WAITING)), "paid": None, "waiting_for_keeper": None, "asked": None, "left": None}
    if c.rt.paid:
        sums = [c.sums(x) for x in live]
        out.update(paid=str(_sum(s[0] for s in sums)), waiting_for_keeper=str(_sum(s[1] for s in sums)), asked=str(_sum(s[2] for s in sums)),
                   left=str(_sum(c.left(x) for x in live)))
    return out


def _stage(c: Ctx, stage) -> dict:
    costs = [x for x in c.costs if x.stage_id == stage.id]
    editable = c.rt.edit and not c.frozen and c.project.status not in (BuildProject.Status.DONE, BuildProject.Status.STOPPED)
    return {
        "id": str(stage.id), "name": stage.name, "position": stage.position, "status": stage.status, "status_label": stage.get_status_display(),
        "budget": _s(stage.budget) if c.rt.plan else None, "contractor": {"id": _s(stage.contractor_id), "name": stage.contractor.name} if stage.contractor_id else None,
        "starts_on": stage.starts_on, "ends_on": stage.ends_on, "notes": stage.notes, "figures": _figures(c, [stage], costs),
        "costs": [_cost(c, x) for x in costs] if c.rt.plan else [],
        "can": {"edit": editable, "add_cost": editable and stage.status != "done" and (not _private(c.prop) or bool(svc.decides_alone(c.account, c.prop)))},
    }


def _private(prop) -> bool:
    from . import privacy as pv

    return pv.is_private(prop)


def _linked(c: Ctx) -> dict:
    """The investment or loan on the same property, only if this person may see it."""
    from apps.departments.finance import family_debt as fd
    from apps.departments.finance import investments as inv_s
    from apps.departments.finance.models import Investment, Loan

    p, out = c.project, {"investment": None, "loan": None}
    if p.investment_id and (inv := Investment.objects.select_related("entity").filter(id=p.investment_id).first()) is not None:
        r = inv_s.rights(c.account, inv)
        if r["see"]:
            out["investment"] = {"id": str(inv.id), "name": inv.name, "currency": inv.currency, "amount": str(inv.capital) if r["amounts"] else None}
    if p.loan_id and (loan := Loan.objects.select_related("entity").filter(id=p.loan_id).first()) is not None and fd.may_see(c.account, loan.entity):
        out["loan"] = {"id": str(loan.id), "reference": loan.reference, "currency": loan.entity.primary_currency, "amount": str(loan.principal)}
    return out


def _limit_request(c: Ctx):
    from apps.departments.places.models import PlaceRequest

    row = PlaceRequest.objects.filter(target_type=b.LIMIT_TYPE, target_id=c.project.id, kind="build_limit", status__in=pr.OPEN).first()
    return pr.brief(row, c.account) if row is not None else None


def project_dict(account, prop, project, rights=None) -> dict:
    rt = rights or b.rights(account, prop, project)
    c = Ctx(account, prop, project, rt)
    part = project.component if project.component_id and not project.component.is_archived else None
    open_ = not c.frozen and rt.edit
    d = {
        "id": str(project.id), "name": project.name, "status": project.status, "status_label": project.get_status_display(), "currency": project.currency,
        "component": {"id": str(part.id), "name": part.name} if part is not None else None, "starts_on": project.starts_on, "ends_on": project.ends_on,
        "notes": project.notes, "limit": _s(project.limit) if rt.plan else None, "linked": bool(project.investment_id or project.loan_id),
        "figures": _figures(c, c.stages, c.costs), "stages": [_stage(c, s) for s in c.stages],
        "history": project.history if rt.plan else [], "limit_request": _limit_request(c) if rt.plan else None,
        **(_linked(c) if rt.paid else {"investment": None, "loan": None}),
        "can": {"edit": open_, "add_stage": open_ and project.status not in (BuildProject.Status.DONE, BuildProject.Status.STOPPED),
                "set_limit": open_ and rt.plan, "raise_limit": open_ and rt.owner, "link": not c.frozen and rt.paid,
                "statuses": sorted(b.PROJECT_STATES.get(project.status, set())) if open_ else []},
        "pay_accounts": _pay_accounts(c) if c.recordable else [],
        "created_at": project.created_at,
    }
    return d


def _pay_accounts(c: Ctx) -> list:
    from apps.departments.finance import area_money
    from apps.departments.finance.area_money import book_for

    book = book_for(c.prop)[0]
    return [a for a in area_money._accounts_to_use(c.account, book) if a["currency"] == c.project.currency] if book is not None else []


# --- the list ----------------------------------------------------------------------------------------------------------------------


def listing(account, prop, acts, params, looking=False) -> tuple[dict, int]:
    rows = [x for x in prop.building_projects.select_related("component") if (LOOKING if looking else b.rights(account, prop, x)).see]
    if params.get("status"):
        rows = [x for x in rows if x.status == params["status"]]
    if params.get("component"):
        rows = [x for x in rows if str(x.component_id) == params["component"]]
    total = len(rows)
    try:
        page = max(1, int(params.get("page") or 1))
    except (TypeError, ValueError):
        page = 1
    whole = LOOKING if looking else b.rights(account, prop)
    show = rows[(page - 1) * PAGE: page * PAGE]
    can_add = not looking and not _frozen(prop) and ("edit" in acts or any("edit" in a for a in pa.part_rights(account, prop, given_only=True).values()))
    return {
        "projects": [project_dict(account, prop, x, LOOKING if looking else None) for x in show], "page": page, "page_size": PAGE, "total": total,
        "currency": prop.currency, "default_limit": str(prop.maintenance_limit) if whole.plan else None,
        "spent": bm.spent(prop) if whole.paid else None,
        "can": {"add": can_add, "set_limit": can_add and whole.owner, "link": whole.paid},
    }, total


# --- the views ---------------------------------------------------------------------------------------------------------------------


def _data(request) -> dict:
    return dict(request.data) if hasattr(request.data, "items") else {}


def _project(account, prop, project, code=status.HTTP_200_OK, **extra):
    project.refresh_from_db()
    return Response({**project_dict(account, prop, project), **extra}, status=code)


class BuildingView(APIView):
    """GET ?status=&component=&page=: {projects, page, page_size, total, currency, default_limit, spent, can}, 10 a page, X-Total-Count.
    POST {name, component_id?, limit?, starts_on?, ends_on?, notes?}: 201 the project."""

    def get(self, request, property_id):
        prop, acts = _get(request, property_id, look=True)
        looking = "basic" not in svc.actions_for(request.user, prop)
        body, total = listing(request.user, prop, acts, request.query_params, looking)
        response = Response(body)
        response["X-Total-Count"] = str(total)
        return response

    def post(self, request, property_id):
        prop, _ = _get(request, property_id)
        project = b.create_project(account=request.user, prop=prop, d=_data(request))
        return _project(request.user, prop, project, status.HTTP_201_CREATED)


class ProjectView(APIView):
    """GET; PATCH {name?, notes?, starts_on?, ends_on?, status?, limit?, investment_id?, loan_id?}. A lower limit is set at once; a higher one on a
    family property opens a request for one other adult and the answer says so in `limit_request`."""

    def get(self, request, property_id, project_id):
        prop, _ = _get(request, property_id, look=True)
        looking = "basic" not in svc.actions_for(request.user, prop)
        project = b.find_project(prop, project_id)
        rt = LOOKING if looking else b.rights(request.user, prop, project)
        if not rt.see:
            raise b.PermissionDeniedError("Not found.")
        return Response(project_dict(request.user, prop, project, rt))

    def patch(self, request, property_id, project_id):
        prop, _ = _get(request, property_id)
        project, _ = b.update_project(account=request.user, prop=prop, project=b.find_project(prop, project_id), d=_data(request))
        return _project(request.user, prop, project)


class StagesView(APIView):
    """POST {name, budget?, contractor_id?, starts_on?, ends_on?, notes?, position?}: 201 the project."""

    def post(self, request, property_id, project_id):
        prop, _ = _get(request, property_id)
        project = b.find_project(prop, project_id)
        stage = b.add_stage(account=request.user, prop=prop, project=project, d=_data(request))
        return _project(request.user, prop, project, status.HTTP_201_CREATED, this={"stage_id": str(stage.id)})


class StageView(APIView):
    """PATCH {name?, budget?, contractor_id?, starts_on?, ends_on?, notes?, position?, status?}."""

    def patch(self, request, property_id, stage_id):
        prop, _ = _get(request, property_id)
        stage = b.find_stage(prop, stage_id)
        b.update_stage(account=request.user, prop=prop, stage=stage, d=_data(request))
        return _project(request.user, prop, stage.project)


class CostsView(APIView):
    """POST {what, amount, contractor_id?, contractor_name?, document_id?}: 201 the project; `this.cost_id` is the new cost, agreed at once or
    `waiting` for one other adult (its `request` says who is asked)."""

    def post(self, request, property_id, stage_id):
        prop, _ = _get(request, property_id)
        stage = b.find_stage(prop, stage_id)
        cost = b.propose_cost(account=request.user, prop=prop, stage=stage, d=_data(request))
        return _project(request.user, prop, stage.project, status.HTTP_201_CREATED, this={"cost_id": str(cost.id)})


class CostView(APIView):
    """POST withdraw/ ; close/ ; pay/ {amount, date?, account_id?, note?} (pays at once with the money access, else asks)."""

    @charged
    def post(self, request, property_id, cost_id, action):
        prop, _ = _get(request, property_id)
        cost = b.find_cost(prop, cost_id)
        d = _data(request)
        if action == "withdraw":
            b.withdraw_cost(account=request.user, prop=prop, cost=cost)
        elif action == "close":
            b.close_cost(account=request.user, prop=prop, cost=cost)
        elif action == "pay":
            pay = bm.pay_cost(account=request.user, prop=prop, cost=cost, d=d)
            return _project(request.user, prop, cost.stage.project, status.HTTP_201_CREATED, this={"payment_id": str(pay.id)})
        else:
            raise ValidationPlatformError("Unknown action.")
        return _project(request.user, prop, cost.stage.project)


class PaymentView(APIView):
    """POST pay/ {account_id, date?} (answers an asked payment); decline/ {reason}; withdraw/ (the asker); undo/ {reason}."""

    @charged
    def post(self, request, property_id, payment_id, action):
        prop, _ = _get(request, property_id)
        payment = b.find_payment(prop, payment_id)
        d = _data(request)
        if action == "pay":
            bm.pay_asked(account=request.user, prop=prop, payment=payment, d=d)
        elif action == "decline":
            bm.decline_payment(account=request.user, prop=prop, payment=payment, reason=d.get("reason"))
        elif action == "withdraw":
            bm.withdraw_payment(account=request.user, prop=prop, payment=payment)
        elif action == "undo":
            bm.undo_payment(account=request.user, prop=prop, payment=payment, reason=d.get("reason"))
        else:
            raise ValidationPlatformError("Unknown action.")
        return _project(request.user, prop, payment.cost.stage.project)
