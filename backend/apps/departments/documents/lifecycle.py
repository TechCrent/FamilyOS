"""D11 Phase 2: safer intake, versions, integrity, previews, superseding,
retention, legal holds and disposal.

Rules kept here:
  - a file's content must match its type, known executables are refused,
    the EICAR test file is always refused, and a configured virus scanner
    (ClamAV) must pass it (§6.2);
  - each version keeps its own file and checksum; nothing overwrites an
    earlier version; restoring adds a new version (§8);
  - previews are derived and never mistaken for, or stored as, the
    original (§8.4);
  - reaching a retention date only flags a document for review; disposal
    needs the records permission, a second approver, and no legal hold, and
    leaves a disposal record behind (§15);
  - editing rights alone never allow disposal (§15.4).
"""

from __future__ import annotations

import datetime
import hashlib
import io
import logging
import os
import threading
import socket
import struct

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.platform.audit.services import record_audit
from apps.platform.authz.services import has_permission
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError

from .models import DisposalRecord, Document, DocumentEvent, DocumentVersion, RetentionRule
from .services import can_edit, can_view

PERM_RECORDS = "d11.records.manage"
PERM_DISPOSE = "d11.records.dispose"
PERM_HOLD = "d11.legal_hold.manage"
EICAR = b"X5O!P%@AP[4\\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*"
TEXT_TYPES = {".txt", ".md", ".csv"}
IMAGE_TYPES = {".jpg", ".jpeg", ".png", ".gif", ".webp"}
MAX_PREVIEW_PIXELS = 40_000_000
PREVIEW_TYPES = IMAGE_TYPES | TEXT_TYPES | {".pdf"}
SIGNATURES = {
    ".pdf": [b"%PDF"],
    ".png": [b"\x89PNG"],
    ".jpg": [b"\xff\xd8\xff"], ".jpeg": [b"\xff\xd8\xff"],
    ".gif": [b"GIF87a", b"GIF89a"],
    ".docx": [b"PK\x03\x04"], ".xlsx": [b"PK\x03\x04"], ".pptx": [b"PK\x03\x04"],
    ".odt": [b"PK\x03\x04"], ".ods": [b"PK\x03\x04"], ".odp": [b"PK\x03\x04"], ".zip": [b"PK\x03\x04", b"PK\x05\x06"],
    ".doc": [b"\xd0\xcf\x11\xe0"], ".xls": [b"\xd0\xcf\x11\xe0"], ".ppt": [b"\xd0\xcf\x11\xe0"],
    ".tif": [b"II*\x00", b"MM\x00*"], ".tiff": [b"II*\x00", b"MM\x00*"],
    ".rtf": [b"{\\rtf"],
    ".wav": [b"RIFF"],
}
EXECUTABLES = [b"MZ", b"\x7fELF", b"\xca\xfe\xba\xbe", b"\xcf\xfa\xed\xfe", b"#!"]


def _event(doc, actor, action, summary):
    DocumentEvent.objects.create(document=doc, actor=actor, action=action, summary=summary[:255])
    record_audit(department="D11", action=f"document.{action}", summary=f"{summary}, {doc.title}"[:255], actor=actor,
                 family_group=doc.family_group, object_type="Document", object_id=str(doc.id))


# --- intake -------------------------------------------------------------------------------


def _head(upload, n=8192) -> bytes:
    upload.seek(0)
    data = upload.read(n)
    upload.seek(0)
    return data


def _contains_eicar(upload) -> bool:
    upload.seek(0)
    tail = b""
    for chunk in upload.chunks():
        if EICAR in tail + chunk:
            upload.seek(0)
            return True
        tail = chunk[-len(EICAR):]
    upload.seek(0)
    return False


def _clamav(upload) -> str:
    """INSTREAM to clamd. Returns 'clean' or raises on a finding or error."""
    host = getattr(settings, "CLAMAV_HOST", "localhost")
    port = int(getattr(settings, "CLAMAV_PORT", 3310))
    try:
        with socket.create_connection((host, port), timeout=30) as sock:
            sock.sendall(b"zINSTREAM\0")
            upload.seek(0)
            for chunk in upload.chunks(64 * 1024):
                sock.sendall(struct.pack("!L", len(chunk)) + chunk)
            sock.sendall(struct.pack("!L", 0))
            reply = sock.recv(4096).decode(errors="replace").strip("\0 \n")
    except OSError as exc:
        # Fail closed: an unreachable scanner never lets a file through unscanned.
        raise ValidationPlatformError("The virus scanner isn't available right now. Try again shortly.") from exc
    finally:
        upload.seek(0)
    if reply.endswith("OK"):
        return "clean"
    if "FOUND" in reply:
        raise ValidationPlatformError("This file was refused: the virus scanner flagged it.")
    raise ValidationPlatformError("The virus scanner couldn't check this file.")


def inspect_upload(upload) -> str:
    """Content checks before anything is stored. Returns the scan status."""
    ext = os.path.splitext(upload.name or "")[1].lower()
    head = _head(upload)
    if any(head.startswith(sig) for sig in EXECUTABLES):
        raise ValidationPlatformError("Programs and scripts can't be stored as documents.")
    expected = SIGNATURES.get(ext)
    if expected and not any(head.startswith(sig) for sig in expected):
        raise ValidationPlatformError(f"This file's contents don't match its '{ext}' type, so it was refused.")
    if ext == ".webp" and not (head.startswith(b"RIFF") and head[8:12] == b"WEBP"):
        raise ValidationPlatformError("This file's contents don't match its '.webp' type, so it was refused.")
    if ext in TEXT_TYPES and b"\x00" in head:
        raise ValidationPlatformError(f"This doesn't look like a text file, so it was refused as '{ext}'.")
    if _contains_eicar(upload):
        raise ValidationPlatformError("This file was refused: it matches a known virus test signature.")
    if (getattr(settings, "DOCUMENT_SCANNER", "") or "").lower() == "clamav":
        return _clamav(upload)
    return "not_scanned"


def checksum(upload) -> str:
    digest = hashlib.sha256()
    upload.seek(0)
    for chunk in upload.chunks():
        digest.update(chunk)
    upload.seek(0)
    return digest.hexdigest()


def find_duplicate(*, account, family_group, digest: str, exclude_id=None):
    """A document with the same content that this person can already see."""
    from apps.platform.files.models import FileAsset

    assets = FileAsset.objects.filter(family_group=family_group, checksum_sha256=digest).values_list("id", flat=True)
    qs = Document.objects.filter(family_group=family_group, file_id__in=list(assets)).exclude(status=Document.Status.DISPOSED)
    if exclude_id:
        qs = qs.exclude(id=exclude_id)
    return next((d for d in qs if can_view(account=account, document=d)), None)


def _store(account, family_group, upload, digest):
    from apps.platform.files.models import FileAsset

    return FileAsset.objects.create(family_group=family_group, uploaded_by=account, department="D11",
                                    original_filename=os.path.basename(upload.name)[:512],
                                    content_type=(getattr(upload, "content_type", "") or "")[:255], size_bytes=upload.size,
                                    checksum_sha256=digest, file=upload, storage_backend="local")


# --- versions -------------------------------------------------------------------------------


def first_version(doc, account, scan_status):
    DocumentVersion.objects.create(document=doc, number=1, file=doc.file, checksum_sha256=doc.file.checksum_sha256,
                                   summary="Original upload", created_by=account, scan_status=scan_status)
    DocumentEvent.objects.create(document=doc, actor=account, action="uploaded", summary="Uploaded (version 1)")
    apply_retention(doc)


def _require_live(doc):
    if doc.status == Document.Status.DISPOSED:
        raise ValidationPlatformError("This document was disposed of.")


def add_version(*, account, document, upload, summary="", based_on: int | None = None) -> DocumentVersion:
    from .services import _validate_file

    if not can_edit(account=account, document=document):
        raise PermissionDeniedError("You are not allowed to add versions to this document.")
    _require_live(document)
    if based_on is not None and int(based_on) != document.current_version:
        # Concurrent change (§8.3): never silently overwrite someone else's version.
        raise ValidationPlatformError(
            f"Someone added version {document.current_version} while you were working on version {based_on}. "
            "Look at it first, then upload yours as a new version.")
    _validate_file(upload)
    scan = inspect_upload(upload)
    digest = checksum(upload)
    stored = None
    try:
        with transaction.atomic():
            doc = Document.objects.select_for_update().get(pk=document.pk)
            if based_on is not None and int(based_on) != doc.current_version:
                raise ValidationPlatformError("Someone added a version at the same moment. Reload and try again.")
            asset = _store(account, doc.family_group, upload, digest)
            stored = asset.file.name
            number = doc.current_version + 1
            version = DocumentVersion.objects.create(document=doc, number=number, file=asset, checksum_sha256=digest,
                                                     summary=(summary or "")[:255], created_by=account, scan_status=scan)
            doc.file, doc.current_version = asset, number
            doc.save(update_fields=["file", "current_version", "updated_at"])
    except Exception:
        if stored:
            from django.core.files.storage import default_storage

            try:
                default_storage.delete(stored)
            except OSError:
                pass
        raise
    _event(doc, account, "version_added", f"Version {number} added" + (f": {summary}" if summary else ""))
    document.refresh_from_db()
    return version


def restore_version(*, account, document, number: int) -> DocumentVersion:
    """Bring back an earlier version as the newest one; nothing is deleted."""
    if not can_edit(account=account, document=document):
        raise PermissionDeniedError("You are not allowed to change this document.")
    _require_live(document)
    old = document.versions.filter(number=number).first()
    if old is None:
        raise ValidationPlatformError("No such version.")
    if number == document.current_version:
        raise ValidationPlatformError("That's already the current version.")
    with transaction.atomic():
        doc = Document.objects.select_for_update().get(pk=document.pk)
        new_number = doc.current_version + 1
        version = DocumentVersion.objects.create(document=doc, number=new_number, file=old.file, checksum_sha256=old.checksum_sha256,
                                                 summary=f"Restored from version {number}", created_by=account,
                                                 restored_from=number, scan_status=old.scan_status)
        doc.file, doc.current_version = old.file, new_number
        doc.save(update_fields=["file", "current_version", "updated_at"])
    _event(doc, account, "version_restored", f"Version {number} restored as version {new_number}")
    document.refresh_from_db()
    return version


def get_version(*, account, document, number: int) -> DocumentVersion:
    if not can_view(account=account, document=document):
        raise PermissionDeniedError("Document not found.")
    _require_live(document)
    version = document.versions.select_related("file").filter(number=number).first()
    if version is None:
        raise ValidationPlatformError("No such version.")
    return version


def verify_integrity(*, account, document) -> list[dict]:
    """Recompute every version's checksum from storage (§8.2)."""
    if not can_view(account=account, document=document):
        raise PermissionDeniedError("Document not found.")
    _require_live(document)
    out = []
    for v in document.versions.select_related("file"):
        try:
            digest = hashlib.sha256()
            with v.file.file.open("rb") as fh:
                for chunk in iter(lambda: fh.read(64 * 1024), b""):
                    digest.update(chunk)
            ok = digest.hexdigest() == v.checksum_sha256
            out.append({"version": v.number, "status": "intact" if ok else "changed"})
        except (OSError, ValueError):
            out.append({"version": v.number, "status": "missing"})
    _event(document, account, "integrity_checked",
           "Integrity checked: " + ("all intact" if all(r["status"] == "intact" for r in out) else "PROBLEM FOUND"))
    return out


def preview(*, account, document) -> tuple[str, bytes] | None:
    """A derived preview of the current version: a small image, or the start
    of a text file. Never stored, never offered as the original (§8.4)."""
    if not can_view(account=account, document=document):
        raise PermissionDeniedError("Document not found.")
    _require_live(document)
    ext = os.path.splitext(document.file.original_filename or "")[1].lower()
    if ext in IMAGE_TYPES:
        from PIL import Image, UnidentifiedImageError

        from apps.platform.common.images import open_picture

        try:
            with document.file.file.open("rb") as fh:
                img = open_picture(fh)
                # Refuse "decompression bombs": tiny files claiming huge sizes (review finding).
                if img.width * img.height > MAX_PREVIEW_PIXELS:
                    raise ValidationPlatformError("This image is too large to preview. Download it to open it.")
                img.thumbnail((640, 640))
                if img.mode not in ("RGB", "L"):
                    img = img.convert("RGB")
                buf = io.BytesIO()
                img.save(buf, format="JPEG", quality=80)  # re-encoding also drops embedded metadata
        except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
            raise ValidationPlatformError("This image can't be previewed. Download it to open it.") from exc
        return "image/jpeg", buf.getvalue()
    if ext == ".pdf":
        return "image/jpeg", _pdf_first_page(document)
    if ext in TEXT_TYPES:
        with document.file.file.open("rb") as fh:
            return "text/plain; charset=utf-8", fh.read(20_000).decode("utf-8", errors="replace").encode()
    return None


MAX_PDF_PREVIEW_BYTES = 25 * 1024 * 1024
_PDF_LOCK = threading.Lock()
logger = logging.getLogger(__name__)


def _pdf_first_page(document) -> bytes:
    """The first page of a PDF as a small JPEG, built on request and never stored (R3). Encrypted or
    damaged files, and very large ones, aren't previewed: the person downloads them instead."""
    import pypdfium2 as pdfium

    size = getattr(document.file.file, "size", 0) or 0
    if size > MAX_PDF_PREVIEW_BYTES:
        raise ValidationPlatformError("This PDF is too large to preview. Download it to open it.")
    try:
        with document.file.file.open("rb") as fh:
            data = fh.read(MAX_PDF_PREVIEW_BYTES + 1)
        # PDFium isn't documented as thread-safe: one render at a time per process.
        with _PDF_LOCK:
            pdf = pdfium.PdfDocument(data)
            try:
                if len(pdf) == 0:
                    raise ValidationPlatformError("This PDF has no pages to preview.")
                page = pdf[0]
                try:
                    width, height = page.get_size()
                    if width <= 0 or height <= 0 or width * height > 50_000_000:
                        raise ValidationPlatformError("This PDF can't be previewed. Download it to open it.")
                    scale = min(2.0, 900 / max(width, height))  # about 900 pixels on the long side
                    img = page.render(scale=scale).to_pil()
                finally:
                    page.close()
            finally:
                pdf.close()
        img.thumbnail((900, 900))  # rounding can add a pixel
    except ValidationPlatformError:
        raise
    except Exception as exc:  # noqa: BLE001 - a damaged or hostile file must not become a server error
        logger.warning("PDF preview failed for document %s: %s", document.id, type(exc).__name__)
        raise ValidationPlatformError("This PDF can't be previewed (it may be locked or damaged). Download it to open it.") from exc
    if img.mode not in ("RGB", "L"):
        img = img.convert("RGB")
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=82)
    return buf.getvalue()


# --- superseding ------------------------------------------------------------------------------


def supersede(*, account, document, replacement, reason: str, effective=None) -> Document:
    if replacement.id == document.id or replacement.family_group_id != document.family_group_id:
        raise ValidationPlatformError("Choose a different document from this family.")
    if not (can_edit(account=account, document=document) and can_view(account=account, document=replacement)):
        raise PermissionDeniedError("You need to be able to edit this document and see its replacement.")
    if not (reason or "").strip():
        raise ValidationPlatformError("Say why it's being replaced.")
    _require_live(document)
    document.superseded_by, document.supersede_reason = replacement, reason.strip()[:255]
    document.superseded_on = effective or timezone.localdate()
    document.status = Document.Status.SUPERSEDED
    document.save()
    _event(document, account, "superseded", f"Superseded by '{replacement.title}' from {document.superseded_on}: {reason}")
    _event(replacement, account, "supersedes", f"Replaces '{document.title}'")
    return document


# --- retention, legal holds, disposal -----------------------------------------------------------


def may(account, family_group, code) -> bool:
    return has_permission(account=account, family_group=family_group, permission_code=code)


def _require_perm(account, family_group, code, what):
    if not has_permission(account=account, family_group=family_group, permission_code=code):
        raise PermissionDeniedError(f"Only people responsible for {what} can do this.")


def _add_years(d: datetime.date, years: int) -> datetime.date:
    try:
        return d.replace(year=d.year + years)
    except ValueError:  # 29 February
        return d.replace(year=d.year + years, day=28)


def apply_retention(doc) -> None:
    rule = RetentionRule.objects.filter(family_group=doc.family_group, category_id=doc.category_id).first() if doc.category_id else None
    start = doc.document_date or doc.created_at.date()
    doc.retain_until = _add_years(start, rule.keep_years) if rule else None
    doc.save(update_fields=["retain_until", "updated_at"])


def set_rule(*, account, family_group, category, keep_years: int, basis: str) -> RetentionRule:
    _require_perm(account, family_group, PERM_RECORDS, "family records")
    keep_years = int(keep_years)
    if not 1 <= keep_years <= 150:
        raise ValidationPlatformError("Keep documents for 1 to 150 years.")
    if not (basis or "").strip():
        raise ValidationPlatformError("Record why (a law, a family decision, a practical need).")
    rule, _ = RetentionRule.objects.update_or_create(family_group=family_group, category=category,
                                                     defaults={"keep_years": keep_years, "basis": basis.strip()[:255],
                                                               "created_by": account})
    for doc in Document.objects.filter(family_group=family_group, category=category).exclude(status=Document.Status.DISPOSED):
        apply_retention(doc)
    record_audit(department="D11", action="retention.rule_set", summary=f"{category.name}: keep {keep_years} years ({basis})",
                 actor=account, family_group=family_group, object_type="DocumentCategory", object_id=str(category.id))
    return rule


def flag_due(today=None) -> int:
    """Daily: documents past their retention date are flagged for review -
    never deleted - and the people responsible are told."""
    from apps.platform.notifications.services import create_notification

    today = today or timezone.localdate()
    due = Document.objects.filter(retain_until__lt=today, legal_hold=False,
                                  status__in=[Document.Status.ACTIVE, Document.Status.ARCHIVED, Document.Status.SUPERSEDED])
    count = 0
    for doc in due.select_related("owner_person", "custodian"):
        doc.status = Document.Status.PENDING_DISPOSAL
        doc.save(update_fields=["status", "updated_at"])
        DocumentEvent.objects.create(document=doc, action="retention_due", summary=f"Retention period ended on {doc.retain_until}")
        people = [doc.custodian, getattr(doc.owner_person, "account", None) if doc.owner_person_id else None]
        for person in {p.id: p for p in people if p is not None}.values():
            create_notification(recipient=person, department="D11", family_group=doc.family_group,
                                title=f"Retention period ended: {doc.title}", body="Decide whether to keep it longer or dispose of it.",
                                locked_preview="Records review", opens=("Document", doc.id))
        count += 1
    return count


def keep_longer(*, account, document, years: int, reason: str) -> Document:
    _require_perm(account, document.family_group, PERM_RECORDS, "family records")
    if not (reason or "").strip():
        raise ValidationPlatformError("Record why it's being kept.")
    base = max(document.retain_until or timezone.localdate(), timezone.localdate())
    document.retain_until = _add_years(base, max(int(years), 1))
    if document.status == Document.Status.PENDING_DISPOSAL:
        document.status = Document.Status.ACTIVE
    document.disposal_requested_by, document.disposal_reason = None, ""
    document.save()
    _event(document, account, "retention_extended", f"Kept until {document.retain_until}: {reason}")
    return document


def set_legal_hold(*, account, document, on: bool, reason: str, authority: str = "") -> Document:
    _require_perm(account, document.family_group, PERM_HOLD, "legal holds")
    if not (reason or "").strip() or (on and not (authority or "").strip()):
        raise ValidationPlatformError("Record the reason, and for a new hold the authority behind it.")
    _require_live(document)
    document.legal_hold = bool(on)
    if on:
        document.legal_hold_reason, document.legal_hold_authority = reason.strip()[:500], authority.strip()[:255]
        document.disposal_requested_by, document.disposal_reason = None, ""  # suspends any pending disposal (§15.3)
    document.save()
    _event(document, account, "legal_hold_on" if on else "legal_hold_off",
           f"Legal hold {'placed' if on else 'released'}: {reason}" + (f" (authority: {authority})" if on else ""))
    return document


def request_disposal(*, account, document, reason: str) -> Document:
    _require_perm(account, document.family_group, PERM_DISPOSE, "disposing of records")
    if document.legal_hold:
        raise ValidationPlatformError("This document is under legal hold and can't be disposed of.")
    _require_live(document)
    if not (reason or "").strip():
        raise ValidationPlatformError("Record why it should be disposed of.")
    document.disposal_requested_by, document.disposal_reason = account, reason.strip()[:500]
    document.save(update_fields=["disposal_requested_by", "disposal_reason", "updated_at"])
    _event(document, account, "disposal_requested", f"Disposal requested: {reason}")
    return document


def approve_disposal(*, account, document) -> DisposalRecord:
    """A second person confirms. The files of every version are deleted; a
    disposal record (with their checksums) remains as the certificate."""
    from django.core.files.storage import default_storage

    _require_perm(account, document.family_group, PERM_DISPOSE, "disposing of records")
    if not document.disposal_requested_by_id:
        raise ValidationPlatformError("Disposal hasn't been requested.")
    if document.disposal_requested_by_id == account.id:
        raise PermissionDeniedError("Someone other than the person who asked must approve the disposal.")
    if document.legal_hold:
        raise ValidationPlatformError("This document is under legal hold and can't be disposed of.")
    _require_live(document)
    with transaction.atomic():
        versions = list(document.versions.select_related("file"))
        record = DisposalRecord.objects.create(family_group=document.family_group, document_id=document.id, title=document.title,
                                               versions=len(versions), checksums=[v.checksum_sha256 for v in versions],
                                               requested_by=document.disposal_requested_by, approved_by=account,
                                               reason=document.disposal_reason)
        names = set()
        for v in versions:
            still_used = Document.objects.exclude(id=document.id).filter(file=v.file).exists() or \
                DocumentVersion.objects.exclude(document=document).filter(file=v.file).exists()
            if not still_used and v.file.file:
                names.add(v.file.file.name)
            v.file.is_archived = True
            v.file.save(update_fields=["is_archived", "updated_at"])
        document.status, document.disposed_at = Document.Status.DISPOSED, timezone.now()
        document.description = ""
        document.save()
        document.tags.all().delete()
        document.shares.all().delete()
        document.links.all().delete()  # a disposed document is attached to nothing (Part B)
        _event(document, account, "disposed", f"Disposed of ({len(versions)} version(s)); certificate {record.id}")
    for name in names:  # bytes go only after the record is safely written
        try:
            default_storage.delete(name)
        except OSError:
            pass
    from apps.platform.search.models import SearchIndexEntry

    SearchIndexEntry.objects.filter(family_group=document.family_group, object_type="Document", object_id=str(document.id)).delete()
    return record
