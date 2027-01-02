"""How money sent to be recorded is shown (rules: submissions.py). The sender sees only their own sending: never the book, its balance or
its accounts. Someone who can answer sees what they need to answer: the book, the accounts they may use, and the categories."""

from __future__ import annotations

import datetime

from django.db.models import Q
from django.utils import timezone

from . import keepers, marks, submissions
from . import services as fin
from .area_money import _accounts_to_use
from .models import LedgerAccount
from .models_submissions import MoneySubmission
from .private_names import scrub

S = MoneySubmission.Status
ANSWERED_DAYS = 14


def _place(sub, account) -> dict | None:
    rows = marks.rows_for(sub, account)
    if rows:
        return {"kind": rows[0]["target_type"], "id": rows[0]["target_id"], "name": rows[0]["name"]}
    shown = marks._shown(account, sub.target_type, sub.target_id)
    return {"kind": sub.target_type, "id": shown["target_id"], "name": shown["name"]}


def _base(sub, account) -> dict:
    return {"id": str(sub.id), "status": sub.status, "status_label": sub.get_status_display(), "direction": sub.direction, "amount": str(sub.amount),
            "currency": sub.currency, "date": str(sub.date), "description": scrub(sub.description, account, sub.entity.family_group),
            "place": _place(sub, account), "document_id": str(sub.document_id) if sub.document_id else None, "created_at": sub.created_at,
            "decided_at": sub.decided_at, "reason": scrub(sub.decline_reason, account, sub.entity.family_group)}


def mine_dict(sub, account) -> dict:
    """What the sender sees: their own sending, nothing of the book."""
    return {**_base(sub, account), "role": "sender", "can": {"withdraw": sub.status == S.WAITING, "confirm": False, "decline": False}}


def answer_dict(sub, account) -> dict:
    """What someone who can answer sees: the sending, the book, and where and how it could be recorded."""
    book = sub.entity
    waiting = sub.status == S.WAITING
    can = waiting and submissions.may_answer(account, sub) and not submissions._is_sender(account, sub)
    alone = waiting and submissions._is_sender(account, sub) and submissions.may_answer(account, sub)
    out = {**_base(sub, account), "role": "answerer", "sender": keepers.name(sub.sender) if sub.sender_id else None,
           "book": {"id": str(book.id), "name": book.name, "currency": book.primary_currency},
           "can": {"confirm": can or alone, "decline": can, "withdraw": waiting and submissions._is_sender(account, sub)}}
    if can or alone:
        kind = LedgerAccount.Kind.INCOME if sub.direction == "in" else LedgerAccount.Kind.EXPENSE
        out["accounts"] = [a for a in _accounts_to_use(account, book) if a["currency"] == sub.currency]
        out["categories"] = [{"id": str(c.id), "name": c.name} for c in book.ledger_accounts.filter(kind=kind, is_archived=False).order_by("name")]
        out["category_id"] = str(sub.category_id) if sub.category_id else None
    return out


def dict_for(sub, account) -> dict:
    if submissions._is_sender(account, sub) and not submissions.may_answer(account, sub):
        return mine_dict(sub, account)
    return answer_dict(sub, account)


def mine(account, family, status=None) -> list:
    rows = MoneySubmission.objects.filter(sender=account, entity__family_group=family).select_related("entity").order_by("-created_at")
    if status:
        rows = rows.filter(status=status)
    return [mine_dict(s, account) for s in rows[:100]]


def waiting_for(account, family) -> list:
    """What waits for this person's yes: in books where they could confirm, newest first."""
    books = [e.id for e in fin.visible_entities(account=account, family_group=family)]
    rows = MoneySubmission.objects.filter(entity_id__in=books, status=S.WAITING).filter(~Q(sender=account) | Q(sender__isnull=True)) \
        .select_related("entity", "sender").order_by("-created_at")
    out = []
    for s in rows[:200]:
        if submissions.may_answer(account, s) and not submissions._is_sender(account, s):
            out.append(answer_dict(s, account))
    return out


def one(account, family, sub_id) -> dict:
    from apps.platform.common.exceptions import PermissionDeniedError

    sub = MoneySubmission.objects.select_related("entity", "sender").filter(
        id=sub_id, entity__family_group=family).first() if marks._is_uuid(sub_id) else None
    if sub is None or not (submissions._is_sender(account, sub) or submissions.may_answer(account, sub)):
        raise PermissionDeniedError("Not found.")
    return dict_for(sub, account)


def for_my_finance(account, family) -> dict:
    """Two new keys for `my_finance`: what waits for my yes, and what I sent: waiting, or answered in the last two weeks."""
    lately = timezone.now() - datetime.timedelta(days=ANSWERED_DAYS)
    sent = MoneySubmission.objects.filter(sender=account, entity__family_group=family).filter(Q(status=S.WAITING) | Q(decided_at__gte=lately)) \
        .select_related("entity").order_by("-created_at")
    return {"submissions_to_confirm": waiting_for(account, family), "submissions_sent": [mine_dict(s, account) for s in sent[:50]]}
