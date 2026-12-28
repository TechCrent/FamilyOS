"""Who holds a fund's money.

Each account of a fund has one keeper: the person who physically has the money. `may_move` decides every movement of
money in or out of an account. Managers run the fund and see everything; what they record in someone else's account waits
for its keeper's yes (services.record_transaction), as does money moved to another keeper's account."""

from __future__ import annotations

import datetime

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError

from . import ledger
from .models import AccountHandover, FinancialAccount, Transaction

H = AccountHandover.Status
FA = FinancialAccount
GONE = (FA.Status.CLOSED,)
REMIND_AGAIN = datetime.timedelta(days=7)


# --- who may move money -----------------------------------------------------------------------------


def kept_funds(account) -> set:
    """The funds where this person holds at least one open account."""
    from apps.platform.common.request_cache import remembered

    return set(remembered(("kept_funds", getattr(account, "pk", None)), lambda: set(
        FA.objects.filter(keeper_id=getattr(account, "pk", None), keeper__isnull=False, is_archived=False)
        .exclude(status__in=GONE).values_list("entity_id", flat=True))))


def holds_any(account, entity) -> bool:
    return entity.id in kept_funds(account)


def holds(account, fa: FinancialAccount) -> bool:
    """This account is theirs to keep. Never true of one nobody keeps yet."""
    return account is not None and fa.keeper_id is not None and fa.keeper_id == account.id


def may_move(account, fa: FinancialAccount) -> bool:
    """Money in or out of this account is this person's to record. A personal book has no keepers; an account nobody
    keeps yet is its fund's managers'."""
    from .services import access_of

    a = access_of(account, fa.entity)
    if a.minor or a.via_emergency:
        return False
    if fa.entity.is_personal:
        return a.owner or a.manage
    return holds(account, fa) if fa.keeper_id else a.manage


def require_move(actor, fa: FinancialAccount, what: str = "move its money") -> None:
    if may_move(actor, fa):
        return
    if fa.keeper_id:
        raise PermissionDeniedError(f"Only {name(fa.keeper)}, who keeps {fa.name}, can {what}.")
    raise PermissionDeniedError(f"You need manage access to {what}.")


def name(account) -> str:
    from apps.surfaces.console import name_of

    return name_of(account) or account.username


def keepers_of(entity) -> list:
    """Everyone who holds some of this fund's money."""
    from apps.platform.identity.models import UserAccount

    ids = entity.accounts.filter(is_archived=False, keeper__isnull=False).exclude(status__in=GONE).values("keeper_id")
    return list(UserAccount.objects.filter(id__in=ids, is_active=True).select_related("person"))


def keeper_or_managers(fa: FinancialAccount) -> list:
    """Who hears about this account's money: its keeper, or while nobody keeps it, the fund's managers."""
    from .services import G, active_grants

    if fa.keeper_id:
        return [fa.keeper]
    return [g.account for g in active_grants(fa.entity).filter(access_level=G.MANAGE).select_related("account")]


# --- accounts ---------------------------------------------------------------------------------------


def balance(fa: FinancialAccount):
    return ledger.native_balance(fa)


def main_accounts(entity):
    return entity.accounts.filter(is_archived=False).select_related("keeper__person")


def check_kind(account_type: str, institution_name: str) -> None:
    if account_type == FA.AccountType.OTHER and not (institution_name or "").strip():
        raise ValidationPlatformError("Name where the money is kept.")


def check_closing(fa: FinancialAccount) -> None:
    """Before an account is closed."""
    if balance(fa) != 0:
        raise ValidationPlatformError("Bring the balance to zero before closing the account.")
    if Transaction.objects.filter(Q(account=fa) | Q(to_account=fa), status=Transaction.Status.AWAITING).exists():
        raise ValidationPlatformError("Money is still waiting to be confirmed there.")


# --- changing the keeper ----------------------------------------------------------------------------


def check_keeper(who, entity) -> None:
    from apps.surfaces.console import is_console_office

    from .services import _adult_member

    if entity.is_personal:
        raise ValidationPlatformError("A personal book has no keepers: it's its owner's.")
    if is_console_office(who):
        raise ValidationPlatformError("The console can't keep money. Choose the person who holds it.")
    _adult_member(who, entity.family_group, "The keeper")


def _figures(fa, counted=None) -> tuple[list, bool]:
    """What the books say is in it, and what was counted: a list with one line."""
    counted = counted or {}
    if set(counted) - {str(fa.id)}:
        raise ValidationPlatformError("Count the money in this account.")
    recorded = ledger.native_balance(fa)
    said = counted.get(str(fa.id))
    got = recorded if said in (None, "") else ledger.money(said)
    return [{"account_id": str(fa.id), "name": fa.name, "currency": fa.currency, "recorded": str(recorded), "counted": str(got)}], got != recorded


def _set_keeper(fa, keeper) -> None:
    fa.keeper = keeper
    fa.save(update_fields=["keeper", "updated_at"])


def _locked(fa) -> FinancialAccount:
    fa = FA.objects.select_for_update(of=("self",)).select_related("entity", "keeper").get(pk=fa.pk)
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
        old = fa.keeper
        if old is not None and old.id == to.id:
            raise ValidationPlatformError(f"{name(to)} already keeps it.")
        row = _start(actor=actor, fa=fa, to=to, reason=reason, immediate=True)
        _set_keeper(fa, to)
        if to.id == actor.id:  # they counted it themselves
            row.status, row.decided_at = H.CONFIRMED, timezone.now()
            row.save(update_fields=["status", "decided_at", "updated_at"])
        _event(fa.entity, actor, "keeper_changed", f"{name(to)} now keeps {fa.name}" + (f" instead of {name(old)}" if old else "")
               + f": {reason}", fa)
    e = fa.entity
    if to.id != actor.id:
        _notify([to], e, f"You now keep {fa.name} in {e.name}", f"{reason} Check how much is in it and confirm.", e)
    _notify([old] if old is not None and old.id != actor.id else [], e, f"{name(to)} now keeps {fa.name}", reason)
    _notify(approvers(e, exclude=[x for x in (actor, to, old) if x is not None]), e, f"{name(to)} now keeps {fa.name} in {e.name}", reason, e)
    return row


def hand_over(*, actor, fa, to, reason: str) -> AccountHandover:
    """The keeper gives it to someone else, who becomes its keeper once they confirm."""
    from .services import _event, _notify

    reason = (reason or "").strip()
    if not holds(actor, fa):
        raise PermissionDeniedError("Only its keeper can hand it over.")
    if not reason:
        raise ValidationPlatformError("Say why you're handing it over.")
    if to.id == actor.id:
        raise ValidationPlatformError("You already keep it.")
    check_keeper(to, fa.entity)
    with transaction.atomic():
        fa = _locked(fa)
        if not holds(actor, fa):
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


def confirmer_of(tx: Transaction):
    """Whose yes a waiting entry needs: the keeper of the account the money goes to, or of the one it was recorded in."""
    return (tx.to_account if tx.to_account_id else tx.account).keeper


def waiting_for(account, family_group) -> list:
    rows = Transaction.objects.filter(status=Transaction.Status.AWAITING, entity__family_group=family_group).filter(
        Q(to_account__keeper=account) | Q(to_account__isnull=True, account__keeper=account))
    return list(rows.select_related("entity", "account", "to_account", "category", "created_by__person", "journal"))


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
    """Each keeper, their accounts and their total in each currency. Accounts nobody keeps come last."""
    from apps.surfaces.console import name_of

    out: dict = {}
    for fa in main_accounts(entity).exclude(status__in=GONE):
        row = out.setdefault(fa.keeper_id, {"id": str(fa.keeper_id) if fa.keeper_id else None,
                                            "name": name_of(fa.keeper) if fa.keeper_id else None, "accounts": [], "totals": {}})
        row["accounts"].append({"id": str(fa.id), "name": fa.name})
        row["totals"][fa.currency] = row["totals"].get(fa.currency, ledger.ZERO) + balance(fa)
    rows = [{**r, "totals": [{"currency": c, "amount": str(v)} for c, v in r["totals"].items()]} for r in out.values()]
    return sorted(rows, key=lambda r: (r["id"] is None, (r["name"] or "").lower()))


def remind() -> int:
    """Weekly, whoever something waits for."""
    from .services import _notify

    now, sent = timezone.now(), 0
    due = Q(reminded_at__isnull=True, created_at__lt=now - REMIND_AGAIN) | Q(reminded_at__lt=now - REMIND_AGAIN)
    for tx in Transaction.objects.filter(due, status=Transaction.Status.AWAITING).select_related("entity", "account__keeper", "to_account__keeper"):
        who = confirmer_of(tx)
        if who is not None:
            _notify([who], tx.entity, f"Still to confirm: {tx.currency} {tx.amount}", tx.description, tx)
            sent += 1
        Transaction.objects.filter(pk=tx.pk).update(reminded_at=now)
    for row in AccountHandover.objects.filter(due, status=H.WAITING).select_related("account__entity", "to_keeper"):
        _notify([row.to_keeper], row.account.entity, f"Still to confirm: {row.account.name}", "Count the money and confirm how much is there.")
        AccountHandover.objects.filter(pk=row.pk).update(reminded_at=now)
        sent += 1
    return sent
