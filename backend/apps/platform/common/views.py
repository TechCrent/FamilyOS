from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from .departments import DEPARTMENTS


class HealthView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request):
        return Response({"status": "ok", "service": "familyos"})


class DepartmentListView(APIView):
    # Uses DEFAULT_PERMISSION_CLASSES (authenticated + unlocked session).

    def get(self, request):
        return Response(
            [
                {
                    "id": dept.id,
                    "name": dept.name,
                    "specification_status": dept.specification_status,
                }
                for dept in DEPARTMENTS.values()
            ]
        )


class UndoView(APIView):
    """Undo a task, event or contact created in the last 10 seconds (Batch 8.3)."""

    def post(self, request):
        from .undo import undo

        kind = undo(account=request.user, token=str(request.data.get("token") or ""))
        return Response({"undone": kind})
