"""Banks, wallets and their charges: the list, what one movement would cost, and the charge on a record."""

from __future__ import annotations

from decimal import Decimal

from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.platform.common.api.family_context import resolve_family_group
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError

from . import charges, ledger, services
from .models import FinancialAccount, FinancialEntity, Transaction
from .models_charges import ChargeProvider
from .views import _ctx, _data, _get, tx_dict

NOT_FOUND = "Not found, or you don't have access to it."


def _member(request):
    """The list is the family's: someone in the Circle has no use for it."""
    family = resolve_family_group(request)
    services._member(request.user, family)
    return family


def _in_book(account, entity) -> bool:
    """Sees the book's records or keeps one of its accounts; someone shown only the total learns nothing of its accounts."""
    a = services.access_of(account, entity)
    if a.minor:
        return False  # amounts are hidden from them, and a charge would give one away
    return bool(a.view or a.manage or a.approve or a.owner or a.guardian or a.keeper)


def _book(request, family, value):
    if not value:
        return None
    entity = FinancialEntity.objects.filter(id=value, family_group=family, is_archived=False).first() if services.marks._is_uuid(value) else None
    if entity is None or not _in_book(request.user, entity):
        raise PermissionDeniedError(NOT_FOUND)
    return entity


class ProvidersView(APIView):
    """GET ?entity_id=: the family's banks and wallets, with that book's own. POST {name, kind, rates?, entity_id?}."""

    def get(self, request):
        family = _member(request)
        entity = _book(request, family, request.query_params.get("entity_id"))
        return Response({
            "providers": [charges.provider_dict(p, request.user, family) for p in charges.providers(family, entity)],
            "movements": {k: [{"key": a, "label": b} for a, b in v] for k, v in charges.MOVEMENTS.items()},
            "can_edit": services.can_assign_roles(request.user, family)})

    def post(self, request):
        family, d = _member(request), _data(request)
        row = charges.save_provider(actor=request.user, family_group=family, d=d, entity=_book(request, family, d.get("entity_id")))
        return Response(charges.provider_dict(row, request.user, family), status=status.HTTP_201_CREATED)


class ProviderView(APIView):
    """PATCH {name?, rates?, checked?, archive?}."""

    def patch(self, request, provider_id):
        family = _member(request)
        row = ChargeProvider.objects.select_related("entity").filter(id=provider_id, family_group=family, is_archived=False).first()
        if row is None or (row.entity_id and not _in_book(request.user, row.entity)):
            raise PermissionDeniedError(NOT_FOUND)
        row = charges.save_provider(actor=request.user, family_group=family, d=_data(request), row=row)
        return Response(charges.provider_dict(row, request.user, family))


class SuggestView(APIView):
    """GET ?account_id=&amount=&to_account_id=&movement=: the charge a form shows. Reads only, so the web app needs no passkey."""

    def _account(self, request, family, value):
        fa = FinancialAccount.objects.select_related("entity__family_group", "provider").filter(
            id=value, entity__family_group=family, is_archived=False).first() if services.marks._is_uuid(value) else None
        if fa is None or not _in_book(request.user, fa.entity):
            raise PermissionDeniedError(NOT_FOUND)
        return fa

    def get(self, request):
        family, q = _member(request), request.query_params
        fa = self._account(request, family, q.get("account_id"))
        to = self._account(request, family, q["to_account_id"]) if q.get("to_account_id") else None
        amount = None
        if q.get("amount"):
            try:
                amount = ledger.money(q["amount"])
            except ValidationPlatformError:
                amount = None  # still being typed
            if amount is not None and not Decimal(0) < amount < Decimal("1e15"):
                amount = None
        return Response(charges.suggest(actor=request.user, fa=fa, amount=amount, to=to, movement=q.get("movement") or ""))


class TransactionChargeView(APIView):
    """POST {amount, movement?}: add, change or (empty, or 0) remove the charge on a record."""

    def post(self, request, entity_id, tx_id):
        _, entity, _ = _ctx(request, entity_id)
        tx = _get(Transaction, id=tx_id, entity=entity)
        d = _data(request)
        charges.change(actor=request.user, tx=tx, amount=d.get("amount"), movement=d.get("movement") or "")
        tx = Transaction.objects.get(pk=tx.pk)
        return Response({**tx_dict(tx, request.user), "actions": services.tx_actions(request.user, tx)})
