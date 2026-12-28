from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.platform.common.api.family_context import resolve_family_group
from apps.platform.common.exceptions import ValidationPlatformError

from .models import WorkflowDefinition, WorkflowInstance


class WorkflowDefinitionListView(APIView):
    def get(self, request):
        qs = WorkflowDefinition.objects.filter(is_archived=False)
        return Response(
            [
                {
                    "id": str(d.id),
                    "code": d.code,
                    "title": d.title,
                    "owning_department": d.owning_department,
                    "participating_departments": d.participating_departments,
                    "version": d.version,
                    "is_enabled": d.is_enabled,
                    "notes": d.notes,
                }
                for d in qs
            ]
        )


class WorkflowInstanceListCreateView(APIView):
    def get(self, request):
        family = resolve_family_group(request)
        qs = WorkflowInstance.objects.filter(family_group=family, is_archived=False)
        return Response(
            [
                {
                    "id": str(i.id),
                    "title": i.title,
                    "status": i.status,
                    "definition_code": i.definition.code if i.definition else None,
                    "created_at": i.created_at,
                }
                for i in qs
            ]
        )

    def post(self, request):
        """Create a draft coordination shell only, no execution."""
        family = resolve_family_group(request)
        title = (request.data.get("title") or "").strip()
        if not title:
            raise ValidationPlatformError("title is required.")
        definition = None
        if request.data.get("definition_code"):
            try:
                definition = WorkflowDefinition.objects.get(
                    code=request.data["definition_code"], is_archived=False
                )
            except WorkflowDefinition.DoesNotExist as exc:
                raise ValidationPlatformError("Workflow definition not found.") from exc
        instance = WorkflowInstance.objects.create(
            family_group=family,
            definition=definition,
            title=title,
            status=WorkflowInstance.Status.DRAFT,
            created_by=request.user,
            metadata={
                "note": "Draft only. Execution policies deferred (Batch 8).",
            },
        )
        return Response(
            {
                "id": str(instance.id),
                "status": instance.status,
                "note": "Draft coordination record created. No workflow was executed.",
            },
            status=status.HTTP_201_CREATED,
        )


# ---- Batch 8: running workflows ------------------------------------------------------------------------

from . import services as wf  # noqa: E402
from .templates import TEMPLATES  # noqa: E402


class TemplateListView(APIView):
    def get(self, request):
        return Response([{"code": c, "title": t["title"], "description": t["description"],
                          "steps": [s["title"] for s in t["steps"]]} for c, t in TEMPLATES.items()])


class RunListView(APIView):
    def get(self, request):
        return Response(wf.mine(account=request.user, family_group=resolve_family_group(request)))

    def post(self, request):
        w = wf.start(account=request.user, family_group=resolve_family_group(request),
                     template=str(request.data.get("template") or ""), title=str(request.data.get("title") or ""),
                     participants=request.data.get("participants") or [])
        return Response(wf.present(request.user, w), status=status.HTTP_201_CREATED)


class RunView(APIView):
    def get(self, request, workflow_id):
        w = wf.get(account=request.user, family_group=resolve_family_group(request), workflow_id=workflow_id)
        return Response(wf.present(request.user, w))


class StepActionView(APIView):
    def get(self, request, workflow_id, key, action):
        w = wf.get(account=request.user, family_group=resolve_family_group(request), workflow_id=workflow_id)
        if action != "candidates":
            raise ValidationPlatformError("Unknown action.")
        return Response(wf.candidates(account=request.user, w=w, key=key))

    def post(self, request, workflow_id, key, action):
        w = wf.get(account=request.user, family_group=resolve_family_group(request), workflow_id=workflow_id)
        if action == "done":
            wf.complete(account=request.user, w=w, key=key, note=str(request.data.get("note") or ""))
        elif action == "skip":
            wf.skip(account=request.user, w=w, key=key)
        elif action == "link":
            wf.link(account=request.user, w=w, key=key, linked_id=str(request.data.get("id") or ""))
        else:
            raise ValidationPlatformError("Unknown action.")
        w.refresh_from_db()
        return Response(wf.present(request.user, w))


class CancelView(APIView):
    def post(self, request, workflow_id):
        w = wf.get(account=request.user, family_group=resolve_family_group(request), workflow_id=workflow_id)
        done = wf.cancel(account=request.user, w=w, reason=str(request.data.get("reason") or ""))
        w.refresh_from_db()
        return Response({**wf.present(request.user, w), "already_done": done})
