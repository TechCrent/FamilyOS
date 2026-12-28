"""Investments of every kind.

Who sees an investment (§5, §9):
  - anyone with "view" on its book, as for every record there;
  - in a family-shared book (anything but a personal book), the family members tagged as
    having invested, without seeing anything else in that book;
  - under-18s see that it exists, never amounts.
Recording needs "manage" on the book; a write-off in a shared book needs an approver.

Money posts to the book's ledger: money in goes to the "Investments" asset account (from an
account, or from outside the books through opening balances), payouts and gains to
"Investment income and gains", losses and fees to "Investment losses and fees". Nothing is
deleted: a mistake is reversed with a reason.

The console may record a family investment for a member, or fill in what's missing. Each
change is labelled with the console's role and the member is asked to confirm it (§5).
Finance never stores a key, seed phrase or password (spec §14.2).
"""

from __future__ import annotations

import datetime
import re
from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError

from . import investment_math as im
from . import ledger
from .ledger import Line, positive
from .models import (
    ZERO,
    FinancialEntity,
    Investment,
    InvestmentActivity,
    InvestmentInvestor,
    Transaction,
)
from .keepers import keepers_of, may_move, require_move
from .services import (
    child_sees_amounts,
    owner_side,
    G,
    _account,
    _event,
    _notify,
    _parse_date,
    access_of,
    active_grants,
    approvers,
    is_child,
    require,
)

INV = Investment
A = InvestmentActivity.Kind
T = Transaction
# Money comes back with these; they carry a gain or loss.
BACK_KINDS = {A.WITHDRAWAL, A.MATURED, A.SELL, A.ROLLED_OVER}
# Money goes in with these.
IN_KINDS = {A.INVESTED, A.TOP_UP, A.BUY}
MONEY_FIELDS = ("amount_invested", "capital", "return_value", "payout_amount", "expected_total", "value")
# Anything that looks like a secret is refused in free-text fields (§6: pointers only, never keys).
SECRET_RE = re.compile(r"\b(?:[a-z]{3,8}\s+){11,23}[a-z]{3,8}\b|\b(?:xprv|xpriv|tprv)[1-9A-HJ-NP-Za-km-z]{20,}|\b[5KL][1-9A-HJ-NP-Za-km-z]{50,51}\b|\b(?:0x)?[0-9a-fA-F]{64}\b")
EDITABLE = {
    "name", "kind", "kind_other", "platform", "contact_id", "business_id", "property_id", "external_reference",
    "return_kind", "return_value", "access", "maturity_on", "first_payout_on", "payout_frequency", "payout_amount",
    "lock_in_until", "expected_total", "document_ids", "notes", "risk", "network", "address", "keys_kept",
}
LABELS = {
    "name": "name", "kind": "kind", "kind_other": "description", "platform": "where the money went", "contact_id": "contact",
    "business_id": "business", "property_id": "property", "external_reference": "reference", "return_kind": "expected return",
    "return_value": "expected return", "access": "when the money can be taken", "maturity_on": "maturity date",
    "first_payout_on": "payout dates", "payout_frequency": "payout dates", "payout_amount": "payout amount",
    "lock_in_until": "lock-in date", "expected_total": "expected total", "document_ids": "documents", "notes": "notes",
    "risk": "risk", "network": "network", "address": "address", "keys_kept": "where the keys are", "investors": "who invested",
}


def _console(actor) -> bool:
    from apps.surfaces.console import is_console_office

    return is_console_office(actor)


def is_shared_book(entity: FinancialEntity) -> bool:
    """Family investments live in any book that isn't one person's own (§5)."""
    return entity.entity_type != FinancialEntity.EntityType.PERSON


# --- who sees what ----------------------------------------------------------------------------


def _investor_ids(inv) -> set:
    return set(inv.investors.values_list("person_id", flat=True))


def is_investor(account, inv) -> bool:
    pid = getattr(account, "person_id", None)
    return bool(pid and pid in _investor_ids(inv))


def rights(account, inv) -> dict:
    """What this person may do with the investment."""
    a = access_of(account, inv.entity)
    tagged = is_investor(account, inv)
    # Under 18: their own money is theirs to see and run. A family investment shows only if they're tagged on it, and its
    # amounts only once a parent, guardian or the family's manager allows them.
    young = is_child(account) and not a.owner
    see = (a.view and not a.minor) or (tagged and is_shared_book(inv.entity))
    hidden = young and not child_sees_amounts(account, inv.entity)
    active = inv.status == INV.Status.ACTIVE
    return {
        "see": see,
        "amounts": see and not hidden,
        "manage": a.manage and not a.via_emergency and not young,
        "approve": a.approve and not young,
        "investor": tagged,
        "confirm": tagged and inv.confirmation != INV.Confirmation.CONFIRMED and not young,
        # A keeper records what goes in or out of their own account (record() checks which one).
        "record": (a.manage or a.keeper) and not a.via_emergency and not young and active,
        # Seeing the book itself: tagged investors see the investment, not the fund's accounts.
        "book_view": a.view and not hidden,
    }


def get_investment(account, family_group, investment_id) -> tuple[Investment, dict]:
    inv = Investment.objects.select_related("entity", "paid_from", "recorded_by").filter(
        id=investment_id, entity__family_group=family_group, entity__is_archived=False).first()
    if inv is None:
        raise PermissionDeniedError("Not found, or you don't have access to it.")
    r = rights(account, inv)
    if not r["see"]:
        raise PermissionDeniedError("Not found, or you don't have access to it.")
    return inv, r


def tagged_investments(account, family_group):
    """The investments you're tagged on (§7): in shared books, and in your own book."""
    pid = getattr(account, "person_id", None)
    if not pid:
        return Investment.objects.none()
    mine = Q(entity__owner_person_id=pid) | ~Q(entity__entity_type=FinancialEntity.EntityType.PERSON)
    return Investment.objects.filter(mine, investors__person_id=pid, entity__family_group=family_group, entity__is_archived=False) \
        .select_related("entity").distinct().order_by("-invested_on", "-created_at", "id")


def visible_investments(account, family_group, entities=None):
    """Every investment you may see: books where you have view, and ones you're tagged on."""
    from .services import visible_entities

    books = entities if entities is not None else visible_entities(account=account, family_group=family_group)
    viewable = [e.id for e in books if (a := access_of(account, e)).view and not a.minor]
    tagged = tagged_investments(account, family_group).values("id")
    return Investment.objects.filter(Q(entity_id__in=viewable) | Q(id__in=tagged), entity__family_group=family_group) \
        .select_related("entity").distinct().order_by("-invested_on", "-created_at", "id")


# --- parsing ----------------------------------------------------------------------------------


def _text(value, limit, what=None, required=False) -> str:
    text = str(value or "").strip()
    if required and not text:
        raise ValidationPlatformError(f"Enter {what}.")
    if SECRET_RE.search(text):
        raise ValidationPlatformError("That looks like a key or recovery phrase. Keep those in the Vault; here, only say where they are.")
    return text[:limit]


def _decimal(value, what, *, low=None, high=None, allow_none=True) -> Decimal | None:
    if value in (None, ""):
        if allow_none:
            return None
        raise ValidationPlatformError(f"Enter {what}.")
    try:
        d = Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:
        raise ValidationPlatformError(f"Enter {what} as a number.") from exc
    if not d.is_finite() or (low is not None and d < low) or (high is not None and d > high):
        raise ValidationPlatformError(f"{what[0].upper()}{what[1:]} is out of range.")
    return d


def _opt_date(value, what):
    return _parse_date(value, what) if value not in (None, "") else None


def _choice(value, choices, what, default=""):
    value = (value or default or "").strip()
    if value and value not in choices:
        raise ValidationPlatformError(f"Choose {what}.")
    return value


def _uuid_or_none(value):
    import uuid

    if value in (None, ""):
        return None
    try:
        return uuid.UUID(str(value))
    except ValueError as exc:
        raise ValidationPlatformError("That link isn't valid.") from exc


def _clean_details(data: dict, current: Investment | None = None) -> dict:
    """The descriptive fields (not money already recorded), validated."""
    out: dict = {}
    has = lambda k: k in data  # noqa: E731
    if has("name") or current is None:
        out["name"] = _text(data.get("name"), 255, "a name for it", required=True)
    if has("kind") or current is None:
        out["kind"] = _choice(data.get("kind"), INV.Kind.values, "what kind of investment it is")
        if not out["kind"]:
            raise ValidationPlatformError("Choose what kind of investment it is.")
    kind = out.get("kind") or (current.kind if current else "")
    if has("kind_other"):
        out["kind_other"] = _text(data.get("kind_other"), 120)
    if kind == INV.Kind.OTHER and not (out.get("kind_other") if "kind_other" in out else (current.kind_other if current else "")):
        raise ValidationPlatformError("Say what kind of investment it is.")
    if has("platform") or current is None:
        out["platform"] = _text(data.get("platform"), 255, "where the money went (a bank, platform or person)", required=True)
    for k in ("contact_id", "business_id", "property_id"):
        if has(k):
            out[k] = _uuid_or_none(data.get(k))
    if has("external_reference"):
        out["external_reference"] = _text(data.get("external_reference"), 128)
    if has("return_kind"):
        out["return_kind"] = _choice(data.get("return_kind"), INV.ReturnKind.values, "the kind of expected return", INV.ReturnKind.NOT_AGREED)
    if has("return_value"):
        rk = out.get("return_kind") or (current.return_kind if current else INV.ReturnKind.NOT_AGREED)
        high = Decimal("1000") if rk in (INV.ReturnKind.PERCENT_YEAR, INV.ReturnKind.PERCENT_TOTAL, INV.ReturnKind.PROFIT_SHARE) else Decimal("1e14")
        out["return_value"] = _decimal(data.get("return_value"), "the expected return", low=Decimal("0"), high=high)
    if has("access"):
        out["access"] = _choice(data.get("access"), INV.Access.values, "when the money can be taken", INV.Access.NOT_AGREED)
    for k, what in (("maturity_on", "maturity date"), ("first_payout_on", "first payout date"), ("lock_in_until", "lock-in date")):
        if has(k):
            out[k] = _opt_date(data.get(k), what)
    if has("payout_frequency"):
        out["payout_frequency"] = _choice(data.get("payout_frequency"), INV.Frequency.values, "how often it pays out")
    if has("payout_amount"):
        out["payout_amount"] = _decimal(data.get("payout_amount"), "the payout amount", low=Decimal("0"), high=Decimal("1e14"))
    if has("expected_total"):
        out["expected_total"] = _decimal(data.get("expected_total"), "the expected total", low=Decimal("0"), high=Decimal("1e14"))
    if has("document_ids"):
        ids = data.get("document_ids") or []
        if not isinstance(ids, list) or len(ids) > 50:
            raise ValidationPlatformError("Attach up to 50 documents.")
        out["document_ids"] = [str(_uuid_or_none(i)) for i in ids if i]
    if has("notes"):
        out["notes"] = _text(data.get("notes"), 4000)
    if has("risk"):
        out["risk"] = _choice(data.get("risk"), INV.Risk.values, "low, medium or high risk")
    if has("network"):
        out["network"] = _text(data.get("network"), 64)
    if has("address"):
        address = _text(data.get("address"), 128)
        if address and not re.fullmatch(r"[A-Za-z0-9:_.\-]{8,128}", address):
            raise ValidationPlatformError("The address should be the public address only, letters and numbers.")
        out["address"] = address
    if has("keys_kept"):
        out["keys_kept"] = _text(data.get("keys_kept"), 255)
    return out


def _check_dates(inv: Investment):
    if inv.maturity_on and inv.maturity_on < inv.invested_on:
        raise ValidationPlatformError("The maturity date is before the date invested.")
    if inv.first_payout_on and inv.first_payout_on < inv.invested_on:
        raise ValidationPlatformError("The first payout is before the date invested.")
    if inv.access == INV.Access.MATURITY and not inv.maturity_on:
        raise ValidationPlatformError("Give the maturity date.")
    if inv.access == INV.Access.PAYOUTS and not inv.first_payout_on:
        raise ValidationPlatformError("Give the first payout date.")
    if inv.access == INV.Access.LOCK_IN and not inv.lock_in_until:
        raise ValidationPlatformError("Give the date the lock-in ends.")


def _investors(entity, rows) -> list[dict]:
    """[{person_id, amount?, share?}] → checked rows: active family members, no repeats."""
    from apps.platform.authz.services import has_active_membership
    from apps.platform.identity.models import Person

    if not isinstance(rows, list) or len(rows) > 50:
        raise ValidationPlatformError("Tag up to 50 people.")
    out, seen = [], set()
    for row in rows:
        row = row if isinstance(row, dict) else {"person_id": row}
        pid = _uuid_or_none(row.get("person_id"))
        if pid is None or pid in seen:
            continue
        person = Person.objects.filter(id=pid).first()
        if person is None or not has_active_membership(person=person, family_group=entity.family_group):
            raise ValidationPlatformError("Tag family members only.")
        if entity.entity_type == FinancialEntity.EntityType.PERSON and person.id != entity.owner_person_id:
            raise ValidationPlatformError("A personal book's investments are its owner's; record shared ones in a family fund.")
        seen.add(pid)
        out.append({"person": person, "amount": _decimal(row.get("amount"), "their amount", low=Decimal("0"), high=Decimal("1e14")),
                    "share": _decimal(row.get("share"), "their share", low=Decimal("0"), high=Decimal("100"))})
    shares = [r["share"] for r in out if r["share"] is not None]
    if sum(shares, ZERO) > 100:
        raise ValidationPlatformError("The shares add up to more than 100%.")
    return out


def _set_investors(inv, rows):
    keep = {r["person"].id for r in rows}
    inv.investors.exclude(person_id__in=keep).delete()
    for r in rows:
        InvestmentInvestor.objects.update_or_create(investment=inv, person=r["person"], defaults={"amount": r["amount"], "share": r["share"]})


# --- posting ----------------------------------------------------------------------------------


def _cash_tx(actor, inv, *, kind, fa, amount, date, description, lines, approved_by=None) -> Transaction:
    entity = inv.entity
    tx = Transaction.objects.create(entity=entity, kind=kind, status=T.Status.SETTLED, date=date, amount=amount, currency=fa.currency,
                                    exchange_rate=ledger.rate_for(entity, fa.currency, date), description=description[:255], account=fa,
                                    counterparty=inv.platform[:255], created_by=actor, source_type="investment", source_id=str(inv.id))
    tx.journal = ledger.post(entity=entity, date=date, description=tx.description, lines=lines, actor=actor,
                             source_type="investment", source_id=inv.id, approved_by=approved_by)
    tx.save(update_fields=["journal"])
    return tx


def _base(entity, amount, currency_code, date):
    rate = ledger.rate_for(entity, currency_code, date)
    return ledger.to_base(amount, rate), rate


def _release(inv, capital) -> Decimal:
    """The base-currency cost of `capital` leaving: in proportion to what's in, all of it at the end.
    Capital is released at the rates it went in; the difference is gain or loss (exchange included)."""
    if capital <= 0 or inv.capital <= 0:
        return ZERO
    if capital >= inv.capital:
        return inv.capital_base
    return im.cents(inv.capital_base * capital / inv.capital)


def _money_in(actor, inv, *, amount, date, fa, what) -> tuple[Transaction | None, object, Decimal]:
    """Money put in: from an account, or from outside the books (opening balances). Returns the base cost too."""
    entity = inv.entity
    base, rate = _base(entity, amount, inv.currency, date)
    native = {"currency": inv.currency, "original_amount": amount, "rate": rate}
    invest = Line(ledger.system_account(entity, "investments"), debit=base, **native)
    if fa is None:
        journal = ledger.post(entity=entity, date=date, description=f"{what}: {inv.name} (paid from outside the books)",
                              lines=[invest, Line(ledger.system_account(entity, "opening_equity"), credit=base, **native)],
                              actor=actor, source_type="investment", source_id=inv.id)
        return None, journal, base
    tx = _cash_tx(actor, inv, kind=T.Kind.INVESTED, fa=fa, amount=amount, date=date, description=f"{what}: {inv.name}",
                  lines=[invest, Line(ledger.ledger_for(fa), credit=base, **native)])
    return tx, tx.journal, base


def _money_back(actor, inv, *, amount, cap_base, date, fa, what, approved_by=None) -> Transaction:
    """Money coming back into an account: `cap_base` of it returns cost (in the book's currency, at
    the rates it went in), the rest is gain or loss."""
    entity = inv.entity
    base, rate = _base(entity, amount, inv.currency, date)
    native = {"currency": inv.currency, "original_amount": amount, "rate": rate}
    lines = [Line(ledger.ledger_for(fa), debit=base, **native)]
    if cap_base:
        lines.append(Line(ledger.system_account(entity, "investments"), credit=cap_base))
    gain = base - cap_base
    if gain > 0:
        lines.append(Line(ledger.system_account(entity, "investment_income"), credit=gain))
    elif gain < 0:
        lines.append(Line(ledger.system_account(entity, "investment_losses"), debit=-gain))
    return _cash_tx(actor, inv, kind=T.Kind.INVESTMENT_RETURN, fa=fa, amount=amount, date=date, description=f"{what}: {inv.name}",
                    lines=lines, approved_by=approved_by)


def _loss(actor, inv, *, base, date, what, approved_by=None):
    entity = inv.entity
    return ledger.post(entity=entity, date=date, description=f"{what}: {inv.name}",
                       lines=[Line(ledger.system_account(entity, "investment_losses"), debit=base),
                              Line(ledger.system_account(entity, "investments"), credit=base)],
                       actor=actor, source_type="investment", source_id=inv.id, approved_by=approved_by)


def _same_currency(fa, inv):
    if fa is not None and fa.currency != inv.currency:
        raise ValidationPlatformError(f"Use a {inv.currency} account: this investment is in {inv.currency}.")


def _lots(inv, exclude_id=None) -> list[im.Lot]:
    """What's still held, coin by coin, from the records so far (first in, first out)."""
    lots: list[im.Lot] = []
    reversed_ids = set(inv.activity.filter(kind=A.REVERSAL).values_list("reverses_id", flat=True))
    for act in inv.activity.exclude(kind=A.REVERSAL).order_by("date", "created_at"):
        if act.id in reversed_ids or act.id == exclude_id or not act.asset or act.quantity is None:
            continue
        if act.kind in (A.INVESTED, A.TOP_UP, A.BUY):
            lots.append(im.Lot(act.asset, act.quantity, act.amount or ZERO, act.date))
        elif act.kind in (A.SELL, A.FEE):
            try:
                im.take_fifo(lots, act.asset, act.quantity)
            except ValueError:
                pass
    return lots


def _asset(value) -> str:
    code = str(value or "").strip().upper()
    if code and not re.fullmatch(r"[A-Z0-9.\-]{1,24}", code):
        raise ValidationPlatformError("Write the coin or unit as its short code, e.g. BTC or USDT.")
    return code


# --- recording --------------------------------------------------------------------------------


def _people_to_tell(inv, *, exclude=()) -> list:
    """Investors, whoever recorded it, and the book's keepers and approvers (or owner and those it's shared with)."""
    from apps.platform.identity.models import UserAccount

    excluded = {getattr(x, "id", x) for x in exclude}
    people = list(UserAccount.objects.filter(person_id__in=_investor_ids(inv), is_active=True))
    if inv.recorded_by_id:
        people.append(inv.recorded_by)
    entity = inv.entity
    if is_shared_book(entity):
        people += keepers_of(entity) + approvers(entity)
    else:
        people += owner_side(entity)
        people += [g.account for g in active_grants(entity).filter(access_level__in=[G.VIEW, G.MANAGE, G.APPROVE]).select_related("account")]
    return [p for p in {p.id: p for p in people if p is not None}.values() if p.id not in excluded]


def _tell(people, inv, title, body="", *, child_title=None, child_body=""):
    """Notify people; under-18s get words without amounts, unless it's their own money."""
    kids = [p for p in people if is_child(p) and p.person_id != inv.entity.owner_person_id]
    adults = [p for p in people if p not in kids]
    if adults:
        _notify(adults, inv.entity, title, body, inv)
    if kids:
        _notify(kids, inv.entity, child_title or f"{inv.name}: there's an update", child_body, inv)


def _tell_investors(inv, actor, title, body="", *, child_body=""):
    from apps.platform.identity.models import UserAccount

    who = [a for a in UserAccount.objects.filter(person_id__in=_investor_ids(inv), is_active=True) if a.id != actor.id]
    _tell(who, inv, title, body, child_body=child_body)


@transaction.atomic
def create_investment(*, actor, entity, data: dict) -> Investment:
    a = access_of(actor, entity)
    fa = _account(entity, data["paid_from_id"], "account it was paid from") if data.get("paid_from_id") else None
    if not (fa is not None and a.keeper and may_move(actor, fa)):  # its keeper may invest what they hold
        require(actor, entity, "manage")
    if is_child(actor) and not a.owner:
        raise PermissionDeniedError("Family investments are recorded by adults.")
    console = _console(actor)
    if console and not is_shared_book(entity):
        raise PermissionDeniedError("The console records family investments only.")
    details = _clean_details(data)
    amount = positive(data.get("amount"), "amount invested")
    invested_on = _parse_date(data.get("invested_on"), "date invested")
    if invested_on > timezone.localdate():
        raise ValidationPlatformError("The date invested can't be in the future.")
    if fa is not None:
        require_move(actor, fa, "record money leaving it")
    currency = fa.currency if fa is not None else ledger.currency(data.get("currency") or entity.primary_currency)
    asset = _asset(data.get("asset"))
    quantity = _decimal(data.get("quantity"), "the quantity", low=Decimal("0"), high=Decimal("1e20"))
    if asset and not quantity:
        raise ValidationPlatformError(f"Say how much {asset} was bought.")
    rows = _investors(entity, data.get("investors") or [])
    if not rows and not is_shared_book(entity) and entity.owner_person_id:
        rows = _investors(entity, [{"person_id": str(entity.owner_person_id)}])  # a personal book's are its owner's
    elif not rows and not console and actor.person_id:
        rows = _investors(entity, [{"person_id": str(actor.person_id)}])
    if not rows:
        raise ValidationPlatformError("Tag who invested.")
    inv = Investment(entity=entity, currency=currency, invested_on=invested_on, amount_invested=amount, capital=amount, paid_from=fa,
                     recorded_by=actor, confirmation=INV.Confirmation.UNCONFIRMED if console else INV.Confirmation.CONFIRMED, **details)
    if inv.expected_total is None:
        inv.expected_total = im.expected_total(amount=amount, return_kind=inv.return_kind, return_value=inv.return_value,
                                               start=invested_on, end=inv.maturity_on)
    _check_dates(inv)
    inv.save()
    _set_investors(inv, rows)
    tx, journal, base = _money_in(actor, inv, amount=amount, date=invested_on, fa=fa, what="Invested")
    inv.capital_base = base
    inv.save(update_fields=["capital_base"])
    InvestmentActivity.objects.create(investment=inv, kind=A.INVESTED, date=invested_on, amount=amount, account=fa, asset=asset, capital_base=base,
                                      quantity=quantity if asset else None, price=(amount / quantity) if asset and quantity else None,
                                      transaction=tx, journal=journal, recorded_by=actor, note="" if fa else "Paid from outside the books")
    _event(entity, actor, "investment_recorded", f"Investment {inv.reference} recorded: {inv.name}, {inv.currency} {amount} with {inv.platform}", inv)
    if console:
        _tell_investors(inv, actor, f"The console recorded {inv.name} for you", "Check the details and confirm them, or say what's wrong.")
    else:
        _tell_investors(inv, actor, f"You're tagged on {inv.name}", f"{inv.platform}, {inv.currency} {amount}.", child_body=inv.platform)
    return inv


@transaction.atomic
def update_investment(*, actor, inv: Investment, data: dict) -> Investment:
    """Change the details (not money already recorded: that's a record or a reversal)."""
    inv = Investment.objects.select_for_update().get(pk=inv.pk)
    r = rights(actor, inv)
    if not r["manage"]:
        raise PermissionDeniedError("You need manage access to change it.")
    unknown = set(data) - EDITABLE - {"investors"}
    if unknown:
        raise ValidationPlatformError("Amounts and dates already recorded are changed by recording, or reversing, an entry.")
    console = _console(actor)
    changes = _clean_details(data, inv)
    changed = [k for k, v in changes.items() if getattr(inv, k) != v]
    for k in changed:
        setattr(inv, k, changes[k])
    if "investors" in data:
        given = data.get("investors") or []
        rows = _investors(inv.entity, given)
        # A row without "amount" or "share" keeps what was recorded for that person.
        sent = {str(_uuid_or_none(g.get("person_id") if isinstance(g, dict) else g)): g for g in given if g}
        old = {str(i.person_id): i for i in inv.investors.all()}
        for row in rows:
            g, o = sent.get(str(row["person"].id)), old.get(str(row["person"].id))
            if o is not None:
                if not (isinstance(g, dict) and "amount" in g):
                    row["amount"] = o.amount
                if not (isinstance(g, dict) and "share" in g):
                    row["share"] = o.share
        if not rows:
            raise ValidationPlatformError("Tag who invested.")
        before = {(i.person_id, i.amount, i.share) for i in inv.investors.all()}
        if before != {(x["person"].id, x["amount"], x["share"]) for x in rows}:
            _set_investors(inv, rows)
            changed.append("investors")
    if not changed:
        return inv
    if {"return_kind", "return_value", "maturity_on"} & set(changed) and "expected_total" not in data:
        inv.expected_total = im.expected_total(amount=inv.capital, return_kind=inv.return_kind, return_value=inv.return_value,
                                               start=inv.invested_on, end=inv.maturity_on)
    _check_dates(inv)
    what = sorted({LABELS[k] for k in changed})
    if console:
        inv.confirmation = INV.Confirmation.UNCONFIRMED
    inv.save()
    _event(inv.entity, actor, "investment_changed", f"Investment {inv.reference} changed: {', '.join(what)}", inv)
    if console:
        # The labels listed after the name, so any label reads right.
        _tell_investors(inv, actor, f"The console changed {inv.name}: {', '.join(what)}", "Check it and confirm, or say what's wrong.")
    return inv


@transaction.atomic
def confirm(*, actor, inv: Investment) -> Investment:
    inv = Investment.objects.select_for_update().get(pk=inv.pk)
    if not rights(actor, inv)["confirm"]:
        raise PermissionDeniedError("Only someone tagged as having invested can confirm what was recorded.")
    inv.confirmation, inv.dispute_reason = INV.Confirmation.CONFIRMED, ""
    inv.save(update_fields=["confirmation", "dispute_reason", "updated_at"])
    _event(inv.entity, actor, "investment_confirmed", f"Investment {inv.reference}: details confirmed", inv)
    return inv


@transaction.atomic
def dispute(*, actor, inv: Investment, reason: str) -> Investment:
    inv = Investment.objects.select_for_update().get(pk=inv.pk)
    if not rights(actor, inv)["investor"] or is_child(actor):
        raise PermissionDeniedError("Only someone tagged as having invested can dispute what was recorded.")
    reason = _text(reason, 1000, "what's wrong", required=True)
    if len(reason) < 5:
        raise ValidationPlatformError("Say what's wrong in a few words.")
    inv.confirmation, inv.dispute_reason = INV.Confirmation.DISPUTED, reason
    inv.save(update_fields=["confirmation", "dispute_reason", "updated_at"])
    _event(inv.entity, actor, "investment_disputed", f"Investment {inv.reference} disputed: {reason}", inv)
    _notify([p for p in [inv.recorded_by, *keepers_of(inv.entity)] if p and p.id != actor.id], inv.entity,
            f"{inv.name}: details disputed", reason, inv)
    return inv


def record(*, actor, inv: Investment, kind: str, data: dict) -> InvestmentActivity:
    """Something that happened (§3): payout, withdrawal, top_up, valuation, matured, rolled_over,
    buy, sell, move, fee, written_off, or reversal of an earlier record."""
    with transaction.atomic():
        inv = Investment.objects.select_for_update(of=("self",)).select_related("entity").get(pk=inv.pk)
        entity = inv.entity
        r = rights(actor, inv)
        # An approver may write off (or undo a write-off) without managing the book.
        approver_only = kind in (A.WRITTEN_OFF, A.REVERSAL) and r["approve"]
        fa = _account(entity, data["account_id"]) if data.get("account_id") else None
        keeps_it = r["record"] and fa is not None and may_move(actor, fa)
        if not r["manage"] and not approver_only and not (keeps_it or (kind == A.REVERSAL and r["record"])):
            raise PermissionDeniedError("You need manage access on this book to record on its investments.")
        if kind == A.REVERSAL:
            return _reverse(actor, inv, data, r)
        if kind not in A.values or kind == A.INVESTED:
            raise ValidationPlatformError("Unknown record.")
        if inv.status != INV.Status.ACTIVE:
            raise ValidationPlatformError("This investment is closed.")
        date = _parse_date(data.get("date") or timezone.localdate(), "date")
        if date > timezone.localdate():
            raise ValidationPlatformError("Record what has happened: the date can't be in the future.")
        if date < inv.invested_on:
            raise ValidationPlatformError("That's before the money was invested.")
        note = _text(data.get("note"), 255)
        doc = _uuid_or_none(data.get("document_id"))
        act = InvestmentActivity(investment=inv, kind=kind, date=date, note=note, document_id=doc, recorded_by=actor)
        if fa is not None:
            require_move(actor, fa, "record its money")
        _same_currency(fa, inv)

        if kind in (A.TOP_UP, A.BUY):
            amount = positive(data.get("amount"), "amount")
            act.asset, act.quantity = _asset(data.get("asset")), _decimal(data.get("quantity"), "the quantity", low=Decimal("0"), high=Decimal("1e20"))
            if kind == A.BUY and not (act.asset and act.quantity):
                raise ValidationPlatformError("Say what was bought and how much of it.")
            if act.quantity:
                act.price = amount / act.quantity
            act.amount, act.account = amount, fa
            act.transaction, act.journal, act.capital_base = _money_in(actor, inv, amount=amount, date=date, fa=fa,
                                                                       what="Top-up" if kind == A.TOP_UP else "Bought")
            inv.amount_invested += amount
            inv.capital += amount
            inv.capital_base += act.capital_base
        elif kind == A.PAYOUT:
            amount = positive(data.get("amount"), "amount received")
            if fa is None:
                raise ValidationPlatformError("Choose the account the money came into.")
            act.amount, act.account, act.capital, act.gain = amount, fa, ZERO, amount
            act.transaction = _money_back(actor, inv, amount=amount, cap_base=ZERO, date=date, fa=fa, what="Payout")
            act.journal = act.transaction.journal
        elif kind in (A.WITHDRAWAL, A.MATURED, A.SELL):
            amount = positive(data.get("amount"), "amount received")
            if fa is None:
                raise ValidationPlatformError("Choose the account the money came into.")
            if kind == A.SELL:
                act.asset = _asset(data.get("asset"))
                act.quantity = _decimal(data.get("quantity"), "the quantity sold", low=Decimal("0"), high=Decimal("1e20"), allow_none=False)
                if not act.asset or not act.quantity:
                    raise ValidationPlatformError("Say what was sold and how much of it.")
                try:
                    capital = im.take_fifo(_lots(inv), act.asset, act.quantity)
                except ValueError as exc:
                    raise ValidationPlatformError(str(exc)) from exc
                act.price = amount / act.quantity
            elif kind == A.MATURED:
                capital = inv.capital
            else:
                given = _decimal(data.get("capital"), "the part that was money put in", low=Decimal("0"), high=inv.capital)
                capital = given if given is not None else min(amount, inv.capital)
            capital = min(capital, inv.capital)
            act.amount, act.account, act.capital, act.gain = amount, fa, capital, amount - capital
            act.capital_base = _release(inv, capital)
            act.transaction = _money_back(actor, inv, amount=amount, cap_base=act.capital_base, date=date, fa=fa,
                                          what={A.WITHDRAWAL: "Taken out", A.MATURED: "Matured", A.SELL: "Sold"}[kind])
            act.journal = act.transaction.journal
            inv.capital -= capital
            inv.capital_base -= act.capital_base
            if kind == A.MATURED or (inv.capital == 0 and kind == A.WITHDRAWAL):
                inv.status = INV.Status.CLOSED
        elif kind == A.ROLLED_OVER:
            act = _roll_over(actor, inv, act, data, fa)
        elif kind == A.VALUATION:
            act.amount = _decimal(data.get("amount"), "what it's worth now", low=Decimal("0"), high=Decimal("1e14"), allow_none=False)
            act.asset = _asset(data.get("asset"))
            act.price = _decimal(data.get("price"), "the price", low=Decimal("0"), high=Decimal("1e14"))
            if not inv.value_on or date >= inv.value_on:
                inv.value, inv.value_on, inv.value_source = act.amount, date, note[:120]
        elif kind == A.MOVE:
            act.asset = _asset(data.get("asset"))
            act.quantity = _decimal(data.get("quantity"), "the quantity moved", low=Decimal("0"), high=Decimal("1e20"))
            act.tx_hash = _text(data.get("tx_hash"), 128)
            if not note:
                raise ValidationPlatformError("Say where it moved from and to.")
        elif kind == A.FEE:
            act.asset = _asset(data.get("asset"))
            if act.asset:
                act.quantity = _decimal(data.get("quantity"), "the quantity", low=Decimal("0"), high=Decimal("1e20"), allow_none=False)
                try:
                    cost = im.take_fifo(_lots(inv), act.asset, act.quantity)
                except ValueError as exc:
                    raise ValidationPlatformError(str(exc)) from exc
            else:
                cost = positive(data.get("amount"), "fee")
            cost = min(cost, inv.capital)
            act.amount, act.capital, act.gain = cost, cost, -cost
            act.capital_base = _release(inv, cost)
            if act.capital_base:
                act.journal = _loss(actor, inv, base=act.capital_base, date=date, what="Fee")
            inv.capital -= cost
            inv.capital_base -= act.capital_base
        elif kind == A.WRITTEN_OFF:
            if is_shared_book(entity) and not r["approve"]:
                raise PermissionDeniedError("An approver writes off a family investment.")
            if not note or len(note) < 5:
                raise ValidationPlatformError("Say why it's being written off.")
            act.amount, act.capital, act.gain, act.capital_base = inv.capital, inv.capital, -inv.capital, inv.capital_base
            if inv.capital_base:
                act.journal = _loss(actor, inv, base=inv.capital_base, date=date, what="Written off", approved_by=actor)
            inv.capital = inv.capital_base = ZERO
            inv.status, inv.status_reason = INV.Status.WRITTEN_OFF, note
        act.save()
        inv.save()
        label = act.get_kind_display()
        _event(entity, actor, f"investment_{kind}",
               f"Investment {inv.reference}: {label.lower()}" + (f" {inv.currency} {act.amount}" if act.amount is not None else "") + (f" ({note})" if note else ""), inv)
    if kind in (A.PAYOUT, A.MATURED, A.ROLLED_OVER, A.WITHDRAWAL, A.WRITTEN_OFF):
        _tell_investors(inv, actor, f"{inv.name}: {label.lower()}", f"{inv.currency} {act.amount}" if act.amount is not None else "", child_body="")
    return act


def _roll_over(actor, inv, act, data, fa):
    """Matured, and put straight into a new investment in one step (§3)."""
    amount = positive(data.get("amount"), "amount at maturity")
    taken = _decimal(data.get("taken_out"), "the part taken out", low=Decimal("0"), high=amount) or ZERO
    if taken and fa is None:
        raise ValidationPlatformError("Choose the account for the part taken out.")
    again = amount - taken
    if again <= 0:
        raise ValidationPlatformError("Nothing is left to roll over; record it as matured instead.")
    entity, date = inv.entity, act.date
    changes = data.get("new") or {}
    if not isinstance(changes, dict):
        raise ValidationPlatformError("Give the new investment's details as a set of fields.")
    carried = {k: getattr(inv, k) for k in ("name", "kind", "kind_other", "platform", "external_reference", "return_kind", "return_value", "access",
                                            "payout_frequency", "risk", "contact_id", "business_id", "property_id", "network", "address", "keys_kept")}
    details = _clean_details({**carried, "maturity_on": None, "first_payout_on": None, "lock_in_until": None,
                              **{k: v for k, v in changes.items() if k in EDITABLE}})
    new = Investment(entity=entity, currency=inv.currency, invested_on=date, amount_invested=again, capital=again, paid_from=None,
                     recorded_by=actor, confirmation=inv.confirmation, **details)
    new.expected_total = im.expected_total(amount=again, return_kind=new.return_kind, return_value=new.return_value, start=date, end=new.maturity_on)
    _check_dates(new)
    new.save()
    for row in inv.investors.all():
        InvestmentInvestor.objects.create(investment=new, person=row.person, amount=row.amount, share=row.share)
    gain = amount - inv.capital
    base, rate = _base(entity, amount, inv.currency, date)
    cap_base, again_base, taken_base = inv.capital_base, ledger.to_base(again, rate), ledger.to_base(taken, rate)
    new.capital_base = again_base
    new.save(update_fields=["capital_base"])
    lines = [Line(ledger.system_account(entity, "investments"), debit=again_base)]
    if taken:
        lines.append(Line(ledger.ledger_for(fa), debit=taken_base))
    if cap_base:
        lines.append(Line(ledger.system_account(entity, "investments"), credit=cap_base))
    diff = again_base + taken_base - cap_base
    if diff > 0:
        lines.append(Line(ledger.system_account(entity, "investment_income"), credit=diff))
    elif diff < 0:
        lines.append(Line(ledger.system_account(entity, "investment_losses"), debit=-diff))
    if taken:
        act.transaction = _cash_tx(actor, inv, kind=T.Kind.INVESTMENT_RETURN, fa=fa, amount=taken, date=date,
                                   description=f"Rolled over (part taken out): {inv.name}", lines=lines)
        act.journal = act.transaction.journal
    else:
        act.journal = ledger.post(entity=entity, date=date, description=f"Rolled over: {inv.name}", lines=lines, actor=actor,
                                  source_type="investment", source_id=inv.id)
    act.amount, act.account, act.capital, act.gain, act.rolled_into, act.capital_base = amount, fa, inv.capital, gain, new, cap_base
    InvestmentActivity.objects.create(investment=new, kind=A.INVESTED, date=date, amount=again, journal=act.journal, recorded_by=actor,
                                      capital_base=again_base, note=f"Rolled over from {inv.reference}")
    inv.capital = inv.capital_base = ZERO
    inv.status = INV.Status.CLOSED
    _event(entity, actor, "investment_recorded", f"Investment {new.reference} recorded: {new.name}, rolled over from {inv.reference}", new)
    return act


def _reverse(actor, inv, data, r) -> InvestmentActivity:
    target = inv.activity.filter(id=_uuid_or_none(data.get("activity_id"))).first()
    if target is None:
        raise ValidationPlatformError("Choose the record to reverse.")
    if target.kind in (A.REVERSAL, A.INVESTED) or InvestmentActivity.objects.filter(reverses=target).exists():
        raise ValidationPlatformError("That record can't be reversed." if target.kind != A.INVESTED else
                                      "The first investment can't be reversed here; write it off, or ask the keeper to correct the books.")
    if target.kind == A.ROLLED_OVER:
        raise ValidationPlatformError("A roll-over can't be reversed; record a correction on the new investment instead.")
    # Write-offs in a shared book are an approver's; so is undoing one. Everything else needs manage.
    if target.kind == A.WRITTEN_OFF and is_shared_book(inv.entity):
        if not r["approve"]:
            raise PermissionDeniedError("An approver undoes a write-off of a family investment.")
    elif not r["manage"] and not (target.account_id and may_move(actor, target.account)):
        raise PermissionDeniedError("You need manage access on this book to reverse its records.")
    reason = _text(data.get("note") or data.get("reason"), 255, "why it's being reversed", required=True)
    # Money records are undone newest first, so capital, coins and the books never go out of step.
    if target.kind != A.VALUATION:
        later = inv.activity.filter(Q(date__gt=target.date) | Q(date=target.date, created_at__gt=target.created_at)).exclude(
            kind__in=[A.VALUATION, A.MOVE, A.REVERSAL]).exclude(
            id__in=InvestmentActivity.objects.filter(investment=inv, kind=A.REVERSAL).values("reverses_id"))
        if later.exists():
            raise ValidationPlatformError("Reverse the later records first: money records are undone newest first.")
    if target.transaction_id and target.account_id:
        require_move(actor, target.account, "undo this")
    if target.journal_id:
        ledger.reverse(target.journal, actor=actor, reason=reason)
    if target.transaction_id:
        Transaction.objects.filter(id=target.transaction_id).update(status=T.Status.REVERSED, status_reason=reason)
    if target.kind in (A.TOP_UP, A.BUY):
        if inv.capital < (target.amount or ZERO):
            raise ValidationPlatformError("Some of that money has already been taken out; reverse those records first.")
        inv.amount_invested -= target.amount or ZERO
        inv.capital -= target.amount or ZERO
        inv.capital_base -= target.capital_base or ZERO
    elif target.kind in (A.WITHDRAWAL, A.MATURED, A.SELL, A.FEE, A.WRITTEN_OFF):
        inv.capital += target.capital or ZERO
        inv.capital_base += target.capital_base or ZERO
        if inv.status != INV.Status.ACTIVE:
            inv.status, inv.status_reason = INV.Status.ACTIVE, ""
    elif target.kind == A.VALUATION:
        last = inv.activity.filter(kind=A.VALUATION).exclude(id=target.id).exclude(
            id__in=InvestmentActivity.objects.filter(investment=inv, kind=A.REVERSAL).values("reverses_id")).order_by("-date", "-created_at").first()
        inv.value, inv.value_on, inv.value_source = (last.amount, last.date, last.note[:120]) if last else (None, None, "")
    act = InvestmentActivity.objects.create(investment=inv, kind=A.REVERSAL, date=timezone.localdate(), amount=target.amount, note=reason,
                                            reverses=target, recorded_by=actor)
    inv.save()
    _event(inv.entity, actor, "investment_reversal", f"Investment {inv.reference}: {target.get_kind_display().lower()} of {target.date} reversed ({reason})", inv)
    return act


# --- reading ----------------------------------------------------------------------------------


def _live(inv) -> list[InvestmentActivity]:
    rows = list(inv.activity.all().order_by("date", "created_at"))
    gone = {a.reverses_id for a in rows if a.kind == A.REVERSAL}
    return [a for a in rows if a.kind != A.REVERSAL and a.id not in gone]


def standing(inv, today=None) -> dict:
    """Expected against actual so far, the next date, and anything late (§3)."""
    today = today or timezone.localdate()
    live = _live(inv)
    received = sum((a.amount or ZERO for a in live if a.kind == A.PAYOUT), ZERO)
    back = sum((a.amount or ZERO for a in live if a.kind in BACK_KINDS), ZERO)
    gains = sum((a.gain or ZERO for a in live if a.kind in BACK_KINDS | {A.PAYOUT, A.FEE, A.WRITTEN_OFF}), ZERO)
    due = im.due_dates(inv, until=today)
    late = []
    if inv.status == INV.Status.ACTIVE:
        late = im.late_payouts(due, [a.date for a in live if a.kind == A.PAYOUT], today)
        if inv.maturity_on and inv.maturity_on < today:
            late = [*late, im.Due(inv.maturity_on, "maturity", inv.expected_total)]
    nxt = im.next_due(inv, today) if inv.status == INV.Status.ACTIVE else None
    expected = im.expected_by(amount=inv.amount_invested, return_kind=inv.return_kind, return_value=inv.return_value,
                              start=inv.invested_on, end=inv.maturity_on, today=today, payouts_due=due)
    # A closed investment is worth nothing more: what came back is counted in money back.
    worth = (inv.value if inv.value is not None else inv.capital) if inv.status == INV.Status.ACTIVE else ZERO
    return {"received": received, "money_back": back, "realised": gains, "expected_so_far": expected,
            "unrealised": (inv.value - inv.capital) if inv.value is not None and inv.status == INV.Status.ACTIVE else None,
            "worth": worth, "next": nxt, "late": late}


def _due(d):
    return {"date": d.date, "what": d.what, "amount": str(d.amount) if d.amount is not None else None} if d else None


def summary(inv, r: dict, today=None) -> dict:
    """One line in a list."""
    st = standing(inv, today)
    hide = not r["amounts"]
    m = (lambda v: None if hide or v is None else str(v))  # noqa: E731
    return {"id": str(inv.id), "reference": inv.reference, "name": inv.name, "kind": inv.kind, "kind_label": inv.kind_other or inv.get_kind_display(),
            "platform": inv.platform, "book": inv.entity.name, "book_id": str(inv.entity_id), "shared_book": is_shared_book(inv.entity),
            "currency": inv.currency, "amount_invested": m(inv.amount_invested), "capital": m(inv.capital), "worth": m(st["worth"]),
            "return_kind": inv.return_kind, "return_value": m(inv.return_value), "return_label": return_label(inv, hide),
            "invested_on": inv.invested_on, "status": inv.status, "status_label": inv.get_status_display(),
            "next": None if hide else _due(st["next"]), "late": len(st["late"]) if not hide else None,
            "confirmation": inv.confirmation, "risk": inv.risk}


def return_label(inv, hide=False) -> str:
    v = inv.return_value
    if inv.return_kind == INV.ReturnKind.NOT_AGREED or v is None:
        return "Not agreed"
    if hide:
        return INV.ReturnKind(inv.return_kind).label
    n = f"{v.normalize():f}"
    return {"percent_year": f"{n}% a year", "percent_total": f"{n}% over the term", "amount": f"{inv.currency} {n} profit",
            "profit_share": f"{n}% of profits"}.get(inv.return_kind, "")


def detail(inv, r: dict, account, today=None) -> dict:
    from apps.surfaces.console import name_of, name_of_person

    out = summary(inv, r, today)
    hide = not r["amounts"]
    st = standing(inv, today)
    m = (lambda v: None if hide or v is None else str(v))  # noqa: E731
    live_ids = {a.id for a in _live(inv)}
    lots = im.holdings(_lots(inv)) if inv.kind in (INV.Kind.DIGITAL_ASSET, INV.Kind.SHARES) and not hide else {}
    out.update({
        "kind_other": inv.kind_other, "external_reference": inv.external_reference, "contact_id": inv.contact_id, "business_id": inv.business_id,
        "property_id": inv.property_id, "paid_from": inv.paid_from.name if inv.paid_from and r["book_view"] else None,
        "paid_from_outside": inv.paid_from_id is None, "access": inv.access, "access_label": inv.get_access_display(),
        "maturity_on": inv.maturity_on, "first_payout_on": inv.first_payout_on, "payout_frequency": inv.payout_frequency,
        "payout_amount": m(inv.payout_amount), "lock_in_until": inv.lock_in_until, "expected_total": m(inv.expected_total),
        "document_ids": inv.document_ids, "notes": None if hide else inv.notes, "network": inv.network,
        "address": im.short_address(inv.address), "address_full": None if hide else inv.address, "keys_kept": None if hide else inv.keys_kept,
        "value": m(inv.value), "value_on": inv.value_on, "value_source": inv.value_source, "status_reason": inv.status_reason,
        "recorded_by": name_of(inv.recorded_by), "recorded_by_console": bool(inv.recorded_by and getattr(inv.recorded_by, "is_console_holder", False)),
        "confirmation_label": inv.get_confirmation_display(), "dispute_reason": inv.dispute_reason,
        "investors": [{"person_id": str(i.person_id), "name": name_of_person(i.person), "amount": m(i.amount), "share": m(i.share)}
                      for i in inv.investors.select_related("person")],
        "standing": None if hide else {"received": str(st["received"]), "money_back": str(st["money_back"]), "realised": str(st["realised"]),
                                       "expected_so_far": m(st["expected_so_far"]), "unrealised": m(st["unrealised"]),
                                       "late": [_due(d) for d in st["late"]]},
        "holdings": [{"asset": k, "quantity": f"{v['quantity'].normalize():f}", "cost": str(v["cost"])} for k, v in lots.items()],
        "activity": [{"id": str(a.id), "kind": a.kind, "label": a.get_kind_display(), "date": a.date, "amount": m(a.amount),
                      "account": a.account.name if a.account and r["book_view"] else None, "gain": m(a.gain), "asset": a.asset,
                      "quantity": None if hide or a.quantity is None else f"{a.quantity.normalize():f}", "price": m(a.price),
                      "tx_hash": a.tx_hash, "note": a.note, "document_id": a.document_id, "reversed": a.id not in live_ids and a.kind != A.REVERSAL,
                      "rolled_into": str(a.rolled_into_id) if a.rolled_into_id else None, "by": name_of(a.recorded_by)}
                     for a in inv.activity.select_related("account", "recorded_by__person").order_by("date", "created_at")],
        "can": {k: r[k] for k in ("manage", "approve", "confirm", "record")},
    })
    return out


def history(inv, r) -> list[dict]:
    from .services import record_history

    return record_history(entity=inv.entity, object_ids={str(inv.id)}, child=not r["amounts"])


def platforms(account, family_group) -> list[str]:
    """Names used before, so the same place is written the same way (§2)."""
    names = visible_investments(account, family_group).values_list("platform", flat=True)
    seen: dict[str, str] = {}
    for n in names:
        seen.setdefault(n.strip().lower(), n.strip())
    return sorted(seen.values(), key=str.lower)[:200]


def dates_between(account, family_group, start: datetime.date, end: datetime.date) -> list[dict]:
    """Dates money can be taken, for the calendar (§4): investments you're tagged on, or whose book you manage."""
    out = []
    for inv in visible_investments(account, family_group).filter(status=INV.Status.ACTIVE):
        r = rights(account, inv)
        if not (r["investor"] or r["manage"]) or not r["amounts"]:
            continue
        for d in im.due_dates(inv, until=end):
            if d.date >= start:
                out.append({"date": d.date, "what": d.what, "investment_id": str(inv.id), "name": inv.name,
                            "title": {"maturity": f"{inv.name} matures", "payout": f"{inv.name}: payout due",
                                      "lock_in": f"{inv.name}: lock-in ends"}[d.what],
                            "amount": str(d.amount) if d.amount is not None else None, "currency": inv.currency})
    return sorted(out, key=lambda x: (x["date"], x["name"]))


# --- alerts (§4) --------------------------------------------------------------------------------


def send_alerts(today=None) -> int:
    """A week before any date the money can be taken, on the day, and every three days while
    an expected payout or maturity isn't recorded. Each alert goes once."""
    today = today or timezone.localdate()
    sent = 0
    for inv in Investment.objects.filter(status=INV.Status.ACTIVE, entity__is_archived=False).select_related("entity"):
        st = standing(inv, today)
        wanted = []
        for d in im.due_dates(inv, until=today + datetime.timedelta(days=im.SOON_DAYS)):
            amount = f" of about {inv.currency} {d.amount}" if d.amount is not None else ""
            words = {"maturity": ("matures{}", ""), "payout": ("payout{} due", ""), "lock_in": ("lock-in ends; the money can be taken", "")}[d.what][0]
            what, plain = words.format(amount), words.format("")  # under-18s get the words without the amount
            if (d.date - today).days == im.SOON_DAYS:
                wanted.append((f"{d.date}:{d.what}:soon", f"{inv.name}: {what} on {d.date:%d %B}", f"{inv.name}: {plain} on {d.date:%d %B}"))
            elif d.date == today:
                wanted.append((f"{d.date}:{d.what}:today", f"{inv.name}: {what} today", f"{inv.name}: {plain} today"))
        for d in st["late"]:
            days = (today - d.date).days
            if days > 0 and days % im.LATE_EVERY_DAYS == 0:
                what = "maturity" if d.what == "maturity" else "payout"
                title = f"{inv.name}: {what} expected on {d.date:%d %B} isn't recorded yet"
                wanted.append((f"{d.date}:{d.what}:late:{today}", title, title))
        new = [w for w in wanted if w[0] not in inv.alerts_sent]
        if not new:
            continue
        people = _people_to_tell(inv)
        for _, title, plain in new:
            _tell(people, inv, title, inv.platform, child_title=plain, child_body=inv.platform)
            sent += 1
        inv.alerts_sent = (list(inv.alerts_sent) + [w[0] for w in new])[-80:]
        inv.save(update_fields=["alerts_sent", "updated_at"])
    return sent


# --- analysis (the console, §8) ------------------------------------------------------------------


def _year_rows(inv, year):
    for a in _live(inv):
        if a.date.year != year:
            continue
        if a.kind == A.PAYOUT:
            yield {"kind": "income", "label": "Payout received", "amount": a.amount or ZERO, "activity": a}
        elif a.kind in BACK_KINDS and a.gain:
            yield {"kind": "gain" if a.gain > 0 else "loss", "label": f"{a.get_kind_display()}: {'gain' if a.gain > 0 else 'loss'}",
                   "amount": a.gain, "activity": a}
        elif a.kind in (A.FEE, A.WRITTEN_OFF) and a.gain:
            yield {"kind": "loss", "label": a.get_kind_display(), "amount": a.gain, "activity": a}


def tax_summary(account, entity, year: int) -> dict:
    """Per book and year: interest, dividends and payouts, gains and losses received, each with its record (§8)."""
    require(account, entity, "view")
    if access_of(account, entity).minor:
        raise PermissionDeniedError("This shows amounts, which aren't shown to under-18s.")
    rows, totals = [], {"income": ZERO, "gain": ZERO, "loss": ZERO}
    for inv in entity.investments.all().order_by("name"):
        for row in _year_rows(inv, year):
            a = row["activity"]
            totals[row["kind"]] += row["amount"]
            rows.append({"date": a.date, "investment": inv.name, "reference": inv.reference, "kind": inv.get_kind_display(),
                         "platform": inv.platform, "what": row["label"], "currency": inv.currency, "amount": str(row["amount"]),
                         "activity_id": str(a.id)})
    rows.sort(key=lambda x: (x["date"], x["investment"]))
    return {"book": entity.name, "year": year, "rows": rows, "totals": {k: str(v) for k, v in totals.items()},
            "net": str(totals["income"] + totals["gain"] + totals["loss"]),
            "note": "Figures only: how they're taxed is for the family's accountant."}


def analysis(account, family_group, investments, today=None) -> dict:
    """Performance, spread, the calendar of dates and expected against actual, across what you may see (§8)."""
    today = today or timezone.localdate()
    perf = {"money_in": ZERO, "money_back": ZERO, "realised": ZERO, "unrealised": ZERO, "worth": ZERO}
    spread: dict[str, dict[str, Decimal]] = {"kind": {}, "platform": {}, "investor": {}, "book": {}}
    months: dict[str, dict[str, Decimal]] = {}
    upcoming, late = [], []
    currencies = set()
    from apps.surfaces.console import name_of_person

    for inv in investments:
        r = rights(account, inv)
        if not r["amounts"]:
            continue
        currencies.add(inv.currency)
        st = standing(inv, today)
        perf["money_in"] += inv.amount_invested
        perf["money_back"] += st["money_back"] + st["received"]
        perf["realised"] += st["realised"]
        perf["unrealised"] += st["unrealised"] or ZERO
        perf["worth"] += st["worth"]
        if inv.status == INV.Status.ACTIVE:
            for key, label in (("kind", inv.kind_other or inv.get_kind_display()), ("platform", inv.platform), ("book", inv.entity.name)):
                spread[key][label] = spread[key].get(label, ZERO) + st["worth"]
            for i in inv.investors.select_related("person"):
                share = (i.share / 100) if i.share is not None else (Decimal(1) / max(1, inv.investors.count()))
                name = name_of_person(i.person) or "Someone"
                spread["investor"][name] = spread["investor"].get(name, ZERO) + (st["worth"] * share)
        for a in _live(inv):
            key = a.date.strftime("%Y-%m")
            row = months.setdefault(key, {"expected": ZERO, "actual": ZERO})
            if a.kind == A.PAYOUT or (a.kind in BACK_KINDS and a.gain):
                row["actual"] += a.amount if a.kind == A.PAYOUT else (a.gain or ZERO)
        for d in im.due_dates(inv, until=today + datetime.timedelta(days=366)):
            if d.amount is not None and d.what == "payout":
                row = months.setdefault(d.date.strftime("%Y-%m"), {"expected": ZERO, "actual": ZERO})
                row["expected"] += d.amount
            if inv.status == INV.Status.ACTIVE and today <= d.date:
                upcoming.append({"date": d.date, "what": d.what, "investment_id": str(inv.id), "name": inv.name, "book": inv.entity.name,
                                 "amount": str(d.amount) if d.amount is not None else None, "currency": inv.currency})
        for d in st["late"]:
            late.append({"date": d.date, "what": d.what, "investment_id": str(inv.id), "name": inv.name, "book": inv.entity.name,
                         "amount": str(d.amount) if d.amount is not None else None, "currency": inv.currency})
    years = None
    gained = perf["money_back"] + perf["worth"] - perf["money_in"]
    starts = [i.invested_on for i in investments if rights(account, i)["amounts"]]
    if starts and perf["money_in"]:
        span = max(Decimal((today - min(starts)).days) / 365, Decimal("0.0833"))
        years = str(im.cents(gained / perf["money_in"] * 100 / span))
    as_list = lambda d: [{"label": k, "value": str(im.cents(v))} for k, v in sorted(d.items(), key=lambda kv: -kv[1])]  # noqa: E731
    return {
        "currencies": sorted(currencies),
        "mixed_currencies": len(currencies) > 1,
        "performance": {**{k: str(im.cents(v)) for k, v in perf.items()}, "gained": str(im.cents(gained)), "return_per_year": years},
        "spread": {k: as_list(v) for k, v in spread.items()},
        "by_month": [{"month": k, "expected": str(v["expected"]), "actual": str(v["actual"])} for k, v in sorted(months.items())],
        "upcoming": sorted(upcoming, key=lambda x: x["date"])[:100],
        "late": sorted(late, key=lambda x: x["date"]),
    }
