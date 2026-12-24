from rest_framework.response import Response
from rest_framework.views import APIView

from apps.platform.common.api.family_context import resolve_family_group
from apps.platform.common.exceptions import ValidationPlatformError

from .models import CommandDefinition, CommandHistoryEntry
from .services import assist_only, command_visible_to, discover_commands, preview_command


class CommandDiscoverView(APIView):
    def get(self, request):
        family = resolve_family_group(request)
        commands = discover_commands(
            account=request.user,
            family_group=family,
            query=request.query_params.get("q", ""),
            department=request.query_params.get("department"),
        )
        return Response(
            [
                {
                    **preview_command(cmd),
                    "id": str(cmd.id),
                }
                for cmd in commands
            ]
        )


class CommandAssistView(APIView):
    """Assist-only natural-language surface. Never executes operations."""

    def post(self, request):
        family = resolve_family_group(request)
        payload = assist_only(
            account=request.user,
            family_group=family,
            question=request.data.get("question") or request.data.get("q") or "",
        )
        return Response(payload)


class CommandPreviewView(APIView):
    def get(self, request, code):
        family = resolve_family_group(request)
        try:
            command = CommandDefinition.objects.get(
                code=code, is_enabled=True, is_archived=False
            )
        except CommandDefinition.DoesNotExist as exc:
            raise ValidationPlatformError("Command not found.") from exc
        # Same rule as discovery: a command the user cannot use is treated as
        # not existing, so preview cannot reveal it.
        if not command_visible_to(command=command, account=request.user, family_group=family):
            raise ValidationPlatformError("Command not found.")
        CommandHistoryEntry.objects.create(
            account=request.user,
            command=command,
            phase=CommandHistoryEntry.Phase.SELECTED,
            context={"preview": True},
        )
        return Response(preview_command(command))


class CommandHistoryView(APIView):
    def get(self, request):
        entries = CommandHistoryEntry.objects.filter(account=request.user)[:100]
        return Response(
            [
                {
                    "id": str(e.id),
                    "command_code": e.command.code if e.command else None,
                    "phase": e.phase,
                    "query": e.query,
                    "success": e.success,
                    "created_at": e.created_at,
                }
                for e in entries
            ]
        )
