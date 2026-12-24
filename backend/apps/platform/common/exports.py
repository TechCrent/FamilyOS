"""CSV and PDF exports of what a person may see (A9, X.3). One shape for every export: a title and sections,
each a heading, column names and rows. Returned as {"filename", "content_type", "base64"} so the phone and the
console save it the same way."""

from __future__ import annotations

import base64
import csv
import datetime
import io
import re

from django.utils import timezone

from apps.platform.common.exceptions import ValidationPlatformError

# Exports take ?file=csv or ?file=pdf: DRF keeps ?format= for choosing its own renderer.
FORMATS = ("csv", "pdf")


def _cell(value) -> str:
    """Formula-safe: a spreadsheet never runs what a cell says."""
    if value is None:
        return ""
    if isinstance(value, datetime.datetime):
        value = timezone.localtime(value).strftime("%Y-%m-%d %H:%M")
    text = str(value)
    return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


def _filename(title: str, ext: str) -> str:
    stem = re.sub(r"[^A-Za-z0-9 _-]+", "", title).strip().replace(" ", "-").lower() or "export"
    return f"{stem}-{timezone.localdate():%Y-%m-%d}.{ext}"


def make_file(*, title: str, sections: list[tuple[str, list[str], list[list]]], fmt: str, note: str = "") -> dict:
    fmt = (fmt or "csv").lower()
    if fmt not in FORMATS:
        raise ValidationPlatformError("Choose CSV or PDF.")
    if fmt == "csv":
        buffer = io.StringIO()
        writer = csv.writer(buffer, lineterminator="\n")
        writer.writerow([_cell(title)])
        writer.writerow([_cell(f"Made {timezone.localtime():%Y-%m-%d %H:%M}"), _cell(note)])
        for heading, columns, rows in sections:
            writer.writerow([])
            writer.writerow([_cell(heading)])
            writer.writerow([_cell(c) for c in columns])
            for row in rows:
                writer.writerow([_cell(v) for v in row])
        data, content_type = buffer.getvalue().encode("utf-8-sig"), "text/csv"
    else:
        data, content_type = _pdf(title, sections, note), "application/pdf"
    return {"filename": _filename(title, fmt), "content_type": content_type,
            "base64": base64.b64encode(data).decode("ascii")}


def _pdf(title, sections, note) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    styles = getSampleStyleSheet()
    small = styles["BodyText"].clone("small", fontSize=8, leading=10)
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=landscape(A4), leftMargin=14 * mm, rightMargin=14 * mm,
                            topMargin=14 * mm, bottomMargin=14 * mm, title=title)

    def p(text):
        from xml.sax.saxutils import escape

        return Paragraph(escape(_cell(text)), small)

    story = [Paragraph(title, styles["Title"]),
             Paragraph(f"Made {timezone.localtime():%d %b %Y, %H:%M}. {note}", styles["BodyText"]), Spacer(1, 6 * mm)]
    for heading, columns, rows in sections:
        story.append(Paragraph(heading, styles["Heading2"]))
        if not rows:
            story += [Paragraph("Nothing to show.", styles["BodyText"]), Spacer(1, 4 * mm)]
            continue
        table = Table([[p(c) for c in columns]] + [[p(v) for v in row] for row in rows], repeatRows=1)
        table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#EFEDE8")),
            ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#BDB8AE")),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ]))
        story += [table, Spacer(1, 6 * mm)]
    doc.build(story)
    return buffer.getvalue()
