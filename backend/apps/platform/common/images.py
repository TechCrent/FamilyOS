"""Opening pictures people upload. Every upload goes through here, never through Image.open directly."""

from __future__ import annotations

# The kinds the app accepts. Pillow can read many more, and picks one by what is inside the file, whatever its name says:
# most of its security problems are in kinds nobody here uses, such as TIFF and PSD.
KINDS = ("JPEG", "PNG", "WEBP", "GIF")


def open_picture(file):
    """Like Image.open, for the accepted kinds only. Anything else is an UnidentifiedImageError."""
    from PIL import Image

    return Image.open(file, formats=KINDS)
