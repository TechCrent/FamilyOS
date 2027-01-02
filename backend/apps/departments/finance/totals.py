"""The two totals on the finance overview: what the funds hold now, and what is
still invested.

They are separate and never overlap. Putting money into an investment takes it out of the account (the ledger moves
it to the "Investments" asset account), or it never was in an account at all (paid from outside the books). So
"Total in funds" is the balance of the accounts and "Total invested" is the principal still in active investments.

Different currencies are never added together. Debts (a credit card or a loan account) are shown apart as "owed".
Only what this person may already see is counted, by the same rules as the books and investments lists: nothing for
books they cannot open, nothing for under-18s unless it is their own, investments they are tagged on even when they
cannot see the book."""

from __future__ import annotations

from collections import Counter
from decimal import Decimal

from django.db.models import Case, DecimalField, F, Sum, When
from django.utils import timezone
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.platform.common.api.family_context import resolve_family_group
from apps.platform.common.home import home_currency

from . import area_money
from . import investments as inv_s
from . import services
from .ledger import money
from .models import FinancialAccount, JournalLine
from .models import Investment

ZERO = Decimal("0")


def _counted_books(account, books):
    """The books whose totals this person may see: not under-18 access, not a linked member's own-part access, and a
    personal book only to its owner or a reader."""
    out = []
    for e in books:
        a = services.access_of(account, e)
        if a.minor or not a.summary:
            continue
        if a.member and not a.view:
            continue  # a linked member sees their own part of a fund, not what the whole fund holds
        if e.is_personal and not (a.view or a.owner):
            continue
        out.append(e)
    return out


def _held(books) -> list[dict]:
    """Per currency: what the accounts hold, and what is owed on credit and loan accounts."""
    accounts = list(FinancialAccount.objects.filter(entity_id__in=[e.id for e in books], ledger_account__isnull=False))
    signed = Case(When(debit__gt=0, then=F("original_amount")), default=-F("original_amount"),
                  output_field=DecimalField(max_digits=18, decimal_places=2))
    sums = {r["ledger_account_id"]: r["t"] or ZERO for r in JournalLine.objects.filter(
        ledger_account_id__in=[a.ledger_account_id for a in accounts]).values("ledger_account_id").annotate(t=Sum(signed))}
    held: dict[str, Decimal] = {}
    owed: dict[str, Decimal] = {}
    for a in accounts:
        total = money(sums.get(a.ledger_account_id, ZERO))
        if a.account_type in FinancialAccount.LIABILITY_TYPES:
            owed[a.currency] = owed.get(a.currency, ZERO) - total
        else:
            held[a.currency] = held.get(a.currency, ZERO) + total
    return [{"currency": c, "held": str(held.get(c, ZERO)), "owed": str(owed.get(c, ZERO)),
             "net": str(held.get(c, ZERO) - owed.get(c, ZERO))} for c in sorted(set(held) | set(owed))]


def _invested(account, family, books) -> dict:
    """Principal still in the active investments this person may see (what they put in and has not come back)."""
    principal: dict[str, Decimal] = {}
    count = hidden = 0
    for inv in inv_s.visible_investments(account, family, entities=books).filter(status=Investment.Status.ACTIVE):
        r = inv_s.rights(account, inv)
        if not r["see"]:
            continue
        if not r["amounts"]:
            hidden += 1
            continue
        count += 1
        principal[inv.currency] = principal.get(inv.currency, ZERO) + inv.capital
    return {"count": count, "hidden_count": hidden,
            "currencies": [{"currency": c, "principal": str(v)} for c, v in sorted(principal.items())]}


def _debts(account, books) -> dict:
    """What the family still owes on money it borrowed, per currency: only debts of books this person may see the records of
    (family_debt.may_see). Apart from the funds and the investments, which it never reduces."""
    from . import family_debt as fd
    from .models import Loan

    seen = [e for e in books if fd.may_see(account, e)]
    loans = list(Loan.objects.filter(entity__in=seen, direction=Loan.Direction.BORROWED, status=Loan.Status.ACTIVE))
    return {"count": len(loans), "currencies": fd.totals(loans)}


def _deal_money(books) -> dict:
    """What is still in deals we hold the money for ("in_deals"), and what we owe deal partners ("held_for_partners"), per currency.
    Each deal stands alone: one that has brought back more than went in holds nothing, and never hides what is still in another.
    Money a partner holds is an investment and is counted there, once."""
    from apps.departments.deals import money
    from apps.departments.deals.models import Deal

    from .ledger import balances, system_account

    in_deals: dict[str, Decimal] = {}
    for deal in Deal.objects.filter(entity__in=[e.id for e in books], holder="us", is_archived=False, status__in=(Deal.Status.OPEN, Deal.Status.CLOSING)):
        pos = money.position(deal)
        if not pos.settled and pos.in_progress > 0:
            in_deals[deal.currency] = in_deals.get(deal.currency, ZERO) + pos.in_progress
    held: dict[str, Decimal] = {}
    for e in books:
        bal = balances(e)
        hp = bal.get(system_account(e, "held_for_partners").id, ZERO)
        held[e.primary_currency] = held.get(e.primary_currency, ZERO) + hp
    rows = lambda d: [{"currency": c, "amount": str(v)} for c, v in sorted(d.items()) if v]  # noqa: E731
    return {"in_deals": rows(in_deals), "held_for_partners": rows(held)}


def _building(account, books) -> list[dict]:
    """What stands in the books as spent on building ("Property and building", an asset), per currency: apart from the funds and never
    added to them or to a running cost. A project linked to an investment or a loan is counted there, not here."""
    from apps.departments.properties import building_money

    return _main_first(building_money.totals_for(account, books), books)


def _main_first(rows: list[dict], books) -> list[dict]:
    """The currency most of the books use comes first (the server's own when nothing says otherwise)."""
    used = Counter(e.primary_currency for e in books)
    main = used.most_common(1)[0][0] if used else home_currency()
    return sorted(rows, key=lambda r: (r["currency"] != main, r["currency"]))


def totals_for(account, family) -> dict:
    visible = services.visible_entities(account=account, family_group=family)
    counted = _counted_books(account, visible)
    funds = _main_first(_held(counted), counted)
    invested = _invested(account, family, visible)
    invested["currencies"] = _main_first([{**r, "currency": r["currency"]} for r in invested["currencies"]], counted)
    debts = _debts(account, counted)
    debts["currencies"] = _main_first(debts["currencies"], counted)
    groups = [{**g, "currencies": _main_first(g["currencies"], counted)} for g in area_money.group_totals(counted)]
    deals = _deal_money(counted)
    for key in deals:
        deals[key] = _main_first([{**r} for r in deals[key]], counted)
    return {"funds": {"books": len(counted), "currencies": funds, "groups": groups}, "invested": invested, "debts": debts,
            **deals, "building": _building(account, counted), "note": "Money in investments is not in the funds' balances: the two are never added together."}


class TotalsView(APIView):
    """Total in funds and total invested, for the finance overview (phone and console)."""

    def get(self, request):
        family = resolve_family_group(request)
        services._member_or_circle(request.user, family)
        return Response(totals_for(request.user, family))


def investment_summary(account, family, investments, today=None) -> dict:
    """The figures at the top of the Investments page, over the same investments as the list under them. Each currency stands alone.
    "invested" and "worth" are of the active ones; money put in, back and gained are over all of them, closed ones too. An
    investment whose amounts this person may not see is only counted."""
    today = today or timezone.localdate()
    by_currency: dict[str, dict[str, Decimal]] = {}
    kinds: dict[str, dict] = {}
    count = closed = hidden = late = 0
    coming = []
    for inv in investments:
        r = inv_s.rights(account, inv)
        if not r["see"]:
            continue
        if not r["amounts"]:
            hidden += 1
            continue
        st = inv_s.standing(inv, today)
        row = by_currency.setdefault(inv.currency, dict.fromkeys(("invested", "worth", "money_in", "money_back", "gained", "unrealised"), ZERO))
        row["money_in"] += inv.amount_invested
        row["money_back"] += st["money_back"] + st["received"]
        row["gained"] += st["realised"]
        if inv.status != Investment.Status.ACTIVE:
            closed += 1
            continue
        count += 1
        late += bool(st["late"])
        row["invested"] += inv.capital
        row["worth"] += st["worth"]
        row["unrealised"] += st["unrealised"] or ZERO
        kind = kinds.setdefault(inv.kind, {"kind": inv.kind, "label": inv.get_kind_display(), "count": 0, "held": {}})
        kind["count"] += 1
        kind["held"][inv.currency] = kind["held"].get(inv.currency, ZERO) + inv.capital
        if st["next"] is not None:
            coming.append((st["next"], inv))
    books = _counted_books(account, services.visible_entities(account=account, family_group=family))
    due, inv = min(coming, key=lambda x: (x[0].date, str(x[1].id)), default=(None, None))
    biggest = sorted(kinds.values(), key=lambda k: (-max(k["held"].values()), k["label"]))
    return {
        "count": count, "closed_count": closed, "hidden_count": hidden, "late": late,
        "next": None if due is None else {"investment_id": str(inv.id), "name": inv.name, "date": due.date, "what": due.what,
                                          "amount": None if due.amount is None else str(due.amount), "currency": inv.currency},
        "currencies": _main_first([{"currency": c, **{k: str(money(v)) for k, v in row.items()}} for c, row in by_currency.items()], books),
        "kinds": [{"kind": k["kind"], "label": k["label"], "count": k["count"], "currencies": _main_first([{"currency": c, "held": str(v)} for c, v in k["held"].items()], books)} for k in biggest],
    }
