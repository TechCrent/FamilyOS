"""Stored files (the bytes behind documents and evidence).

Files are never served from a public URL. A file can be fetched by whoever
uploaded it, or by anyone allowed to see a document or approval request that
uses it (D11 §22.1, controlled file access). Departments that attach files
should do so through D11 documents.
"""

import hashlib

from django.http import FileResponse
from rest_framework import status
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.platform.audit.services import record_audit
from apps.platform.common.api.family_context import resolve_family_group
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError

from .models import FileAsset


def can_access_file(*, account, asset: FileAsset) -> bool:
    if asset.uploaded_by_id == account.id:
        return True
    from apps.departments.documents.services import can_view as can_view_document

    for document in asset.documents.select_related("family_group").all():
        if can_view_document(account=account, document=document):
            return True
    from apps.platform.approvals.depth import can_read_evidence

    for evidence in asset.approval_evidence.select_related("request").all():
        if can_read_evidence(request=evidence.request, actor=account):
            return True
    return False


def _get_accessible(request, file_id) -> FileAsset:
    try:
        asset = FileAsset.objects.get(id=file_id, is_archived=False)
    except FileAsset.DoesNotExist as exc:
        raise PermissionDeniedError("File not found.") from exc
    if not can_access_file(account=request.user, asset=asset):
        raise PermissionDeniedError("File not found.")
    return asset


class FileAssetListCreateView(APIView):
    parser_classes = [MultiPartParser, FormParser]

    def get(self, request):
        """Your own uploads. Files belonging to documents are listed through
        /documents/, which applies document access rules."""
        qs = FileAsset.objects.filter(is_archived=False, uploaded_by=request.user)
        family = resolve_family_group(request, required=False)
        if family:
            qs = qs.filter(family_group=family)
        return Response(
            [
                {
                    "id": str(f.id),
                    "original_filename": f.original_filename,
                    "content_type": f.content_type,
                    "size_bytes": f.size_bytes,
                    "department": f.department,
                    "storage_backend": f.storage_backend,
                    "created_at": f.created_at,
                }
                for f in qs[:100]
            ]
        )

    def post(self, request):
        upload = request.FILES.get("file")
        if not upload:
            raise ValidationPlatformError("file is required.")
        from apps.departments.documents.lifecycle import inspect_upload
        from apps.departments.documents.services import _validate_file

        _validate_file(upload)
        inspect_upload(upload)
        upload.seek(0)
        family = resolve_family_group(request, required=False)
        digest = hashlib.sha256()
        for chunk in upload.chunks():
            digest.update(chunk)
        upload.seek(0)
        asset = FileAsset.objects.create(
            family_group=family,
            uploaded_by=request.user,
            department=request.data.get("department") or "",
            original_filename=upload.name,
            content_type=getattr(upload, "content_type", "") or "",
            size_bytes=upload.size,
            checksum_sha256=digest.hexdigest(),
            file=upload,
            required_permissions=request.data.get("required_permissions") or [],
            storage_backend="local",
        )
        return Response(
            {
                "id": str(asset.id),
                "original_filename": asset.original_filename,
                "checksum_sha256": asset.checksum_sha256,
                "storage_backend": asset.storage_backend,
            },
            status=status.HTTP_201_CREATED,
        )


class FileAssetDetailView(APIView):
    def get(self, request, file_id):
        asset = _get_accessible(request, file_id)
        return Response(
            {
                "id": str(asset.id),
                "original_filename": asset.original_filename,
                "content_type": asset.content_type,
                "size_bytes": asset.size_bytes,
                "checksum_sha256": asset.checksum_sha256,
                # An access-checked endpoint, never a public storage URL.
                "download_url": f"/api/v1/files/{asset.id}/download/",
                "department": asset.department,
            }
        )


class FileAssetDownloadView(APIView):
    def get(self, request, file_id):
        asset = _get_accessible(request, file_id)
        record_audit(
            department=asset.department or "D11",
            action="file.downloaded",
            summary=f"File downloaded: {asset.original_filename}",
            actor=request.user,
            family_group=asset.family_group,
            object_type="FileAsset",
            object_id=str(asset.id),
        )
        return FileResponse(
            asset.file.open("rb"),
            as_attachment=True,
            filename=asset.original_filename,
            content_type=asset.content_type or "application/octet-stream",
        )
