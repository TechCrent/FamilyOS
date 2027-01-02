"""Investments in the money history: they are money too.

Paid from an account, an investment event is already a Transaction (kinds "invested" and "investment_return").
Paid from outside the books, rolled over without taking anything out, a fee or a write-off, it only has a journal
and an InvestmentActivity. The history merges those activities in at reading time, so nothing is invented in the
ledger and nothing is listed twice: an activity that has a Transaction is left to the Transaction.

Such a row moves no money in or out of an account, so its direction is "move" and the in/out sums (which read
only Transactions) never count it: Started with + in - out + other = now stays true."""

from __future__ import annotations

from django.db.models import Q

from . import investments as inv_s
from . import keepers, periods
from .models import InvestmentActivity, Transaction

A = InvestmentActivity.Kind
# What moved money (or lost it) in an investment. Valuations, crypto moves and reversal marks do not.
MONEY_KINDS = [A.INVESTED, A.TOP_UP, A.BUY, A.PAYOUT, A.WITHDRAWAL, A.MATURED, A.SELL, A.ROLLED_OVER, A.FEE, A.WRITTEN_OFF]
INTO_INVESTMENT = {A.INVESTED, A.TOP_UP, A.BUY}
OUT_OF_INVESTMENT = {A.PAYOUT, A.WITHDRAWAL, A.MATURED, A.SELL}
OUTSIDE = "Outside the books"


def deal_fields(t, viewer, family) -> dict:
    """The deal a row belongs to, for whoever may open it; nobody else learns there is one to open."""
    if t.source_type != "deal":
        return {"deal_id": None}
    from apps.departments.deals import access
    from apps.departments.deals.models import Deal
    from apps.platform.common.request_cache import remembered

    def look():
        deal = Deal.objects.filter(id=t.source_id, family_group=family, is_archived=False).first()
        return deal is not None and access.can_see(viewer, deal)

    return {"deal_id": t.source_id if remembered(("deal_open", viewer.pk, t.source_id), look) else None}


def investment_fields(t) -> dict:
    """What a Transaction row says about its investment, so tapping it can open the investment."""
    mine = t.source_type == "investment"
    return {"investment_id": t.source_id if mine else None, "outside_books": False}


def activities(account, family, books, params, start, end):
    """(queryset of events with no Transaction, how to show one), or (None, None) when there are none to add.
    `books` is [(entity, access)] the person may read; a tagged investor also sees the events of investments in
    books they cannot read (without the account names)."""
    if params.get("mine") in ("1", "true", "yes") or params.get("direction"):
        return None, None  # these filters are about money moving in or out of accounts
    readable = {e.id for e, _ in books}
    chosen_books = bool(periods.ids(params, "books"))
    see = {}
    for inv in inv_s.visible_investments(account, family):
        r = inv_s.rights(account, inv)
        if r["see"] and (inv.entity_id in readable or not chosen_books):
            see[inv.id] = (inv, r)
    in_books = [i for i, (inv, _) in see.items() if inv.entity_id in readable]
    elsewhere = [i for i, (inv, _) in see.items() if inv.entity_id not in readable]
    if not see:
        return None, None
    qs = InvestmentActivity.objects.filter(kind__in=MONEY_KINDS).filter(
        Q(investment_id__in=in_books, transaction__isnull=True) | Q(investment_id__in=elsewhere)).exclude(
        kind=A.INVESTED, investment__rolled_from__isnull=False)  # the new half of a roll-over is the same event
    if start:
        qs = qs.filter(date__gte=start)
    if end:
        qs = qs.filter(date__lte=end)
    ids = periods.ids(params, "accounts")
    if ids:
        qs = qs.filter(account_id__in=periods.with_places(ids))
    if params.get("q"):
        qs = qs.filter(Q(investment__name__icontains=params["q"]) | Q(note__icontains=params["q"]) | Q(investment__reference__iexact=params["q"]))
    if params.get("kind"):
        qs = qs.filter(kind=params["kind"])
    qs = qs.select_related("investment__entity", "account__parent", "reversed_by").order_by("-date", "-created_at", "-id")

    def row(a):
        inv, r = see[a.investment_id]
        taken = a.transaction_id is not None  # only seen here by someone who cannot read the book's records
        outside = a.kind in INTO_INVESTMENT and a.account_id is None and not taken
        if taken and a.kind in INTO_INVESTMENT:
            direction = "out"
        elif taken and a.kind in OUT_OF_INVESTMENT:
            direction = "in"
        else:
            direction = "move"
        label = a.get_kind_display() + (" (paid from outside the books)" if outside else "")
        place = OUTSIDE if outside else (keepers.place_label(a.account) if a.account_id and r["book_view"] else "")
        return {"id": f"inv-{a.id}", "reference": inv.reference, "date": str(a.date), "direction": direction,
                "amount": str(a.amount) if r["amounts"] and a.amount is not None else None, "currency": inv.currency,
                "fund": inv.entity.name, "fund_id": str(inv.entity_id), "account": place,
                "account_id": str(a.account_id) if a.account_id and r["book_view"] else "", "to_account": None,
                "kind_label": label, "status": "reversed" if getattr(a, "reversed_by", None) else "settled",
                "description": f"{a.get_kind_display()}: {inv.name}", "category": None,
                "investment_id": str(inv.id), "outside_books": outside}

    return qs, row


class Merged:
    """Transactions and investment events as one newest-first list that pages like a queryset."""

    def __init__(self, txs, events):
        self.txs, self.events = txs, events
        self._count = None

    def count(self) -> int:
        if self._count is None:
            self._count = self.txs.count() + self.events.count()
        return self._count

    @staticmethod
    def _key(obj):
        if isinstance(obj, Transaction):
            return (obj.date, obj.created_at, obj.reference, str(obj.id))
        return (obj.date, obj.created_at, obj.investment.reference, str(obj.id))

    def _top(self, n):
        rows = list(self.txs[:n]) + list(self.events[:n])
        rows.sort(key=self._key, reverse=True)
        return rows

    def __getitem__(self, key):
        if isinstance(key, slice):
            return self._top(key.stop)[key.start or 0:key.stop]
        return self._top(key + 1)[key]

    def __iter__(self):
        rows = list(self.txs) + list(self.events.order_by())
        rows.sort(key=self._key, reverse=True)
        return iter(rows)
