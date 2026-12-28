"""Small helpers for words shown to people."""

TITLE_MAX = 255  # what a title column holds; the live database refuses anything longer


def shortened(text, limit: int = TITLE_MAX) -> str:
    """Cut to fit. A title is often a sentence around a name someone typed, which can already be as long as is allowed."""
    text = str(text or "")
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def money_text(currency, amount) -> str:
    """"GHS 1,234.50": an amount in words people read (notices, e-mails, activity lines, cards), with
    thousands separators and always two decimals. Never used for stored or parsed values.
    Anything that is not a number is shown as it came."""
    from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

    code = str(currency or "").strip()
    try:
        value = Decimal(str(amount)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        if not value.is_finite():
            raise InvalidOperation
    except (InvalidOperation, ValueError, TypeError):
        return f"{code} {amount}".strip()
    return f"{code} {value:,.2f}".strip()
