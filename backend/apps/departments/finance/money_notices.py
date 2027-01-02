"""Who hears that money was recorded in a family fund.

Keepers, managers and approvers hear the details: who, how much, what for, which account. Every other member of the fund hears only that
something was recorded. Under-18s always get the general one, whatever their part in it. A private book tells nobody, and nobody in
Family Circle is told. Whoever recorded it isn't told, and nobody hears about the same money twice.

Records reach this from three places: `keepers.posted` (every record that counts), `ledger.reverse` (everything undone) and
`changes_correct.apply` (corrections)."""

from __future__ import annotations

import logging
from contextlib import contextmanager
from contextvars import ContextVar

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.platform.common.text import money_text

log = logging.getLogger(__name__)
_QUIET: ContextVar[bool] = ContextVar("money_notices_quiet", default=False)

GENERAL = {
    ("recorded", "in"): "Money in was recorded in {fund}", ("recorded", "out"): "Money out was recorded in {fund}",
    ("recorded", "move"): "Money was moved between accounts in {fund}",
    "corrected": "A money record was corrected in {fund}", "undone": "A money record was undone in {fund}",
    "charge": "A money record was corrected in {fund}",
}


@contextmanager
def quiet():
    """Records made inside say nothing by themselves: whoever opened this says it once."""
    token = _QUIET.set(True)
    try:
        yield
    finally:
        _QUIET.reset(token)


def tell(tx, actor, *, what="recorded", reason="", since=None) -> None:
    """Once it is really saved. `since`: when the entry behind it was posted, for finding who has been told already."""
    if _QUIET.get() or tx.entity.is_personal or tx.charge_of_id or tx.journal_id is None:
        return
    pk, at = tx.pk, since or (timezone.now() if what == "charge" else tx.journal.created_at)
    transaction.on_commit(lambda: _send(pk, actor, what, reason, at), robust=True)


def undone(entry, reversal, actor, reason) -> None:
    from .models import Transaction

    if _QUIET.get():
        return
    tx = Transaction.objects.select_related("entity", "journal").filter(journal=entry).first()
    if tx is not None:
        tell(tx, actor, what="undone", reason=reason, since=reversal.created_at)


def corrected(done: dict, actor, change) -> None:
    """One approved correction. `done` is what changes_correct.apply returned."""
    from .models import InvestmentActivity, Transaction

    pk = done.get("new_transaction") or InvestmentActivity.objects.filter(id=done.get("new_activity")).values_list("transaction_id", flat=True).first()
    tx = Transaction.objects.select_related("entity", "journal").filter(id=pk).first() if pk else None
    if tx is not None:
        tell(tx, actor, what="corrected", reason=change.reason)
        return
    # An investment that no longer came out of an account here: nothing new was recorded, and its money is back.
    old = InvestmentActivity.objects.filter(id=done.get("reversed_activity")).values_list("transaction_id", flat=True).first()
    tx = Transaction.objects.select_related("entity", "journal").filter(id=old).first() if old else None
    if tx is not None:
        tell(tx, actor, what="undone", reason=change.reason, since=timezone.now())


# --- who, and what they read ------------------------------------------------------------------------------


def _people(entity, actor) -> tuple[list, list]:
    """(the details, the general notice). One person with two accounts, the console and their own, hears once, on their own."""
    from . import services as fin
    from .keepers import keepers_of

    grants = list(fin.active_grants(entity).select_related("account__person"))
    close = {a.id for a in [*keepers_of(entity), *fin.approvers(entity), *(g.account for g in grants if g.access_level == fin.G.MANAGE)]}
    everyone = {a.id: a for a in [*keepers_of(entity), *fin.approvers(entity), *(g.account for g in grants)]}
    details, general, heard = [], [], [actor] if actor is not None else []
    for a in sorted(everyone.values(), key=lambda x: (bool(x.is_console_holder), x.id not in close)):
        access = fin.access_of(a, entity)
        if not a.is_active or fin.is_circle(a) or not access.summary or any(fin._same(a, h) for h in heard):
            continue
        heard.append(a)
        (details if a.id in close and access.view and not access.minor and not fin.is_child(a) else general).append(a)
    return details, general


def _already_told(tx, since) -> set:
    """Whoever got another notice about this same money: a release, a large payment, money held by a relative."""
    from apps.platform.notifications.models import Notification

    from .models import ExpenseClaim, InvestmentActivity, PaymentDue, RepaymentReport

    about = {str(tx.id), tx.source_id} - {""}
    if tx.source_type == "payment":
        about |= {str(i) for i in ExpenseClaim.objects.filter(payment_id=tx.source_id).values_list("id", flat=True)}
    about |= {str(i) for i in RepaymentReport.objects.filter(transaction_id=tx.id).values_list("id", flat=True)}
    about |= {str(i) for i in InvestmentActivity.objects.filter(transaction_id=tx.id).values_list("investment_id", flat=True)}
    rows = Q(source_object_id__in=about)
    if tx.source_type == "payment_due":  # a regular payment's own notice is about its fund (recurring.py)
        plan = PaymentDue.objects.filter(id=tx.source_id).values_list("plan__name", flat=True).first()
        if plan:
            rows |= Q(source_object_type="FinancialEntity", source_object_id=str(tx.entity_id), title__startswith=f"{plan} ")
    return set(Notification.objects.filter(rows, created_at__gte=since).values_list("recipient_id", flat=True))


def _title(tx, actor, what, way) -> str:
    from .keepers import name

    who, much, fund = name(actor) if actor is not None else "Someone", money_text(tx.currency, tx.amount), tx.entity.name
    if what == "corrected":
        return f"{who} corrected a record in {fund}: now {much}"
    if what == "charge":
        return f"{who} changed the charge on {much} in {fund}"
    if what == "undone":
        return f"{who} undid {much} in {fund}"
    if way == "move":
        return f"{who} moved {much} in {fund}"
    if tx.source_type == "payment":
        return f"{who} released {much} from {fund}"
    return f"{who} recorded {much} {'into' if way == 'in' else 'out of'} {fund}"


def _body(tx, reader, reason, actor) -> str:
    from . import charges, payment_rules
    from .keepers import place_label
    from .private_names import scrub

    where = place_label(tx.account) + (f" to {place_label(tx.to_account)}" if tx.to_account_id else "")
    fee = charges.live(tx)
    pay = getattr(tx, "payment", None)
    lines = [tx.description, f"{where}, {tx.date.day} {tx.date:%b %Y}" + (f". Charge: {money_text(fee.currency, fee.amount)}" if fee else ""),
             "Paid to themselves." if pay is not None and payment_rules.to_themselves(actor, pay) else "", f"Why: {reason}" if reason else ""]
    return scrub("\n".join(x for x in lines if x), reader, tx.entity.family_group)


def _send(pk, actor, what, reason, since) -> None:
    from . import services as fin
    from .models import Transaction
    from .views import tx_direction

    tx = Transaction.objects.select_related("entity", "account__parent", "to_account__parent", "journal").prefetch_related("charges", "journal__lines").get(pk=pk)
    entity, way = tx.entity, tx_direction(tx)
    details, general = _people(entity, actor)
    told = _already_told(tx, since)
    for a in details:
        if a.id not in told:
            fin._notify([a], entity, _title(tx, actor, what, way), _body(tx, a, reason, actor), tx)
    # About the fund, not the record: a member can't open the record, and a notice about something hidden is hidden too.
    words = (GENERAL[(what, way)] if what == "recorded" else GENERAL[what]).format(fund=entity.name)
    fin._notify([a for a in general if a.id not in told], entity, words, "", entity)
