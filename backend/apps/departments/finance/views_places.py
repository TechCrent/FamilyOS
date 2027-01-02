"""Books for places, money sent to be recorded, and the places a record belongs to (place_books.py, submissions.py, marks_api.py).
Every rule is in those files; these views only carry the answers."""

from __future__ import annotations

from rest_framework import status
from rest_framework.exceptions import NotFound
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.platform.common.api.family_context import resolve_family_group

from .charges import charged
from . import marks_api, place_books, services, submissions, submissions_view
from .models import Transaction
from .views import _ctx, _data, _get, role_candidates, tx_dict


class PlaceSetUpView(APIView):
    """GET: {people: [{id, name}]}, who may keep its money or approve (none for a private place). POST {name, currency, account_name, account_type, institution_name?, keeper_id?, approver_id?}: its book, first account, access, approver."""

    def get(self, request, kind, place_id):
        family = resolve_family_group(request)
        private = place_books.check_may_set_up(request.user, family, kind, place_id)
        return Response({"people": [] if private else [{"id": p["id"], "name": p["name"]} for p in role_candidates(family)]})

    def post(self, request, kind, place_id):
        family = resolve_family_group(request)
        out = place_books.set_up(actor=request.user, family=family, kind_name=kind, place_id=place_id, d=_data(request))
        return Response(out, status=status.HTTP_201_CREATED)


class SubmissionListView(APIView):
    """GET: what I sent (?status=). POST {target_type, target_id, direction, amount, date, description, category_id?, document_id?}: send."""

    def get(self, request):
        family = resolve_family_group(request)
        return Response(submissions_view.mine(request.user, family, request.query_params.get("status") or None))

    def post(self, request):
        family = resolve_family_group(request)
        sub = submissions.send(actor=request.user, family=family, d=_data(request))
        return Response(submissions_view.mine_dict(sub, request.user), status=status.HTTP_201_CREATED)


class SubmissionWaitingView(APIView):
    """GET: what waits for my yes."""

    def get(self, request):
        return Response(submissions_view.waiting_for(request.user, resolve_family_group(request)))


class SubmissionPlacesView(APIView):
    """GET: the places I may send money for, and whether each has a book yet."""

    def get(self, request):
        return Response(submissions.places_for_sending(request.user, resolve_family_group(request)))


class SubmissionView(APIView):
    def get(self, request, sub_id):
        return Response(submissions_view.one(request.user, resolve_family_group(request), sub_id))


class SubmissionActionView(APIView):
    """POST confirm {account_id, category_id?, date?, allow_duplicate?} | decline {reason} | withdraw."""

    @charged
    def post(self, request, sub_id, action):
        family, d = resolve_family_group(request), _data(request)
        if action == "confirm":
            sub = submissions.confirm(actor=request.user, family=family, sub_id=sub_id, d=d)
        elif action == "decline":
            sub = submissions.decline(actor=request.user, family=family, sub_id=sub_id, reason=d.get("reason") or "")
        elif action != "withdraw":
            raise NotFound()
        else:
            sub = submissions.withdraw(actor=request.user, family=family, sub_id=sub_id)
        return Response(submissions_view.dict_for(sub, request.user))


class PlacesToMarkView(APIView):
    """GET: the places this person may mark money for in this book: [{id, kind, name}]."""

    def get(self, request, entity_id):
        family, entity, _ = _ctx(request, entity_id)
        return Response({"places": marks_api.places_to_mark(request.user, family, entity)})


class TransactionMarksView(APIView):
    """GET: the places a record belongs to. POST {marks: [{target_type, target_id, amount?}]}: change them (an empty list clears them)."""

    def get(self, request, entity_id, tx_id):
        _, entity, access = _ctx(request, entity_id, "view")
        tx = _get(Transaction, id=tx_id, entity=entity)
        return Response({"marks": [] if access.minor else marks_api.rows_by_id("transaction", [tx.id], request.user)[str(tx.id)],
                         "can_change": marks_api.may_change(request.user, tx)})

    def post(self, request, entity_id, tx_id):
        _, entity, _ = _ctx(request, entity_id)
        tx = _get(Transaction, id=tx_id, entity=entity)
        d = _data(request)
        marks_api.change(actor=request.user, tx=tx, rows=d.get("marks") if d.get("marks") is not None else [])
        return Response({**tx_dict(tx, request.user), "actions": services.tx_actions(request.user, tx),
                         "marks": marks_api.rows_by_id("transaction", [tx.id], request.user)[str(tx.id)]})
