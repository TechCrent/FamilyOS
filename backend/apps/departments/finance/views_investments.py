"""Investments API. The services decide who
sees and does what; these views only read the request and shape the answer."""

import csv
import datetime
import io

from django.db.models import Q
from django.http import HttpResponse
from django.utils import timezone
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.platform.common.api.family_context import resolve_family_group
from apps.platform.common.exceptions import ValidationPlatformError
from apps.platform.common.paging import paged

from .charges import charged
from . import investments as inv_s
from . import services, totals
from .models import Investment


def _data(request) -> dict:
    return request.data.dict() if hasattr(request.data, "dict") else dict(request.data)


def _date(value, what):
    try:
        return datetime.date.fromisoformat(str(value))
    except (TypeError, ValueError) as exc:
        raise ValidationPlatformError(f"Give the {what} as YYYY-MM-DD.") from exc


def _uuid(value, what):
    import uuid

    try:
        return uuid.UUID(str(value))
    except ValueError as exc:
        raise ValidationPlatformError(f"That {what} isn't valid.") from exc


def _filtered(request, qs):
    p = request.query_params
    if p.get("q"):
        qs = qs.filter(Q(name__icontains=p["q"]) | Q(platform__icontains=p["q"]) | Q(reference__icontains=p["q"]))
    for key in ("kind", "status", "risk"):
        if p.get(key):
            qs = qs.filter(**{key: p[key]})
    if p.get("platform"):
        qs = qs.filter(platform__iexact=p["platform"])
    if p.get("book"):
        qs = qs.filter(entity_id=_uuid(p["book"], "book"))
    if p.get("investor"):
        qs = qs.filter(investors__person_id=_uuid(p["investor"], "investor"))
    if p.get("from"):
        qs = qs.filter(invested_on__gte=_date(p["from"], "start date"))
    if p.get("to"):
        qs = qs.filter(invested_on__lte=_date(p["to"], "end date"))
    if p.get("confirmation"):
        qs = qs.filter(confirmation=p["confirmation"])
    return qs.distinct()


def _rows(request, qs):
    today = timezone.localdate()
    return paged(request, qs, lambda i: inv_s.summary(i, inv_s.rights(request.user, i), today))


class MyInvestmentsView(APIView):
    """The phone's Investments page: the ones you're tagged on (§7)."""

    def get(self, request):
        family = resolve_family_group(request)
        services._member(request.user, family)
        return _rows(request, _filtered(request, inv_s.tagged_investments(request.user, family)))


class InvestmentRegisterView(APIView):
    """Every investment you may see, with filters (the console's register, §8)."""

    def get(self, request):
        family = resolve_family_group(request)
        return _rows(request, _filtered(request, inv_s.visible_investments(request.user, family)))


class InvestmentSummaryView(APIView):
    """The figures at the top of the Investments page, for the same investments as its list: all you may see, or with ?mine=1
    only the ones you're tagged on. "all" and "yours" say how many each list has."""

    def get(self, request):
        family = resolve_family_group(request)
        services._member(request.user, family)
        everything = _filtered(request, inv_s.visible_investments(request.user, family))
        yours = _filtered(request, inv_s.tagged_investments(request.user, family))
        rows = yours if request.query_params.get("mine") else everything
        return Response({**totals.investment_summary(request.user, family, rows.prefetch_related("activity")),
                         "all": everything.count(), "yours": yours.count()})


class InvestmentAnalysisView(APIView):
    def get(self, request):
        family = resolve_family_group(request)
        qs = _filtered(request, inv_s.visible_investments(request.user, family)).prefetch_related("activity", "investors")
        return Response(inv_s.analysis(request.user, family, list(qs)))


class InvestmentDatesView(APIView):
    """Dates money can be taken, for the calendar (§4)."""

    def get(self, request):
        family = resolve_family_group(request)
        start = _date(request.query_params.get("from"), "start date")
        end = _date(request.query_params.get("to"), "end date")
        if end < start or (end - start).days > 400:
            raise ValidationPlatformError("Ask for up to 400 days at a time.")
        return Response(inv_s.dates_between(request.user, family, start, end))


class PlatformsView(APIView):
    def get(self, request):
        return Response(inv_s.platforms(request.user, resolve_family_group(request)))


class BookInvestmentsView(APIView):
    """A book's investments, and adding one."""

    def get(self, request, entity_id):
        family = resolve_family_group(request)
        entity, access = services.get_entity(request.user, family, entity_id, "summary")
        qs = Investment.objects.filter(entity=entity).select_related("entity").order_by("-invested_on", "-created_at", "id")
        if not access.view or access.minor:
            # Totals only, for summary access (§3.3 of the finance spec), and under-18s in a family fund.
            mine = inv_s.tagged_investments(request.user, family).filter(entity=entity)
            return _rows(request, mine)
        return _rows(request, _filtered(request, qs))

    @charged
    def post(self, request, entity_id):
        family = resolve_family_group(request)
        entity, _ = services.get_entity(request.user, family, entity_id, "manage")
        inv = inv_s.create_investment(actor=request.user, entity=entity, data=_data(request))
        return Response(inv_s.detail(inv, inv_s.rights(request.user, inv), request.user), status=status.HTTP_201_CREATED)


class InvestmentDetailView(APIView):
    def get(self, request, investment_id):
        inv, r = inv_s.get_investment(request.user, resolve_family_group(request), investment_id)
        return Response(inv_s.detail(inv, r, request.user))

    def patch(self, request, investment_id):
        inv, _ = inv_s.get_investment(request.user, resolve_family_group(request), investment_id)
        inv = inv_s.update_investment(actor=request.user, inv=inv, data=_data(request))
        return Response(inv_s.detail(inv, inv_s.rights(request.user, inv), request.user))


class InvestmentRecordView(APIView):
    @charged
    def post(self, request, investment_id):
        family = resolve_family_group(request)
        inv, _ = inv_s.get_investment(request.user, family, investment_id)
        d = _data(request)
        inv_s.record(actor=request.user, inv=inv, kind=(d.get("kind") or "").strip(), data=d)
        inv, r = inv_s.get_investment(request.user, family, investment_id)
        return Response(inv_s.detail(inv, r, request.user), status=status.HTTP_201_CREATED)


class InvestmentConfirmView(APIView):
    def post(self, request, investment_id):
        family = resolve_family_group(request)
        inv, _ = inv_s.get_investment(request.user, family, investment_id)
        d = _data(request)
        if d.get("dispute"):
            inv = inv_s.dispute(actor=request.user, inv=inv, reason=d.get("reason") or "")
        else:
            inv = inv_s.confirm(actor=request.user, inv=inv)
        return Response(inv_s.detail(inv, inv_s.rights(request.user, inv), request.user))


class InvestmentHistoryView(APIView):
    def get(self, request, investment_id):
        inv, r = inv_s.get_investment(request.user, resolve_family_group(request), investment_id)
        return Response(inv_s.history(inv, r))


class TaxSummaryView(APIView):
    """Per book and year (§8), as JSON or `?as=csv` (DRF keeps `format` for itself)."""

    def get(self, request, entity_id):
        family = resolve_family_group(request)
        entity, _ = services.get_entity(request.user, family, entity_id, "view")
        try:
            year = int(request.query_params.get("year") or timezone.localdate().year)
        except ValueError as exc:
            raise ValidationPlatformError("Give the year as a number.") from exc
        out = inv_s.tax_summary(request.user, entity, year)
        if request.query_params.get("as") != "csv":
            return Response(out)
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["Date", "Investment", "Reference", "Kind", "Where", "What", "Currency", "Amount"])
        for r in out["rows"]:
            w.writerow([r["date"], r["investment"], r["reference"], r["kind"], r["platform"], r["what"], r["currency"], r["amount"]])
        w.writerow([])
        w.writerow(["Payouts received", out["totals"]["income"]])
        w.writerow(["Gains", out["totals"]["gain"]])
        w.writerow(["Losses", out["totals"]["loss"]])
        w.writerow(["Net", out["net"]])
        resp = HttpResponse(buf.getvalue(), content_type="text/csv; charset=utf-8")
        resp["Content-Disposition"] = f'attachment; filename="investments-{year}.csv"'
        return resp


class RegisterExportView(APIView):
    """The register as CSV (§8 exports)."""

    def get(self, request):
        family = resolve_family_group(request)
        today = timezone.localdate()
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["Reference", "Name", "Kind", "Where", "Book", "Currency", "Invested on", "Amount invested", "Still in", "Worth",
                    "Expected return", "Next date", "Status", "Confirmation"])
        for i in _filtered(request, inv_s.visible_investments(request.user, family)):
            row = inv_s.summary(i, inv_s.rights(request.user, i), today)
            nxt = row["next"]
            w.writerow([row["reference"], row["name"], row["kind_label"], row["platform"], row["book"], row["currency"], row["invested_on"],
                        row["amount_invested"] or "", row["capital"] or "", row["worth"] or "", row["return_label"],
                        nxt["date"] if nxt else "", row["status_label"], row["confirmation"]])
        resp = HttpResponse(buf.getvalue(), content_type="text/csv; charset=utf-8")
        resp["Content-Disposition"] = 'attachment; filename="investments.csv"'
        return resp
