from rest_framework.response import Response
from rest_framework.views import APIView

from apps.platform.common.api.family_context import resolve_family_group
from apps.platform.common.exceptions import ValidationPlatformError

from .models import SavedSearch, SearchHistoryEntry
from .services import CHANGED_WINDOWS, clear_history, run_search


class SearchView(APIView):
    def get(self, request):
        family = resolve_family_group(request)
        query = (request.query_params.get("q") or "").strip()
        if not query:
            raise ValidationPlatformError("Query parameter 'q' is required.")
        changed = request.query_params.get("changed") or None
        if changed and changed not in CHANGED_WINDOWS:
            raise ValidationPlatformError("changed must be week, month or year.")
        found = run_search(
            account=request.user,
            family_group=family,
            query=query,
            department=request.query_params.get("department"),
            object_type=request.query_params.get("object_type"),
            changed=changed,
        )
        results = found["results"]
        # Group by department for presentation.
        grouped: dict[str, list] = {}
        for item in results:
            grouped.setdefault(item["department"], []).append(item)
        return Response(
            {
                "query": query,
                "corrected_query": found["corrected_query"],
                "result_count": len(results),
                "results": results,
                "grouped_by_department": grouped,
            }
        )


class SearchHistoryView(APIView):
    def get(self, request):
        entries = SearchHistoryEntry.objects.filter(account=request.user)[:50]
        return Response(
            [
                {
                    "id": str(e.id),
                    "query": e.query,
                    "filters": e.filters,
                    "result_count_visible": e.result_count_visible,
                    "created_at": e.created_at,
                }
                for e in entries
            ]
        )

    def delete(self, request):
        """Clear your own search history (Batch 15, G6)."""
        return Response({"cleared": clear_history(account=request.user)})


class SavedSearchListCreateView(APIView):
    def get(self, request):
        qs = SavedSearch.objects.filter(account=request.user)
        return Response(
            [
                {
                    "id": str(s.id),
                    "name": s.name,
                    "query": s.query,
                    "filters": s.filters,
                    "is_shared": s.is_shared,
                }
                for s in qs
            ]
        )

    def post(self, request):
        name = (request.data.get("name") or "").strip()
        query = (request.data.get("query") or "").strip()
        if not name or not query:
            raise ValidationPlatformError("name and query are required.")
        saved = SavedSearch.objects.create(
            account=request.user,
            name=name,
            query=query,
            filters=request.data.get("filters") or {},
            is_shared=bool(request.data.get("is_shared", False)),
        )
        return Response(
            {
                "id": str(saved.id),
                "name": saved.name,
                "query": saved.query,
                "filters": saved.filters,
                "is_shared": saved.is_shared,
                "note": "Sharing a saved search does not grant access to its results.",
            },
            status=201,
        )
