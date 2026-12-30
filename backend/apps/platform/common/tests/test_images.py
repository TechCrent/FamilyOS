"""Only the kinds of picture the app accepts are ever read, and the parts of Pillow with an open problem aren't used."""

import io
import re
from pathlib import Path

import pytest
from PIL import Image, UnidentifiedImageError

from apps.platform.common.images import KINDS, open_picture

BACKEND = Path(__file__).resolve().parents[4]


def _picture(kind):
    out = io.BytesIO()
    Image.new("RGB", (8, 8), "red").save(out, format=kind)
    out.seek(0)
    return out


@pytest.mark.parametrize("kind", KINDS)
def test_accepted_kinds_open(kind):
    assert open_picture(_picture(kind)).size == (8, 8)


@pytest.mark.parametrize("kind", ["TIFF", "BMP", "PPM", "ICO"])
def test_other_kinds_are_refused_whatever_the_file_is_called(kind):
    with pytest.raises(UnidentifiedImageError):
        open_picture(_picture(kind))


def test_nothing_opens_pictures_another_way_or_uses_imagemath():
    """ImageMath can be crashed by a made-up picture (CVE-2026-137940), and no version of Pillow fixes it yet."""
    found = []
    for folder in ("apps", "config"):
        for path in (BACKEND / folder).rglob("*.py"):
            if "tests" in path.parts or path.name == "images.py":
                continue
            if re.search(r"\bImage\.open\(|\bImageMath\b", path.read_text(encoding="utf-8")):
                found.append(str(path.relative_to(BACKEND)))
    assert found == []
