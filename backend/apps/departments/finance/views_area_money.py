"""Business and property money: the Money section, choosing and removing a book, and putting rent, deposits and repairs in
Finance (area_money.py, area_money_records.py). Every rule is in those files; these views only carry the answers."""

from __future__ import annotations

from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.platform.common.api.family_context import resolve_family_group

from .charges import charged
from . import area_money, area_money_records as records
from .views import _data


def _tx(tx) -> dict:
    """A Finance record, or the journal entry when a deposit was kept with nothing paid back."""
    return {"id": str(tx.id), "reference": tx.reference, "entity_id": str(tx.entity_id), "amount": str(getattr(tx, "amount", "") or ""),
            "currency": getattr(tx, "currency", "")}


def _property(request, property_id):
    family = resolve_family_group(request)
    prop, _ = area_money.area_for(request.user, family, "property", property_id)
    return prop


class AreaMoneyView(APIView):
    """GET: the Money section of a business or property (what this person may see of its book)."""

    def get(self, request, kind, area_id):
        family = resolve_family_group(request)
        return Response(area_money.section(actor=request.user, family=family, kind=kind, area_id=area_id, params=request.query_params))


class AreaBookView(APIView):
    """POST {action: create | use | remove, entity_id, name, currency, reason}."""

    def post(self, request, kind, area_id):
        family, d = resolve_family_group(request), _data(request)
        action = d.get("action") or ""
        if action == "remove":
            area_money.remove_book(actor=request.user, family=family, kind=kind, area_id=area_id, reason=d.get("reason") or "")
        elif action in ("create", "use"):
            area_money.set_book(actor=request.user, family=family, kind=kind, area_id=area_id, entity_id=d.get("entity_id"),
                                create=action == "create", name=d.get("name") or "", currency=d.get("currency") or "", reason=d.get("reason") or "")
        else:
            from apps.platform.common.exceptions import ValidationPlatformError

            raise ValidationPlatformError("Choose what to do with its book.")
        return Response(area_money.section(actor=request.user, family=family, kind=kind, area_id=area_id, params={}),
                        status=status.HTTP_200_OK)


class BooksToUseView(APIView):
    """The books this person manages. ?kind=&area_id= for one place: a private one is offered only its owner's own."""

    def get(self, request):
        q = request.query_params
        return Response({"books": area_money.books_to_use(request.user, resolve_family_group(request), q.get("kind") or None, q.get("area_id") or None)})


class BookAreaView(APIView):
    """From a book: does a business or property use it, and (only if this person may see it) which."""

    def get(self, request, entity_id):
        return Response(area_money.area_of_book(request.user, resolve_family_group(request), entity_id))


class PropertyPaymentRecordView(APIView):
    """POST {account_id, date?}: verified rent as Rental income, or a verified deposit as money held."""

    def post(self, request, property_id, payment_id):
        d = _data(request)
        tx = records.record_payment(actor=request.user, prop=_property(request, property_id), payment_id=payment_id,
                                    account_id=d.get("account_id"), date=d.get("date") or None)
        return Response(_tx(tx), status=status.HTTP_201_CREATED)


class PropertyRepairRecordView(APIView):
    """POST {account_id, date?}: a finished repair as Property and maintenance."""

    @charged
    def post(self, request, property_id, request_id):
        d = _data(request)
        tx = records.record_repair(actor=request.user, prop=_property(request, property_id), request_id=request_id,
                                   account_id=d.get("account_id"), date=d.get("date") or None)
        return Response(_tx(tx), status=status.HTTP_201_CREATED)


class PropertyDepositReturnView(APIView):
    """POST {account_id, returned, kept?, reason?, date?}: pay a deposit back, all or part."""

    @charged
    def post(self, request, property_id, tenancy_id):
        d = _data(request)
        tx = records.return_deposit(actor=request.user, prop=_property(request, property_id), tenancy_id=tenancy_id,
                                    account_id=d.get("account_id"), returned=d.get("returned"), kept=d.get("kept") or 0,
                                    reason=d.get("reason") or "", date=d.get("date") or None)
        return Response(_tx(tx), status=status.HTTP_201_CREATED)


class PropertyDepositKeptUndoView(APIView):
    """POST {reason}: undo a deposit that was kept with nothing paid back."""

    def post(self, request, property_id, return_id):
        d = _data(request)
        records.undo_keep(actor=request.user, prop=_property(request, property_id), return_id=return_id, reason=d.get("reason") or "")
        return Response({"ok": True})
