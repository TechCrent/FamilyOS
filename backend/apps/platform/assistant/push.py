"""FamilyAI's own phone notices. Registering this phone is the switch: while it's registered,
answers, briefings and reminders go to FamilyAI itself instead of the family app (see notifications.contacts)."""

from rest_framework import status as http
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.platform.authn.permissions import IsAuthenticatedAndUnlocked
from apps.surfaces.permissions import FamilyAISurfaceOnly

APP = "familyai"


class PushView(APIView):
    """POST {token, label?} registers this phone for FamilyAI's notices; DELETE {token?} stops them."""

    permission_classes = [IsAuthenticatedAndUnlocked, FamilyAISurfaceOnly]

    def post(self, request):
        from apps.platform.notifications import contacts

        contacts.register_push(account=request.user, token=request.data.get("token") or "",
                               label=request.data.get("label") or "", app=APP, channel_set=request.data.get("channel_set"),
                               device=getattr(getattr(request, "auth_session", None), "device", None))
        return Response({"registered": True}, status=http.HTTP_201_CREATED)

    def delete(self, request):
        from apps.platform.notifications.models import ContactMethod

        found = ContactMethod.objects.filter(account=request.user, kind=ContactMethod.Kind.PUSH, app=APP, is_active=True)
        token = (request.data.get("token") or "").strip() if hasattr(request.data, "get") else ""
        if token:
            found = found.filter(address=token)
        for contact in found:
            contact.is_active, contact.disabled_reason = False, "Switched off in FamilyAI"
            contact.save(update_fields=["is_active", "disabled_reason", "updated_at"])
        return Response(status=http.HTTP_204_NO_CONTENT)
