"""What the bank or mobile money network takes for moving money.

A charge is its own expense, joined to the payment it was taken on (`Transaction.charge_of`), and never part of that payment's amount: a debt
of 100 paid with a charge of 1 is still 100 paid. The two always go the same way:
  - recorded: a form sends `charge` with the payment, and `charged` joins it once the payment is made;
  - confirmed or refused by the account's keeper, questioned and settled: `follow_status`;
  - undone, by anything, anywhere: `follow_undo`, called by ledger.reverse itself;
  - corrected: `again`, on the record that replaces it.
Nothing is ever charged by itself: without `charge` in the request there is none, so older phones record as they always did."""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from functools import wraps

from django.db import transaction
from django.utils import timezone

from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.platform.common.home import home_currency
from apps.platform.common.text import money_text

from . import charge_scope, ledger, marks
from .charge_defaults import STARTING
from .models import FinancialAccount, Transaction
from .models_charges import ChargeProvider

T = Transaction
A = FinancialAccount.AccountType
SOURCE = "charge"
MAX_BANDS = 8
SMALL = Decimal("50")
LIVE = [T.Status.AWAITING, T.Status.PENDING, *T.POSTED]
NO_CHARGE_TYPES = {A.CASH, A.INVESTMENT, A.LIABILITY, A.MULTI}
MOVEMENTS = {
    "mobile": [("same", "Same network"), ("other", "Another network"), ("bank", "To a bank"), ("cash", "Cash out")],
    "bank": [("same", "Same bank"), ("bank", "Another bank"), ("wallet", "To mobile money"), ("cash", "Cash at this bank"), ("atm", "Another bank's ATM")],
}
USUAL = {"mobile": "same", "bank": "bank"}


def _fin():
    from . import services

    return services


# --- the list of providers ---------------------------------------------------------------------------------------------------


def ensure(family_group) -> None:
    """The banks and networks this server starts a family with (charge_defaults.py), once each: one that was removed stays removed."""
    have = set(ChargeProvider.objects.filter(family_group=family_group).exclude(slug="").values_list("slug", flat=True))
    ChargeProvider.objects.bulk_create([
        ChargeProvider(family_group=family_group, **{k: row[k] for k in ("slug", "name", "kind", "rates", "source", "checked")})
        for row in STARTING if row["slug"] not in have], ignore_conflicts=True)


def providers(family_group, entity=None):
    from django.db.models import Q

    ensure(family_group)
    return ChargeProvider.objects.filter(Q(entity__isnull=True) | Q(entity=entity) if entity is not None else Q(entity__isnull=True),
                                         family_group=family_group, is_archived=False).order_by("name")


def _number(value, what, *, top=None) -> str:
    try:
        n = Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:
        raise ValidationPlatformError(f"Enter the {what} as a number.") from exc
    if not n.is_finite() or n < 0 or (top is not None and n > top) or n >= Decimal("1e9") or n != n.quantize(Decimal("0.0001")):
        raise ValidationPlatformError(f"Check the {what}.")
    return f"{n.normalize():f}"


def clean_rates(kind: str, rates) -> dict:
    """{movement: [bands]} as typed, checked: each band ends higher than the one before, and only the last has no end."""
    if not isinstance(rates, dict):
        raise ValidationPlatformError("Give the charges for each kind of movement.")
    known = dict(MOVEMENTS[kind])
    out: dict = {}
    for movement, bands in rates.items():
        if movement not in known:
            raise ValidationPlatformError("Unknown kind of movement.")
        if not bands:
            continue
        if not isinstance(bands, list) or len(bands) > MAX_BANDS or not all(isinstance(x, dict) for x in bands):
            raise ValidationPlatformError(f"{known[movement]}: give up to {MAX_BANDS} steps.")
        rows, last = [], Decimal(0)
        for i, x in enumerate(bands):
            end = x.get("up_to")
            if i == len(bands) - 1:
                end = None  # the last step covers everything above
            elif end in (None, ""):
                raise ValidationPlatformError(f"{known[movement]}: say up to how much each step goes.")
            else:
                end = _number(end, "highest amount of a step")
                if Decimal(end) <= last:
                    raise ValidationPlatformError(f"{known[movement]}: each step must go higher than the one before.")
                last = Decimal(end)
            low, high = ((_number(x[k], what) if x.get(k) not in (None, "") else None) for k, what in (("min", "lowest charge"), ("max", "highest charge")))
            if low is not None and high is not None and Decimal(low) > Decimal(high):
                raise ValidationPlatformError(f"{known[movement]}: the lowest charge is more than the highest.")
            rows.append({"up_to": end, "flat": _number(x.get("flat") or 0, "charge"), "percent": _number(x.get("percent") or 0, "percentage", top=100),
                         "min": low, "max": high})
        out[movement] = rows
    return out


def save_provider(*, actor, family_group, d: dict, row=None, entity=None) -> ChargeProvider:
    """The family's list is changed by the console or a finance administrator; a book's own one by whoever manages the book."""
    if row is not None:
        entity = row.entity
    if entity is not None:
        if not _may_edit_book(actor, entity):
            raise PermissionDeniedError("Only people who manage this book or keep its accounts can change its providers.")
    elif not _fin().can_assign_roles(actor, family_group):
        raise PermissionDeniedError("Only the family affairs manager or a finance administrator changes the family's list.")
    if row is None:
        kind = d.get("kind")
        if kind not in ChargeProvider.Kind.values:
            raise ValidationPlatformError("Choose bank or mobile money.")
        row = ChargeProvider(family_group=family_group, entity=entity, kind=kind)
    if "name" in d or not row.name:
        name = " ".join(str(d.get("name") or "").split())[:80]
        if not name:
            raise ValidationPlatformError("Give it a name.")
        if providers(family_group, entity).filter(name__iexact=name).exclude(pk=row.pk).exists():
            raise ValidationPlatformError(f"{name} is already on the list.")
        row.name = name
    if "rates" in d:
        row.rates, row.checked = clean_rates(row.kind, d["rates"]), True
        row.source = f"Set on {timezone.localdate():%d %b %Y}"
    if d.get("checked") is True:
        row.checked = True
    if "archive" in d:
        row.is_archived = bool(d["archive"])
    row.changed_by = actor
    row.save()
    return row


def _may_edit_book(actor, entity) -> bool:
    a = _fin().access_of(actor, entity)
    return bool((a.manage or a.keeper) and not a.minor and not a.via_emergency)


def provider_dict(p, actor=None, family_group=None) -> dict:
    out = {"id": str(p.id), "name": p.name, "kind": p.kind, "kind_label": p.get_kind_display(), "rates": p.rates, "source": p.source,
           "checked": p.checked, "own": p.entity_id is not None}
    if actor is not None:
        out["can_edit"] = _may_edit_book(actor, p.entity) if p.entity_id else _fin().can_assign_roles(actor, family_group)
    return out


def for_account(fa, value, actor) -> ChargeProvider | None:
    """A chosen provider, if it is one this account's book can use. {"new": name} adds it to the book first, in the same request
    as the account: the web app then asks for one passkey, and a save that fails leaves nothing half done."""
    if value in (None, ""):
        return None
    if isinstance(value, dict):
        name = " ".join(str(value.get("new") or "").split())[:80]
        kind = kind_of(fa)
        if not name or kind is None:
            raise ValidationPlatformError("Give the bank or network a name.")
        known = providers(fa.entity.family_group, fa.entity).filter(name__iexact=name, kind=kind).first()
        return known or save_provider(actor=actor, family_group=fa.entity.family_group, d={"name": name, "kind": kind}, entity=fa.entity)
    row = providers(fa.entity.family_group, fa.entity).filter(id=value).first() if marks._is_uuid(value) else None
    if row is None:
        raise ValidationPlatformError("Choose a bank or network from the list.")
    if kind_of(fa) not in (None, row.kind):
        raise ValidationPlatformError(f"{row.name} is not {'a bank' if kind_of(fa) == 'bank' else 'a mobile money network'}.")
    return row


# --- working one out ----------------------------------------------------------------------------------------------------------


def kind_of(fa) -> str | None:
    if fa.account_type == A.MOBILE_MONEY:
        return "mobile"
    return "bank" if fa.account_type in (A.BANK, A.SAVINGS) else None


def provider_of(fa) -> ChargeProvider | None:
    """The one chosen, else the one its bank or network name says exactly. Never guessed from part of a name."""
    if fa.provider_id:
        return fa.provider
    kind = kind_of(fa)
    if kind is None:
        return None
    rows = list(providers(fa.entity.family_group, fa.entity).filter(kind=kind))
    also_called = {alias: row["slug"] for row in STARTING for alias in row["aliases"]}
    for text in (fa.institution_name, fa.name):
        said = " ".join((text or "").lower().split())
        found = next((r for r in rows if said and (r.name.lower() == said or (r.slug and also_called.get(said) == r.slug))), None)
        if found is not None:
            return found
    return None


def work_out(bands, amount: Decimal) -> Decimal:
    """The charge on `amount`: the first step that reaches it."""
    band = next((x for x in bands if x["up_to"] is None or amount <= Decimal(x["up_to"])), bands[-1])
    charge = Decimal(band["flat"]) + amount * Decimal(band["percent"]) / 100
    if band.get("min") is not None:
        charge = max(charge, Decimal(band["min"]))
    if band.get("max") is not None:
        charge = min(charge, Decimal(band["max"]))
    return charge.quantize(ledger.CENT, rounding=ROUND_HALF_UP)


def _between(fa, to, mine, theirs) -> str | None:
    """The kind of movement, when both accounts are known."""
    if to is None:
        return None
    if to.account_type == A.CASH:
        return "cash"
    here, there = kind_of(fa), kind_of(to)
    if here is None or there is None:
        return None
    if here != there:
        return "bank" if here == "mobile" else "wallet"
    if mine is not None and theirs is not None and mine.id == theirs.id:
        return "same"
    return "other" if here == "mobile" else "bank"


def _last_used(actor, fa, known) -> str | None:
    row = Transaction.objects.filter(account=fa, created_by=actor, source_type=SOURCE).order_by("-created_at").values_list("source_id", flat=True).first()
    return row if row in known else None


def takes_charges(fa) -> bool:
    return fa.account_type not in NO_CHARGE_TYPES


def suggest(*, actor, fa, amount=None, to=None, movement="") -> dict:
    """What a form shows. `charge` is empty when nobody has said what this movement costs. Nothing is saved."""
    provider = provider_of(fa)
    kind = kind_of(fa) or (provider.kind if provider else None)
    if not takes_charges(fa) or kind is None:
        return {"applies": False, "charge": None, "movement": None, "movements": [], "provider": None, "known": False, "checked": True}
    names = dict(MOVEMENTS[kind])
    asked = movement if movement in names else None
    fixed = _between(fa, to, provider, provider_of(to) if to is not None else None)
    chosen = asked or fixed or _last_used(actor, fa, names) or USUAL[kind]
    rates = {**(provider.rates if provider else {}), **(fa.charge_rates or {})}
    bands = rates.get(chosen) if fa.currency == home_currency() else None  # the list is in the server's own currency
    charge = work_out(bands, amount) if bands and amount else None
    return {"applies": True, "charge": str(charge) if charge is not None else None, "movement": chosen, "currency": fa.currency,
            "movements": [{"key": k, "label": v} for k, v in MOVEMENTS[kind]], "provider": provider.name if provider else None,
            "known": bool(bands), "checked": bool(provider is None or provider.checked or chosen in (fa.charge_rates or {}))}


# --- the charge on a payment ----------------------------------------------------------------------------------------------------


def live(tx):
    """The charge standing on this payment, if any (uses what the caller already loaded)."""
    return next((c for c in tx.charges.all() if c.status in LIVE), None)


def typed(value) -> Decimal | None:
    """The charge on a form; none when it is empty or zero."""
    if value in (None, "", False):
        return None
    amount = ledger.money(value)
    if amount < 0:
        raise ValidationPlatformError("A charge can't be less than zero.")
    return amount or None


def check(fa, amount, paid) -> Decimal:
    """A charge this account can have on a payment of `paid`. More than the payment itself is a slip of the finger, unless both are small."""
    amount = ledger.positive(amount, "charge")
    if not takes_charges(fa):
        raise ValidationPlatformError(f"{fa.name} has no bank or network charge.")
    if amount > max(paid, SMALL):
        raise ValidationPlatformError("The charge is more than the payment. Check it.")
    return amount


def attach(tx, amount, actor, movement="") -> Transaction:
    """Join a charge to a payment that was just recorded, or is being put right."""
    fin, fa, entity = _fin(), tx.account, tx.entity
    if tx.status == T.Status.EXPECTED:
        raise ValidationPlatformError("Money that hasn't come yet has no charge.")
    amount = check(fa, amount, tx.amount)
    waiting = tx.status == T.Status.AWAITING
    child = Transaction.objects.create(
        entity=entity, kind=T.Kind.EXPENSE, status=T.Status.AWAITING if waiting else T.Status.SETTLED, date=tx.date, amount=amount, currency=tx.currency,
        exchange_rate=tx.exchange_rate, description=f"Charge: {tx.description}"[:255], account=fa, category=ledger.system_account(entity, "bank_charges"),
        created_by=actor, source_type=SOURCE, source_id=str(movement or "")[:16], charge_of=tx)
    _mark(tx, child, actor)
    if not waiting:
        _post(child, actor)
    fin._event(entity, actor, "charge_recorded", f"Charge of {money_text(child.currency, amount)} on {tx.reference}", child)
    return child


def _post(child, actor) -> None:
    """The payment's own notices already went out, so the charge sends none. Budgets still hear of it: it is money spent."""
    from .keepers import check_out

    fin = _fin()
    check_out(actor, child.account)
    child.journal = ledger.post(entity=child.entity, date=child.date, description=child.description, lines=fin._lines_for(child), actor=actor,
                                source_type="transaction", source_id=child.id)
    child.save(update_fields=["journal", "updated_at"])
    fin._check_budget_alert(child)


def _mark(tx, child, actor) -> None:
    """It belongs to the same places as its payment. Two kinds of payment carry no marks of their own, and say where they belong otherwise."""
    if tx.source_type == "deal":
        marks.mark_record(child, "deal", tx.source_id, actor=None)
    elif tx.source_type == "deposit_return":
        from apps.departments.properties.models import Tenancy

        prop_id = Tenancy.objects.filter(id=tx.source_id).values_list("property_id", flat=True).first()
        if prop_id:
            marks.mark_record(child, "property", prop_id, actor=None)
    else:
        marks.carry(tx, child, amount=child.amount, replace=True)


def remark(tx) -> None:
    """The payment's places were changed: its charge follows."""
    child = live(tx)
    if child is not None:
        from .models_marks import MoneyMark

        MoneyMark.objects.filter(carrier_type="transaction", carrier_id=child.id).delete()
        _mark(tx, child, None)


def _answer(response, tx) -> None:
    """The view made its answer before the charge was joined: when it is the payment itself, it says so now."""
    body = getattr(response, "data", None)
    if isinstance(body, dict) and body.get("id") == str(tx.id) and "charge" in body:
        body.update(charge_dicts(Transaction.objects.select_related("charge_of").get(pk=tx.pk)))


def charged(view):
    """For a view that pays money out: joins the `charge` on its form to the payment it makes, in one step, or records neither."""

    @wraps(view)
    def run(self, request, *args, **kwargs):
        data = request.data if hasattr(request.data, "get") else {}
        amount = typed(data.get("charge"))
        if amount is None:
            return view(self, request, *args, **kwargs)
        with transaction.atomic():
            with charge_scope.watch() as made:
                response = view(self, request, *args, **kwargs)
            if made == [charge_scope.AGAIN]:
                return response
            if not made:  # said plainly: never an answer that looks as if the charge was kept
                raise ValidationPlatformError("No money leaves an account here, so there is no charge. Take it off.")
            if len(made) != 1 or made == [charge_scope.SENT]:
                raise ValidationPlatformError("The charge can be added once the money has left. Take it off for now.")
            if made == [None]:
                return response  # kept with what waits
            tx = Transaction.objects.select_related("entity", "account").get(pk=made[0])
            attach(tx, amount, request.user, data.get("charge_movement") or "")
            _answer(response, tx)
        return response

    return run


# --- keeping the two together ---------------------------------------------------------------------------------------------------


def _children(tx):
    return Transaction.objects.select_for_update(of=("self",)).filter(charge_of=tx, status__in=LIVE)


def follow_status(tx, actor, reason="") -> None:
    """The payment was confirmed, refused, questioned or settled: so is its charge."""
    for child in _children(tx).select_related("entity", "account", "category"):
        if tx.status == T.Status.SETTLED and child.status == T.Status.AWAITING:
            child.status = T.Status.SETTLED
            child.save(update_fields=["status", "updated_at"])
            _post(child, actor)
        else:
            child.status, child.status_reason = tx.status, reason
            child.save(update_fields=["status", "status_reason", "updated_at"])


def follow_undo(journal, *, actor, reason, date) -> None:
    """Called for every reversed journal. When it was a payment's, its charge is undone with it. The payment is held first, as `change`
    holds it, so a charge being changed at that moment is never left behind."""
    list(Transaction.objects.select_for_update(of=("self",)).filter(journal=journal).values_list("pk", flat=True))
    for child in Transaction.objects.select_for_update(of=("self",)).filter(charge_of__journal=journal, status__in=LIVE):
        _undo(child, actor, reason, date)


def _undo(child, actor, reason, date) -> None:
    if child.journal_id is None:
        child.status = T.Status.CANCELLED
    else:
        child.reversal_journal = ledger.reverse(child.journal, actor=actor, reason=reason, date=date)
        child.status = T.Status.REVERSED
    child.status_reason = reason
    child.save(update_fields=["reversal_journal", "status", "status_reason", "updated_at"])


def kept(tx) -> dict | None:
    """Read before a payment is replaced, for `again` on the one that takes its place."""
    child = live(tx) if tx is not None else None
    return {"amount": str(child.amount), "movement": child.source_id, "currency": child.currency} if child is not None else None


def again(was: dict | None, tx, actor) -> None:
    if was and tx is not None and takes_charges(tx.account) and was.get("currency", tx.currency) == tx.currency and Decimal(was["amount"]) <= max(tx.amount, SMALL):
        attach(tx, was["amount"], actor, was.get("movement") or "")


def may_change(actor, tx) -> bool:
    """Whoever moves that account's money, in a book whose records they may change."""
    from .keepers import may_move

    fin = _fin()
    a = fin.access_of(actor, tx.entity)
    return bool(tx.status in (T.Status.SETTLED, T.Status.DISPUTED, T.Status.AWAITING) and tx.charge_of_id is None and takes_charges(tx.account)
                and tx.kind != T.Kind.OPENING_BALANCE and may_move(actor, tx.account) and not a.minor and not a.via_emergency
                and fin.may_alter_records(actor, tx.entity))


def change(*, actor, tx, amount, movement="") -> Transaction | None:
    """Add, change or remove (nothing, or zero) the charge on a payment, also on one that can't be corrected itself."""
    from . import money_notices

    new = typed(amount)
    with transaction.atomic():
        tx = Transaction.objects.select_for_update(of=("self",)).select_related("entity", "account").get(pk=tx.pk)
        if tx.charge_of_id:
            raise ValidationPlatformError("This is the charge itself. Change it on the payment it belongs to.")
        if tx.status == T.Status.RECONCILED:
            raise ValidationPlatformError("It was checked against a bank statement. Mark it as disputed first, then change the charge.")
        if not may_change(actor, tx):
            raise PermissionDeniedError("Only the person who keeps this account can change its charge.")
        _fin()._account(tx.entity, tx.account_id)  # a closed or frozen account takes no more money records
        old = live(tx)
        if old is not None and new == old.amount:
            return old
        if old is not None:
            _undo(old, actor, "Charge changed" if new else "Charge removed", old.date)
        if new is None:
            if old is not None:
                money_notices.tell(tx, actor, what="charge")
            return None
        child = attach(tx, new, actor, movement or (old.source_id if old is not None else ""))
        if tx.status == T.Status.DISPUTED:
            follow_status(tx, actor, tx.status_reason)
        money_notices.tell(tx, actor, what="charge")
    return child


def charge_dicts(tx) -> dict:
    """What a record's row says about its charge, or about the payment it is a charge on."""
    child = live(tx) if not tx.charge_of_id else None
    return {"charge": {"id": str(child.id), "amount": str(child.amount), "movement": child.source_id} if child is not None else None,
            "charge_of": {"id": str(tx.charge_of_id), "reference": tx.charge_of.reference} if tx.charge_of_id else None}
