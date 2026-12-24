from rest_framework.response import Response
from rest_framework.views import APIView

from apps.platform.common.api.family_context import resolve_family_group

from .services import authorised_feed, correction_links
from apps.surfaces.console import actor_label


class ActivityFeedView(APIView):
    def get(self, request):
        family = resolve_family_group(request)
        try:
            limit = int(request.query_params.get("limit") or 100)
        except ValueError:
            limit = 100
        events = authorised_feed(
            account=request.user,
            family_group=family,
            department=request.query_params.get("department"),
            event_type=request.query_params.get("event_type"),
            importance=request.query_params.get("importance"),
            source_object_type=request.query_params.get("source_object_type"),
            source_object_id=request.query_params.get("source_object_id"),
            q=request.query_params.get("q"),
            limit=limit,
        )
        # Batch 15, G5: corrections and withdrawals link both ways, counting only events this person may see.
        links = correction_links(events, account=request.user, family_group=family)
        return Response(
            [
                {
                    "id": str(e.id),
                    "department": e.department,
                    "event_type": e.event_type,
                    "title": e.title,
                    "summary": e.summary,
                    "importance": e.importance,
                    "status": e.status,
                    "occurred_at": e.occurred_at,
                    "source_object_type": e.source_object_type,
                    "source_object_id": e.source_object_id,
                    "actor_username": e.actor.username if e.actor else None,
                    "actor": actor_label(e.actor),
                    "correction": e.correction,
                    "corrects_id": str(e.corrects_id) if e.corrects_id in links["originals"] else None,
                    "corrected_later": links["corrected_later"].get(e.id),
                }
                for e in events
            ]
        )


class ActivityExportView(APIView):
    """X.3: the activity you can see, as CSV or PDF. The same permission filter as the feed."""

    def get(self, request):
        from apps.platform.common.exports import make_file

        from .services import authorised_feed

        family = resolve_family_group(request)
        events = authorised_feed(account=request.user, family_group=family, limit=1000)
        return Response(make_file(
            title="My activity", fmt=request.query_params.get("file") or "csv",
            note="Only what you are allowed to see.",
            sections=[("Activity", ["When", "Area", "What", "Details"],
                       [[e.created_at, e.department, e.title, e.summary] for e in events])]))
