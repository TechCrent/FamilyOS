"""The request an audit entry belongs to.

The action recorder opens a context for each changing request. Audit entries written
while it is open take their request id and address from it, and mark the request as
recorded, so the recorder adds its own entry only when nothing else described it.
"""

from __future__ import annotations

import contextvars
from collections.abc import Callable
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Saying:
    """One change in the family's words. `named` says more (who it was about), for those `may_name` allows."""

    general: str
    named: str = ""
    may_name: Callable = lambda account: False

    def to(self, account, *, holder: bool = False) -> str:
        return self.named if self.named and (holder or self.may_name(account)) else self.general


@dataclass
class RequestAudit:
    request_id: str = ""
    ip_address: str | None = None
    recorded: bool = False
    # What happened, in words the family can read, for the notice about a console change.
    saying: Saying | None = None
    # The notices this request already sent: (account id, record type, record id, tag, notice id).
    told: list[tuple[str, str, str, str, str]] = field(default_factory=list)


_current: contextvars.ContextVar[RequestAudit | None] = contextvars.ContextVar("audit_request", default=None)


def current() -> RequestAudit | None:
    return _current.get()


def say(general: str, named: str = "", may_name: Callable = lambda account: False) -> None:
    """Name the change a request is making. Only used if the console made it (surfaces/console_alerts.py), and shown
    only to people who may see the record it is about."""
    if (req := _current.get()) is not None:
        req.saying = Saying(general, named, may_name)


def note_told(notification) -> None:
    """Remember that this request told someone, so the notice about the console's change isn't a second one."""
    if (req := _current.get()) is not None:
        req.told.append((str(notification.recipient_id), notification.source_object_type, notification.source_object_id,
                         str(notification.tag), str(notification.id)))


def open_request(request_id: str, ip_address: str | None):
    return _current.set(RequestAudit(request_id=request_id, ip_address=ip_address))


def close_request(token) -> None:
    _current.reset(token)
