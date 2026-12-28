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
    return {"funds": {"books": len(counted), "currencies": funds, "groups": groups}, "invested": invested, "debts": debts,
            "note": "Money in investments is not in the funds' balances: the two are never added together."}


class TotalsView(APIView):
    """Total in funds and total invested, for the finance overview (phone and console)."""

    def get(self, request):
        family = resolve_family_group(request)
        services._member_or_circle(request.user, family)
        return Response(totals_for(request.user, family))
