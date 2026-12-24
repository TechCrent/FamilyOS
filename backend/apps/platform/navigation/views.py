from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.platform.common.api.family_context import resolve_family_group

from . import services


class PinListView(APIView):
    def get(self, request):
        return Response(services.list_pins(account=request.user, family_group=resolve_family_group(request)))

    def post(self, request):
        pin = services.add_pin(account=request.user, family_group=resolve_family_group(request),
                               kind=str(request.data.get("kind") or ""), object_type=str(request.data.get("type") or ""),
                               object_id=str(request.data.get("id") or ""))
        return Response({"pin_id": str(pin.id)}, status=status.HTTP_201_CREATED)


class PinView(APIView):
    def delete(self, request, pin_id):
        services.remove_pin(account=request.user, pin_id=pin_id)
        return Response(status=status.HTTP_204_NO_CONTENT)


class RecentView(APIView):
    def get(self, request):
        return Response(services.list_recent(account=request.user, family_group=resolve_family_group(request)))

    def post(self, request):
        services.record_opened(account=request.user, family_group=resolve_family_group(request),
                               object_type=str(request.data.get("type") or ""), object_id=str(request.data.get("id") or ""))
        return Response(status=status.HTTP_204_NO_CONTENT)

    def delete(self, request):
        services.forget_recent(account=request.user)
        return Response(status=status.HTTP_204_NO_CONTENT)
