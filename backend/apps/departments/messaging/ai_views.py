"""Endpoints for FamilyAI in a chat: record an event from it, and what people do with the draft."""

from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.platform.common.api.family_context import resolve_family_group

from . import services


class RecordEventView(APIView):
    """The chat's "Record an event" action: the same as writing `@ai record this`."""

    def post(self, request, conversation_id):
        from apps.platform.assistant import in_chat

        family = resolve_family_group(request)
        conv, member = services.get_conversation(account=request.user, conversation_id=conversation_id,
                                                 family_group=family, write=True)
        called = in_chat.start(conversation=conv, member=member, account=request.user, kind="record",
                               question=str(request.data.get("note") or "")[:300])
        return Response(called, status=status.HTTP_202_ACCEPTED if called.get("writing") else status.HTTP_200_OK)


class DraftView(APIView):
    """`action` is suggest, edit, add or drop; each goes through assistant/chat_events.py, which says who may."""

    def post(self, request, conversation_id, draft_id, action):
        from django.http import Http404

        from apps.platform.assistant import chat_events as events

        if action not in {"suggest", "edit", "add", "drop"}:
            raise Http404
        who = dict(account=request.user, family_group=resolve_family_group(request), conversation_id=conversation_id,
                   draft_id=draft_id)
        d = request.data
        if action == "suggest":
            return Response(events.suggest(**who, text=d.get("text") or ""))
        if action == "edit":
            return Response(events.edit(**who, changes=dict(d.items()) if hasattr(d, "items") else {}))
        if action == "add":
            return Response(events.add(**who, privacy=str(d.get("privacy") or ""), people_ids=d.get("people_ids")))
        return Response(events.drop(**who))
