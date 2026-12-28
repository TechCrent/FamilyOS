"""Small helpers for words shown to people."""

TITLE_MAX = 255  # what a title column holds; the live database refuses anything longer


def shortened(text, limit: int = TITLE_MAX) -> str:
    """Cut to fit. A title is often a sentence around a name someone typed, which can already be as long as is allowed."""
    text = str(text or "")
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"
