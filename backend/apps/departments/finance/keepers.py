"""Who holds a fund's money.

Each account of a fund has one keeper: the person who physically has the money. `may_move` decides every movement of
money in or out of an account. Managers run the fund and see everything; what they record in someone else's account waits
for its keeper's yes (services.record_transaction), as does money moved to another keeper's account. A multi-account
holds nothing itself: its places do, and they always have its keeper.

An account can instead be held by a relative who doesn't use the app. Its
recorders, one or more, do for it what a keeper does; the others and the approvers hear when money leaves it."""

from __future__ import annotations

import datetime

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.platform.common.text import money_text

from . import ledger
from .models import AccountHandover, FinancialAccount, FinancialEntity, Transaction

H = AccountHandover.Status
FA = FinancialAccount
GONE = (FA.Status.CLOSED,)
REMIND_AGAIN = datetime.timedelta(days=7)
MAX_PLACES = 20
MAX_RECORDERS = 10


# --- who may move money -----------------------------------------------------------------------------


def recorded(account) -> set:
    """The accounts this person records for a relative. A multi-account stands for its places."""
    from apps.platform.common.request_cache import remembered

    pk = getattr(account, "pk", None)
    return set() if pk is None else set(remembered(("recorded_accounts", pk), lambda: set(
        FA.objects.filter(recorders=pk, held_by__isnull=False).values_list("id", flat=True))))


def kept_funds(account) -> set:
    """The funds where this person keeps, or records for a relative, at least one open account."""
    from apps.platform.common.request_cache import remembered

    pk = getattr(account, "pk", None)
    return set() if pk is None else set(remembered(("kept_funds", pk), lambda: set(
        FA.objects.filter(Q(keeper_id=pk) | Q(id__in=recorded(account)), is_archived=False)
        .exclude(status__in=GONE).values_list("entity_id", flat=True))))


def holds_any(account, entity) -> bool:
    return entity.id in kept_funds(account)


def holds(account, fa: FinancialAccount) -> bool:
    """This account is theirs to keep, or to record for the relative who has it. Never true of one nobody keeps yet."""
    if account is None:
        return False
    if fa.held_by_id is not None:
        return (fa.parent_id or fa.id) in recorded(account)
    return fa.keeper_id is not None and fa.keeper_id == account.id


def recorders_of(fa: FinancialAccount) -> list:
    if fa.held_by_id is None:
        return []
    top = fa.parent if fa.parent_id else fa
    return sorted((r for r in top.recorders.all() if r.is_active), key=lambda r: name(r).lower())


def people_of(fa: FinancialAccount) -> list:
    """Whose yes this account's money needs: its keeper, or any one of its recorders."""
    return [fa.keeper] if fa.keeper_id else recorders_of(fa)


def any_of(names: list[str]) -> str:
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} or {names[-1]}" if names else ""


def answers_for(fa: FinancialAccount) -> str | None:
    """The same people, named: "Ama or Kofi". None while there's nobody."""
    return any_of([name(p) for p in people_of(fa)]) or None


def holder(fa: FinancialAccount) -> str | None:
    """Who physically has the money."""
    from apps.surfaces.console import name_of_person

    return name(fa.keeper) if fa.keeper_id else name_of_person(fa.held_by) if fa.held_by_id else None


def may_move(account, fa: FinancialAccount) -> bool:
    """Money in or out of this account is this person's to record. A personal book has no keepers; an account nobody
    keeps yet is its fund's managers'."""
    from .services import access_of

    a = access_of(account, fa.entity)
    if a.minor or a.via_emergency:
        return False
    if fa.entity.is_personal:
        return a.owner or a.manage
    return holds(account, fa) if fa.is_kept else a.manage


def require_move(actor, fa: FinancialAccount, what: str = "move its money") -> None:
    if may_move(actor, fa):
        return
    if fa.keeper_id:
        raise PermissionDeniedError(f"Only {name(fa.keeper)}, who keeps {fa.name}, can {what}.")
    if fa.held_by_id:
        who = answers_for(fa)
        raise PermissionDeniedError(f"{holder(fa)} holds {fa.name}. Only {who} can {what}." if who
                                    else f"Nobody records for {holder(fa)} any more. The family affairs manager chooses who does.")
    raise PermissionDeniedError(f"You need manage access to {what}.")


def name(account) -> str:
    from apps.surfaces.console import name_of

    return name_of(account) or account.username


def keepers_of(entity) -> list:
    """Everyone who keeps some of this fund's money, or records it for a relative."""
    from apps.platform.identity.models import UserAccount

    open_ = entity.accounts.filter(is_archived=False).exclude(status__in=GONE)
    return list(UserAccount.objects.filter(
        Q(id__in=open_.filter(keeper__isnull=False).values("keeper_id"))
        | Q(id__in=open_.filter(held_by__isnull=False, recorders__isnull=False).values("recorders")), is_active=True).select_related("person"))


def keeper_or_managers(fa: FinancialAccount) -> list:
    """Who hears about this account's money: its keeper or recorders, or while there's nobody, the fund's managers."""
    from .services import G, active_grants

    if found := people_of(fa):
        return found
    return [g.account for g in active_grants(fa.entity).filter(access_level=G.MANAGE).select_related("account")]


# --- multi-accounts and their places ----------------------------------------------------------------


def places_of(fa: FinancialAccount) -> list:
    return [p for p in fa.places.all() if not p.is_archived] if fa.is_multi else []


def leaves(fa: FinancialAccount) -> list:
    """Where the money really is: the account itself, or a multi-account's places."""
    return places_of(fa) if fa.is_multi else [fa]


def balance(fa: FinancialAccount):
    return sum((ledger.native_balance(p) for p in leaves(fa)), ledger.ZERO)


def main_accounts(entity):
    """The accounts a fund lists: places are shown inside their multi-account."""
    return entity.accounts.filter(is_archived=False, parent__isnull=True).select_related("keeper__person", "held_by").prefetch_related(
        "recorders__person", "places__held_by", "places__parent__recorders__person")


def place_label(fa: FinancialAccount) -> str:
    """Said on its own, a place is named with its multi-account: "Ama's account, Cash"."""
    return f"{fa.parent.name}, {fa.name}" if fa.parent_id else fa.name


def check_kind(account_type: str, institution_name: str) -> None:
    if account_type == FA.AccountType.OTHER and not (institution_name or "").strip():
        raise ValidationPlatformError("Name where the money is kept.")


def _place_name(d: dict) -> str:
    kind = d.get("account_type") or ""
    if kind not in FA.PLACE_TYPES:
        raise ValidationPlatformError("A place is cash, a bank, savings, mobile money or other.")
    check_kind(kind, d.get("institution_name") or "")
    return (d.get("name") or "").strip() or (d.get("institution_name") or "").strip() or FA.AccountType(kind).label


def make_place(*, actor, parent: FinancialAccount, d: dict) -> FinancialAccount:
    """Callers check who may first."""
    from .services import mask_reference, set_opening_balance, set_provider

    label = _place_name(d)[:255]
    now = places_of(parent)
    if len(now) >= MAX_PLACES:
        raise ValidationPlatformError(f"A multi-account has at most {MAX_PLACES} places.")
    if any(p.name.lower() == label.lower() and p.status not in GONE for p in now):
        raise ValidationPlatformError(f"There's already a place called {label}. Give this one another name.")
    place = FA.objects.create(entity=parent.entity, parent=parent, keeper=parent.keeper, held_by=parent.held_by, name=label, currency=parent.currency,
                              account_type=d["account_type"], institution_name=(d.get("institution_name") or "").strip()[:255],
                              masked_reference=mask_reference(d.get("masked_reference") or ""))
    set_provider(place, d.get("provider_id"), actor)
    ledger.ledger_for(place)
    opening = d.get("opening_balance")
    if opening not in (None, "") and ledger.money(opening) != 0:
        set_opening_balance(actor=actor, fin_account=place, amount=opening, date=timezone.localdate())
    parent._prefetched_objects_cache = {}
    return place


def add_place(*, actor, fa: FinancialAccount, data: dict) -> FinancialAccount:
    from .services import _event

    require_move(actor, fa, "add a place to it")
    if not fa.is_multi:
        raise ValidationPlatformError("Make it a multi-account first.")
    if fa.status in (*GONE, FA.Status.FROZEN):
        raise ValidationPlatformError(f"{fa.name} is {fa.status}; it can't be used.")
    with transaction.atomic():
        place = make_place(actor=actor, parent=fa, d=data)
        _event(fa.entity, actor, "place_added", f"Added {place.name} to {fa.name}", place)
    return place


def make_multi(*, actor, fa: FinancialAccount, place_name: str = "") -> FinancialAccount:
    """A new multi-account goes above this account, which becomes its first place with its history untouched."""
    from .services import _event

    require_move(actor, fa, "make it a multi-account")
    with transaction.atomic():
        fa = FA.objects.select_for_update(of=("self",)).select_related("entity", "keeper").get(pk=fa.pk)
        if fa.is_multi or fa.parent_id:
            raise ValidationPlatformError("It's already part of a multi-account.")
        if fa.account_type not in FA.PLACE_TYPES:
            raise ValidationPlatformError("Only cash, bank, savings, mobile money and other accounts can become one.")
        if fa.status != FA.Status.ACTIVE:
            raise ValidationPlatformError(f"{fa.name} is {fa.status}; it can't be changed.")
        if fa.handovers.filter(status=H.WAITING).exists():
            raise ValidationPlatformError("Finish handing it over first.")
        parent = FA.objects.create(entity=fa.entity, name=fa.name, account_type=FA.AccountType.MULTI, currency=fa.currency,
                                   keeper=fa.keeper, held_by=fa.held_by, opened_on=fa.opened_on)
        parent.recorders.set(fa.recorders.all())
        fa.recorders.clear()
        fa.parent = parent
        fa.name = ((place_name or "").strip() or fa.institution_name or fa.get_account_type_display())[:255]
        fa.save(update_fields=["parent", "name", "updated_at"])
        fa.handovers.update(account=parent)  # who has kept it belongs to the whole account, not to its first place
        FinancialEntity.objects.filter(pk=fa.entity_id, default_account=fa).update(default_account=parent)
        _event(fa.entity, actor, "made_multi", f"{parent.name} is now a multi-account; {fa.name} is its first place", parent)
    return parent


def check_closing(fa: FinancialAccount) -> None:
    """Before an account or a place is closed."""
    if balance(fa) != 0:
        raise ValidationPlatformError("Bring the balance to zero before closing the account.")
    ids = [p.id for p in leaves(fa)]
    if Transaction.objects.filter(Q(account__in=ids) | Q(to_account__in=ids), status=Transaction.Status.AWAITING).exists():
        raise ValidationPlatformError("Money is still waiting to be confirmed there.")
    if fa.parent_id and not fa.parent.places.exclude(pk=fa.pk).filter(is_archived=False).exclude(status__in=GONE).exists():
        raise ValidationPlatformError(f"It's the last place in {fa.parent.name}. Close {fa.parent.name} instead.")


# --- changing the keeper ----------------------------------------------------------------------------


def check_keeper(who, entity, what: str = "The keeper") -> None:
    from apps.surfaces.console import is_console_office

    from .services import _adult_member

    if entity.is_personal:
        raise ValidationPlatformError("A personal book has no keepers: it's its owner's.")
    if is_console_office(who):
        raise ValidationPlatformError("The console can't keep money. Choose the person who holds it.")
    _adult_member(who, entity.family_group, what)


def _figures(fa, counted=None) -> tuple[list, bool]:
    """What the books say is in each place, and what was counted there."""
    counted, rows, differs = counted or {}, [], False
    known = {str(p.id) for p in leaves(fa)}
    if set(counted) - known:
        raise ValidationPlatformError("Count the money in this account's own places.")
    for p in leaves(fa):
        recorded = ledger.native_balance(p)
        said = counted.get(str(p.id))
        got = recorded if said in (None, "") else ledger.money(said)
        differs = differs or got != recorded
        rows.append({"account_id": str(p.id), "name": p.name, "currency": p.currency, "recorded": str(recorded), "counted": str(got)})
    return rows, differs


def _set_keeper(fa, keeper) -> None:
    # Saved one by one, not updated together: saving is what clears the request's remembered access.
    fa.recorders.clear()
    for x in [fa, *fa.places.all()]:
        x.keeper, x.held_by = keeper, None
        x.save(update_fields=["keeper", "held_by", "updated_at"])


def _locked(fa) -> FinancialAccount:
    fa = FA.objects.select_for_update(of=("self",)).select_related("entity", "keeper", "parent").get(pk=fa.pk)
    if fa.parent_id:
        raise ValidationPlatformError(f"It goes with {fa.parent.name}. Change that one's keeper.")
    if fa.status in GONE or fa.is_archived:
        raise ValidationPlatformError("This account is closed.")
    return fa


def _start(*, actor, fa, to, reason, immediate, first=False) -> AccountHandover:
    fa.handovers.filter(status=H.WAITING).update(status=H.CANCELLED, decided_at=timezone.now())
    rows, _ = _figures(fa)
    return AccountHandover.objects.create(account=fa, from_keeper=None if first else fa.keeper, to_keeper=to, started_by=actor, reason=reason,
                                          immediate=immediate, balances=[{**r, "counted": None} for r in rows])


def first_keeper(*, actor, fa, to) -> None:
    """A new account's keeper: theirs at once. What's in it waits for their yes, unless they added it themselves."""
    from .services import _notify

    if to.id == getattr(actor, "id", None):
        return
    _start(actor=actor, fa=fa, to=to, reason="New account", immediate=True, first=True)
    _notify([to], fa.entity, f"You now keep {fa.name} in {fa.entity.name}", "Check how much is in it and confirm.", fa.entity)


def change_keeper(*, actor, fa, to, reason: str) -> AccountHandover:
    """The console, or a family finance administrator, at any time. It takes effect at once."""
    from .services import _event, _notify, approvers, can_assign_roles

    reason = (reason or "").strip()
    if not can_assign_roles(actor, fa.entity.family_group):
        raise PermissionDeniedError("Only the family affairs manager or a family finance administrator changes who keeps an account.")
    if not reason:
        raise ValidationPlatformError("Say why.")
    check_keeper(to, fa.entity)
    with transaction.atomic():
        fa = _locked(fa)
        old, before, recorders = fa.keeper, holder(fa), recorders_of(fa)
        if old is not None and old.id == to.id:
            raise ValidationPlatformError(f"{name(to)} already keeps it.")
        row = _start(actor=actor, fa=fa, to=to, reason=reason, immediate=True)
        _set_keeper(fa, to)
        if to.id == actor.id:  # they counted it themselves
            row.status, row.decided_at = H.CONFIRMED, timezone.now()
            row.save(update_fields=["status", "decided_at", "updated_at"])
        _event(fa.entity, actor, "keeper_changed", f"{name(to)} now keeps {fa.name}" + (f" instead of {before}" if before else "")
               + f": {reason}", fa)
    e = fa.entity
    if to.id != actor.id:
        _notify([to], e, f"You now keep {fa.name} in {e.name}", f"{reason} Check how much is in it and confirm.", e)
    were = [p for p in (old, *recorders) if p is not None and p.id not in (actor.id, to.id)]
    _notify(were, e, f"{name(to)} now keeps {fa.name}", reason)
    _notify(approvers(e, exclude=[actor, to, *were]), e, f"{name(to)} now keeps {fa.name} in {e.name}", reason, e)
    return row


def check_held(person, recorders, entity) -> list:
    """A relative who has the money but doesn't use the app, and the people who record it for them."""
    from apps.platform.authz.authority import is_minor
    from apps.platform.authz.services import has_active_membership
    from apps.surfaces.console import is_console_person

    if entity.is_personal:
        raise ValidationPlatformError("A personal book is its owner's.")
    if person.is_deceased or person.is_archived or is_console_person(person) or not has_active_membership(person=person, family_group=entity.family_group):
        raise ValidationPlatformError("Choose a living member of this family who holds the money.")
    if person.date_of_birth and is_minor(person):
        raise ValidationPlatformError("Whoever holds the money must be 18 or older.")
    recorders = list({r.id: r for r in recorders}.values())
    if not recorders:
        raise ValidationPlatformError("Choose at least one person to record this account's money.")
    if len(recorders) > MAX_RECORDERS:
        raise ValidationPlatformError(f"Choose at most {MAX_RECORDERS} people to record it.")
    for r in recorders:
        if r.person_id == person.id:
            raise ValidationPlatformError(f"{name(r)} can't record for themselves. Make them the account's keeper instead.")
        check_keeper(r, entity, "Whoever records it")
    return recorders


def tell_recorders(fa, people, *, exclude=()) -> None:
    from .services import _notify

    skip = {getattr(x, "id", x) for x in exclude}
    _notify([p for p in people if p.id not in skip], fa.entity, f"You now record {fa.name} in {fa.entity.name}",
            f"{holder(fa)} holds the money. Record what comes in and goes out for them.", fa.entity)


def set_held(*, actor, fa, person, recorders, reason: str) -> FinancialAccount:
    """The console, or a family finance administrator: who holds this money, and who records it. Not a handover: when
    only the recorders change, the money hasn't moved."""
    from .services import _event, _notify, approvers, can_assign_roles

    reason = (reason or "").strip()
    if not can_assign_roles(actor, fa.entity.family_group):
        raise PermissionDeniedError("Only the family affairs manager or a family finance administrator changes who records an account.")
    if not reason:
        raise ValidationPlatformError("Say why.")
    recorders = check_held(person, recorders, fa.entity)
    with transaction.atomic():
        fa = _locked(fa)
        before, were, moved = holder(fa), people_of(fa), fa.held_by_id != person.id
        if not moved and {p.id for p in were} == {r.id for r in recorders}:
            raise ValidationPlatformError("Nothing has changed.")
        fa.handovers.filter(status=H.WAITING).update(status=H.CANCELLED, decided_at=timezone.now())
        fa.recorders.set(recorders)
        for x in [fa, *fa.places.all()]:
            x.keeper, x.held_by = None, person
            x.save(update_fields=["keeper", "held_by", "updated_at"])
        fa._prefetched_objects_cache = {}
        said = any_of([name(r) for r in recorders])
        summary = f"{holder(fa)} holds {fa.name}" + (f" instead of {before}" if moved and before else "") + f", recorded by {said}"
        _event(fa.entity, actor, "recorders_changed", f"{summary}: {reason}", fa)
    now, old = {r.id for r in recorders}, {p.id for p in were}
    tell_recorders(fa, [r for r in recorders if moved or r.id not in old], exclude=[actor])
    gone = [p for p in were if p.id not in now and p.id != actor.id]
    _notify(gone, fa.entity, f"You no longer {'record' if not moved else 'look after'} {fa.name}", reason)
    _notify(approvers(fa.entity, exclude=[actor, *recorders, *gone]), fa.entity, f"{fa.name}: {summary}"[:255], reason, fa.entity)
    return fa


def payable_from(account, entity, currency: str) -> list:
    """The open accounts (or places) this person keeps, or records for a relative, that a payment in this currency can come from."""
    from apps.platform.common.request_cache import remembered

    return list(remembered(("payable_from", account.pk, entity.pk, currency), lambda: _payable_from(account, entity, currency)))


def _payable_from(account, entity, currency: str) -> list:
    shut = (*GONE, FA.Status.FROZEN)
    rows = entity.accounts.filter(is_archived=False, currency=currency).exclude(status__in=shut).select_related("entity", "keeper", "held_by", "parent")
    return [a for a in rows.order_by("created_at") if not a.is_multi and holds(account, a) and not (a.parent_id and a.parent.status in shut)]


def check_out(actor, fa: FinancialAccount) -> None:
    """A family fund's money goes out only through a keeper: while nobody keeps the account, not an approver, a
    manager or the console either."""
    if actor is not None and not fa.entity.is_personal and not fa.is_kept:
        raise PermissionDeniedError(f"Nobody keeps {fa.name} yet, so no money can leave it. Choose its keeper first.")


def left(tx: Transaction) -> bool:
    """Posted, and money went out of its account."""
    return tx.journal_id is not None and tx.journal.lines.filter(ledger_account_id=tx.account.ledger_account_id, credit__gt=0).exists()


def posted(tx: Transaction, actor=None) -> None:
    """Every record that counts passes here once its journal is posted: who may release it, and who hears of it."""
    from . import money_notices

    if left(tx):
        check_out(actor, tx.account)
    tell_of_money_out(tx, actor)
    money_notices.tell(tx, actor)


def tell_of_money_out(tx: Transaction, actor=None) -> None:
    """Money left an account someone holds for the family: its other recorders and the approvers hear of it."""
    from .services import _notify, approvers

    fa = tx.account
    if fa.held_by_id is None or tx.journal_id is None:
        return
    if tx.to_account_id and (tx.to_account.parent_id or tx.to_account_id) == (fa.parent_id or fa.id):
        return  # between its own places
    if not left(tx):
        return
    actor = actor or tx.created_by
    # Whoever decides on requests and payments has been told of those already.
    others = [*recorders_of(fa), *([] if tx.source_type == "payment" else approvers(tx.entity))]
    _notify([p for p in others if p.id != getattr(actor, "id", None)], tx.entity,
            f"{money_text(tx.currency, tx.amount)} left {place_label(fa)}, held by {holder(fa)}",
            f"{tx.description}. Recorded by {name(actor)}." if actor is not None else tx.description, tx)


def hand_over(*, actor, fa, to, reason: str) -> AccountHandover:
    """The keeper gives it to someone else, who becomes its keeper once they confirm."""
    from .services import _event, _notify

    reason = (reason or "").strip()
    if fa.held_by_id:
        raise ValidationPlatformError(f"{holder(fa)} holds this money. The family affairs manager changes who records it.")
    if not holds(actor, fa):
        raise PermissionDeniedError("Only its keeper can hand it over.")
    if not reason:
        raise ValidationPlatformError("Say why you're handing it over.")
    if to.id == actor.id:
        raise ValidationPlatformError("You already keep it.")
    check_keeper(to, fa.entity)
    with transaction.atomic():
        fa = _locked(fa)
        if fa.keeper_id != actor.id:
            raise PermissionDeniedError("Only its keeper can hand it over.")
        if fa.handovers.filter(status=H.WAITING, immediate=False).exists():
            raise ValidationPlatformError("It's already being handed over. Cancel that first.")
        if fa.handovers.filter(status=H.WAITING).exists():
            raise ValidationPlatformError("Confirm how much you received first.")
        row = _start(actor=actor, fa=fa, to=to, reason=reason, immediate=False)
        _event(fa.entity, actor, "handover_started", f"{name(actor)} is handing {fa.name} to {name(to)}: {reason}", fa)
    # No record to open: they may not see this fund until they say yes. It opens Finance, where it waits.
    _notify([to], fa.entity, f"{name(actor)} is handing you {fa.name} in {fa.entity.name}", f"{reason} Count the money and confirm.")
    return row


def _waiting(row) -> AccountHandover:
    row = AccountHandover.objects.select_for_update(of=("self",)).select_related("account__entity", "from_keeper", "to_keeper", "started_by").get(pk=row.pk)
    if row.status != H.WAITING:
        raise ValidationPlatformError("This has already been dealt with.")
    return row


def confirm_handover(*, actor, row, counted: dict | None = None, note: str = "") -> AccountHandover:
    """The new keeper says what they got. A different amount is kept beside the books' own; nothing is corrected."""
    from .services import G, _event, _notify, active_grants, approvers

    note = (note or "").strip()
    if row.to_keeper_id != actor.id:
        raise PermissionDeniedError("Only the person it's given to can confirm it.")
    with transaction.atomic():
        fa = _locked(row.account)
        row = _waiting(row)
        check_keeper(actor, fa.entity)
        rows, differs = _figures(fa, counted)
        if differs and not note:
            raise ValidationPlatformError("Say what's different.")
        row.balances, row.differs, row.note = rows, differs, note
        row.status, row.decided_at = H.CONFIRMED, timezone.now()
        row.save()
        if not row.immediate:
            _set_keeper(fa, actor)
        shown = ", ".join(f"{r['currency']} {r['counted']}" + (f" (the books say {r['recorded']})" if r["counted"] != r["recorded"] else "")
                          for r in rows)
        _event(fa.entity, actor, "handover_confirmed", f"{name(actor)} keeps {fa.name} and counted {shown}" + (f": {note}" if note else ""), fa)
    e = fa.entity
    managers = [g.account for g in active_grants(e).filter(access_level=G.MANAGE).select_related("account")] if differs else []
    told = [p for p in (*managers, *approvers(e)) if p.id != actor.id and p.id != row.from_keeper_id]
    title = f"{fa.name}: {name(actor)} counted a different amount" if differs else f"{name(actor)} now keeps {fa.name} in {e.name}"
    if differs or not row.immediate:  # when the console changed it, they've been told already
        _notify(told, e, title, f"{shown}. {note}".strip(), e)
    if row.from_keeper_id and row.from_keeper_id != actor.id:
        _notify([row.from_keeper], e, title if differs else f"{name(actor)} confirmed they have {fa.name}", f"{shown}. {note}".strip())
    return row


def end_handover(*, actor, row, reason: str = "") -> AccountHandover:
    """The new keeper says no, with a reason, or the old one changes their mind."""
    from .services import _event, _notify

    reason = (reason or "").strip()
    saying_no = row.to_keeper_id == actor.id
    if not saying_no and row.from_keeper_id != actor.id:
        raise PermissionDeniedError("Only the two keepers can stop this.")
    with transaction.atomic():
        row = _waiting(row)
        if row.immediate:
            raise ValidationPlatformError("You're already its keeper. Say how much you counted, even if it's nothing.")
        if saying_no and not reason:
            raise ValidationPlatformError("Say why.")
        row.status, row.note, row.decided_at = H.DECLINED if saying_no else H.CANCELLED, reason, timezone.now()
        row.save(update_fields=["status", "note", "decided_at", "updated_at"])
        fa = row.account
        _event(fa.entity, actor, "handover_ended", f"{name(actor)} {'said no to keeping' if saying_no else 'stopped handing over'} {fa.name}"
               + (f": {reason}" if reason else ""), fa)
    other = row.from_keeper if saying_no else row.to_keeper
    _notify([other], fa.entity, f"{name(actor)} {'said no to keeping' if saying_no else 'is no longer handing you'} {fa.name}", reason)
    return row


# --- what waits, and who holds what -----------------------------------------------------------------


def confirmers_of(tx: Transaction) -> list:
    """Whose yes a waiting entry needs: the keeper, or any recorder, of the account the money goes to, or of the one it was
    recorded in."""
    return people_of(tx.to_account if tx.to_account_id else tx.account)


def waits_on(tx: Transaction) -> str | None:
    return answers_for(tx.to_account if tx.to_account_id else tx.account)


def waiting_for(account, family_group) -> list:
    tops = recorded(account)
    mine = FA.objects.filter(Q(keeper=account) | Q(id__in=tops) | Q(parent__in=tops), entity__family_group=family_group).values("id")
    rows = Transaction.objects.filter(status=Transaction.Status.AWAITING, entity__family_group=family_group, charge_of__isnull=True).filter(
        Q(to_account__in=mine) | Q(to_account__isnull=True, account__in=mine))
    return list(rows.select_related("entity", "account__parent", "to_account__parent", "category", "created_by__person", "journal").prefetch_related("charges"))


def handovers_for(account, family_group) -> list:
    return list(AccountHandover.objects.filter(status=H.WAITING, account__entity__family_group=family_group).filter(
        Q(to_keeper=account) | Q(from_keeper=account, immediate=False)).select_related(
        "account__entity", "from_keeper__person", "to_keeper__person", "started_by__person"))


def handover_dict(row, account) -> dict:
    from apps.surfaces.console import name_of

    mine = row.to_keeper_id == account.id
    waiting = row.status == H.WAITING
    now = _figures(row.account)[0] if waiting and mine else row.balances
    return {"id": str(row.id), "account_id": str(row.account_id), "account": row.account.name, "entity_id": str(row.account.entity_id),
            "fund": row.account.entity.name, "from": name_of(row.from_keeper) if row.from_keeper_id else None, "to": name_of(row.to_keeper),
            "by": name_of(row.started_by) if row.started_by_id else None, "reason": row.reason, "immediate": row.immediate,
            "status": row.status, "differs": row.differs, "note": row.note, "since": row.created_at, "decided_at": row.decided_at,
            "balances": now, "can_confirm": waiting and mine, "can_decline": waiting and mine and not row.immediate,
            "can_cancel": waiting and not mine and not row.immediate and row.from_keeper_id == account.id}


def who_holds_what(entity) -> list[dict]:
    """Each person with the fund's money, their accounts and their total in each currency. Accounts nobody keeps come last."""
    out: dict = {}
    for fa in main_accounts(entity).exclude(status__in=GONE):
        key = fa.keeper_id or fa.held_by_id
        row = out.setdefault(key, {"id": str(key) if key else None, "name": holder(fa), "accounts": [], "totals": {}})
        row["accounts"].append({"id": str(fa.id), "name": fa.name})
        row["totals"][fa.currency] = row["totals"].get(fa.currency, ledger.ZERO) + balance(fa)
    rows = [{**r, "totals": [{"currency": c, "amount": str(v)} for c, v in r["totals"].items()]} for r in out.values()]
    return sorted(rows, key=lambda r: (r["id"] is None, (r["name"] or "").lower()))


def remind() -> int:
    """Weekly, whoever something waits for."""
    from .services import _notify

    now, sent = timezone.now(), 0
    due = Q(reminded_at__isnull=True, created_at__lt=now - REMIND_AGAIN) | Q(reminded_at__lt=now - REMIND_AGAIN)
    for tx in Transaction.objects.filter(due, status=Transaction.Status.AWAITING, charge_of__isnull=True).select_related("entity", "account__keeper", "to_account__keeper"):
        who = confirmers_of(tx)
        if who:
            _notify(who, tx.entity, f"Still to confirm: {money_text(tx.currency, tx.amount)}", tx.description, tx)
            sent += 1
        Transaction.objects.filter(pk=tx.pk).update(reminded_at=now)
    for row in AccountHandover.objects.filter(due, status=H.WAITING).select_related("account__entity", "to_keeper"):
        _notify([row.to_keeper], row.account.entity, f"Still to confirm: {row.account.name}", "Count the money and confirm how much is there.")
        AccountHandover.objects.filter(pk=row.pk).update(reminded_at=now)
        sent += 1
    return sent
