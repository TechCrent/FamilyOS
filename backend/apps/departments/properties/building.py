"""Building work: projects, stages, agreed costs (this file) and the payments made against them (building_money.py).

Every payment is made against a cost that was agreed first, so the limit can't be walked around:
  - a family property: once the WHOLE PROJECT's costs (waiting, agreed and closed ones, plus the new one) come to more than its limit,
    each new cost waits for one other adult (a place request of kind "build_cost"); until then they are agreed at once. Splitting a job
    over stages or contractors changes nothing, and raising the limit once, with one yes, covers what comes after.
  - a private property: the owner (or guardian, or caretaker) agrees alone and nobody is asked.
  - nobody who proposes ever answers: one person, one voice (`people.same`), the contractor's own login included. A family with no
    other adult, or only the console holder, agrees at once rather than waiting for ever.
Raising a project's limit later needs the same one other adult (kind "build_limit"); lowering it is free."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from apps.departments.places import people
from apps.departments.places import requests as pr
from apps.departments.places.models import PlaceRequest
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.platform.common.text import money_text

from . import part_access as pa
from . import parts
from . import privacy as pv
from . import services as svc
from .models import Contractor
from .models_building import BuildCost, BuildPayment, BuildProject, BuildStage

PS, SS, CS, PAY = BuildProject.Status, BuildStage.Status, BuildCost.Status, BuildPayment.Status
COST_TYPE, LIMIT_TYPE = "property_cost", "property_build"
COUNTED_FOR_LIMIT = (CS.WAITING, CS.AGREED, CS.CLOSED)
PROJECT_STATES = {PS.PLANNED: {PS.GOING, PS.STOPPED}, PS.GOING: {PS.DONE, PS.STOPPED}, PS.STOPPED: {PS.GOING}, PS.DONE: {PS.GOING}}
MOST_PROJECTS = 200
ZERO = Decimal("0.00")


# --- who may do what -------------------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Rights:
    see: bool  # the project and its stages, with no money in them
    edit: bool  # plan it, add stages, propose costs
    plan: bool  # the budgets, limit and agreed costs
    paid: bool  # what has been paid, and the payments
    pay: bool  # may make or answer a payment (never the console)
    owner: bool  # the owner's authority: sets and raises the limit


def may_plan(account, prop, part=None) -> bool:
    """May this person plan building work here? Someone whose only right is that their business runs the part may not: the work, its
    budget and its costs are the owner's side's."""
    acts = svc.actions_for(account, prop)
    return "edit" in acts or bool(part) and "parts" in acts and "edit" in pa.part_rights(account, prop, given_only=True).get(str(part), ())


def _require_plan(account, prop, part=None) -> None:
    svc.require(account, prop, "edit", part)
    _need(may_plan(account, prop, part), "The owner's side plans building work.")


def rights(account, prop, project=None) -> Rights:
    acts = svc.actions_for(account, prop)
    part = project.component_id if project is not None else None
    on = svc.actions_on(account, prop, part)
    money, plans = bool({"owner", "finance"} & acts), may_plan(account, prop, part)
    return Rights(see="view" in on, edit=plans, plan=plans or money, paid=money,
                  pay=money and not people.is_console(account), owner="owner" in acts)


def _need(ok, said) -> None:
    if not ok:
        raise PermissionDeniedError(said)


def _text(value, what, *, required=False, limit=255) -> str:
    text = " ".join(str(value or "").split()) if limit <= 255 else str(value or "").strip()
    if required and not text:
        raise ValidationPlatformError(f"Give {what}.")
    if len(text) > limit:
        raise ValidationPlatformError(f"The {what} is too long.")
    return text


def tell(prop, accounts, title) -> None:
    """A notice that opens the property, only to people who may know the property is there."""
    ok = [a for a in accounts if a is not None and "basic" in svc.actions_for(a, prop)]
    svc._notify(ok, prop, title)


# --- finding things ------------------------------------------------------------------------------------------------------------


def find_project(prop, project_id) -> BuildProject:
    row = prop.building_projects.filter(id=project_id).first() if svc._uuid(project_id) else None
    if row is None:
        raise PermissionDeniedError("Not found.")
    return row


def find_stage(prop, stage_id) -> BuildStage:
    row = BuildStage.objects.filter(id=stage_id, project__property=prop).select_related("project").first() if svc._uuid(stage_id) else None
    if row is None:
        raise PermissionDeniedError("Not found.")
    return row


def find_cost(prop, cost_id) -> BuildCost:
    row = BuildCost.objects.filter(id=cost_id, stage__project__property=prop).select_related("stage__project", "contractor").first() \
        if svc._uuid(cost_id) else None
    if row is None:
        raise PermissionDeniedError("Not found.")
    return row


def find_payment(prop, payment_id) -> BuildPayment:
    row = BuildPayment.objects.filter(id=payment_id, cost__stage__project__property=prop).select_related("cost__stage__project").first() \
        if svc._uuid(payment_id) else None
    if row is None:
        raise PermissionDeniedError("Not found.")
    return row


def _event(prop, account, action, note="") -> None:
    """The property's history. It is read by everyone who may see the property, so it never holds an amount or a contractor's name."""
    svc._event(prop, account, f"building_{action}", note)


def _history(project, account, action, note="") -> None:
    project.history = [*project.history, {"at": timezone.now().isoformat(), "by": people.who(account), "action": action, "note": note}]


def _lock_project(project_id) -> BuildProject:
    return BuildProject.objects.select_for_update(of=("self",)).select_related("property").get(pk=project_id)


def _lock_stage(stage_id) -> BuildStage:
    return BuildStage.objects.select_for_update(of=("self",)).get(pk=stage_id)


# --- projects ------------------------------------------------------------------------------------------------------------------


def _day(value, what):
    return svc._date(value, what, required=False)


def _order(starts, ends) -> None:
    if starts and ends and ends < starts:
        raise ValidationPlatformError("It can't end before it starts.")


def _limit(value, what="limit"):
    return svc._money(value, what, allow_zero=True)


@transaction.atomic
def create_project(*, account, prop, d: dict) -> BuildProject:
    part = svc._component(prop, d.get("component_id"))
    _require_plan(account, prop, part.id if part else None)
    svc._not_frozen(prop, "record")
    name = _text(d.get("name"), "the project's name", required=True)
    if prop.building_projects.count() >= MOST_PROJECTS:
        raise ValidationPlatformError(f"A property can have up to {MOST_PROJECTS} building projects.")
    limit = wanted = prop.maintenance_limit
    if d.get("limit") not in (None, ""):
        _need(rights(account, prop).owner, "Only the owner's authority sets the limit. Leave it empty to use the property's own limit.")
        wanted = _limit(d["limit"])
        limit = min(limit, wanted)
    starts, ends = _day(d.get("starts_on"), "start date"), _day(d.get("ends_on"), "end date")
    _order(starts, ends)
    project = BuildProject(property=prop, component=part, name=name, currency=prop.currency, limit=limit, starts_on=starts, ends_on=ends,
                           notes=_text(d.get("notes"), "notes", limit=5000), created_by=account)
    _history(project, account, "created")
    project.save()
    if wanted > limit:  # above the property's own limit is a raise like any other: a new project is no way round the second yes
        _set_limit(account, prop, project, wanted)
        project.save()
    _event(prop, account, "project_added", project.name)
    if not pv.is_private(prop):  # a second project has a limit of its own, so the others who run the place hear of it
        tell(prop, [a for a in svc._owners(prop) if not people.same(a, account)], f"New building work on {prop.name}: {project.name}")
    return project


def _change_status(prop, project, account, new) -> None:
    if new == project.status:
        return
    if new not in PROJECT_STATES.get(project.status, set()):
        raise ValidationPlatformError(f"It can't go from {project.get_status_display().lower()} to {BuildProject.Status(new).label.lower()}.")
    if new in (PS.DONE, PS.STOPPED):
        if BuildCost.objects.filter(stage__project=project, status=CS.WAITING).exists():
            raise ValidationPlatformError("A cost is still waiting for a yes. Wait for it, or take it back first.")
        if BuildPayment.objects.filter(cost__stage__project=project, status=PAY.ASKED).exists():
            raise ValidationPlatformError("A payment is still waiting to be paid. Pay it or turn it down first.")
    old = project.status
    project.status = new
    _history(project, account, "status", f"{old} -> {new}")
    _event(prop, account, "project_status", f"{project.name}: {old} -> {new}")


@transaction.atomic
def update_project(*, account, prop, project, d: dict) -> tuple[BuildProject, PlaceRequest | None]:
    """Plan it again. Returns the project and, when a higher limit needed one other adult, the request that was opened for it."""
    if d.get("limit") not in (None, ""):  # a waiting limit request is locked before the project, as when it is answered
        for req in PlaceRequest.objects.filter(target_type=LIMIT_TYPE, target_id=project.id, kind="build_limit", status__in=pr.OPEN):
            pr._locked(req.id, req.family_group)
    project = _lock_project(project.id)
    _require_plan(account, prop, project.component_id)
    svc._not_frozen(prop, "record")
    asked = None
    if "name" in d:
        project.name = _text(d["name"], "the project's name", required=True)
    if "notes" in d:
        project.notes = _text(d["notes"], "notes", limit=5000)
    if "starts_on" in d:
        project.starts_on = _day(d["starts_on"], "start date")
    if "ends_on" in d:
        project.ends_on = _day(d["ends_on"], "end date")
    _order(project.starts_on, project.ends_on)
    if d.get("status") not in (None, "", project.status):
        if d["status"] not in PS.values:
            raise ValidationPlatformError("Choose planned, being built, stopped or finished.")
        _change_status(prop, project, account, d["status"])
    if d.get("limit") not in (None, ""):
        asked = _set_limit(account, prop, project, _limit(d["limit"]))
    if "investment_id" in d or "loan_id" in d:
        _link(account, prop, project, d)
    project.save()
    _event(prop, account, "project_changed", project.name)
    return project, asked


def _set_limit(account, prop, project, new) -> PlaceRequest | None:
    if new == project.limit:
        return None
    if new < project.limit:  # lowering only tightens: anyone who plans it may, and a higher one still waiting is dropped
        for req in PlaceRequest.objects.filter(target_type=LIMIT_TYPE, target_id=project.id, kind="build_limit", status__in=pr.OPEN):
            pr.finish(req, PlaceRequest.Status.WITHDRAWN, "withdraw", "The limit was lowered instead.")
        _history(project, account, "limit_lowered")
        project.limit = new
        return None
    _need(rights(account, prop).owner, "Only the owner's authority raises the limit.")
    if pv.is_private(prop):
        _need(svc.decides_alone(account, prop), "Only the owner, or whoever looks after it for them, raises the limit.")
        _history(project, account, "limit_raised", "owner alone")
        project.limit = new
        return None
    approvers = limit_approvers(prop, account)
    if not approvers:  # nobody else can answer: it is the one adult's own call, kept in the history
        _history(project, account, "limit_raised", "nobody else could answer")
        project.limit = new
        return None
    summary = (f"{prop.name}: {project.name}. The limit for the whole project would go from {money_text(project.currency, project.limit)} "
               f"to {money_text(project.currency, new)}. Once the project's costs come to more than the limit, each new one needs a second adult's yes.")
    return pr.open_request(actor=account, family_group=prop.family_group, kind="build_limit", target_type=LIMIT_TYPE, record_id=project.id,
                           name=f"{project.name}"[:255], approvers=approvers, title=f"Raise the building limit: {prop.name}"[:255], summary=summary,
                           details={"limit": str(new), "was": str(project.limit)}, need="any")


def _link(account, prop, project, d) -> None:
    from apps.departments.finance import family_debt as fd
    from apps.departments.finance import investments as inv_s
    from apps.departments.finance.area_money import book_for
    from apps.departments.finance.models import Investment, Loan

    _need(rights(account, prop).paid, "Only people who work on the property's money link an investment or a loan.")
    if "investment_id" in d:
        given = d["investment_id"]
        if given in (None, ""):
            project.investment_id = None
        else:
            inv = Investment.objects.select_related("entity").filter(id=given, entity__family_group=prop.family_group).first() if svc._uuid(given) else None
            if inv is None or not inv_s.rights(account, inv)["see"] or inv.kind != Investment.Kind.REAL_ESTATE or inv.property_id != prop.id:
                raise ValidationPlatformError("Choose a real estate investment of this property that you can see.")
            project.investment_id = inv.id
    if "loan_id" in d:
        given = d["loan_id"]
        if given in (None, ""):
            project.loan_id = None
        else:
            loan = Loan.objects.select_related("entity").filter(id=given, entity__family_group=prop.family_group).first() if svc._uuid(given) else None
            book = book_for(prop)[0]
            if loan is None or loan.direction != Loan.Direction.BORROWED or book is None or loan.entity_id != book.id or not fd.may_see(account, loan.entity):
                raise ValidationPlatformError("Choose a loan this property's book borrowed that you can see.")
            project.loan_id = loan.id
    _history(project, account, "linked", "investment or loan")


# --- stages --------------------------------------------------------------------------------------------------------------------


def _contractor_row(prop, given) -> Contractor | None:
    if given in (None, ""):
        return None
    row = Contractor.objects.filter(id=given, family_group=prop.family_group).first() if svc._uuid(given) else None
    if row is None or row.status != Contractor.Status.ACTIVE:
        raise ValidationPlatformError("Choose a contractor from the family's list.")
    return row


def _stage_fields(prop, stage, d) -> None:
    if "name" in d:
        stage.name = _text(d["name"], "the stage's name", required=True)
    if "budget" in d:
        stage.budget = None if d["budget"] in (None, "") else svc._money(d["budget"], "budget", allow_zero=True)
    if "contractor_id" in d:
        stage.contractor = _contractor_row(prop, d["contractor_id"])
    if "starts_on" in d:
        stage.starts_on = _day(d["starts_on"], "start date")
    if "ends_on" in d:
        stage.ends_on = _day(d["ends_on"], "end date")
    _order(stage.starts_on, stage.ends_on)
    if "notes" in d:
        stage.notes = _text(d["notes"], "notes", limit=5000)
    if "position" in d:
        try:
            stage.position = max(0, min(int(d["position"]), 1000))
        except (TypeError, ValueError, OverflowError) as exc:
            raise ValidationPlatformError("Give the position as a whole number.") from exc
    if d.get("status") not in (None, "", stage.status):
        if d["status"] not in SS.values:
            raise ValidationPlatformError("Choose not started, under way or finished.")
        stage.status = d["status"]


@transaction.atomic
def add_stage(*, account, prop, project, d: dict) -> BuildStage:
    project = _lock_project(project.id)
    _require_plan(account, prop, project.component_id)
    svc._not_frozen(prop, "record")
    if project.status in (PS.DONE, PS.STOPPED):
        raise ValidationPlatformError(f"It is {project.get_status_display().lower()}, so no stage can be added.")
    stage = BuildStage(project=project, position=project.stages.count() + 1)
    _stage_fields(prop, stage, {**d, "name": d.get("name")})
    stage.save()
    _event(prop, account, "stage_added", f"{project.name}: {stage.name}")
    return stage


@transaction.atomic
def update_stage(*, account, prop, stage, d: dict) -> BuildStage:
    project = _lock_project(stage.project_id)
    stage = _lock_stage(stage.id)
    _require_plan(account, prop, project.component_id)
    svc._not_frozen(prop, "record")
    _stage_fields(prop, stage, d)
    stage.save()
    _event(prop, account, "stage_changed", f"{project.name}: {stage.name}")
    return stage


# --- the limit ------------------------------------------------------------------------------------------------------------------


def project_total(project) -> Decimal:
    """What the whole project's costs come to: waiting, agreed and closed ones. Splitting a job over stages or contractors changes nothing."""
    rows = BuildCost.objects.filter(stage__project=project, status__in=COUNTED_FOR_LIMIT)
    return sum(rows.values_list("amount", flat=True), ZERO)


# --- costs ---------------------------------------------------------------------------------------------------------------------


def _approvers(prop, proposer, contractor_accounts) -> list:
    """Any other adult in the family; failing that, the console. Never the proposer, the contractor, or the same person under another
    account."""
    def clear(a) -> bool:
        return a is not None and not people.same(a, proposer) and not any(people.same(a, c) for c in contractor_accounts if c is not None)

    adults = [a for a in people.adults_of(prop.family_group) if clear(a)]
    if adults:
        return adults
    console = people.console_account()
    return [console] if clear(console) else []


def limit_approvers(prop, asker) -> list:
    """Who can say yes to a higher limit. Nobody on a private property: that is its owner's own decision, and nobody else's to see."""
    return [] if pv.is_private(prop) else _approvers(prop, asker, [])


def raise_still_ok(prop) -> None:
    """A yes to a higher limit counts only while the property is still a family one, and still theirs."""
    if pv.is_private(prop) or prop.is_archived or prop.status in svc.TERMINAL:
        raise ValidationPlatformError("The property has changed since this was asked, so the limit can't be raised here.")


def _paper(account, prop, given):
    from apps.departments.documents.models import Document
    from apps.platform.authz.record_visibility import can_view_record

    if given in (None, ""):
        return None
    doc = Document.objects.filter(id=given, family_group=prop.family_group, is_archived=False).first() if svc._uuid(given) else None
    if doc is None or not can_view_record(account=account, family_group=prop.family_group, object_type="Document", object_id=doc.id):
        raise ValidationPlatformError("Attach a paper you can open.")
    return doc


def _summary(prop, project, stage, cost, doc, total, limit) -> str:
    cur = project.currency
    who = cost.contractor_name or "no contractor named"
    paper = f"Paper attached: {getattr(doc, 'title', None) or 'yes'}." if doc is not None else "No paper attached."
    return (f"{prop.name}, {project.name}, stage {stage.name}. {cost.what}: {money_text(cur, cost.amount)} to {who}. The whole project's costs "
            f"would come to {money_text(cur, total)} against a limit of {money_text(cur, limit)}. {paper}")


@transaction.atomic
def propose_cost(*, account, prop, stage, d: dict) -> BuildCost:
    project = _lock_project(stage.project_id)
    stage = _lock_stage(stage.id)
    _require_plan(account, prop, project.component_id)
    svc._not_frozen(prop, "record")
    private = pv.is_private(prop)
    if private:
        _need(svc.decides_alone(account, prop), "Only the owner, or whoever looks after it for them, agrees costs on a private property.")
    if project.status in (PS.DONE, PS.STOPPED):
        raise ValidationPlatformError(f"The project is {project.get_status_display().lower()}, so no cost can be added.")
    if stage.status == SS.DONE:
        raise ValidationPlatformError("That stage is finished, so no cost can be added.")
    what = _text(d.get("what"), "what the cost is for", required=True)
    amount = svc._money(d.get("amount"), "amount")
    row = _contractor_row(prop, d.get("contractor_id"))
    name = row.name if row is not None else _text(d.get("contractor_name"), "the contractor's name")
    doc = _paper(account, prop, d.get("document_id"))
    cost = BuildCost(stage=stage, what=what, contractor=row, contractor_name=name, amount=amount, proposed_by=account,
                     document_id=doc.id if doc is not None else None)
    total = project_total(project) + amount
    over = (not private) and total > project.limit
    approvers = _approvers(prop, account, [row.account if row is not None else None]) if over else []
    if over and not approvers and _approvers(prop, account, []):  # naming them as the contractor must not take the second yes away
        raise ValidationPlatformError("The only other person who could agree this cost is its contractor. Lower it, or ask them to raise the limit.")
    cost.over_limit = over
    if not over or not approvers:
        cost.status, cost.agreed_at = CS.AGREED, timezone.now()
        cost.reason = "owner alone" if private else ("no other adult could answer" if over else "")
    cost.save()
    if cost.status == CS.AGREED:
        _event(prop, account, "cost_agreed", f"{project.name}: {stage.name}")
        return cost
    pr.open_request(actor=account, family_group=prop.family_group, kind="build_cost", target_type=COST_TYPE, record_id=cost.id,
                    name=f"{project.name}: {stage.name}"[:255], approvers=approvers, title=f"Agree a building cost: {prop.name}"[:255],
                    summary=_summary(prop, project, stage, cost, doc, total, project.limit), details={"total": str(total), "limit": str(project.limit)})
    _event(prop, account, "cost_proposed", f"{project.name}: {stage.name}")
    return cost


def _cost_answer_ok(cost, decided_by) -> None:
    if decided_by is None or people.same(decided_by, cost.proposed_by) or (
            cost.contractor is not None and cost.contractor.account is not None and people.same(decided_by, cost.contractor.account)):
        raise PermissionDeniedError("The person who proposed it, or the contractor, can't also say yes to it.")


@pr.approvers_for("build_cost", COST_TYPE)
def _cost_approvers(request) -> list:
    cost = BuildCost.objects.filter(id=request.target_id).select_related("stage__project__property", "contractor").first()
    if cost is None or request.requester is None or pv.is_private(cost.stage.project.property):
        return []
    return _approvers(cost.stage.project.property, request.requester, [cost.contractor.account if cost.contractor is not None else None])


@pr.handles("build_cost", COST_TYPE)
def _cost_answered(request, outcome, decided_by, note) -> None:
    # Lock order everywhere: the request (and its approval), then the project, then the stage, then the cost.
    project_id = BuildCost.objects.filter(id=request.target_id).values_list("stage__project_id", flat=True).first()
    cost = None
    if project_id is not None:
        project = _lock_project(project_id)
        cost = BuildCost.objects.select_for_update(of=("self",)).filter(id=request.target_id).select_related("contractor__account").first()
    if cost is None:
        if outcome == "approve":
            raise ValidationPlatformError("That cost is gone.")
        return
    prop = project.property
    if outcome == "approve":
        if cost.status != CS.WAITING:
            raise ValidationPlatformError("This cost isn't waiting for a yes any more.")
        if project.status in (PS.DONE, PS.STOPPED):
            raise ValidationPlatformError(f"The project is {project.get_status_display().lower()}, so the cost can't be agreed now.")
        _cost_answer_ok(cost, decided_by)
        _lock_stage(cost.stage_id)
        cost.status, cost.agreed_by, cost.agreed_at = CS.AGREED, decided_by, timezone.now()
        cost.save(update_fields=["status", "agreed_by", "agreed_at", "updated_at"])
        _event(prop, decided_by, "cost_agreed", f"{project.name}: {cost.stage.name}")
        tell(prop, [cost.proposed_by], f"A building cost on {prop.name} was agreed")
        return
    if cost.status != CS.WAITING:
        return
    cost.status = CS.WITHDRAWN if outcome == "withdraw" else CS.REFUSED
    cost.reason = (note or "")[:1000]
    cost.save(update_fields=["status", "reason", "updated_at"])
    _event(prop, decided_by, "cost_withdrawn" if outcome == "withdraw" else "cost_turned_down", f"{project.name}: {cost.stage.name}")


@pr.approvers_for("build_limit", LIMIT_TYPE)
def _limit_approvers(request) -> list:
    project = BuildProject.objects.filter(id=request.target_id).select_related("property").first()
    return limit_approvers(project.property, request.requester) if project is not None and request.requester is not None else []


@pr.handles("build_limit", LIMIT_TYPE)
def _limit_answered(request, outcome, decided_by, note) -> None:
    project = BuildProject.objects.filter(id=request.target_id).first()
    if project is None:
        if outcome == "approve":
            raise ValidationPlatformError("That project is gone.")
        return
    project = _lock_project(project.id)
    if outcome == "approve":
        if decided_by is None or people.same(decided_by, request.requester):
            raise PermissionDeniedError("The person who asked can't also say yes.")
        raise_still_ok(project.property)
        if request.requester is None or "owner" not in svc.actions_for(request.requester, project.property):
            raise ValidationPlatformError("The person who asked can't change this limit any more.")
        project.limit = Decimal((request.details or {}).get("limit"))
        _history(project, decided_by, "limit_raised", "agreed by another adult")
        project.save(update_fields=["limit", "history", "updated_at"])
        _event(project.property, decided_by, "limit_raised", project.name)
        tell(project.property, [request.requester], f"The building limit on {project.property.name} was raised")


def family_note(prop) -> str:
    """For the request to make a private property a family one: the limits of its building work were its owner's own choice until now."""
    going = prop.building_projects.exclude(status__in=[PS.DONE, PS.STOPPED]).order_by("created_at")[:10]
    return "".join(f"\nBuilding work “{x.name}” has a limit of {money_text(x.currency, x.limit)}." for x in going)


def call_off(prop, why: str) -> None:
    """The property goes private: what the family was asked about its building work (costs, higher limits) is called off."""
    costs = BuildCost.objects.filter(stage__project__property=prop).values("id")
    for req in [*PlaceRequest.objects.filter(target_type=LIMIT_TYPE, target_id__in=prop.building_projects.values("id"), status__in=pr.OPEN),
                *PlaceRequest.objects.filter(target_type=COST_TYPE, target_id__in=costs, status__in=pr.OPEN)]:
        pr.finish(req, PlaceRequest.Status.WITHDRAWN, "withdraw", why)


def live_request(cost):
    return PlaceRequest.objects.filter(target_type=COST_TYPE, target_id=cost.id, kind="build_cost", status__in=pr.OPEN).first()


@transaction.atomic
def withdraw_cost(*, account, prop, cost) -> BuildCost:
    """The one who proposed it (or the owner's authority) takes it back: while it waits, or once agreed, if nothing was paid or asked."""
    first = live_request(cost)
    if first is not None:
        pr._locked(first.id, first.family_group)  # the request and its approval before the project, as when it is answered
    project = _lock_project(cost.stage.project_id)
    cost = BuildCost.objects.select_for_update(of=("self",)).get(pk=cost.pk)
    rt = rights(account, prop, project)
    _need(rt.edit, "You don't have 'edit' access to this property.")
    svc._not_frozen(prop, "record")
    _need(people.same(account, cost.proposed_by) or rt.owner, "Only the person who proposed it, or the owner's authority, takes it back.")
    if cost.status == CS.WAITING:
        req = live_request(cost)
        if req is not None:
            pr.finish(req, PlaceRequest.Status.WITHDRAWN, "withdraw", "Taken back by the person who proposed it.")
            cost.refresh_from_db()
        if cost.status == CS.WAITING:
            cost.status = CS.WITHDRAWN
            cost.save(update_fields=["status", "updated_at"])
        return cost
    if cost.status != CS.AGREED:
        raise ValidationPlatformError("It can't be taken back now.")
    if any(p.status in (PAY.ASKED, PAY.PAID) for p in cost.payments.all()):
        raise ValidationPlatformError("Money was paid or asked for on it. Undo that first, or close the cost.")
    cost.status = CS.WITHDRAWN
    cost.reason = "Taken back."
    cost.save(update_fields=["status", "reason", "updated_at"])
    _event(prop, account, "cost_withdrawn", f"{project.name}: {cost.stage.name}")
    return cost


@transaction.atomic
def close_cost(*, account, prop, cost) -> BuildCost:
    """Nothing more will be paid on it. Its agreed amount still counts towards the limit."""
    project = _lock_project(cost.stage.project_id)
    cost = BuildCost.objects.select_for_update(of=("self",)).get(pk=cost.pk)
    _require_plan(account, prop, project.component_id)
    svc._not_frozen(prop, "record")
    if cost.status != CS.AGREED:
        raise ValidationPlatformError("Only an agreed cost can be closed." if cost.status != CS.WAITING else "Wait for the yes first, or take it back.")
    if cost.payments.filter(status=PAY.ASKED).exists():
        raise ValidationPlatformError("A payment is waiting to be paid. Answer it first.")
    cost.status = CS.CLOSED
    cost.save(update_fields=["status", "updated_at"])
    _event(prop, account, "cost_closed", f"{project.name}: {cost.stage.name}")
    return cost


# --- what still holds a part ---------------------------------------------------------------------------------------------------


@parts.holds
def _holds(prop, ids) -> list[str]:
    projects = prop.building_projects.filter(status__in=[PS.PLANNED, PS.GOING])
    asked = BuildPayment.objects.filter(status=PAY.ASKED, cost__stage__project__property=prop)
    if ids is not None:
        projects, asked = projects.filter(component_id__in=ids), asked.filter(cost__stage__project__component_id__in=ids)
    out = []
    if projects.exists():
        out.append("Building work is planned or going on there. Finish or stop it first.")
    if asked.exists():
        out.append("A payment for building work is waiting to be paid.")
    return out
