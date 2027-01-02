from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.platform.common.api.family_context import resolve_family_group
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError

from apps.surfaces.console import actor_label

from . import depth
from .models import ApprovalDecision, ApprovalRequest
from .services import (
    add_discussion,
    can_view_request,
    open_queue_for,
    record_decision,
    serialize_discussion,
    submit_request,
    visible_discussions_queryset,
    withdraw_request,
)


def _get_family_request(request, request_id) -> ApprovalRequest:
    family = resolve_family_group(request)
    try:
        return ApprovalRequest.objects.select_related("requester").get(
            id=request_id, family_group=family, is_archived=False
        )
    except ApprovalRequest.DoesNotExist as exc:
        raise PermissionDeniedError("Approval request not found.") from exc


class ApprovalQueueView(APIView):
    def get(self, request):
        family = resolve_family_group(request)
        qs = open_queue_for(account=request.user, family_group=family)
        department = request.query_params.get("department")
        if department:
            qs = qs.filter(department=department)
        return Response(
            [
                {
                    "id": str(r.id),
                    "title": r.title,
                    "department": r.department,
                    "status": r.status,
                    "requester": r.requester.username,
                    "deadline_at": r.deadline_at,
                    "is_emergency": r.is_emergency,
                    "created_at": r.created_at,
                }
                for r in qs.select_related("requester")
            ]
        )


class ApprovalRequestListCreateView(APIView):
    def get(self, request):
        family = resolve_family_group(request)
        qs = ApprovalRequest.objects.filter(
            family_group=family, requester=request.user, is_archived=False
        )
        return Response(
            [
                {
                    "id": str(r.id),
                    "title": r.title,
                    "department": r.department,
                    "status": r.status,
                    "created_at": r.created_at,
                }
                for r in qs
            ]
        )

    def post(self, request):
        family = resolve_family_group(request)
        title = (request.data.get("title") or "").strip()
        department = (request.data.get("department") or "").strip()
        if not title or not department:
            raise ValidationPlatformError("title and department are required.")
        depth.check_emergency_allowed(department=department, is_emergency=bool(request.data.get("is_emergency", False)),
                                      justification=request.data.get("emergency_justification") or "")
        deadline = None
        if request.data.get("deadline_at"):
            from django.utils import timezone as tz

            deadline = depth._when(request.data.get("deadline_at"))
            if deadline is None or deadline <= tz.now():
                raise ValidationPlatformError("The deadline must be a date in the future.")
        extra = {}
        for key in ("amount", "terms"):
            if str(request.data.get(key) or "").strip():
                extra[key] = str(request.data.get(key)).strip()[:2000]
        req = ApprovalRequest.objects.create(
            deadline_at=deadline,
            metadata=extra,
            family_group=family,
            department=department,
            title=title,
            summary=request.data.get("summary") or "",
            requester=request.user,
            source_object_type=request.data.get("source_object_type") or "",
            source_object_id=request.data.get("source_object_id") or "",
            is_emergency=bool(request.data.get("is_emergency", False)),
            emergency_justification=request.data.get("emergency_justification") or "",
            requires_retrospective_review=bool(request.data.get("is_emergency", False)),
        )
        if request.data.get("submit"):
            submit_request(request=req, actor=request.user)
        return Response(
            {"id": str(req.id), "status": req.status, "title": req.title},
            status=status.HTTP_201_CREATED,
        )


class ApprovalRequestDetailView(APIView):
    def get(self, request, request_id):
        req = _get_family_request(request, request_id)
        if not can_view_request(request=req, actor=request.user):
            raise PermissionDeniedError("Not authorised to view this approval request.")
        return Response(present_detail(req, request.user))


def _finance_change(req, user):
    """A request to delete or correct something in the books: what it would do, with the figures for those who may
    see them, so the approver can decide on the approvals page itself."""
    if req.source_object_type != "FinanceChange":
        return None
    from apps.departments.finance import changes

    return changes.detail_for_approval(req, user)


def place_ok(value) -> bool:
    import uuid

    try:
        uuid.UUID(str(value))
        return True
    except (ValueError, TypeError):
        return False


def _place(req, user) -> dict:
    """Requests about businesses, properties and deals: the record they are about (only if this person may open it) and
    which answers this person may give. Anyone can create an approval that names any record, so only the request that holds
    this approval counts."""
    if req.source_object_type == "HomeAsk":  # answered from its own page, where the home is chosen
        from apps.departments.households.models import HomeAsk

        ask = HomeAsk.objects.filter(id=req.source_object_id, approval=req).first() if place_ok(req.source_object_id) else None
        mine = ask is not None and user.id in (ask.asked_id, ask.asked_by_id)
        return {"record": {"type": "HomeAsk", "id": str(ask.id), "label": "Request", "name": "the request"} if mine else None, "decisions": []}
    if req.source_object_type != "PlaceRequest":
        return {"record": None, "decisions": None}
    from apps.departments.places import requests as place_requests
    from apps.departments.places.models import PlaceRequest

    pr = PlaceRequest.objects.filter(id=req.source_object_id if place_requests.is_uuid(req.source_object_id) else None,
                                     approval=req).select_related("family_group").first()
    if pr is None:
        return {"record": None, "decisions": []}
    return {"record": place_requests.record_of(pr, user), "decisions": place_requests.may_answer(pr, user)}


def present_detail(req, user) -> dict:
    from .models import ApprovalAssignment

    decisions = ApprovalDecision.objects.filter(request=req).select_related("actor", "on_behalf_of")
    discussions = visible_discussions_queryset(request=req, actor=user)
    assignees = {a.assignee_id for a in ApprovalAssignment.objects.filter(request=req, is_active=True)}
    deciding_for = [
        {"username": p.username, "name": depth._name(p)}
        for p in depth.delegators_for(user, req.family_group)
        if p.id in assignees and p.id != req.requester_id and user.id not in assignees and not depth.own_lifecycle(req)
    ]
    open_now = req.status in {"submitted", "in_review", "clarification"}
    meta = req.metadata or {}
    place = _place(req, user)
    already_decided = set(ApprovalDecision.objects.filter(request=req, decision="approve").values_list("actor_id", flat=True))
    already_decided |= set(ApprovalDecision.objects.filter(request=req, decision="approve", on_behalf_of__isnull=False)
                           .values_list("on_behalf_of_id", flat=True))
    return {
        "id": str(req.id),
        "title": req.title,
        "summary": req.summary,
        "amount": meta.get("amount") or None,
        "terms": meta.get("terms") or None,
        "department": req.department,
        "status": req.status,
        "status_label": depth.STATUS_LABEL.get(req.status, req.status),
        "requester": req.requester.username,
        "is_emergency": req.is_emergency,
        "emergency_justification": req.emergency_justification if req.is_emergency else "",
        "requires_retrospective_review": req.requires_retrospective_review,
        "review": {
            "due_at": req.review_due_at, "done": bool(req.reviewed_at), "outcome": req.review_outcome or None,
            "note": req.review_note or None, "by": depth._name(req.reviewed_by) if req.reviewed_by else None,
            "at": req.reviewed_at,
        } if req.status == "emergency_approved" else None,
        "deadline_at": req.deadline_at,
        "version": req.request_version,
        "revisions": [
            {"at": r.get("at"), "changed": r.get("changed", []), "before": r.get("before", {}), "after": r.get("after", {}),
             "approvals_cancelled": len(r.get("approvals_cancelled", []))}
            for r in meta.get("revisions", [])
        ],
        "decisions": [
            {
                "id": str(d.id),
                "decision": d.decision,
                "actor": actor_label(d.actor),
                # "Decided by X for Y" (A9).
                "for": depth._name(d.on_behalf_of) if d.on_behalf_of_id else None,
                "reason": d.reason,
                "conditions": d.conditions,
                "approved_components": d.approved_components,
                "content_hash": d.content_hash,
                "created_at": d.created_at,
            }
            for d in decisions
        ],
        "conditions": depth.conditions_of(req),
        "finance_change": _finance_change(req, user),
        "record": place["record"],
        "watchers": depth.watchers_of(req),
        "discussions": [serialize_discussion(m) for m in discussions],
        "you": {
            "asked": req.requester_id == user.id,
            "decide": open_now and user.id in assignees and req.requester_id != user.id,
            # Which answers this person may give now; screens show a button only for these.
            "decisions": (place["decisions"] if place["decisions"] is not None else
                          (["approve", "reject", "return", "conditional", "partial"] if open_now and user.id in assignees
                           and req.requester_id != user.id else [])),
            "deciding_for": deciding_for if open_now else [],
            "watching": depth.is_watcher(request=req, actor=user),
            "can_change": req.requester_id == user.id and req.status in depth.REVISABLE and not req.source_object_type,
            "can_review": (req.status == "emergency_approved" and not req.reviewed_at and user.id in assignees
                           and user.id != req.requester_id and user.id not in already_decided),
        },
    }


class ApprovalDecideView(APIView):
    def post(self, request, request_id):
        req = _get_family_request(request, request_id)
        decision = (request.data.get("decision") or "").strip()
        if not decision:
            raise ValidationPlatformError("decision is required.")
        row = record_decision(
            request=req,
            actor=request.user,
            decision=decision,
            reason=request.data.get("reason") or "",
            conditions=request.data.get("conditions") or [],
            approved_components=request.data.get("approved_components") or [],
            on_behalf_of=_account_id(request.data["on_behalf_of"]) if request.data.get("on_behalf_of") else None,
        )
        req.refresh_from_db()
        return Response(
            {
                "id": str(row.id),
                "decision": row.decision,
                "content_hash": row.content_hash,
                "request_status": req.status,
            },
            status=status.HTTP_201_CREATED,
        )


class ApprovalSubmitView(APIView):
    def post(self, request, request_id):
        req = _get_family_request(request, request_id)
        req = submit_request(request=req, actor=request.user)
        return Response({"id": str(req.id), "status": req.status})


class ApprovalWithdrawView(APIView):
    def post(self, request, request_id):
        req = _get_family_request(request, request_id)
        req = withdraw_request(
            request=req,
            actor=request.user,
            reason=request.data.get("reason") or "",
        )
        return Response({"id": str(req.id), "status": req.status})


class ApprovalDiscussionListCreateView(APIView):
    def get(self, request, request_id):
        req = _get_family_request(request, request_id)
        if not can_view_request(request=req, actor=request.user):
            raise PermissionDeniedError("Not authorised to view this approval request.")
        discussions = visible_discussions_queryset(request=req, actor=request.user)
        return Response([serialize_discussion(m) for m in discussions])

    def post(self, request, request_id):
        req = _get_family_request(request, request_id)
        message = add_discussion(
            request=req,
            actor=request.user,
            body=request.data.get("body") or "",
            visibility=(request.data.get("visibility") or "requester").strip(),
        )
        req.refresh_from_db()
        return Response(
            {**serialize_discussion(message), "request_status": req.status},
            status=status.HTTP_201_CREATED,
        )


def _private_to_others(req, user) -> bool:
    """A request about someone's private business or property is theirs and its answerers' alone, whoever holds the console."""
    if not (req.metadata or {}).get("private") or req.source_object_type not in depth.PRIVATE_SOURCES:
        return False
    return req.requester_id != user.id and not req.assignments.filter(assignee=user).exists()


class FamilyApprovalsView(APIView):
    """Every approval request in the family, for the console.

    Who asked, who must decide, the status and how long it has waited. A request's title
    is shown when there is no record behind it (a plain family decision) or the console
    may see that record; otherwise it reads "A request in <department>", so a private
    matter isn't given away by its title.
    """

    def get(self, request):
        import datetime

        from django.utils import timezone

        from apps.platform.authz.record_visibility import is_registered, visible_record_ids
        from apps.platform.common.api.filters import person_ids
        from apps.surfaces.console import manages_family

        family = resolve_family_group(request)
        if not manages_family(request.user, family):
            raise PermissionDeniedError("Only the console sees every approval request.")
        params = request.query_params
        qs = (
            ApprovalRequest.objects.filter(family_group=family, is_archived=False)
            .exclude(status=ApprovalRequest.Status.DRAFT)
            .select_related("requester__person")
            .prefetch_related("assignments__assignee__person")
            .order_by("-created_at")
        )
        if params.get("department"):
            qs = qs.filter(department__in=params["department"].split(","))
        if params.get("status"):
            qs = qs.filter(status__in=params["status"].split(","))
        rows = [r for r in qs[:500] if not _private_to_others(r, request.user)]
        people = person_ids(params)
        if people is not None:
            rows = [
                r for r in rows
                if str(r.requester.person_id) in people
                or any(a.is_active and a.assignee.person_id and str(a.assignee.person_id) in people for a in r.assignments.all())
            ]
        now = timezone.now()
        if params.get("waiting_days"):
            try:
                days = int(params["waiting_days"])
            except ValueError as exc:
                raise ValidationPlatformError("waiting_days must be a number.") from exc
            open_statuses = {"submitted", "in_review", "clarification"}
            rows = [r for r in rows if r.status in open_statuses and r.created_at <= now - datetime.timedelta(days=days)]
        # Titles only for records the console may see.
        visible: set[tuple[str, str]] = set()
        by_type: dict[str, list[str]] = {}
        for r in rows:
            if r.source_object_type and r.source_object_id and is_registered(r.source_object_type):
                by_type.setdefault(r.source_object_type, []).append(r.source_object_id)
        for object_type, ids in by_type.items():
            for i in visible_record_ids(account=request.user, family_group=family, object_type=object_type, object_ids=ids):
                visible.add((object_type, i))
        def name(account):
            if account is None:
                return None
            if getattr(account, "is_console_holder", False):
                return actor_label(account)
            person = getattr(account, "person", None)
            return getattr(person, "display_name", None) or account.username

        out = []
        for r in rows:
            # No record behind it: a plain family decision. Otherwise only if the console may see the record.
            shown = not (r.source_object_type and r.source_object_id) or (r.source_object_type, r.source_object_id) in visible
            department = r.get_department_display().split(", ", 1)[-1]
            out.append({
                "id": str(r.id),
                "title": r.title if shown else f"A request in {department}",
                "title_hidden": not shown,
                "department": r.department,
                "status": r.status,
                "requester": name(r.requester),
                "deciders": sorted({name(a.assignee) for a in r.assignments.all() if a.is_active and a.assignee_id}),
                "created_at": r.created_at,
                "deadline_at": r.deadline_at,
                "waiting_days": (now - r.created_at).days,
                "is_emergency": r.is_emergency,
            })
        return Response(out)


def _account_id(username):
    from apps.platform.identity.models import UserAccount

    found = UserAccount.objects.filter(username=str(username)).values_list("id", flat=True).first()
    if found is None:
        raise PermissionDeniedError("You aren't standing in for that approver right now.")
    return found


class ApprovalInboxView(APIView):
    """A9: Waiting for me, Sent by me, Approved, Rejected, Expired."""

    def get(self, request):
        return Response(depth.inbox(account=request.user, family_group=resolve_family_group(request),
                                    view=request.query_params.get("view") or "waiting"))


class DelegationListView(APIView):
    def get(self, request):
        return Response(depth.list_delegations(account=request.user, family_group=resolve_family_group(request)))

    def post(self, request):
        d = depth.create_delegation(account=request.user, family_group=resolve_family_group(request),
                                    delegate_username=request.data.get("username") or "",
                                    starts_at=request.data.get("starts_at"), ends_at=request.data.get("ends_at"),
                                    reason=request.data.get("reason") or "")
        return Response({"id": str(d.id)}, status=status.HTTP_201_CREATED)


class DelegationView(APIView):
    def delete(self, request, delegation_id):
        depth.end_delegation(account=request.user, delegation_id=delegation_id)
        return Response(status=status.HTTP_204_NO_CONTENT)


class WatcherView(APIView):
    def post(self, request, request_id):
        req = _get_family_request(request, request_id)
        depth.add_watcher(request=req, actor=request.user, username=request.data.get("username") or "")
        return Response(depth.watchers_of(req), status=status.HTTP_201_CREATED)

    def delete(self, request, request_id):
        req = _get_family_request(request, request_id)
        depth.remove_watcher(request=req, actor=request.user,
                             username=request.query_params.get("username") or request.user.username)
        return Response(status=status.HTTP_204_NO_CONTENT)


class ReviseView(APIView):
    def post(self, request, request_id):
        req = _get_family_request(request, request_id)
        depth.revise_request(request=req, actor=request.user, data=request.data)
        req.refresh_from_db()
        return Response(present_detail(req, request.user))


class ConditionMetView(APIView):
    def post(self, request, request_id, condition_id):
        req = _get_family_request(request, request_id)
        depth.meet_condition(request=req, actor=request.user, condition_id=condition_id,
                             proof_note=request.data.get("note") or "", document_id=request.data.get("document_id") or "")
        req.refresh_from_db()
        return Response(present_detail(req, request.user))


class EmergencyReviewView(APIView):
    def post(self, request, request_id):
        req = _get_family_request(request, request_id)
        depth.review_emergency(request=req, actor=request.user, outcome=request.data.get("outcome") or "",
                               note=request.data.get("note") or "")
        req.refresh_from_db()
        return Response(present_detail(req, request.user))


class ChainStatusView(APIView):
    """The console: whether the family's approval records pass their check, and when it last ran."""

    def get(self, request):
        from apps.surfaces.console import manages_family

        from .models import DecisionChainHead

        family = resolve_family_group(request)
        if not manages_family(request.user, family):
            raise PermissionDeniedError("Only the console sees this.")
        head = DecisionChainHead.objects.filter(family_group=family).first()
        return Response({"decisions": head.seq if head else 0, "checked_at": head.checked_at if head else None,
                         "ok": not (head and head.broken_at_seq), "broken_at": head.broken_at_seq if head else None})

    def post(self, request):
        """Check now."""
        from django.utils import timezone as tz

        from apps.surfaces.console import manages_family

        from . import chain
        from .models import DecisionChainHead

        family = resolve_family_group(request)
        if not manages_family(request.user, family):
            raise PermissionDeniedError("Only the console sees this.")
        at = chain.verify(family.id)
        DecisionChainHead.objects.update_or_create(family_group=family, defaults={"checked_at": tz.now(), "broken_at_seq": at})
        return self.get(request)


class ApprovalExportView(APIView):
    """A9: your own requests and decisions as CSV or PDF; the console can export everything."""

    def get(self, request):
        scope = request.query_params.get("scope") or "mine"
        if scope == "all":
            from apps.platform.authn.policy import require_console_step_up

            require_console_step_up(request, "export every approval request")
        return Response(depth.export(account=request.user, family_group=resolve_family_group(request),
                                     scope=scope,
                                     fmt=request.query_params.get("file") or "csv"))
