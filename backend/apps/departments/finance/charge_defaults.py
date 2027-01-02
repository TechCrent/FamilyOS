"""The banks and mobile money networks every family on this server starts with. Empty: they differ from country to country, and so do their charges.

A family writes its own list in the console (Finance, Banks and networks). Whoever runs the server can fill this in instead, in the server's
own currency (HOME_CURRENCY). Amounts are text. For example:

    STARTING = [
        {"slug": "example-pay", "name": "Example Pay", "kind": "mobile", "aliases": ("example pay", "examplepay"),
         "checked": False, "source": "Their website, March 2027",
         "rates": {"same": [band("100"), band("1000", percent="0.5"), band(flat="5")], "cash": [band(percent="1", low="0.50", high="20")]}},
    ]

`kind` is "bank" or "mobile". The keys of `rates` are the kinds of movement in charges.py. `checked` is only for figures read from the
provider's own price list: anything else says so on screen until someone checks it."""

from __future__ import annotations


def band(up_to=None, flat="0", percent="0", low=None, high=None) -> dict:
    """One step: amounts up to and including `up_to` (none: everything above the last)."""
    return {"up_to": up_to, "flat": flat, "percent": percent, "min": low, "max": high}


STARTING: list[dict] = []
