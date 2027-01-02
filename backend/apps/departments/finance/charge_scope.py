"""Which money records one request made, so the charge typed on its form can be joined to the right one (charges.py).

Kept apart and free of imports: the Transaction model itself reports here, so a new way of paying money out can't be forgotten."""

from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar

_made: ContextVar[list | None] = ContextVar("money_records_made", default=None)


@contextmanager
def watch():
    """The records made inside, oldest first."""
    made: list = []
    token = _made.set(made)
    try:
        yield made
    finally:
        _made.reset(token)


SENT = "sent"  # only told to the account's keeper so far: there is no payment, and nobody has said which account


def sent() -> None:
    made = _made.get()
    if made is not None:
        made.append(SENT)


def later() -> None:
    """The money waits for someone's yes and has no record yet: whoever made it keeps the charge with it until then."""
    made = _made.get()
    if made is not None:
        made.append(None)


AGAIN = "again"  # the same request sent twice: its payment, with its charge, is already there


def again() -> None:
    made = _made.get()
    if made is not None:
        made.append(AGAIN)


def note(tx) -> None:
    made = _made.get()
    if made is not None and not tx.charge_of_id:
        made.append(tx.pk)
