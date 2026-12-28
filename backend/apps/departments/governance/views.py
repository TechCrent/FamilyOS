from django.utils import timezone
from django.utils.dateparse import parse_date, parse_datetime
from apps.platform.common.api.filters import person_ids
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.platform.common.api.family_context import resolve_family_group
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.platform.identity.models import Person

from . import services
from .models import Appointment, GovernanceBody, GovernanceEvent, Instrument, InstrumentVersion, Office, OfficeDelegation


def _data(request) -> dict:
    return request.data.dict() if hasattr(request.data, "dict") else dict(request.data)


def _date(value, label):
    if value in (None, ""):
        return None
    parsed = parse_date(str(value))
    if parsed is None:
        raise ValidationPlatformError(f"{label} must be a date (YYYY-MM-DD).")
    return parsed


def _person(person_id):
    person = Person.objects.filter(id=person_id).first() if person_id else None
    if person is None:
        raise ValidationPlatformError("Person not found.")
    return person


def _name(person):
    return person.preferred_name or person.legal_name


def _get(model, ctx, obj_id, visible):
    try:
        obj = model.objects.get(id=obj_id, family_group=ctx.family_group)
    except (model.DoesNotExist, ValueError) as exc:
        raise PermissionDeniedError("Not found.") from exc
    if not visible(obj):
        raise PermissionDeniedError("Not found.")
    return obj


def _membership(m) -> dict:
    return {
        "id": str(m.id), "person_id": str(m.person_id), "name": _name(m.person), "role": m.role,
        "has_vote": m.has_vote, "starts_on": m.starts_on, "ends_on": m.ends_on, "basis": m.basis,
    }


def _body(b, ctx, detail=False) -> dict:
    data = {
        "id": str(b.id), "name": b.name, "kind": b.kind, "purpose": b.purpose, "jurisdiction": b.jurisdiction,
        "authority": b.authority, "operating_rules": b.operating_rules,
        "parent_id": str(b.parent_id) if b.parent_id else None, "visibility": b.visibility, "status": b.status,
        "established_on": b.established_on, "dissolved_on": b.dissolved_on,
    }
    if detail:
        data["members"] = [_membership(m) for m in services.current_members(b)]
    return data


def _appointment(a) -> dict:
    return {
        "id": str(a.id), "person_id": str(a.person_id), "name": _name(a.person), "kind": a.kind, "status": a.status,
        "current": services.is_current(a), "starts_on": a.starts_on, "ends_on": a.ends_on, "ended_on": a.ended_on,
        "end_reason": a.end_reason, "basis": a.basis,
    }


def _office(o, detail=False) -> dict:
    data = {
        "id": str(o.id), "title": o.title, "body_id": str(o.body_id) if o.body_id else None,
        "description": o.description, "jurisdiction": o.jurisdiction, "responsibilities": o.responsibilities,
        "authority": o.authority, "limitations": o.limitations, "eligibility": o.eligibility,
        "minimum_age": o.minimum_age, "selection_method": o.selection_method, "term_months": o.term_months,
        "renewable": o.renewable, "max_consecutive_terms": o.max_consecutive_terms, "seats": o.seats,
        "delegable_powers": o.delegable_powers, "status": o.status,
        "holders": [_appointment(a) for a in o.appointments.select_related("person") if services.is_current(a) or a.status == "suspended"],
    }
    if detail:
        data["history"] = [_appointment(a) for a in o.appointments.select_related("person")]
    return data


def _version(v) -> dict:
    return {
        "id": str(v.id), "number": v.number, "status": v.status, "text": v.text, "change_summary": v.change_summary,
        "effective_from": v.effective_from, "review_due": v.review_due, "approval_reference": v.approval_reference,
        "approved_by": v.approved_by.username if v.approved_by_id else None, "approved_at": v.approved_at,
        "decision_reason": v.decision_reason, "author": v.author.username, "created_at": v.created_at,
    }


def _instrument(i, ctx, detail=False) -> dict:
    current = i.versions.filter(status=InstrumentVersion.Status.IN_FORCE).first()
    data = {
        "id": str(i.id), "kind": i.kind, "title": i.title, "body_id": str(i.body_id) if i.body_id else None,
        "precedence": i.precedence, "visibility": i.visibility, "status": i.status, "status_reason": i.status_reason,
        "amendment_procedure": i.amendment_procedure,
        "current_version": _version(current) if current else None,
    }
    if detail:
        data["versions"] = [_version(v) for v in i.versions.select_related("author", "approved_by") if services.can_see_version(ctx, v)]
    return data


class MyPermissionsView(APIView):
    def get(self, request):
        ctx = services.Ctx(request.user, resolve_family_group(request))
        return Response({"administer": ctx.admin, "approve_instruments": ctx.approver})


class BodyListCreateView(APIView):
    def get(self, request):
        ctx = services.Ctx(request.user, resolve_family_group(request))
        bodies = GovernanceBody.objects.filter(family_group=ctx.family_group)
        return Response([_body(b, ctx) for b in bodies if services.can_see_body(ctx, b)])

    def post(self, request):
        family = resolve_family_group(request)
        data = _data(request)
        parent = None
        if data.get("parent_id"):
            parent = GovernanceBody.objects.filter(id=data["parent_id"], family_group=family).first()
            if parent is None:
                raise ValidationPlatformError("Parent body not found.")
        data["established_on"] = _date(data.get("established_on"), "established_on")
        body = services.create_body(account=request.user, family_group=family, data=data, parent=parent)
        return Response(_body(body, None, True), status=status.HTTP_201_CREATED)


class BodyDetailView(APIView):
    def get(self, request, body_id):
        ctx = services.Ctx(request.user, resolve_family_group(request))
        body = _get(GovernanceBody, ctx, body_id, lambda b: services.can_see_body(ctx, b))
        return Response(_body(body, ctx, True))

    def patch(self, request, body_id):
        ctx = services.Ctx(request.user, resolve_family_group(request))
        body = _get(GovernanceBody, ctx, body_id, lambda b: services.can_see_body(ctx, b))
        data = _data(request)
        if "established_on" in data:
            data["established_on"] = _date(data["established_on"], "established_on")
        return Response(_body(services.update_body(account=request.user, body=body, data=data), ctx, True))


class BodyDissolveView(APIView):
    def post(self, request, body_id):
        ctx = services.Ctx(request.user, resolve_family_group(request))
        body = _get(GovernanceBody, ctx, body_id, lambda b: services.can_see_body(ctx, b))
        body = services.dissolve_body(account=request.user, body=body, reason=request.data.get("reason") or "")
        return Response(_body(body, ctx))


class BodyMemberView(APIView):
    def post(self, request, body_id):
        ctx = services.Ctx(request.user, resolve_family_group(request))
        body = _get(GovernanceBody, ctx, body_id, lambda b: services.can_see_body(ctx, b))
        m = services.add_body_member(
            account=request.user, body=body, person=_person(request.data.get("person_id")),
            role=request.data.get("role") or "voting_member",
            starts_on=_date(request.data.get("starts_on"), "starts_on"), ends_on=_date(request.data.get("ends_on"), "ends_on"),
            basis=request.data.get("basis") or "",
        )
        return Response(_membership(m), status=status.HTTP_201_CREATED)


class BodyMemberEndView(APIView):
    def post(self, request, body_id, membership_id):
        ctx = services.Ctx(request.user, resolve_family_group(request))
        body = _get(GovernanceBody, ctx, body_id, lambda b: services.can_see_body(ctx, b))
        membership = body.memberships.filter(id=membership_id).first()
        if membership is None:
            raise ValidationPlatformError("Membership not found.")
        services.end_body_membership(account=request.user, membership=membership, reason=request.data.get("reason") or "")
        return Response(status=status.HTTP_204_NO_CONTENT)


class OfficeListCreateView(APIView):
    def get(self, request):
        ctx = services.Ctx(request.user, resolve_family_group(request))
        offices = Office.objects.filter(family_group=ctx.family_group).select_related("body")
        people = person_ids(request.query_params)  # who holds it
        if people is not None:
            offices = [o for o in offices if any(
                (services.is_current(a) or a.status == "suspended") and str(a.person_id) in people for a in o.appointments.all()
            )]
        return Response([_office(o) for o in offices if services.can_see_body(ctx, o.body)])

    def post(self, request):
        family = resolve_family_group(request)
        data = _data(request)
        body = None
        if data.get("body_id"):
            body = GovernanceBody.objects.filter(id=data["body_id"], family_group=family).first()
            if body is None:
                raise ValidationPlatformError("Body not found.")
        office = services.create_office(account=request.user, family_group=family, data=data, body=body)
        return Response(_office(office), status=status.HTTP_201_CREATED)


class OfficeDetailView(APIView):
    def get(self, request, office_id):
        ctx = services.Ctx(request.user, resolve_family_group(request))
        office = _get(Office, ctx, office_id, lambda o: services.can_see_body(ctx, o.body))
        return Response(_office(office, detail=True))


class AppointView(APIView):
    def post(self, request, office_id):
        ctx = services.Ctx(request.user, resolve_family_group(request))
        office = _get(Office, ctx, office_id, lambda o: services.can_see_body(ctx, o.body))
        from apps.platform.authn.policy import require_console_step_up

        require_console_step_up(request, "appoint someone to an office")
        a = services.appoint(
            account=request.user, office=office, person=_person(request.data.get("person_id")),
            kind=request.data.get("kind") or "substantive", basis=request.data.get("basis") or "",
            starts_on=_date(request.data.get("starts_on"), "starts_on"), ends_on=_date(request.data.get("ends_on"), "ends_on"),
        )
        return Response(_appointment(a), status=status.HTTP_201_CREATED)


def _appointment_for(request, appointment_id):
    ctx = services.Ctx(request.user, resolve_family_group(request))
    a = Appointment.objects.select_related("office", "office__body", "person").filter(
        id=appointment_id, office__family_group=ctx.family_group
    ).first()
    if a is None or not services.can_see_body(ctx, a.office.body):
        raise PermissionDeniedError("Not found.")
    return a


class AppointmentEndView(APIView):
    def post(self, request, appointment_id):
        a = _appointment_for(request, appointment_id)
        a = services.end_appointment(account=request.user, appointment=a, how=request.data.get("how") or "", reason=request.data.get("reason") or "")
        return Response(_appointment(a))


class AppointmentSuspendView(APIView):
    suspended = True

    def post(self, request, appointment_id):
        a = _appointment_for(request, appointment_id)
        a = services.set_suspended(account=request.user, appointment=a, suspended=self.suspended, reason=request.data.get("reason") or "")
        return Response(_appointment(a))


class AppointmentReinstateView(AppointmentSuspendView):
    suspended = False


class DelegateView(APIView):
    def post(self, request, appointment_id):
        a = _appointment_for(request, appointment_id)
        expires = request.data.get("expires_at")
        link = services.delegate_power(
            account=request.user, appointment=a, recipient=_person(request.data.get("recipient_person_id")),
            powers=request.data.get("powers") or [], purpose=request.data.get("purpose") or "",
            expires_at=parse_datetime(expires) if expires else None,
        )
        d = link.delegation
        return Response(
            {"id": str(link.id), "delegation_id": str(d.id), "status": d.status, "expires_at": d.expires_at,
             "powers": [s.permitted_actions for s in d.scopes.all()][0]},
            status=status.HTTP_201_CREATED,
        )


class DelegationRevokeView(APIView):
    def post(self, request, link_id):
        family = resolve_family_group(request)
        link = OfficeDelegation.objects.select_related("appointment__office", "delegation").filter(
            id=link_id, appointment__office__family_group=family
        ).first()
        if link is None:
            raise PermissionDeniedError("Not found.")
        services.revoke_office_delegation(account=request.user, link=link, reason=request.data.get("reason") or "")
        return Response(status=status.HTTP_204_NO_CONTENT)


class InstrumentListCreateView(APIView):
    def get(self, request):
        ctx = services.Ctx(request.user, resolve_family_group(request))
        items = Instrument.objects.filter(family_group=ctx.family_group).select_related("body")
        return Response([_instrument(i, ctx) for i in items if services.can_see_instrument(ctx, i)])

    def post(self, request):
        family = resolve_family_group(request)
        data = _data(request)
        body = None
        if data.get("body_id"):
            body = GovernanceBody.objects.filter(id=data["body_id"], family_group=family).first()
            if body is None:
                raise ValidationPlatformError("Body not found.")
        instrument = services.create_instrument(
            account=request.user, family_group=family, data=data, text=data.get("text") or "", body=body
        )
        ctx = services.Ctx(request.user, family)
        return Response(_instrument(instrument, ctx, True), status=status.HTTP_201_CREATED)


class InstrumentDetailView(APIView):
    def get(self, request, instrument_id):
        ctx = services.Ctx(request.user, resolve_family_group(request))
        i = _get(Instrument, ctx, instrument_id, lambda x: services.can_see_instrument(ctx, x))
        return Response(_instrument(i, ctx, True))


class InstrumentStatusView(APIView):
    def post(self, request, instrument_id):
        ctx = services.Ctx(request.user, resolve_family_group(request))
        i = _get(Instrument, ctx, instrument_id, lambda x: services.can_see_instrument(ctx, x))
        i = services.set_instrument_status(account=request.user, instrument=i, status=request.data.get("status") or "", reason=request.data.get("reason") or "")
        return Response(_instrument(i, ctx, True))


class AmendmentView(APIView):
    def post(self, request, instrument_id):
        ctx = services.Ctx(request.user, resolve_family_group(request))
        i = _get(Instrument, ctx, instrument_id, lambda x: services.can_see_instrument(ctx, x))
        v = services.draft_amendment(
            account=request.user, instrument=i, text=request.data.get("text") or "", change_summary=request.data.get("change_summary") or ""
        )
        return Response(_version(v), status=status.HTTP_201_CREATED)


class VersionActionView(APIView):
    """POST {action: edit|submit|withdraw|approve|reject, ...}"""

    def post(self, request, version_id):
        ctx = services.Ctx(request.user, resolve_family_group(request))
        v = InstrumentVersion.objects.select_related("instrument", "instrument__body").filter(
            id=version_id, instrument__family_group=ctx.family_group
        ).first()
        if v is None or not services.can_see_version(ctx, v):
            raise PermissionDeniedError("Not found.")
        action = request.data.get("action")
        data = request.data
        if action == "edit":
            v = services.edit_draft(account=request.user, version=v, text=data.get("text") or "", change_summary=data.get("change_summary"))
        elif action == "submit":
            v = services.submit_version(account=request.user, version=v)
        elif action == "withdraw":
            v = services.withdraw_version(account=request.user, version=v, reason=data.get("reason") or "")
        elif action == "approve":
            v = services.approve_version(
                account=request.user, version=v, approval_reference=data.get("approval_reference") or "",
                effective_from=_date(data.get("effective_from"), "effective_from"), review_due=_date(data.get("review_due"), "review_due"),
            )
        elif action == "reject":
            v = services.reject_version(account=request.user, version=v, reason=data.get("reason") or "")
        else:
            raise ValidationPlatformError("action must be edit, submit, withdraw, approve or reject.")
        v.refresh_from_db()
        return Response(_version(v))


class HistoryView(APIView):
    def get(self, request):
        ctx = services.Ctx(request.user, resolve_family_group(request))
        object_type, object_id = request.query_params.get("object_type"), request.query_params.get("object_id")
        model = {"GovernanceBody": GovernanceBody, "Office": Office, "Instrument": Instrument}.get(object_type or "")
        if model is None or not object_id:
            raise ValidationPlatformError("Give object_type (GovernanceBody, Office or Instrument) and object_id.")
        visible = {
            GovernanceBody: lambda b: services.can_see_body(ctx, b),
            Office: lambda o: services.can_see_body(ctx, o.body),
            Instrument: lambda i: services.can_see_instrument(ctx, i),
        }[model]
        _get(model, ctx, object_id, visible)
        events = GovernanceEvent.objects.filter(family_group=ctx.family_group, object_type=object_type, object_id=str(object_id))
        return Response(
            [{"action": e.action, "actor": e.actor.username if e.actor_id else None, "detail": e.detail, "at": e.created_at}
             for e in events.select_related("actor")]
        )


class MyAuthorityView(APIView):
    """Offices the signed-in person holds now, and powers delegated to them."""

    def get(self, request):
        family = resolve_family_group(request)
        person = request.user.person
        held = [
            a for a in Appointment.objects.filter(person=person, office__family_group=family).select_related("office")
            if services.is_current(a)
        ]
        delegated = OfficeDelegation.objects.filter(
            delegation__representative=person, delegation__status="approved", appointment__office__family_group=family
        ).select_related("appointment__office", "delegation")
        return Response(
            {
                "offices": [{"office_id": str(a.office_id), "title": a.office.title, "kind": a.kind, "ends_on": a.ends_on} for a in held],
                "delegated_powers": [
                    {"office_id": str(link.appointment.office_id), "title": link.appointment.office.title,
                     "powers": [p for s in link.delegation.scopes.all() for p in s.permitted_actions],
                     "expires_at": link.delegation.expires_at}
                    for link in delegated
                    if services.is_current(link.appointment)
                ],
            }
        )



# ---- Phase 2: proceedings ------------------------------------------------------

from django.utils.dateparse import parse_date as _pd  # noqa: E402
from django.utils.dateparse import parse_datetime as _pdt  # noqa: E402

from apps.platform.common.exceptions import PermissionDeniedError as _Denied  # noqa: E402

from . import proceedings as pr  # noqa: E402
from .models import (  # noqa: E402
    Candidate,
    Dispute,
    Election,
    IncapacityNote,
    Meeting,
    Office,
    Proposal,
    Resolution,
    SuccessionPlan,
)


def _ctx(request):
    family = resolve_family_group(request)
    return family, services.Ctx(request.user, family)


def _when(value, label):
    dt = _pdt(str(value or ""))
    if dt is None:
        raise ValidationPlatformError(f"{label} must be a date and time.")
    return dt


def _person_names(ids):
    return {str(person.id): str(person) for person in Person.objects.filter(id__in=list(ids))}


def _weight_by_person(p) -> dict:
    snap = p.rule_snapshot or {}
    if snap.get("weighted"):
        return {str(pid): int(weight) for pid, weight in (snap.get("weights") or {}).items()}
    return {str(row.person_id): row.weight for row in p.weights.all()}


def _dispute_row(d, account) -> dict:
    reviewable = pr.review_block(account, d) is None and (
        d.status == "open" or (d.status == "under_review" and d.reviewer_id == account.id)
    )
    return {
        "id": str(d.id), "status": d.status, "status_label": d.get_status_display(), "reason": d.reason,
        "raised_by": d.raised_by.username, "review_reason": d.review_reason, "can_review": reviewable,
        "note": "This is the dispute as raised. It is not a finding of personal misconduct. " + pr.NOT_BINDING,
    }


def _proposal(p, ctx) -> dict:
    me = ctx.account.person
    voted = p.vote_records.filter(person=me).first()
    can_vote = p.status == "voting" and str(me.id) in p.electorate and voted is None
    snap = p.rule_snapshot or {}
    pre_vote = p.status in ("draft", "consultation", "deferred")
    voter_ids = [str(person.id) for person in pr.voters_of(p.body)] if pre_vote or not p.electorate else list(p.electorate)
    names = _person_names(set(voter_ids) | {str(me.id)})
    weights = _weight_by_person(p)
    already = {str(pid) for pid in p.vote_records.values_list("person_id", flat=True)}
    proxy_for = []
    for principal_id, entry in (snap.get("proxies") or {}).items():
        if entry.get("proxy_id") == str(me.id) and str(principal_id) not in already:
            proxy_for.append({"person_id": str(principal_id), "person": names.get(str(principal_id)) or _person_names([principal_id]).get(str(principal_id), "")})
    mine = p.proxies.filter(principal_id=me.id).select_related("proxy").first() if pre_vote else None
    decided = p.status in ("approved", "rejected", "no_quorum")
    data = {
        "id": str(p.id), "reference": p.reference, "body": {"id": str(p.body_id), "name": p.body.name}, "title": p.title,
        "purpose": p.purpose, "background": p.background, "proposed_action": p.proposed_action,
        "financial_implications": p.financial_implications, "risks": p.risks, "proposer": p.proposer.username,
        "proposer_name": _who(p.proposer),
        "status": p.status, "status_label": p.get_status_display(), "method": p.method, "method_label": p.get_method_display(),
        "quorum_percent": p.quorum_percent, "secret_ballot": p.secret_ballot, "closes_at": p.closes_at, "opened_at": p.opened_at,
        "rule_snapshot": p.rule_snapshot, "electorate_size": len(p.electorate), "votes_cast": p.vote_records.count(),
        "result": p.result, "decided_at": p.decided_at, "status_reason": p.status_reason,
        "can_vote": can_vote, "i_voted": voted is not None, "my_choice": (voted.choice or None) if voted and not p.secret_ballot else None,
        "can_run": pr.can_run(ctx, p.body), "is_proposer": p.proposer_id == ctx.account.id,
        "conflicts": [{"person": str(c.person), "nature": c.nature, "recused": c.recused} for c in p.conflicts.select_related("person")],
        "meeting_id": str(p.meeting_id) if p.meeting_id else None,
        "resolution": None,
        "weighted": bool(snap.get("weighted")),
        "voters": [{"person_id": pid, "person": names.get(pid, pid), "weight": weights.get(pid)} for pid in voter_ids],
        "can_appoint_proxy": pre_vote and str(me.id) in set(voter_ids),
        "my_proxy": None if mine is None else {
            "person_id": str(mine.proxy_id), "person": str(mine.proxy), "starts_at": mine.starts_at, "ends_at": mine.ends_at,
        },
        "proxy_for": proxy_for,
        "outcome_disputed": p.outcome_disputed,
        "settled": decided and not p.outcome_disputed,
        "can_dispute": decided and pr._voting_member(ctx.account, p.body),
        "disputes": [_dispute_row(d, ctx.account) for d in p.disputes.select_related("raised_by")],
    }
    if not p.secret_ballot and p.status not in ("draft", "consultation", "voting"):
        data["votes"] = [
            {"person": str(v.person), "choice": v.choice, **({"proxy": True} if v.via_proxy else {})}
            for v in p.vote_records.select_related("person")
        ]
    if hasattr(p, "resolution"):
        r = p.resolution
        data["resolution"] = {"id": str(r.id), "reference": r.reference, "effective_on": r.effective_on, "review_on": r.review_on,
                              "responsible": r.responsible.username if r.responsible_id else None, "implementation": r.implementation,
                              "task_id": str(r.task_id) if r.task_id else None}
    return data


def _get_proposal(request, proposal_id):
    family, ctx = _ctx(request)
    p = Proposal.objects.select_related("body", "proposer").filter(id=proposal_id, body__family_group=family).first()
    if p is None or not services.can_see_body(ctx, p.body):
        raise _Denied("Not found.")
    return p, ctx


class MyVotesView(APIView):
    """Votes waiting for this person, for the family app's Approvals.

    Proposals open for voting where they are in the frozen electorate (or hold a proxy in force) and haven't voted.
    """

    def get(self, request):
        from django.utils import timezone as tz

        family, ctx = _ctx(request)
        from apps.platform.authz.services import has_active_membership

        me = request.user.person
        if me is None or not has_active_membership(person=me, family_group=family):
            return Response([])
        now = tz.now()

        def in_force(entry):
            start, end = pr._as_aware(entry.get("starts_at")), pr._as_aware(entry.get("ends_at"))
            return start is not None and end is not None and start <= now <= end

        rows = []
        for p in Proposal.objects.filter(body__family_group=family, status="voting").select_related("body"):
            if p.closes_at and p.closes_at <= now:
                continue
            voted = {str(x) for x in p.vote_records.values_list("person_id", flat=True)}
            own = str(me.id) in (p.electorate or []) and str(me.id) not in voted
            proxies = [pid for pid, e in ((p.rule_snapshot or {}).get("proxies") or {}).items()
                       if e.get("proxy_id") == str(me.id) and pid in (p.electorate or []) and pid not in voted and in_force(e)]
            if own or proxies:
                rows.append({"id": str(p.id), "reference": p.reference, "title": p.title, "body": p.body.name,
                             "purpose": p.purpose, "proposed_action": p.proposed_action, "closes_at": p.closes_at,
                             "secret_ballot": p.secret_ballot, "mine": own, "proxy_for": _person_names(set(proxies)) if proxies else {}})
        return Response(rows)


class ProposalListView(APIView):
    def get(self, request):
        family, ctx = _ctx(request)
        # Voting closes at its time, not at the next hourly run.
        pr.close_due(family_group=family)
        qs = Proposal.objects.filter(body__family_group=family).select_related("body", "proposer")
        params = request.query_params
        people = person_ids(params)  # who proposed it
        if people is not None:
            qs = qs.filter(proposer__person_id__in=people)
        if params.get("status"):
            qs = qs.filter(status__in=params["status"].split(","))
        return Response([_proposal(p, ctx) for p in qs if services.can_see_body(ctx, p.body)][:200])

    def post(self, request):
        family, ctx = _ctx(request)
        body = GovernanceBody.objects.filter(id=request.data.get("body_id"), family_group=family).first()
        if body is None:
            raise ValidationPlatformError("Choose a body.")
        meeting = Meeting.objects.filter(id=request.data.get("meeting_id"), body=body).first() if request.data.get("meeting_id") else None
        p = pr.create_proposal(account=request.user, body=body, data=request.data, meeting=meeting)
        return Response(_proposal(p, ctx), status=status.HTTP_201_CREATED)


class ProposalActionView(APIView):
    """{action: consult | open | vote | verify | close | withdraw | defer | declare}"""

    def post(self, request, proposal_id):
        p, ctx = _get_proposal(request, proposal_id)
        d = request.data
        action = d.get("action")
        extra = {}
        if action == "consult":
            pr.start_consultation(account=request.user, proposal=p)
        elif action == "open":
            pr.open_voting(account=request.user, proposal=p, method=d.get("method") or "simple_majority",
                           closes_at=_when(d.get("closes_at"), "closes_at"), quorum_percent=d.get("quorum_percent") or 50,
                           secret_ballot=bool(d.get("secret_ballot")),
                           abstentions_count_for_quorum=d.get("abstentions_count_for_quorum", True) not in (False, "false"),
                           weighted=d.get("weighted", False) not in (False, "false", None, "", 0))
        elif action == "vote":
            extra = pr.cast_vote(account=request.user, proposal=p, choice=d.get("choice") or "", principal_id=d.get("principal_id") or None)
        elif action == "verify":
            return Response(pr.verify_ballot(proposal=p, receipt=d.get("receipt") or ""))
        elif action == "close":
            # Only once the published closing time has passed: closing early would
            # change the rules mid-vote (rule 8, review finding).
            pr._require_run(ctx, p.body)
            if p.closes_at and p.closes_at > timezone.now():
                raise ValidationPlatformError("Voting runs until its published closing time; it also closes once everyone has voted.")
            pr.close_voting(proposal=p, actor=request.user)
        elif action in ("withdraw", "defer"):
            pr.change_status(account=request.user, proposal=p, action=action, reason=d.get("reason") or "")
        elif action == "declare":
            pr.declare_conflict(account=request.user, proposal=p, nature=d.get("nature") or "", recused=d.get("recused", True) not in (False, "false"))
        else:
            raise ValidationPlatformError("Unknown action.")
        p.refresh_from_db()
        return Response({**_proposal(p, ctx), **extra})


class ResolutionView(APIView):
    def post(self, request, resolution_id):
        family, ctx = _ctx(request)
        r = Resolution.objects.select_related("proposal__body").filter(id=resolution_id, proposal__body__family_group=family).first()
        if r is None or not services.can_see_body(ctx, r.proposal.body):
            raise _Denied("Not found.")
        from apps.platform.identity.models import UserAccount

        d = request.data
        responsible = UserAccount.objects.filter(username=d.get("responsible")).first() if d.get("responsible") else None
        if d.get("responsible") and responsible is None:
            raise ValidationPlatformError("No such user.")
        pr.update_resolution(account=request.user, resolution=r, responsible=responsible, effective_on=_pd(d.get("effective_on") or "") or None,
                             review_on=_pd(d.get("review_on") or "") if "review_on" in d else None,
                             implementation=d.get("implementation") or None, create_task=bool(d.get("create_task")))
        r.proposal.refresh_from_db()
        return Response(_proposal(r.proposal, ctx))


WHOLE_FAMILY = "Whole family"


def _meeting(m, ctx) -> dict:
    whole = m.body_id is None
    # The phone apps of 3.0.0 read body.name, so a whole-family meeting still sends a body object.
    body = {"id": "", "name": WHOLE_FAMILY} if whole else {"id": str(m.body_id), "name": m.body.name}
    return {"id": str(m.id), "body": body, "whole_family": whole, "title": m.title, "kind": m.kind,
            "starts_at": m.starts_at, "location": m.location, "virtual_link": m.virtual_link, "agenda": m.agenda,
            "status": m.status, "confidential": m.confidential, "quorum_percent": m.quorum_percent,
            "minutes": m.minutes, "minutes_status": m.minutes_status,
            "minutes_approved_by": m.minutes_approved_by.username if m.minutes_approved_by_id else None,
            "minutes_history": [{"at": v.created_at, "by": v.author.username if v.author_id else None, "note": v.note}
                                for v in m.minutes_versions.select_related("author").order_by("-created_at")],
            "attendance": [{"person_id": str(a.person_id), "person": str(a.person), "status": a.status} for a in m.attendance.select_related("person")],
            "members": ([{"person_id": str(p.id), "person": str(p), "role": "invited"} for p in pr.family_people(m.family_group)] if whole
                        else [{"person_id": str(x.person_id), "person": str(x.person), "role": x.role} for x in services.current_members(m.body)]),
            "quorum": pr.quorum_status(m), "can_run": pr.can_run_meeting(ctx, m),
            "can_edit": pr.can_run_meeting(ctx, m) and m.status == "scheduled" and m.starts_at > timezone.now(),
            "can_rsvp": pr.can_rsvp(ctx.account, m),
            "my_status": next((a.status for a in m.attendance.all() if a.person_id == ctx.account.person_id), None),
            "proposals": [{"id": str(p.id), "reference": p.reference, "title": p.title, "status": p.status} for p in m.proposals.all()]}


class MeetingListView(APIView):
    def get(self, request):
        family, ctx = _ctx(request)
        qs = Meeting.objects.filter(family_group=family).select_related("body", "family_group")
        params = request.query_params
        people = person_ids(params)  # who attends
        if people is not None:
            qs = qs.filter(attendance__person_id__in=people).distinct()
        if params.get("status"):
            qs = qs.filter(status__in=params["status"].split(","))
        return Response([_meeting(m, ctx) for m in qs if pr.can_see_meeting(ctx, m)][:100])

    def post(self, request):
        family, ctx = _ctx(request)
        d = request.data
        said = str(d.get("body_id") or "").strip()
        if d.get("whole_family") is True or said.lower() in pr.WHOLE_FAMILY_WORDS:
            body = None
        else:
            body = GovernanceBody.objects.filter(id=said, family_group=family).first() if _is_uuid(said) else None
            if body is None:
                raise ValidationPlatformError("Choose a body, or the whole family.")
        m = pr.schedule_meeting(account=request.user, body=body, family_group=family, title=d.get("title") or "", starts_at=_when(d.get("starts_at"), "starts_at"),
                                kind=d.get("kind") or "ordinary", location=d.get("location") or "", virtual_link=d.get("virtual_link") or "",
                                agenda=d.get("agenda") or [], quorum_percent=d.get("quorum_percent") or 50, confidential=bool(d.get("confidential")))
        return Response(_meeting(m, ctx), status=status.HTTP_201_CREATED)


def _is_uuid(value) -> bool:
    import uuid

    try:
        uuid.UUID(str(value))
        return True
    except ValueError:
        return False


class MeetingRightsView(APIView):
    """Who may call which meeting, for the "Call a meeting" form: the bodies this person runs and whether they may call
    one for the whole family. The same checks run again when the meeting is called."""

    def get(self, request):
        family, ctx = _ctx(request)
        whole = pr.can_call_family_meeting(ctx)
        bodies = [b for b in GovernanceBody.objects.filter(family_group=family, status=GovernanceBody.Status.ACTIVE).order_by("name")
                  if pr.can_run(ctx, b)]
        return Response({"can_call_meeting": whole or bool(bodies), "can_call_family_meeting": whole,
                         "bodies": [{"id": str(b.id), "name": b.name} for b in bodies]})


class MeetingActionView(APIView):
    """{action: attendance | rsvp | minutes | approve_minutes | cancel | agenda | update}"""

    def post(self, request, meeting_id):
        family, ctx = _ctx(request)
        m = Meeting.objects.select_related("body", "family_group").filter(id=meeting_id, family_group=family).first()
        if m is None or not pr.can_see_meeting(ctx, m):
            raise _Denied("Not found.")
        d = request.data
        action = d.get("action")
        if action == "attendance":
            pr.record_attendance(account=request.user, meeting=m, entries=d.get("entries") or [])
        elif action == "rsvp":
            pr.rsvp_meeting(account=request.user, meeting=m, coming=d.get("coming") is True)
        elif action == "minutes":
            pr.save_minutes(account=request.user, meeting=m, text=d.get("text") or "", note=d.get("note") or "")
        elif action == "approve_minutes":
            pr.approve_minutes(account=request.user, meeting=m)
        elif action == "cancel":
            pr.cancel_meeting(account=request.user, meeting=m, reason=d.get("reason") or "")
        elif action in ("agenda", "update"):  # agenda: send the whole list (add, reorder, remove); update: time and place too
            pr.update_meeting(account=request.user, meeting=m, agenda=d.get("agenda") if "agenda" in d else None,
                              starts_at=_when(d.get("starts_at"), "starts_at") if action == "update" and d.get("starts_at") else None,
                              location=d.get("location") if action == "update" else None,
                              virtual_link=d.get("virtual_link") if action == "update" else None)
        else:
            raise ValidationPlatformError("Unknown action.")
        m.refresh_from_db()
        return Response(_meeting(m, ctx))


def _election(e, ctx) -> dict:
    me = ctx.account.person
    voted = e.vote_records.filter(person=me).exists()
    return {"id": str(e.id), "office": {"id": str(e.office_id), "title": e.office.title, "seats": e.office.seats},
            "electorate_body": e.electorate_body.name, "status": e.status, "method": e.method,
            "secret_ballot": e.secret_ballot, "closes_at": e.closes_at,
            "candidates": [{"id": str(c.id), "person": str(c.person), "accepted": c.accepted, "statement": c.statement,
                            "is_me": c.person_id == me.id} for c in e.candidates.select_related("person")],
            "can_vote": e.status == "voting" and str(me.id) in e.electorate and not voted, "i_voted": voted,
            "can_nominate": e.status == "nominations" and (ctx.admin or me.id in {p.id for p in pr.voters_of(e.electorate_body)}),
            "eligible": len(e.electorate), "votes_cast": e.vote_records.count(), "result": e.result, "is_admin": ctx.admin,
            "outcome_disputed": e.outcome_disputed,
            # Certify is offered only when a seat is free.
            "free_seats": max(0, e.office.seats - services._occupied(e.office, services.today()).filter(kind=Appointment.Kind.SUBSTANTIVE).count()),
            "settled": e.status == "certified" and not e.outcome_disputed and not (e.result or {}).get("tie"),
            "can_dispute": e.status == "certified" and pr._voting_member(ctx.account, e.electorate_body),
            "disputes": [_dispute_row(d, ctx.account) for d in e.disputes.select_related("raised_by")]}


class ElectionListView(APIView):
    def get(self, request):
        family, ctx = _ctx(request)
        pr.close_due(family_group=family)
        qs = Election.objects.filter(office__family_group=family).select_related("office", "electorate_body")
        return Response([_election(e, ctx) for e in qs if services.can_see_body(ctx, e.electorate_body)])

    def post(self, request):
        family, ctx = _ctx(request)
        office = Office.objects.filter(id=request.data.get("office_id"), family_group=family).first()
        body = GovernanceBody.objects.filter(id=request.data.get("electorate_body_id"), family_group=family).first()
        if office is None or body is None:
            raise ValidationPlatformError("Choose the office and the body that votes.")
        e = pr.create_election(account=request.user, office=office, electorate_body=body,
                               secret_ballot=request.data.get("secret_ballot", True) not in (False, "false"),
                               method=request.data.get("method") or "plurality")
        return Response(_election(e, ctx), status=status.HTTP_201_CREATED)


class ElectionActionView(APIView):
    """{action: nominate | respond | open | vote | close | certify}"""

    def post(self, request, election_id):
        from apps.platform.identity.models import Person

        family, ctx = _ctx(request)
        e = Election.objects.select_related("office", "electorate_body").filter(id=election_id, office__family_group=family).first()
        if e is None or not services.can_see_body(ctx, e.electorate_body):
            raise _Denied("Not found.")
        d = request.data
        action = d.get("action")
        extra = {}
        if action == "nominate":
            person = Person.objects.filter(id=d.get("person_id")).first()
            if person is None:
                raise ValidationPlatformError("Choose who to nominate.")
            pr.nominate(account=request.user, election=e, person=person, statement=d.get("statement") or "")
        elif action == "respond":
            c = Candidate.objects.filter(election=e, person=request.user.person).first()
            if c is None:
                raise _Denied("You weren't nominated.")
            pr.respond_nomination(account=request.user, candidate=c, accept=bool(d.get("accept")), statement=d.get("statement") or "")
        elif action == "open":
            pr.open_election(account=request.user, election=e, closes_at=_when(d.get("closes_at"), "closes_at"),
                             method=d.get("method") or None)
        elif action == "vote":
            if e.method == "ranked":
                extra = pr.cast_election_vote(account=request.user, election=e, ranking=d.get("ranking"))
            else:
                c = Candidate.objects.filter(election=e, id=d.get("candidate_id")).first()
                if c is None:
                    raise ValidationPlatformError("Choose a candidate.")
                extra = pr.cast_election_vote(account=request.user, election=e, candidate=c)
        elif action == "verify":
            return Response(pr.verify_election_ballot(election=e, receipt=d.get("receipt") or ""))
        elif action == "close":
            services._require_admin(ctx)
            if e.closes_at and e.closes_at > timezone.now():
                raise ValidationPlatformError("Voting runs until its published closing time; it also closes once everyone has voted.")
            pr.close_election(election=e)
        elif action == "certify":
            pr.certify_election(account=request.user, election=e)
        else:
            raise ValidationPlatformError("Unknown action.")
        e.refresh_from_db()
        return Response({**_election(e, ctx), **extra})


def _succession_plan(plan) -> dict:
    return {
        "id": str(plan.id), "office": {"id": str(plan.office_id), "title": plan.office.title},
        "basis": plan.basis, "text": plan.text, "status": plan.status, "status_label": plan.get_status_display(),
        "successors": [
            {"position": row.position, "person_id": str(row.person_id), "person": str(row.person)}
            for row in plan.successors.select_related("person")
        ],
        "note": pr.NOT_BINDING, "appoints_anyone": False,
    }


def _incapacity(row) -> dict:
    return {
        "id": str(row.id), "office": {"id": str(row.office_id), "title": row.office.title},
        "person_id": str(row.person_id), "person": str(row.person), "kind": row.kind, "kind_label": row.get_kind_display(),
        "noted_on": row.noted_on, "note": row.note, "recorded_by": row.recorded_by.username,
        "removes_anyone": False, "medical_determination": False, "note_disclaimer": pr.NOT_BINDING,
    }


class ProposalWeightsView(APIView):
    def post(self, request, proposal_id):
        p, ctx = _get_proposal(request, proposal_id)
        pr.set_weights(account=request.user, proposal=p, weights=request.data.get("weights"))
        return Response(_proposal(p, ctx))


class ProposalProxyView(APIView):
    def post(self, request, proposal_id):
        p, ctx = _get_proposal(request, proposal_id)
        pr.appoint_proxy(
            account=request.user, proposal=p, proxy=_person(request.data.get("proxy_person_id")),
            starts_at=_when(request.data.get("starts_at"), "starts_at"), ends_at=_when(request.data.get("ends_at"), "ends_at"),
        )
        return Response(_proposal(p, ctx))


class DisputeListView(APIView):
    def get(self, request):
        family, ctx = _ctx(request)
        rows = Dispute.objects.filter(proposal__body__family_group=family).select_related("proposal__body", "raised_by")
        election_rows = Dispute.objects.filter(election__office__family_group=family).select_related(
            "election__office", "election__electorate_body", "raised_by",
        )
        visible = []
        for dispute in list(rows) + list(election_rows):
            body = pr._dispute_body(dispute)
            if services.can_see_body(ctx, body) and (ctx.admin or body.id in ctx.my_bodies or dispute.raised_by_id == ctx.account.id):
                visible.append(_dispute_row(dispute, ctx.account))
        return Response(visible[:200])

    def post(self, request):
        family, ctx = _ctx(request)
        d = request.data
        proposal = election = None
        if d.get("proposal_id"):
            proposal = Proposal.objects.select_related("body").filter(id=d.get("proposal_id"), body__family_group=family).first()
            if proposal is None or not services.can_see_body(ctx, proposal.body):
                raise _Denied("Not found.")
        if d.get("election_id"):
            election = Election.objects.select_related("office", "electorate_body").filter(
                id=d.get("election_id"), office__family_group=family,
            ).first()
            if election is None or not services.can_see_body(ctx, election.electorate_body):
                raise _Denied("Not found.")
        dispute = pr.raise_dispute(account=request.user, reason=d.get("reason") or "", proposal=proposal, election=election)
        return Response(_dispute_row(dispute, request.user), status=status.HTTP_201_CREATED)


class DisputeActionView(APIView):
    def post(self, request, dispute_id):
        family, ctx = _ctx(request)
        dispute = Dispute.objects.select_related(
            "proposal__body", "election__office", "election__electorate_body", "raised_by",
        ).filter(id=dispute_id).first()
        if dispute is None:
            raise _Denied("Not found.")
        body = pr._dispute_body(dispute)
        if body.family_group_id != family.id or not services.can_see_body(ctx, body):
            raise _Denied("Not found.")
        pr.review_dispute(
            account=request.user, dispute=dispute, action=request.data.get("action") or "", reason=request.data.get("reason") or "",
        )
        dispute.refresh_from_db()
        payload = _dispute_row(dispute, request.user)
        if dispute.election_id:
            dispute.election.refresh_from_db()
            payload["election"] = {"id": str(dispute.election_id), "status": dispute.election.status, "result": dispute.election.result,
                                   "outcome_disputed": dispute.election.outcome_disputed}
        if dispute.proposal_id:
            dispute.proposal.refresh_from_db()
            payload["proposal"] = {"id": str(dispute.proposal_id), "status": dispute.proposal.status, "result": dispute.proposal.result,
                                   "outcome_disputed": dispute.proposal.outcome_disputed}
        return Response(payload)


class SuccessionPlanListView(APIView):
    def get(self, request):
        family, ctx = _ctx(request)
        plans = SuccessionPlan.objects.filter(office__family_group=family).select_related("office")
        return Response([_succession_plan(plan) for plan in plans if pr.can_see_office(ctx, plan.office)][:100])

    def post(self, request):
        family, ctx = _ctx(request)
        office = Office.objects.filter(id=request.data.get("office_id"), family_group=family).select_related("body").first()
        if office is None or not pr.can_see_office(ctx, office):
            raise _Denied("Not found.")
        plan = pr.create_succession_plan(
            account=request.user, office=office, basis=request.data.get("basis") or "",
            successor_ids=request.data.get("successors") or [],
        )
        return Response(_succession_plan(plan), status=status.HTTP_201_CREATED)


class SuccessionPlanActionView(APIView):
    """{action: activate | supersede | successors}"""

    def post(self, request, plan_id):
        family, ctx = _ctx(request)
        plan = SuccessionPlan.objects.select_related("office").filter(id=plan_id, office__family_group=family).first()
        if plan is None or not pr.can_see_office(ctx, plan.office):
            raise _Denied("Not found.")
        action = request.data.get("action")
        if action == "activate":
            pr.activate_succession_plan(account=request.user, plan=plan)
        elif action == "supersede":
            pr.supersede_succession_plan(account=request.user, plan=plan)
        elif action == "successors":
            pr.set_successors(account=request.user, plan=plan, successor_ids=request.data.get("successors") or [])
        else:
            raise ValidationPlatformError("Unknown action.")
        plan.refresh_from_db()
        return Response(_succession_plan(plan))


class IncapacityNoteListView(APIView):
    def get(self, request):
        family, ctx = _ctx(request)
        rows = IncapacityNote.objects.filter(office__family_group=family).select_related("office", "person", "recorded_by")
        return Response([_incapacity(row) for row in rows if pr.can_see_office(ctx, row.office)][:100])

    def post(self, request):
        family, ctx = _ctx(request)
        office = Office.objects.filter(id=request.data.get("office_id"), family_group=family).select_related("body").first()
        if office is None or not pr.can_see_office(ctx, office):
            raise _Denied("Not found.")
        row = pr.record_incapacity(
            account=request.user, office=office, person=_person(request.data.get("person_id")),
            noted_on=_date(request.data.get("noted_on"), "noted_on"), note=request.data.get("note") or "",
            kind=request.data.get("kind") or "",
        )
        return Response(_incapacity(row), status=status.HTTP_201_CREATED)


def _who(account):
    from apps.surfaces.console import name_of

    return name_of(account)
