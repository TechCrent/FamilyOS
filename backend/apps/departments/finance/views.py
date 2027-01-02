"""D07 API. Every view resolves the entity through services.get_entity, which
applies the access rules; hiding a button in the UI is never the control (§59.2)."""

import datetime
from decimal import Decimal

from django.db.models import Q
from django.utils import timezone
from django.utils.dateparse import parse_date, parse_datetime
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.platform.common.home import home_currency
from apps.platform.common.api.family_context import resolve_family_group
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.platform.common.paging import paged, wants_page
from apps.platform.authz.authority import is_minor
from apps.platform.identity.models import Person, UserAccount

from .charges import charged
from . import charges, disputes, history_investments, keepers, ledger, marks_api, payment_rules, services
from .models import (
    AccountHandover,
    AccountingPeriod,
    Budget,
    ContributionDue,
    ContributionPlan,
    ExchangeRate,
    ExpenseClaim,
    FamilyFinanceApprover,
    FinancialAccessGrant,
    FinancialAccount,
    FinancialEntity,
    LedgerAccount,
    Loan,
    PaymentRequest,
    Reconciliation,
    RepaymentReport,
    Transaction,
)


def _data(request) -> dict:
    return request.data.dict() if hasattr(request.data, "dict") else dict(request.data)


def _ctx(request, entity_id, level="summary"):
    family = resolve_family_group(request)
    entity, access = services.get_entity(request.user, family, entity_id, level)
    return family, entity, access


def _no_child(access):
    """Under 18s see that records exist, never the money in them."""
    if access is not None and access.minor:
        raise PermissionDeniedError("This shows amounts, which aren't shown to under-18s.")


def _redact(rows: list, *keys) -> list:
    for row in rows:
        for k in keys:
            if k in row:
                row[k] = None
    return rows


TX_MONEY = ("charge", "amount", "to_amount", "exchange_rate", "counterparty", "external_reference", "status_reason")


def _date(value, default=None):
    if not value:
        return default
    try:
        parsed = parse_date(str(value))
    except ValueError:  # well-formed but impossible, e.g. 2026-13-01
        parsed = None
    if parsed is None:
        raise ValidationPlatformError("Dates are YYYY-MM-DD.")
    return parsed


def _person(family, person_id):
    from apps.platform.authz.services import has_active_membership

    person = Person.objects.filter(id=person_id).first() if person_id else None
    if person is None or not has_active_membership(person=person, family_group=family):
        raise ValidationPlatformError("Choose a member of this family.")
    return person


def _get(model_or_qs, **kwargs):
    qs = model_or_qs.objects.all() if hasattr(model_or_qs, "objects") else model_or_qs
    obj = qs.filter(**kwargs).first()
    if obj is None:
        raise PermissionDeniedError("Not found, or you don't have access to it.")
    return obj


# --- serialisers -----------------------------------------------------------------


def entity_dict(e, access=None) -> dict:
    from .area_money import group_of

    return {"id": str(e.id), "public_id": e.public_id, "name": e.name, "entity_type": e.entity_type,
            "entity_type_label": e.get_entity_type_display(), "status": e.status, "primary_currency": e.primary_currency,
            "description": e.description, "purpose": e.purpose, "restricted": e.restricted, "personal": e.is_personal,
            "access": access.as_dict() if access else None,
            "group": group_of(e),  # funds, businesses, properties or personal, for the overview
            # Whose books these are, for personal workspaces.
            "owner": _owner_name(e), "owner_id": str(e.owner_person_id) if e.owner_person_id else None, **roles_dict(e)}


def _who(account):
    from apps.surfaces.console import name_of

    return {"id": str(account.id), "name": name_of(account)} if account is not None else None


def _kept_by(a) -> dict | None:
    """Whoever has this account's money. A relative who doesn't use the app is named too, so older phone apps don't
    say "No keeper yet"."""
    return _who(a.keeper) if a.keeper_id else {"id": str(a.held_by_id), "name": keepers.holder(a)} if a.held_by_id else None


def _held(a) -> dict:
    """For an account held by a relative and recorded by others; `answers` is who a waiting record waits for."""
    return {"held_by": _kept_by(a) if a.held_by_id else None, "recorders": [_who(r) for r in keepers.recorders_of(a)],
            "answers": keepers.answers_for(a)}


def roles_dict(e) -> dict:
    """Who holds the money and who approves."""
    if e.is_personal:
        return {"keeper": None, "second_keeper": None, "keepers": [], "default_account_id": None, "approvers": [], "approvers_from": None}
    own = [g.account for g in services.active_grants(e).filter(access_level=FinancialAccessGrant.AccessLevel.APPROVE).select_related("account__person")]
    people = own or (services.family_approvers(e.family_group) if e.entity_type in services.FAMILY_APPROVER_TYPES else [])
    # keeper and second_keeper are for phones from before each account had its own (2.2.0 and older).
    held = list({k["id"]: k for a in keepers.main_accounts(e).exclude(status__in=keepers.GONE) if (k := _kept_by(a))}.values())
    return {"keeper": held[0] if len(held) == 1 else None, "second_keeper": None, "keepers": held,
            "default_account_id": str(e.default_account_id) if e.default_account_id else None,
            "approvers": [_who(a) for a in people], "approvers_from": "fund" if own else ("family" if people else None)}


def _owner_name(e):
    from apps.surfaces.console import name_of_person

    return name_of_person(e.owner_person) if e.owner_person_id else None


def account_dict(a, account=None) -> dict:
    """`account`: whoever is looking, for what they may do with it."""
    out = {"id": str(a.id), "name": a.name, "account_type": a.account_type, "account_type_label": a.get_account_type_display(),
           "currency": a.currency, "status": a.status,
           "institution_name": a.institution_name, "masked_reference": a.masked_reference, "is_active": a.is_active,
           "balance": str(keepers.balance(a)), "opened_on": str(a.opened_on) if a.opened_on else None,
           "credit_limit": str(a.credit_limit) if a.credit_limit is not None else None,
           "keeper": _kept_by(a), **_held(a), "parent_id": str(a.parent_id) if a.parent_id else None,
           "places": [account_dict(p, account) for p in keepers.places_of(a)],
           "provider_id": str(a.provider_id) if a.provider_id else None, "charge_rates": a.charge_rates or None}
    if account is not None:
        out["may_move"] = keepers.may_move(account, a)
        out["is_mine"] = keepers.holds(account, a)
    return out


def _handover_note(entity) -> dict:
    """Accounts whose new keeper hasn't answered yet: the keeper named, and whether they already are."""
    rows = AccountHandover.objects.filter(account__entity=entity, status=AccountHandover.Status.WAITING).select_related("to_keeper__person")
    return {str(h.account_id): {"id": str(h.id), "to": _name(h.to_keeper), "to_id": str(h.to_keeper_id), "immediate": h.immediate} for h in rows}


def category_dict(c) -> dict:
    return {"id": str(c.id), "code": c.code, "name": c.name, "kind": c.kind, "system": bool(c.system_role)}


IN_KINDS = {"income", "contribution", "loan_received", "opening_balance"}


def tx_direction(t) -> str:
    """'in', 'out' or 'move', read from the posted journal: a debit on the
    account's own ledger line means money came in (or debt went down)."""
    if t.kind == "transfer":
        return "move"
    if t.journal_id and t.account.ledger_account_id:
        for ln in t.journal.lines.all():
            if ln.ledger_account_id == t.account.ledger_account_id:
                return "in" if ln.debit > 0 else "out"
    return "in" if t.kind in IN_KINDS else "out"


def tx_dict(t, viewer=None) -> dict:
    from .private_names import scrub

    return {"id": str(t.id), "direction": tx_direction(t), "reference": t.reference, "kind": t.kind, "kind_label": t.get_kind_display(), "status": t.status,
            "date": str(t.date), "amount": str(t.amount), "currency": t.currency, "exchange_rate": str(t.exchange_rate),
            "description": scrub(t.description, viewer, t.entity.family_group), "account": keepers.place_label(t.account), "account_id": str(t.account_id),
            "to_account": keepers.place_label(t.to_account) if t.to_account_id else None,
            "to_amount": str(t.to_amount) if t.to_amount is not None else None,
            "category": t.category.name if t.category_id else None, "counterparty": scrub(t.counterparty, viewer, t.entity.family_group),
            "external_reference": t.external_reference, "journal": t.journal.reference if t.journal_id else None,
            "status_reason": t.status_reason, "created_by": t.created_by.username if t.created_by_id else None,
            "workflow": t.source_type in ("payment", "loan", "deal"),
            **charges.charge_dicts(t),
            "waiting_for": keepers.waits_on(t) if t.status == Transaction.Status.AWAITING else None,
            # Every change to expected money (phase 3).
            "revisions": [{"at": r.created_at, "by": _name(r.actor), "action": r.action, "reason": r.reason, "changes": r.changes}
                          for r in t.revisions.all()]}


def _scrub(text, viewer, family_group):
    from .private_names import scrub

    return scrub(text, viewer, family_group)


def _name(account):
    from apps.surfaces.console import name_of

    return name_of(account) if account is not None else None


def payment_dict(p, user) -> dict:
    return {"id": str(p.id), "reference": p.reference, "kind": p.kind, "status": p.status, "amount": str(p.amount),
            "currency": p.currency, "from_account": keepers.place_label(p.from_account), "from_account_id": str(p.from_account_id) if p.from_account_id else None, "payee": _scrub(payment_rules.payee_of(p), user, p.entity.family_group),
            "description": _scrub(p.description, user, p.entity.family_group),
            "category": p.category.name if p.category_id else None, "required_approvals": p.required_approvals,
            "approvals": [{"approver": a.approver.username, "decision": a.decision, "reason": a.reason, "at": a.created_at}
                          for a in p.approvals.all()],
            "prepared_by": p.prepared_by.username, "executed_by": p.executed_by.username if p.executed_by_id else None,
            "provider_reference": p.provider_reference, "status_reason": p.status_reason,
            "prepared_by_me": p.prepared_by_id == user.id, "created_at": p.created_at,
            "actions": payment_rules.allowed_actions(user, p), "to_themselves": p.self_requested, **payment_rules.release_facts(user, p), "dispute": disputes.shown(p, user)}


def loan_dict(ln, detail=False, account=None) -> dict:
    data = {"id": str(ln.id), "reference": ln.reference, "direction": ln.direction, "counterparty": _scrub(ln.counterparty, account, ln.entity.family_group),
            "principal": str(ln.principal), "currency": ln.currency, "annual_interest_rate": str(ln.annual_interest_rate),
            "term_months": ln.term_months, "first_due_on": str(ln.first_due_on) if ln.first_due_on else None,
            "repay_by": str(ln.repay_by) if ln.repay_by else None, "from_request": ln.request_id is not None,
            "overdue": Decimal(services.schedule(ln)["arrears"]) > 0, "purpose": ln.purpose, "status": ln.status,
            "reports": [services.report_dict(r) for r in ln.repayment_reports.all()[:20]],
            "actions": services.loan_actions(account, ln) if account is not None else None,
            "verified": ln.verified, "outstanding": str(ln.principal_outstanding), "interest_paid": str(ln.interest_paid),
            "status_reason": ln.status_reason, "created_by": ln.created_by.username if ln.created_by_id else None}
    if detail:
        data["schedule"] = services.schedule(ln)
    return data


def budget_dict(b, detail=False) -> dict:
    data = {"id": str(b.id), "name": b.name, "starts_on": str(b.starts_on), "ends_on": str(b.ends_on), "version": b.version,
            "status": b.status, "created_by": b.created_by.username if b.created_by_id else None,
            "approved_by": b.approved_by.username if b.approved_by_id else None, "notes": b.notes}
    if detail:
        data["lines"] = [{"category_id": str(ln.category_id), "category": ln.category.name, "amount": str(ln.amount)}
                         for ln in b.lines.select_related("category")]
        data["vs_actual"] = services.budget_vs_actual(b)
    return data


def plan_dict(p) -> dict:
    return {"id": str(p.id), "name": p.name, "amount": str(p.amount), "currency": p.currency, "frequency": p.frequency,
            "starts_on": str(p.starts_on), "ends_on": str(p.ends_on) if p.ends_on else None, "mandatory": p.mandatory,
            "authority": p.authority, "is_active": p.is_active,
            "contributors": [{"id": str(x.id), "name": str(x)} for x in p.contributors.all()]}


def due_dict(d) -> dict:
    return {"id": str(d.id), "contributor": str(d.contributor), "due_on": str(d.due_on), "amount_due": str(d.amount_due),
            "amount_paid": str(d.amount_paid), "outstanding": str(d.outstanding), "status": d.status, "reason": d.status_reason,
            "overdue": d.due_on < timezone.localdate() and d.outstanding > 0}


# --- entities --------------------------------------------------------------------


class FinancialEntityListCreateView(APIView):
    def get(self, request):
        family = resolve_family_group(request)
        out = []
        for e in services.visible_entities(account=request.user, family_group=family):
            out.append(entity_dict(e, services.access_of(request.user, e)))
        return Response(out)

    def post(self, request):
        family = resolve_family_group(request)
        d = _data(request)
        entity_type = d.get("entity_type") or ("person" if d.get("personal") else "")
        entity = services.create_financial_entity(
            account=request.user, family_group=family, name=d.get("name") or "", entity_type=entity_type,
            description=d.get("description") or "", primary_currency=d.get("primary_currency") or home_currency(),
            purpose=d.get("purpose") or "", restricted=bool(d.get("restricted")),
            owner_person=_person(family, d["for_person_id"]) if d.get("for_person_id") else None,
        )
        return Response({**entity_dict(entity, services.access_of(request.user, entity)),
                         "note": "Independent financial context; not a shared family ledger."}, status=status.HTTP_201_CREATED)


class FinancialEntityDetailView(APIView):
    def get(self, request, entity_id):
        _, entity, access = _ctx(request, entity_id)
        handing = _handover_note(entity)
        data = {**entity_dict(entity, access), "console_only": services.console_only(request.user, entity),
                "accounts": [{**account_dict(a, request.user), "handover": handing.get(str(a.id))} for a in keepers.main_accounts(entity)],
                "month": services.month_summary(entity),
                "categories": [category_dict(c) for c in entity.ledger_accounts.filter(
                    kind__in=[LedgerAccount.Kind.INCOME, LedgerAccount.Kind.EXPENSE], is_archived=False)]}
        if access.minor:
            for a in data["accounts"]:
                _redact([a, *a["places"]], "balance", "credit_limit", "masked_reference", "provider_id", "charge_rates")
            data["month"] = None
        elif services.is_circle(request.user) and not access.view:
            # Family Circle with summary or linked-member access sees the total, not the accounts
            # behind it.
            totals = {}
            for a in data["accounts"]:
                totals[a["currency"]] = totals.get(a["currency"], Decimal("0")) + Decimal(a["balance"])
            data["totals"] = [{"currency": c, "amount": str(v)} for c, v in totals.items()]
            data["accounts"], data["categories"], data["month"] = [], [], None
        elif access.view:
            data["counts"] = {
                "payments_awaiting_approval": entity.payment_requests.filter(status=PaymentRequest.Status.PENDING_APPROVAL).count(),
                "payments_to_send": entity.payment_requests.filter(status=PaymentRequest.Status.APPROVED).count(),
                "claims_to_review": entity.expense_claims.filter(status__in=[ExpenseClaim.Status.SUBMITTED, ExpenseClaim.Status.DISPUTED]).count(),
                "loans_to_approve": entity.loans.filter(status=Loan.Status.APPLICATION).count(),
                "waiting_for_keepers": entity.transactions.filter(status=Transaction.Status.AWAITING, charge_of__isnull=True).count(),
                "expected_in": entity.transactions.filter(status=Transaction.Status.EXPECTED, kind=Transaction.Kind.INCOME).count(),
            }
            if not access.minor and not entity.is_personal:
                data["holders"] = keepers.who_holds_what(entity)
        return Response(data)

    def patch(self, request, entity_id):
        _, entity, _ = _ctx(request, entity_id, "view")  # update_entity: manage, or approve for the approval rule
        entity = services.update_entity(account=request.user, entity=entity, changes=_data(request))
        return Response(entity_dict(entity, services.access_of(request.user, entity)))


class FinancialAccountCreateView(APIView):
    def post(self, request, entity_id):
        family, entity, _ = _ctx(request, entity_id, "manage")
        d = _data(request)
        keeper = _account_in(family, d.get("keeper_id"), "who keeps it")
        if keeper is None and d.get("keeper"):  # FamilyAI names people by username
            keeper = UserAccount.objects.filter(username=d["keeper"]).select_related("person").first()
        person, recorders = _held_in(family, d)
        if keeper is None and person is None and not entity.is_personal:
            raise ValidationPlatformError("Choose who keeps this money.")
        places = d.get("places") or []
        if not isinstance(places, list) or not all(isinstance(p, dict) for p in places):
            raise ValidationPlatformError("Give each place's details as a set of fields.")
        account = services.add_account(
            actor=request.user, entity=entity, name=d.get("name") or "", account_type=d.get("account_type") or "bank",
            currency=d.get("currency") or "", institution_name=d.get("institution_name") or "",
            masked_reference=d.get("masked_reference") or "", opening_balance=d.get("opening_balance"),
            opened_on=_date(d.get("opened_on")), credit_limit=d.get("credit_limit"), interest_rate=d.get("interest_rate"),
            keeper=keeper, places=places, held_by=person, recorders=recorders, provider_id=d.get("provider_id"),
        )
        return Response(account_dict(account, request.user), status=status.HTTP_201_CREATED)


class FinancialAccountDetailView(APIView):
    def patch(self, request, entity_id, account_id):
        _, entity, _ = _ctx(request, entity_id, "view")  # keepers change their own (services)
        fa = _get(FinancialAccount, id=account_id, entity=entity, is_archived=False)
        changes = _data(request)
        if "closed_on" in changes:
            changes["closed_on"] = _date(changes["closed_on"])
        return Response(account_dict(services.update_account(actor=request.user, fin_account=fa, changes=changes), request.user))


class CategoryView(APIView):
    def get(self, request, entity_id):
        _, entity, _ = _ctx(request, entity_id)
        return Response([category_dict(c) for c in entity.ledger_accounts.filter(is_archived=False)])

    def post(self, request, entity_id):
        _, entity, _ = _ctx(request, entity_id, "manage")
        d = _data(request)
        la = services.add_category(actor=request.user, entity=entity, name=d.get("name") or "", kind=d.get("kind") or "")
        return Response(category_dict(la), status=status.HTTP_201_CREATED)


# --- transactions ------------------------------------------------------------------


class TransactionListView(APIView):
    def get(self, request, entity_id):
        _, entity, access = _ctx(request, entity_id, "view")
        qs = entity.transactions.select_related("entity", "account__parent", "account__keeper__person", "to_account__parent",
                                                 "to_account__keeper__person", "category", "journal", "created_by", "charge_of").prefetch_related(
            "journal__lines", "revisions__actor__person", "charges")
        p = request.query_params
        if p.get("account"):
            from . import periods

            qs = periods.in_accounts(qs, [p["account"]])
        if p.get("status"):
            qs = qs.filter(status=p["status"])
        if p.get("kind"):
            qs = qs.filter(kind=p["kind"])
        if p.get("from"):
            qs = qs.filter(date__gte=_date(p["from"]))
        if p.get("to"):
            qs = qs.filter(date__lte=_date(p["to"]))
        if p.get("q"):
            from .private_names import search_filter

            qs = search_filter(qs, p["q"], request.user, entity.family_group) | qs.filter(reference__iexact=p["q"])
        # All records (phase 5): in or out, one month, one person, and paging as you scroll.
        if p.get("direction"):
            qs = qs.filter(services.direction_q(p["direction"], entity))
        if p.get("month"):
            start = _date(f"{p['month']}-01") if len(p["month"]) == 7 else None
            if start is None:
                raise ValidationPlatformError("Months are YYYY-MM.")
            qs = qs.filter(date__year=start.year, date__month=start.month)
        if p.get("person"):
            from apps.platform.authz.services import has_active_membership

            who = UserAccount.objects.filter(username=p["person"], person__isnull=False).select_related("person").first()
            # Only this family's members; anyone else simply matches nothing (no hint whether they exist).
            if who is None or not has_active_membership(person=who.person, family_group=entity.family_group):
                qs = qs.none()
            else:
                qs = qs.filter(services.person_q(who, entity.family_group))
        qs = qs.order_by("-date", "-created_at", "-reference", "-id")

        shown_marks: dict = {}

        def row(t):
            if str(t.id) not in shown_marks:  # one page (at most 50), a record at a time
                shown_marks.update(marks_api.rows_by_id("transaction", [t.id], request.user))
            r = {**tx_dict(t, request.user), "actions": services.tx_actions(request.user, t), "marks": shown_marks[str(t.id)]}
            if access.minor:
                _redact([r], *TX_MONEY)
                r["revisions"] = []
                r["marks"] = []
            return r

        # Page numbers: ?page=N gives one page and the totals.
        if wants_page(request):
            return paged(request, qs, row)
        try:
            limit = max(1, min(int(p.get("limit") or 200), 1000))
            offset = max(0, int(p.get("offset") or 0))
        except ValueError as exc:
            raise ValidationPlatformError("limit and offset must be whole numbers.") from exc
        page_rows = list(qs[offset:offset + limit])
        shown_marks.update(marks_api.rows_by_id("transaction", [t.id for t in page_rows], request.user))  # all at once
        return Response([row(t) for t in page_rows])

    @charged
    def post(self, request, entity_id):
        _, entity, _ = _ctx(request, entity_id, "view")  # keepers record in their own accounts (services)
        d = _data(request)
        tx = services.record_transaction(
            actor=request.user, entity=entity, kind=d.get("kind") or "", amount=d.get("amount"), date=d.get("date"),
            description=d.get("description") or "", account_id=d.get("account_id"), category_id=d.get("category_id"),
            to_account_id=d.get("to_account_id"), to_amount=d.get("to_amount"), counterparty=d.get("counterparty") or "",
            external_reference=d.get("external_reference") or "", status=d.get("status") or Transaction.Status.SETTLED,
            exchange_rate=d.get("exchange_rate"), to_exchange_rate=d.get("to_exchange_rate"),
            document_id=d.get("document_id") or None, allow_duplicate=bool(d.get("allow_duplicate")),
            marks_rows=marks_api.parse(d.get("marks")),
        )
        return Response(marks_api.add_marks(tx_dict(tx, request.user), tx, request.user), status=status.HTTP_201_CREATED)


class TransactionActionView(APIView):
    def post(self, request, entity_id, tx_id):
        _, entity, _ = _ctx(request, entity_id)  # each action checks its own rule (services)
        tx = _get(Transaction, id=tx_id, entity=entity)
        d = _data(request)
        action = d.get("action") or ""
        if action == "arrive":
            tx = services.arrive_expected(actor=request.user, tx=tx, date=d.get("date"), amount=d.get("amount"),
                                          rest=d.get("rest") or "keep", reason=d.get("reason") or "")
        elif action == "edit":
            changes = {k: d[k] for k in services.EXPECTED_FIELDS if k in d}
            tx = services.edit_expected(actor=request.user, tx=tx, changes=changes, reason=d.get("reason") or "")
        else:
            tx = services.change_transaction(actor=request.user, tx=tx, action=action, reason=d.get("reason") or "",
                                             date=d.get("date"))
        return Response(marks_api.add_marks({**tx_dict(tx, request.user), "actions": services.tx_actions(request.user, tx)}, tx, request.user))


class TransactionHistoryView(APIView):
    """Who did what to one record, when and why (phase 5). Under-18s get the steps without the details."""

    def get(self, request, entity_id, tx_id):
        _, entity, _ = _ctx(request, entity_id, "view")
        tx = _get(Transaction, id=tx_id, entity=entity)
        return Response(services.tx_history(account=request.user, tx=tx))


class ReconciliationView(APIView):
    def get(self, request, entity_id):
        _, entity, access = _ctx(request, entity_id, "view")
        _no_child(access)
        recs = Reconciliation.objects.filter(account__entity=entity).select_related("account", "performed_by")[:100]
        return Response([{"id": str(r.id), "account": r.account.name, "statement_date": str(r.statement_date),
                          "statement_balance": str(r.statement_balance), "ledger_balance": str(r.ledger_balance),
                          "difference": str(r.difference), "status": r.status, "notes": r.notes,
                          "performed_by": r.performed_by.username if r.performed_by_id else None} for r in recs])

    def post(self, request, entity_id):
        _, entity, _ = _ctx(request, entity_id, "view")  # keepers check their own accounts (services)
        d = _data(request)
        fa = _get(FinancialAccount, id=d.get("account_id"), entity=entity, is_archived=False)
        r = services.reconcile(actor=request.user, fin_account=fa, statement_date=d.get("statement_date"),
                               statement_balance=d.get("statement_balance"), notes=d.get("notes") or "")
        return Response({"id": str(r.id), "status": r.status, "ledger_balance": str(r.ledger_balance), "difference": str(r.difference)},
                        status=status.HTTP_201_CREATED)


class JournalView(APIView):
    def get(self, request, entity_id):
        _, entity, access = _ctx(request, entity_id, "view")
        _no_child(access)
        entries = entity.journal_entries.prefetch_related("lines__ledger_account").select_related("created_by", "approved_by")[:200]
        return Response([{
            "reference": e.reference, "date": str(e.date), "description": _scrub(e.description, request.user, entity.family_group), "source_type": e.source_type,
            "created_by": e.created_by.username if e.created_by_id else None,
            "approved_by": e.approved_by.username if e.approved_by_id else None,
            "reversal_of": e.reversal_of.reference if e.reversal_of_id else None,
            "lines": [{"account": f"{ln.ledger_account.code} {ln.ledger_account.name}", "debit": str(ln.debit), "credit": str(ln.credit),
                       "currency": ln.currency, "original_amount": str(ln.original_amount), "rate": str(ln.exchange_rate)}
                      for ln in e.lines.all()],
        } for e in entries])


# --- reports and periods -------------------------------------------------------------


class ReportView(APIView):
    def get(self, request, entity_id, kind):
        _, entity, access = _ctx(request, entity_id)
        _no_child(access)
        today = timezone.localdate()
        p = request.query_params
        if kind == "trial-balance":
            return Response(ledger.trial_balance(entity, _date(p.get("as_of"), today)))
        if kind == "balance-sheet":
            return Response(ledger.balance_sheet(entity, _date(p.get("as_of"), today)))
        if kind == "income-statement":
            start = _date(p.get("from"), today.replace(day=1))
            end = _date(p.get("to"), today)
            if end < start:
                raise ValidationPlatformError("The period ends before it starts.")
            return Response(ledger.income_statement(entity, start, end))
        raise ValidationPlatformError("Unknown report.")


class PeriodView(APIView):
    def get(self, request, entity_id):
        _, entity, _ = _ctx(request, entity_id, "view")
        return Response([{"id": str(p.id), "label": ledger.start_label(p), "starts_on": str(p.starts_on), "ends_on": str(p.ends_on),
                          "status": p.status, "history": p.history} for p in entity.periods.all()[:36]])

    def post(self, request, entity_id):
        _, entity, _ = _ctx(request, entity_id, "view")  # close needs manage, reopen needs approve (services)
        d = _data(request)
        if d.get("action") == "reopen":
            period = _get(AccountingPeriod, id=d.get("period_id"), entity=entity)
            period = services.reopen_period(actor=request.user, entity=entity, period=period, reason=d.get("reason") or "")
        else:
            try:
                year, month = int(d.get("year")), int(d.get("month"))
                datetime.date(year, month, 1)
            except (TypeError, ValueError) as exc:
                raise ValidationPlatformError("Give the year and month to close.") from exc
            period = services.close_period(actor=request.user, entity=entity, year=year, month=month)
        return Response({"id": str(period.id), "status": period.status})


class EventView(APIView):
    def get(self, request, entity_id):
        _, entity, access = _ctx(request, entity_id, "view")
        _no_child(access)
        return Response([{"at": e.created_at, "actor": e.actor.username if e.actor_id else None, "action": e.action,
                          "summary": e.summary} for e in entity.events.select_related("actor")[:200]])


class RateView(APIView):
    def get(self, request):
        family = resolve_family_group(request)
        services._member(request.user, family)
        return Response([{"from": r.from_currency, "to": r.to_currency, "rate": str(r.rate), "as_of": str(r.as_of), "source": r.source}
                         for r in ExchangeRate.objects.filter(family_group=family)[:200]])

    def post(self, request):
        family = resolve_family_group(request)
        d = _data(request)
        r = services.record_rate(actor=request.user, family_group=family, from_currency=d.get("from_currency") or "",
                                 to_currency=d.get("to_currency") or "", rate=d.get("rate"), as_of=d.get("as_of"),
                                 source=d.get("source") or "")
        return Response({"from": r.from_currency, "to": r.to_currency, "rate": str(r.rate), "as_of": str(r.as_of)},
                        status=status.HTTP_201_CREATED)


# --- access -----------------------------------------------------------------------------


class GrantView(APIView):
    def get(self, request, entity_id):
        _, entity, access = _ctx(request, entity_id, "view")
        grants = services.active_grants(entity).select_related("account__person", "granted_by")
        return Response({"can_manage": access.manage and (access.owner or not entity.is_personal),
                         "grants": [{"id": str(g.id), "username": g.account.username, "level": g.access_level, "reason": g.reason,
                                     # So a Circle person linked to the fund can be named in a contribution plan.
                                     "circle": services.is_circle(g.account),
                                     "person_id": str(g.account.person_id) if g.account.person_id else None,
                                     "name": g.account.person.display_name if g.account.person_id else g.account.username,
                                     "granted_by": g.granted_by.username if g.granted_by_id else None,
                                     "expires_at": g.expires_at, "since": g.created_at} for g in grants]})

    def post(self, request, entity_id):
        _, entity, _ = _ctx(request, entity_id, "manage")
        d = _data(request)
        grantee = UserAccount.objects.filter(username=d.get("username") or "").first()
        if grantee is None:
            raise ValidationPlatformError("No one with that username.")
        raw = str(d.get("expires_at") or "").strip()
        expires = None
        if raw:
            # A bare date means the end of that day; parse_datetime reads it as a naive midnight.
            expires = None if len(raw) == 10 else parse_datetime(raw)
            if expires is None:
                expires = timezone.make_aware(datetime.datetime.combine(_date(raw), datetime.time(23, 59)))
            elif timezone.is_naive(expires):
                expires = timezone.make_aware(expires)
        g = services.grant_access(account=request.user, entity=entity, grantee=grantee, level=d.get("level") or "",
                                  reason=d.get("reason") or "", expires_at=expires)
        return Response({"id": str(g.id)}, status=status.HTTP_201_CREATED)


class GrantDetailView(APIView):
    def delete(self, request, entity_id, grant_id):
        _, entity, _ = _ctx(request, entity_id, "manage")
        grant = _get(FinancialAccessGrant, id=grant_id, entity=entity)
        services.revoke_access(account=request.user, entity=entity, grant=grant, reason=request.query_params.get("reason") or "")
        return Response(status=status.HTTP_204_NO_CONTENT)


# --- roles ---------------------------------------


def _account_in(family, account_id, what):
    if not account_id:
        return None
    acct = UserAccount.objects.filter(id=account_id).select_related("person").first()
    if acct is None:
        raise ValidationPlatformError(f"Choose {what} from the family.")
    return acct


def _held_in(family, d) -> tuple:
    """(who holds the money, who records it) from {held_by_id, recorder_ids}. (None, []) when it isn't held that way."""
    ids = d.get("recorder_ids") or []
    if not d.get("held_by_id"):
        if ids:
            raise ValidationPlatformError("Choose who holds this money.")
        return None, []
    if not isinstance(ids, list):
        raise ValidationPlatformError("Choose who records it as a list of people.")
    person = Person.objects.filter(id=d["held_by_id"], family_memberships__family_group=family).distinct().first()
    if person is None:
        raise ValidationPlatformError("Choose who holds it from the family.")
    return person, [_account_in(family, i, "who records it") for i in ids]


def holder_candidates(family) -> list:
    """Living adults of the family, whether or not they have an account: who can hold money others record."""
    from apps.departments.families.models import FamilyMembership
    from apps.surfaces.console import is_console_person

    people = Person.objects.filter(family_memberships__family_group=family, is_deceased=False, is_archived=False,
                                   family_memberships__status=FamilyMembership.MembershipStatus.ACTIVE).distinct()
    return sorted(({"id": str(p.id), "name": p.display_name} for p in people
                   if not (p.date_of_birth and is_minor(p)) and not is_console_person(p)), key=lambda x: x["name"].lower())


def role_candidates(family) -> list:
    """Active adult members with an account: who can hold or approve money."""
    from apps.departments.families.models import FamilyMembership

    out = []
    people = Person.objects.filter(family_memberships__family_group=family,
                                   family_memberships__status=FamilyMembership.MembershipStatus.ACTIVE).distinct()
    for acct in UserAccount.objects.filter(person__in=people, is_active=True).select_related("person"):
        if not services.is_child(acct) and not getattr(acct, "is_console_holder", False):
            out.append(_who(acct))
    return sorted(out, key=lambda x: (x["name"] or "").lower())


class RolesView(APIView):
    def get(self, request, entity_id):
        family, entity, _ = _ctx(request, entity_id)
        return Response({**roles_dict(entity), "can_assign": services.can_assign_roles(request.user, family),
                         "candidates": role_candidates(family), "holder_candidates": holder_candidates(family)})

    def put(self, request, entity_id):
        family, entity, _ = _ctx(request, entity_id)
        d = _data(request)
        if "keeper_id" in d or "second_keeper_id" in d:
            raise ValidationPlatformError("A fund has no keeper of its own any more. Choose who keeps each account.")
        if "default_account_id" in d:
            entity = services.set_default_account(actor=request.user, entity=entity, account_id=d["default_account_id"] or None,
                                                  reason=d.get("reason") or "")
        return Response({**roles_dict(entity), "can_assign": services.can_assign_roles(request.user, family),
                         "candidates": role_candidates(family), "holder_candidates": holder_candidates(family)})


class HandOverView(APIView):
    """Phones from before each account had its own keeper still ask for this (2.2.0 and older)."""

    def post(self, request, entity_id):
        _ctx(request, entity_id)
        raise ValidationPlatformError("Update the app: each account is now handed over on its own.")


def _family_account(request, account_id):
    """An account of this family's, in a fund the person can see."""
    family = resolve_family_group(request)
    fa = _get(FinancialAccount.objects.select_related("entity", "keeper", "parent"), id=account_id, entity__family_group=family, is_archived=False)
    services.get_entity(request.user, family, fa.entity_id)
    return family, fa


class AccountKeeperView(APIView):
    """Change who keeps an account: {to_id, reason}, or {held_by_id, recorder_ids, reason} for a relative who doesn't use
    the app. The console confirms it's really them first."""

    def post(self, request, account_id):
        from apps.platform.authn.policy import require_console_step_up

        family, fa = _family_account(request, account_id)
        d = _data(request)
        to = _account_in(family, d.get("to_id"), "who keeps it")
        person, recorders = _held_in(family, d)
        if to is None and person is None:
            raise ValidationPlatformError("Choose who keeps it.")
        require_console_step_up(request, "change who holds this fund's money")
        if d.get("held_by_id"):
            fa = keepers.set_held(actor=request.user, fa=fa, person=person, recorders=recorders, reason=d.get("reason") or "")
            return Response(account_dict(fa, request.user))
        keepers.change_keeper(actor=request.user, fa=fa, to=to, reason=d.get("reason") or "")
        fa.refresh_from_db()
        return Response(account_dict(fa, request.user))


class AccountHandOverView(APIView):
    """The keeper hands it over: {to_id, reason}. GET: everyone who has kept it."""

    def get(self, request, account_id):
        family, fa = _family_account(request, account_id)
        access = services.access_of(request.user, fa.entity)
        if not access.view:
            raise PermissionDeniedError("Your access shows totals only, not individual records.")
        _no_child(access)
        rows = fa.handovers.select_related("account__entity", "from_keeper__person", "to_keeper__person", "started_by__person")[:50]
        return Response([keepers.handover_dict(h, request.user) for h in rows])

    def post(self, request, account_id):
        family, fa = _family_account(request, account_id)
        d = _data(request)
        to = _account_in(family, d.get("to_id"), "who takes it over")
        if to is None:
            raise ValidationPlatformError("Choose who takes it over.")
        row = keepers.hand_over(actor=request.user, fa=fa, to=to, reason=d.get("reason") or "")
        return Response(keepers.handover_dict(row, request.user), status=status.HTTP_201_CREATED)


class HandoverActionView(APIView):
    """{action: confirm | decline | cancel, counted: {account id: amount}, note, reason}. The person it's given to may not
    see the fund yet, so this asks only that it's theirs to answer."""

    def post(self, request, handover_id):
        family = resolve_family_group(request)
        row = _get(AccountHandover.objects.select_related("account__entity"), id=handover_id, account__entity__family_group=family)
        if request.user.id not in (row.to_keeper_id, row.from_keeper_id):
            raise PermissionDeniedError("Not found, or you don't have access to it.")
        d = _data(request)
        action = d.get("action")
        if action == "confirm":
            counted = d.get("counted") or {}
            if not isinstance(counted, dict):
                raise ValidationPlatformError("Give the amount for each place.")
            row = keepers.confirm_handover(actor=request.user, row=row, counted=counted, note=d.get("note") or "")
        elif action in ("decline", "cancel"):
            row = keepers.end_handover(actor=request.user, row=row, reason=d.get("reason") or "")
        else:
            raise ValidationPlatformError("Unknown action.")
        return Response(keepers.handover_dict(row, request.user))


class PlaceView(APIView):
    """A new place in a multi-account."""

    def post(self, request, account_id):
        _, fa = _family_account(request, account_id)
        place = keepers.add_place(actor=request.user, fa=fa, data=_data(request))
        return Response(account_dict(place, request.user), status=status.HTTP_201_CREATED)


class MakeMultiView(APIView):
    """An ordinary account becomes a multi-account, and its first place: {place_name}."""

    def post(self, request, account_id):
        _, fa = _family_account(request, account_id)
        parent = keepers.make_multi(actor=request.user, fa=fa, place_name=_data(request).get("place_name") or "")
        return Response(account_dict(parent, request.user))


class FamilyApproversView(APIView):
    """Family-wide approvers: one or more, for family and purpose funds without their own."""

    def get(self, request):
        family = resolve_family_group(request)
        can_assign = services.can_assign_roles(request.user, family)
        if not can_assign:
            services._member(request.user, family)
        rows = FamilyFinanceApprover.objects.filter(family_group=family).select_related("account__person", "added_by")
        return Response({"can_assign": can_assign,
                         "approvers": [{**_who(r.account), "row_id": str(r.id), "since": r.created_at, "reason": r.reason} for r in rows],
                         "candidates": role_candidates(family) if can_assign else []})

    def post(self, request):
        family = resolve_family_group(request)
        d = _data(request)
        acct = _account_in(family, d.get("account_id"), "an approver")
        if acct is None:
            raise ValidationPlatformError("Choose an approver.")
        row = services.add_family_approver(actor=request.user, family_group=family, account=acct, reason=d.get("reason") or "")
        return Response({**_who(row.account), "row_id": str(row.id)}, status=status.HTTP_201_CREATED)


class FamilyApproverDetailView(APIView):
    def delete(self, request, row_id):
        family = resolve_family_group(request)
        row = _get(FamilyFinanceApprover, id=row_id, family_group=family)
        services.remove_family_approver(actor=request.user, family_group=family, row=row, reason=request.query_params.get("reason") or "")
        return Response(status=status.HTTP_204_NO_CONTENT)


# --- the console's permissions page (finance plan, Part B) ------------------------------------------


class PermissionsView(APIView):
    """Who can do what in each family and purpose fund, the family-wide approvers, and the children's
    money access: one read for the console's Permissions tab. Changes go through the existing
    endpoints (grants, roles, hand-over, approvers, children)."""

    def get(self, request):
        from apps.platform.authz.authority import is_minor
        from apps.departments.families.models import FamilyMembership

        family = resolve_family_group(request)
        if not services.can_assign_roles(request.user, family):
            raise PermissionDeniedError("Only the family affairs manager or a family finance administrator sees this.")
        soon = timezone.now() + datetime.timedelta(days=14)
        funds = []
        entities = (FinancialEntity.objects.filter(family_group=family, entity_type__in=services.CONSOLE_FUND_TYPES)
                    .exclude(status="closed").select_related("default_account")
                    .order_by("name"))
        for e in entities:
            grants = list(services.active_grants(e).select_related("account__person"))

            def people(level):
                return [{**_who(g.account), "grant_id": str(g.id), "expires_at": g.expires_at, "reason": g.reason}
                        for g in grants if g.access_level == level]
            roles = roles_dict(e)
            funds.append({
                "id": str(e.id), "name": e.name, "type": e.get_entity_type_display(), "currency": e.primary_currency,
                "default_account": {"id": str(e.default_account_id), "name": e.default_account.name} if e.default_account_id else None,
                "accounts": [{"id": str(a.id), "name": a.name, "currency": a.currency, "keeper": _kept_by(a), **_held(a)}
                             for a in keepers.main_accounts(e).exclude(status="closed")],
                "approvers_from": roles["approvers_from"], "approvers": roles["approvers"],
                "own_approvers": people(FinancialAccessGrant.AccessLevel.APPROVE),
                "managers": people(FinancialAccessGrant.AccessLevel.MANAGE),
                "members": people(FinancialAccessGrant.AccessLevel.MEMBER),
                "viewers": people(FinancialAccessGrant.AccessLevel.VIEW),
                "summary_only": people(FinancialAccessGrant.AccessLevel.SUMMARY),
                "ending_soon": [{**_who(g.account), "level": g.access_level, "expires_at": g.expires_at}
                                for g in grants if g.expires_at and g.expires_at <= soon],
            })
        approvers = FamilyFinanceApprover.objects.filter(family_group=family).select_related("account__person")
        kids = [m.person for m in FamilyMembership.objects.filter(family_group=family, status=FamilyMembership.MembershipStatus.ACTIVE)
                .select_related("person") if m.person.date_of_birth and is_minor(m.person)]
        return Response({
            "funds": funds,
            "family_approvers": [{**_who(r.account), "row_id": str(r.id), "since": r.created_at} for r in approvers],
            "candidates": role_candidates(family), "holder_candidates": holder_candidates(family),
            "children": [_child_dict(c, family, request.user) for c in kids],
            "outsiders": None,  # not available yet
        })


# --- children's money (finance plan, Part A) ----------------------------------------------------------


def _child_dict(child, family, account) -> dict:
    from apps.platform.identity.models import UserAccount

    from .models import ChildMoneyAccess, ChildMoneyGuardian

    grants = ChildMoneyAccess.objects.filter(child=child, family_group=family, ended_at__isnull=True).select_related("entity", "granted_by")
    today = timezone.localdate()
    live = [g for g in grants if g.ends_on is None or g.ends_on >= today]
    child_account = UserAccount.objects.filter(person=child, is_active=True).first()
    funds = []
    decides = services.can_manage_child_money(account, child, family)
    if child_account is not None and decides:
        for e in services.visible_entities(account=child_account, family_group=family):
            if e.is_personal:
                continue
            grant = next((g for g in live if g.entity_id == e.id), None)
            funds.append({"id": str(e.id), "name": e.name, "sees_amounts": any(g.entity_id in (None, e.id) for g in live),
                          "grant_id": str(grant.id) if grant else None})
    everywhere = next((g for g in live if g.entity_id is None), None)
    return {
        "child": {"id": str(child.id), "name": str(child)}, "can_manage": decides,
        # Without the app there's nothing for them to see yet.
        "has_account": child_account is not None,
        "looks_after": child.id in services.wards(account, family),
        "can_name_guardians": services.can_assign_roles(account, family),
        "guardians": [{"id": str(g.id), "account_id": str(g.account_id), "name": _who(g.account)["name"]} for g in
                      ChildMoneyGuardian.objects.filter(child=child, family_group=family, ended_at__isnull=True).select_related("account__person")],
        "all_funds": {"grant_id": str(everywhere.id), "ends_on": str(everywhere.ends_on) if everywhere.ends_on else None} if everywhere else None,
        "funds": funds,
        "grants": [{"id": str(g.id), "fund": g.entity.name if g.entity_id else None, "reason": g.reason,
                    "ends_on": str(g.ends_on) if g.ends_on else None, "granted_by": _who(g.granted_by)["name"] if g.granted_by_id else None,
                    "since": g.created_at} for g in live] if decides else [],
    }


class ChildMoneyListView(APIView):
    """Children whose money access you may change: your wards, or every child for the family manager."""

    def get(self, request):
        from apps.platform.authz.authority import is_minor
        from apps.departments.families.models import FamilyMembership

        family = resolve_family_group(request)
        kids = [m.person for m in FamilyMembership.objects.filter(family_group=family, status=FamilyMembership.MembershipStatus.ACTIVE)
                .select_related("person") if m.person.date_of_birth and is_minor(m.person)]
        return Response([_child_dict(c, family, request.user) for c in kids
                         if c.id in services.wards(request.user, family) or services.can_manage_child_money(request.user, c, family)])


class ChildMoneyView(APIView):
    def _child(self, request, person_id, *, or_looks_after=False):
        from apps.platform.identity.models import Person

        family = resolve_family_group(request)
        child = _get(Person, id=person_id)
        minds = or_looks_after and child.id in services.wards(request.user, family)
        if not (minds or services.can_manage_child_money(request.user, child, family)):
            raise PermissionDeniedError("Not found, or you don't have access to it.")
        return family, child

    def get(self, request, person_id):
        family, child = self._child(request, person_id, or_looks_after=True)
        return Response(_child_dict(child, family, request.user))

    def post(self, request, person_id):
        family, child = self._child(request, person_id)
        d = _data(request)
        entity = _get(FinancialEntity, id=d["fund_id"], family_group=family) if d.get("fund_id") else None
        services.grant_child_money(actor=request.user, family_group=family, child=child, entity=entity, reason=d.get("reason") or "",
                                   ends_on=d.get("ends_on") or None)
        return Response(_child_dict(child, family, request.user), status=status.HTTP_201_CREATED)


class ChildGuardiansView(ChildMoneyView):
    """Who looks after a child's own money."""

    def get(self, request, person_id):
        return super().get(request, person_id)

    def post(self, request, person_id):
        from apps.platform.identity.models import UserAccount

        family, child = self._child(request, person_id)
        d = _data(request)
        services.name_money_guardian(actor=request.user, family_group=family, child=child, reason=d.get("reason") or "",
                                     account=_get(UserAccount, id=d.get("account_id"), is_active=True))
        return Response(_child_dict(child, family, request.user), status=status.HTTP_201_CREATED)


class ChildGuardianView(APIView):
    def delete(self, request, row_id):
        from .models import ChildMoneyGuardian

        family = resolve_family_group(request)
        row = _get(ChildMoneyGuardian.objects.select_related("child", "account__person"), id=row_id, family_group=family)
        services.end_money_guardian(actor=request.user, row=row, reason=request.query_params.get("reason") or "")
        return Response(_child_dict(row.child, family, request.user))


class ChildMoneyGrantView(APIView):
    def delete(self, request, grant_id):
        from .models import ChildMoneyAccess

        family = resolve_family_group(request)
        grant = _get(ChildMoneyAccess.objects.select_related("child", "entity"), id=grant_id, family_group=family)
        services.end_child_money(actor=request.user, grant=grant, reason=request.query_params.get("reason") or "")
        return Response(_child_dict(grant.child, family, request.user))


# --- budgets ------------------------------------------------------------------------------


class BudgetListView(APIView):
    def get(self, request, entity_id):
        _, entity, access = _ctx(request, entity_id)
        _no_child(access)
        return Response([budget_dict(b) for b in entity.budgets.select_related("created_by", "approved_by")])

    def post(self, request, entity_id):
        _, entity, _ = _ctx(request, entity_id, "manage")
        d = _data(request)
        b = services.create_budget(actor=request.user, entity=entity, name=d.get("name") or "", starts_on=d.get("starts_on"),
                                   ends_on=d.get("ends_on"), lines=d.get("lines") or [], notes=d.get("notes") or "")
        return Response(budget_dict(b, detail=True), status=status.HTTP_201_CREATED)


class BudgetDetailView(APIView):
    def get(self, request, entity_id, budget_id):
        _, entity, access = _ctx(request, entity_id)
        _no_child(access)
        return Response(budget_dict(_get(Budget, id=budget_id, entity=entity), detail=True))

    def post(self, request, entity_id, budget_id):
        _, entity, _ = _ctx(request, entity_id, "view")  # approve needs approve, revise/archive need manage (services)
        d = _data(request)
        b = services.change_budget(actor=request.user, budget=_get(Budget, id=budget_id, entity=entity), action=d.get("action") or "",
                                   lines=d.get("lines"))
        return Response(budget_dict(b, detail=True))


# --- contributions ----------------------------------------------------------------------------


class PlanListView(APIView):
    def get(self, request, entity_id):
        _, entity, access = _ctx(request, entity_id, "view")
        _no_child(access)
        return Response({"plans": [plan_dict(p) for p in entity.contribution_plans.prefetch_related("contributors")],
                         "arrears": services.arrears(entity)})

    def post(self, request, entity_id):
        family, entity, _ = _ctx(request, entity_id, "manage")
        d = _data(request)
        people = [_person(family, pid) for pid in (d.get("contributor_ids") or [])]
        plan = services.create_plan(actor=request.user, entity=entity, name=d.get("name") or "", amount=d.get("amount"),
                                    frequency=d.get("frequency") or "", starts_on=d.get("starts_on"), ends_on=d.get("ends_on") or None,
                                    contributors=people, authority=d.get("authority") or "", mandatory=d.get("mandatory", True))
        return Response(plan_dict(plan), status=status.HTTP_201_CREATED)


class PlanDuesView(APIView):
    def get(self, request, entity_id, plan_id):
        _, entity, access = _ctx(request, entity_id, "view")
        _no_child(access)
        plan = _get(ContributionPlan, id=plan_id, entity=entity)
        return Response([due_dict(d) for d in plan.dues.select_related("contributor").order_by("-due_on", "contributor__legal_name")[:500]])


class DueActionView(APIView):
    """Managers record payments and waive; contributors may dispute their own."""

    def post(self, request, due_id):
        family = resolve_family_group(request)
        due = _get(ContributionDue.objects.select_related("plan__entity"), id=due_id, plan__entity__family_group=family)
        d = _data(request)
        action = d.get("action") or ""
        if action == "paid":
            # The member who owes says they've paid; the keeper confirms it (DuePaymentNotices below).
            services.notify_due_paid(actor=request.user, due=due, amount=d.get("amount"), paid_on=d.get("date"),
                                     reference=d.get("reference") or "", note=d.get("note") or "", account_id=d.get("account_id") or None)
            return Response(due_dict(due), status=status.HTTP_201_CREATED)
        if action == "pay":
            done = services.pay_due(actor=request.user, due=due, amount=d.get("amount"), account_id=d.get("account_id"),
                                  date=d.get("date"), external_reference=d.get("external_reference") or "")
            if not isinstance(done, Transaction):  # it waits for that account's keeper
                return Response(notice_dict(done), status=status.HTTP_201_CREATED)
            return Response(marks_api.add_marks(tx_dict(done, request.user), done, request.user), status=status.HTTP_201_CREATED)
        if due.contributor_id != request.user.person_id and not services.access_of(request.user, due.plan.entity).view:
            raise PermissionDeniedError("Not found, or you don't have access to it.")
        due = services.change_due(actor=request.user, due=due, action=action, reason=d.get("reason") or "")
        return Response(due_dict(due))


def notice_dict(n) -> dict:
    due = n.due
    return {"id": str(n.id), "status": n.status, "amount": str(n.amount), "currency": due.plan.currency, "paid_on": str(n.paid_on),
            "account_id": str(n.account_id) if n.account_id else None, "account": keepers.place_label(n.account) if n.account_id else None,
            "reference": n.reference, "note": n.note, "contributor": str(due.contributor), "plan": due.plan.name,
            "due_on": str(due.due_on), "outstanding": str(due.outstanding), "reported_at": n.created_at, "decline_reason": n.decline_reason}


class DueNoticeListView(APIView):
    """Members' "I've paid" waiting for a keeper of this fund to confirm."""

    def get(self, request, entity_id):
        from .models import DuePaymentNotice

        _, entity, access = _ctx(request, entity_id, "view")
        _no_child(access)
        rows = DuePaymentNotice.objects.filter(due__plan__entity=entity, status=DuePaymentNotice.Status.WAITING).select_related(
            "due__plan__entity", "due__contributor", "reported_by", "account__keeper", "account__parent")
        # Only the ones this person may decide: never their own report.
        return Response([notice_dict(n) for n in rows if services.may_decide_due_notice(request.user, n)])


class DueNoticeView(APIView):
    def post(self, request, notice_id):
        from .models import DuePaymentNotice

        family = resolve_family_group(request)
        notice = _get(DuePaymentNotice.objects.select_related("due__plan__entity", "due__contributor"), id=notice_id,
                      due__plan__entity__family_group=family)
        d = _data(request)
        notice = services.decide_due_notice(actor=request.user, notice=notice, decision=d.get("action") or "",
                                            account_id=d.get("account_id") or None, reason=d.get("reason") or "")
        return Response(notice_dict(notice))


# --- payments ---------------------------------------------------------------------------------


class PaymentListView(APIView):
    def get(self, request, entity_id):
        _, entity, access = _ctx(request, entity_id, "view")
        qs = entity.payment_requests.exclude(kind=PaymentRequest.Kind.MEMBER_REQUEST).select_related(
            "from_account__parent", "from_account__keeper", "category", "prepared_by", "executed_by", "payee_person", "entity").prefetch_related("approvals__approver")
        if request.query_params.get("status"):
            qs = qs.filter(status=request.query_params["status"])
        pays = list(qs[:300])
        shown = marks_api.rows_by_id("payment_request", [p.id for p in pays], request.user)
        rows = [{**payment_dict(p, request.user), "marks": [] if access.minor else shown[str(p.id)]} for p in pays]
        return Response(_redact(rows, "amount", "from_account", "from_account_id") if access.minor else rows)

    def post(self, request, entity_id):
        family, entity, _ = _ctx(request, entity_id, "manage")
        d = _data(request)
        pay = services.prepare_payment(
            actor=request.user, entity=entity, kind=d.get("kind") or "vendor", amount=d.get("amount"),
            from_account_id=d.get("from_account_id"), payee=d.get("payee") or "", description=d.get("description") or "",
            category_id=d.get("category_id"), payee_person=_person(family, d["payee_person_id"]) if d.get("payee_person_id") else None,
            marks_rows=marks_api.parse(d.get("marks")),
        )
        return Response(marks_api.add_marks(payment_dict(pay, request.user), pay, request.user), status=status.HTTP_201_CREATED)


class PaymentActionView(APIView):
    @charged
    def post(self, request, entity_id, payment_id):
        _, entity, _ = _ctx(request, entity_id, "view")
        pay = _get(PaymentRequest, id=payment_id, entity=entity)
        d = _data(request)
        action = d.get("action") or ""
        if action in ("approve", "reject"):
            pay = services.decide_payment(actor=request.user, payment=pay, decision="approved" if action == "approve" else "rejected",
                                          reason=d.get("reason") or "")
        else:
            pay = services.change_payment(actor=request.user, payment=pay, action=action, reason=d.get("reason") or "",
                                          provider_reference=d.get("provider_reference") or "", date=d.get("date"), account_id=d.get("account_id"))
        return Response(marks_api.add_marks(payment_dict(pay, request.user), pay, request.user))


# --- money requests (phase 2) ----------------------------------------------------------------------


class RequestListView(APIView):
    def get(self, request, entity_id):
        _, entity, _ = _ctx(request, entity_id)
        return Response([services.request_dict(r, request.user) for r in services.requests_for(account=request.user, entity=entity)])

    def post(self, request, entity_id):
        _, entity, _ = _ctx(request, entity_id)
        d = _data(request)
        req = services.request_money(actor=request.user, entity=entity, amount=d.get("amount"), description=d.get("description") or "",
                                     needed_by=d.get("needed_by") or None, is_loan=bool(d.get("is_loan")), repay_by=d.get("repay_by") or None)
        return Response(services.request_dict(req, request.user), status=status.HTTP_201_CREATED)


class RequestActionView(APIView):
    def get(self, request, request_id):
        """The request's history (phase 5)."""
        family = resolve_family_group(request)
        req = _get(PaymentRequest.objects.select_related("entity"), id=request_id, kind=PaymentRequest.Kind.MEMBER_REQUEST,
                   entity__family_group=family)
        return Response(services.request_history(account=request.user, req=req))

    @charged
    def post(self, request, request_id):
        family = resolve_family_group(request)
        req = _get(PaymentRequest.objects.select_related("entity"), id=request_id, kind=PaymentRequest.Kind.MEMBER_REQUEST,
                   entity__family_group=family)
        if req.requester_id != request.user.id and not services.access_of(request.user, req.entity).summary:
            raise PermissionDeniedError("Not found, or you don't have access to it.")
        d = _data(request)
        req = services.act_on_request(actor=request.user, req=req, action=d.get("action") or "", d=d)
        return Response(services.request_dict(req, request.user))


# --- claims -------------------------------------------------------------------------------------


class ClaimListView(APIView):
    """GET for reviewers of an entity; POST lets any member claim against it."""

    def get(self, request, entity_id):
        _, entity, access = _ctx(request, entity_id, "view")
        claims = list(entity.expense_claims.select_related("claimant", "category", "entity", "payment", "possible_duplicate_of")[:300])
        shown = marks_api.rows_by_id("expense_claim", [c.id for c in claims], request.user)
        rows = [{**services.claim_dict(c, request.user), "marks": [] if access.minor else shown[str(c.id)]} for c in claims]
        return Response(_redact(rows, "amount", "approved_amount") if access.minor else rows)

    def post(self, request, entity_id):
        family = resolve_family_group(request)
        entity = services.claimable_entities(account=request.user, family_group=family).filter(id=entity_id).first()
        if entity is None:
            raise PermissionDeniedError("You can't claim against that.")
        d = _data(request)
        claim = services.submit_claim(actor=request.user, entity=entity, category_id=d.get("category_id"), amount=d.get("amount"),
                                      spent_on=d.get("spent_on"), description=d.get("description") or "",
                                      receipt_document_id=d.get("receipt_document_id") or None, marks_rows=marks_api.parse(d.get("marks")))
        return Response(marks_api.add_marks(services.claim_dict(claim, request.user), claim, request.user), status=status.HTTP_201_CREATED)


class ClaimActionView(APIView):
    def post(self, request, claim_id):
        family = resolve_family_group(request)
        claim = _get(ExpenseClaim.objects.select_related("entity"), id=claim_id, entity__family_group=family)
        d = _data(request)
        action = d.get("action") or ""
        if action in ("cancel", "dispute"):
            claim = services.change_claim(actor=request.user, claim=claim, action=action, reason=d.get("reason") or "")
        else:
            if not services.access_of(request.user, claim.entity).summary:
                raise PermissionDeniedError("Not found, or you don't have access to it.")
            claim = services.review_claim(actor=request.user, claim=claim, decision=action, reason=d.get("reason") or "",
                                          approved_amount=d.get("approved_amount"), pay_from_account_id=d.get("pay_from_account_id"))
        return Response(marks_api.add_marks(services.claim_dict(claim, request.user), claim, request.user))


# --- loans ----------------------------------------------------------------------------------------


class LoanListView(APIView):
    def get(self, request, entity_id):
        _, entity, access = _ctx(request, entity_id, "view")
        _no_child(access)
        return Response([loan_dict(ln, account=request.user) for ln in entity.loans.select_related("created_by").prefetch_related("repayment_reports")])

    def post(self, request, entity_id):
        family, entity, _ = _ctx(request, entity_id, "manage")
        d = _data(request)
        if d.get("direction") == "lent" and not entity.is_personal:
            # A fund lends to a member through a money request
            # with "I'll pay it back", so it's asked for, approved and released like any other.
            raise ValidationPlatformError("A fund lends through a money request: the borrower asks, ticking \"I'll pay it back\".")
        loan = services.create_loan(
            actor=request.user, entity=entity, direction=d.get("direction") or "", counterparty=d.get("counterparty") or "",
            principal=d.get("principal"), term_months=d.get("term_months"), first_due_on=d.get("first_due_on"),
            annual_interest_rate=d.get("annual_interest_rate") or 0,
            counterparty_person=_person(family, d["counterparty_person_id"]) if d.get("counterparty_person_id") else None,
            purpose=d.get("purpose") or "", verified=bool(d.get("verified")), agreement_document_id=d.get("agreement_document_id") or None,
        )
        return Response(loan_dict(loan, detail=True), status=status.HTTP_201_CREATED)


class LoanDetailView(APIView):
    def get(self, request, entity_id, loan_id):
        _, entity, access = _ctx(request, entity_id, "view")
        _no_child(access)
        return Response(loan_dict(_get(Loan, id=loan_id, entity=entity), detail=True, account=request.user))

    @charged
    def post(self, request, entity_id, loan_id):
        _, entity, _ = _ctx(request, entity_id, "view")  # change_loan checks manage or approve per action
        d = _data(request)
        loan = services.change_loan(actor=request.user, loan=_get(Loan, id=loan_id, entity=entity), action=d.get("action") or "",
                                    reason=d.get("reason") or "", account_id=d.get("account_id"), amount=d.get("amount"), date=d.get("date"))
        return Response(loan_dict(loan, detail=True, account=request.user))


class MyLoanView(APIView):
    """The borrower's side, without access to the fund: "I've paid back X" (phase 4)."""

    def post(self, request, loan_id):
        family = resolve_family_group(request)
        loan = _get(Loan.objects.select_related("entity"), id=loan_id, entity__family_group=family)
        d = _data(request)
        rep = services.report_repayment(actor=request.user, loan=loan, amount=d.get("amount"), date=d.get("date"), note=d.get("note") or "")
        return Response(services.report_dict(rep), status=status.HTTP_201_CREATED)


class RepaymentReportView(APIView):
    """The keeper confirms (with the account it went into) or declines a reported repayment."""

    def post(self, request, report_id):
        family = resolve_family_group(request)
        rep = _get(RepaymentReport.objects.select_related("loan__entity"), id=report_id, loan__entity__family_group=family)
        d = _data(request)
        if d.get("action") == "confirm":
            rep = services.confirm_repayment(actor=request.user, report=rep, account_id=d.get("account_id"))
        elif d.get("action") == "decline":
            rep = services.decline_repayment(actor=request.user, report=rep, reason=d.get("reason") or "")
        else:
            raise ValidationPlatformError("Confirm or decline.")
        return Response(services.report_dict(rep))


# --- me -------------------------------------------------------------------------------------------


class MyFinanceView(APIView):
    def get(self, request):
        family = resolve_family_group(request)
        return Response(services.my_finance(account=request.user, family_group=family))


class MyHistoryView(APIView):
    """Your money history across funds (phase 5), newest first, a page at a time."""

    def get(self, request):
        family = resolve_family_group(request)
        if wants_page(request):
            qs, row = services.my_history_query(account=request.user, family_group=family)
            return paged(request, qs, row)
        try:
            offset = max(0, int(request.query_params.get("offset") or 0))
            limit = max(1, min(int(request.query_params.get("limit") or 30), 100))
        except ValueError as exc:
            raise ValidationPlatformError("limit and offset must be whole numbers.") from exc
        return Response(services.my_history(account=request.user, family_group=family, offset=offset, limit=limit))


class TransactionExportView(APIView):
    """CSV of an entity's transactions (§44.3). Needs view access; every export
    is recorded, since it takes data out of the platform's controls."""

    def get(self, request, entity_id):
        import csv
        import io

        from django.http import HttpResponse

        from apps.platform.audit.services import record_audit

        _, entity, access = _ctx(request, entity_id, "view")
        _no_child(access)
        start, end = _date(request.query_params.get("from")), _date(request.query_params.get("to"))
        qs = entity.transactions.select_related("account", "to_account", "category", "journal").order_by("date", "created_at")
        if start:
            qs = qs.filter(date__gte=start)
        if end:
            qs = qs.filter(date__lte=end)
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(["reference", "date", "kind", "status", "amount", "currency", "exchange_rate", "account", "to_account",
                         "to_amount", "category", "description", "counterparty", "external_reference", "journal"])
        count = 0
        for t in qs.iterator():
            count += 1
            writer.writerow([t.reference, t.date, t.kind, t.status, t.amount, t.currency, t.exchange_rate, t.account.name,
                             t.to_account.name if t.to_account_id else "", t.to_amount or "", t.category.name if t.category_id else "",
                             _csv_safe(_scrub(t.description, request.user, entity.family_group)),
                             _csv_safe(_scrub(t.counterparty, request.user, entity.family_group)), _csv_safe(t.external_reference),
                             t.journal.reference if t.journal_id else ""])
        record_audit(department="D07", action="finance.exported", summary=f"Exported {count} transactions of {entity.name}",
                     actor=request.user, family_group=entity.family_group, object_type="FinancialEntity", object_id=str(entity.id))
        services._event(entity, request.user, "exported", f"Exported {count} transactions to CSV", entity, audit=False)
        response = HttpResponse(buf.getvalue(), content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = f'attachment; filename="{entity.public_id}-transactions.csv"'
        return response


def _csv_safe(value: str) -> str:
    """Neutralise spreadsheet formulas (CSV injection): a cell starting with
    = + - @ is prefixed with an apostrophe."""
    value = value or ""
    return "'" + value if value[:1] in ("=", "+", "-", "@", "\t", "\r") else value



# ---- money over any period, any accounts, any books --------------


def _summary_payload(params, entities_access, account_ids=None):
    from . import periods

    start, end, label = periods.period(params)
    entity_ids = [e.id for e, _ in entities_access]
    qs = periods.in_accounts(periods.moved(Transaction.objects.filter(entity_id__in=entity_ids), start, end), account_ids)
    expected = periods.in_accounts(Transaction.objects.filter(entity_id__in=entity_ids, status=Transaction.Status.EXPECTED,
                                                              kind=Transaction.Kind.INCOME), account_ids)
    if start:
        expected = expected.filter(date__gte=start)
    if end:
        expected = expected.filter(date__lte=end)
    totals = periods.summarize(qs.select_related("journal", "account", "to_account").prefetch_related("journal__lines"),
                               account_ids=account_ids, expected=list(expected))
    return {
        # "current": the period runs to today (or has no end), so the closing figure is "Now" and not "Ended with".
        "period": {"from": str(start) if start else None, "to": str(end) if end else None, "label": label,
                   "current": end is None or end >= timezone.localdate()},
        "totals": totals,
        # Started with + in - out + other = ended with, per currency (opening balances are not "in").
        "balances": periods.balances_over(totals, entity_ids, start, end, account_ids),
    }


class EntitySummaryView(APIView):
    """One book's money in and out over a period, for all its accounts or the ones chosen."""

    def get(self, request, entity_id):
        from . import periods

        _, entity, access = _ctx(request, entity_id, "view")
        _no_child(access)
        accounts = periods.ids(request.query_params, "accounts")
        own = {str(i) for i in entity.accounts.values_list("id", flat=True)}
        if any(a not in own for a in accounts):
            raise ValidationPlatformError("Choose accounts in this book.")
        return Response(_summary_payload(request.query_params, [(entity, access)], accounts or None))


def _readable_books(request):
    """The books this person may read the records of, optionally narrowed to ?books=a,b."""
    from . import periods

    family = resolve_family_group(request)
    chosen = set(periods.ids(request.query_params, "books"))
    out = []
    for e in services.visible_entities(account=request.user, family_group=family):
        if chosen and str(e.id) not in chosen:
            continue
        a = services.access_of(request.user, e)
        if a.view:
            out.append((e, a))
    from .area_money import group_filter

    return family, group_filter(out, request.query_params.get("group"))  # ?group=funds|businesses|properties|personal


class AllSummaryView(APIView):
    """Money in and out across the books you may read (or the ones chosen), over a period."""

    def get(self, request):
        from . import periods

        _, books = _readable_books(request)
        books = [(e, a) for e, a in books if not a.minor]
        accounts = periods.ids(request.query_params, "accounts") or None
        return Response({**_summary_payload(request.query_params, books, accounts), "books": [{"id": str(e.id), "name": e.name} for e, _ in books]})


class AllHistoryView(APIView):
    """Every movement in the books you may read, newest first, a page at a time: filter by period,
    books, accounts, money in/out/moves, and "only to or from me". Under-18s see records, not amounts."""

    def get(self, request):
        from . import periods

        family, books = _readable_books(request)
        p = request.query_params
        start, end, _label = periods.period(p) if (p.get("period") or p.get("from") or p.get("to")) else (None, None, "")
        qs = Transaction.objects.filter(entity_id__in=[e.id for e, _ in books]).exclude(status=Transaction.Status.EXPECTED)
        if start:
            qs = qs.filter(date__gte=start)
        if end:
            qs = qs.filter(date__lte=end)
        qs = periods.in_accounts(qs, periods.ids(p, "accounts") or None)
        if p.get("direction"):
            qs = qs.filter(services.direction_q(p["direction"]))
        if p.get("mine") in ("1", "true", "yes"):
            qs = qs.filter(periods.to_or_from_q(request.user, family))
        if p.get("q"):
            from .private_names import search_filter

            qs = search_filter(qs, p["q"], request.user, family) | qs.filter(reference__iexact=p["q"])
        if p.get("kind"):
            qs = qs.filter(kind=p["kind"])
        # Investments: ?investments=1 also lists the events that have no transaction (paid from outside the books, roll-overs,
        # fees, write-offs); ?investments=only shows just the investment ones. Without it the answer is what it always was.
        want = p.get("investments")
        if want == "only":
            qs = qs.filter(source_type="investment")
        minors = {e.id for e, a in books if a.minor}
        qs = qs.select_related("entity", "account__parent", "to_account__parent", "category", "journal", "charge_of").prefetch_related("journal__lines", "charges").order_by(
            "-date", "-created_at", "-reference", "-id")

        def row(t):
            r = {"id": str(t.id), "reference": t.reference, "date": str(t.date), "direction": tx_direction(t), "amount": str(t.amount),
                 "currency": t.currency, "fund": t.entity.name, "fund_id": str(t.entity_id), "account": keepers.place_label(t.account),
                 "account_id": str(t.account_id), "to_account": keepers.place_label(t.to_account) if t.to_account_id else None,
                 "kind_label": t.get_kind_display(), "status": t.status, "description": _scrub(t.description, request.user, family),
                 "category": t.category.name if t.category_id else None, **charges.charge_dicts(t), **history_investments.investment_fields(t),
                 **history_investments.deal_fields(t, request.user, family)}
            if t.entity_id in minors:
                r["amount"] = r["charge"] = None
            return r

        if want in ("1", "only"):
            events, event_row = history_investments.activities(request.user, family, books, p, start, end)
            if events is not None:
                return paged(request, history_investments.Merged(qs, events), lambda x: row(x) if isinstance(x, Transaction) else event_row(x))
        return paged(request, qs, row)


class LargePaymentAlertView(APIView):
    """D19 Phase 5 keeper alert: payments out over this amount are reported to the book's keepers."""

    def get(self, request, entity_id):
        _, entity, access = _ctx(request, entity_id)
        _no_child(access)
        rule = getattr(entity, "large_payment_alert", None)
        return Response({"threshold": str(rule.threshold) if rule else None,
                         "can_change": bool(access.keeper or access.manage)})

    def put(self, request, entity_id):
        _, entity, _ = _ctx(request, entity_id)
        return Response(services.set_large_payment_alert(actor=request.user, entity=entity,
                                                         threshold=_data(request).get("threshold")))
