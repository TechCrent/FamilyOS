"""Serves the Circle app file so a dropped download can carry on where it stopped (PH-007). Phones ask for the rest
with a Range header; the ETag makes sure they never join two different builds together."""

from __future__ import annotations

import os
import re

from django.http import FileResponse, HttpResponse, StreamingHttpResponse
from django.utils.http import http_date

APK = "application/vnd.android.package-archive"
CHUNK = 64 * 1024
_ONE_RANGE = re.compile(r"bytes=(\d*)-(\d*)", re.ASCII)


def _wanted(header: str, size: int) -> tuple[int, int] | None:
    """First and last byte asked for, or None to send the whole file (no range, several, or one that makes no sense).
    A start at or past the end comes back as it is, for the caller to refuse."""
    m = _ONE_RANGE.fullmatch(header.strip())
    if not m or not (m[1] or m[2]) or max(len(m[1]), len(m[2])) > 18:
        return None
    if not m[1]:  # the last N bytes
        return (max(size - int(m[2]), 0), size - 1) if int(m[2]) else (size, size)
    first, last = int(m[1]), int(m[2]) if m[2] else size - 1
    if m[2] and last < first:
        return None
    return first, min(last, size - 1)


def _part(file, first: int, length: int):
    with file:
        file.seek(first)
        while length > 0 and (data := file.read(min(CHUNK, length))):
            length -= len(data)
            yield data


def serve(request, path: str, filename: str):
    file = open(path, "rb")  # closed by the response, or below
    info = os.fstat(file.fileno())
    size, etag, changed = info.st_size, f'"{info.st_size:x}-{info.st_mtime_ns:x}"', http_date(info.st_mtime)
    wanted = _wanted(request.headers.get("Range", ""), size)
    if request.headers.get("If-Range", etag) not in (etag, changed):
        wanted = None  # a newer build since the download began: start again
    if wanted is None:
        response = FileResponse(file, as_attachment=True, filename=filename, content_type=APK)
    elif wanted[0] >= size:
        file.close()
        response = HttpResponse(status=416)
        response["Content-Range"] = f"bytes */{size}"
    else:
        first, last = wanted
        response = StreamingHttpResponse(_part(file, first, last - first + 1), status=206, content_type=APK)
        response["Content-Range"] = f"bytes {first}-{last}/{size}"
        response["Content-Length"] = str(last - first + 1)
        response["Content-Disposition"] = f'attachment; filename="{filename}"'
    response["Accept-Ranges"] = "bytes"
    response["ETag"] = etag
    response["Last-Modified"] = changed
    return response
