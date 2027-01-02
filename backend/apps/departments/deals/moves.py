"""Money moves of a deal: record, confirm (by the account's keeper), decline, take back, and undo.

History is never edited. An undo posts the opposite journal and adds a `reverse` move; only the newest live move can be undone,
so the book never goes out of step. Money that leaves or enters one of our accounts waits for that account's keeper unless the
person recording is the keeper, as everywhere in Finance; a partner's money (which never touches our account) and the closing
journal need no keeper."""

from __future__ import annotations

import datetime
from decimal import Decimal

from django.db import transaction
from django.db.models import Max
from django.utils import timezone

from apps.departments.finance import charge_scope, charges, keepers
from apps.departments.places import people
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError

from . import access, money, posting, services
from .models import Deal, DealMove

S, K, M = Deal.Status, DealMove.Kind, DealMove.Status
TWICE_SECONDS = 20
RECORDABLE = (K.PUT_IN, K.COST, K.MONEY_BACK, K.SHARE_PAID)


def _next_seq(deal) -> int:
    return (deal.moves.aggregate(m=Max("seq"))["m"] or 0) + 1


def _lock(deal_id) -> Deal:
    return Deal.objects.select_for_update(of=("self",)).select_related("entity", "account", "owner_person", "investment").get(pk=deal_id)


def _account_for(deal, d, needed: bool):
    from apps.departments.finance.models import FinancialAccount

    if not needed:
        return None
    given = d.get("account_id")
    fa = FinancialAccount.objects.filter(id=given, entity=deal.entity, is_archived=False).first() if given and services.uid(given) else deal.account
    if fa is None:
        raise ValidationPlatformError("Choose the account the money goes through.")
    posting.check_book(deal, fa)
    return fa


def _confirmers(fa) -> list:
    return keepers.keeper_or_managers(fa)


def _may_post_now(actor, fa) -> bool:
    """The keeper (or whoever the book's managers are, while nobody keeps it) posts it; if nobody at all can, the runner does."""
    return keepers.may_move(actor, fa) or not _confirmers(fa)


def _partner(deal, partner_id, *, kind):
    if kind == K.PUT_IN and not partner_id:
        return money.ours_row(deal)
    if kind in (K.COST, K.MONEY_BACK):
        return None
    p = deal.partners.filter(id=partner_id).first() if services.uid(partner_id) else None
    if p is None:
        raise ValidationPlatformError("Choose which partner this is for.")
    if kind == K.SHARE_PAID and p.ours:
        raise ValidationPlatformError("A share is paid to a partner. What is ours stays in our account.")
    if p.person_id is not None and p.agreed_at is None:
        raise ValidationPlatformError(f"{money.name_of(p)} hasn't said yes to being a partner yet.")
    return p


def record(*, actor, family_group, deal_id, d: dict) -> DealMove:
    from apps.departments.places import handover  # noqa: F401  (a frozen private deal is refused in services.require)

    deal, acts = services.get(actor, family_group, deal_id)
    services.require(acts, "run", "record", deal=deal, action="record")
    kind = d.get("kind")
    if kind not in RECORDABLE:
        raise ValidationPlatformError("Record money put in, a cost, money back, or a share paid out.")
    qty = services.amount(d.get("amount"))
    when = services.day(d.get("date"), "the date") or timezone.localdate()
    if when > timezone.localdate():
        raise ValidationPlatformError("Record what has happened: the date can't be in the future.")
    with transaction.atomic():
        deal = _lock(deal.id)
        _check_state(deal, kind)
        partner = _partner(deal, d.get("partner_id"), kind=kind)
        _not_twice(actor, deal, kind, qty, when, partner or (money.ours_row(deal) if deal.holder == "partner" else None))
        if deal.holder == "partner":
            move = _record_held(actor, deal, kind, qty, when, partner, d)
        else:
            move = _record_ours(actor, deal, kind, qty, when, partner, d)
        money.refresh_put_in(deal)
        services.audit(deal, "money_" + kind, f"{move.get_kind_display()} in {deal.name}", actor)
    if kind == K.SHARE_PAID and move.status == M.RECORDED:
        from . import closing

        closing.after_money(deal, actor)
    return move


def _not_twice(actor, deal, kind, qty, when, partner) -> None:
    """A second tap on Save must not record the same money again."""
    just = timezone.now() - datetime.timedelta(seconds=TWICE_SECONDS)
    if deal.moves.filter(kind=kind, amount=qty, date=when, partner=partner, recorded_by=actor, created_at__gte=just, undone_by__isnull=True,
                         status__in=(M.WAITING, M.RECORDED)).exists():
        raise ValidationPlatformError("You just recorded exactly this. If it really happened twice, wait a moment and record it again.")


def _check_state(deal, kind) -> None:
    settled = deal.status == S.CLOSING and money.position(deal).settled
    if kind == K.SHARE_PAID:
        if not settled:
            raise ValidationPlatformError("Shares are paid out once the closing is agreed.")
    elif deal.status != S.OPEN:
        raise ValidationPlatformError(f"It is {deal.get_status_display().lower()}, so no money can be added.")


@transaction.atomic  # with its own notices, so nobody hears about the same money twice (money_notices)
def _record_ours(actor, deal, kind, qty, when, partner, d) -> DealMove:
    posting.check_book(deal)
    if kind == K.SHARE_PAID:
        owed = _owed_to(deal, partner)
        if qty > owed:
            raise ValidationPlatformError(f"Only {deal.currency} {owed} is still owed to them.")
    cash = posting.moves_cash(kind, partner)
    fa = _account_for(deal, d, cash)
    waits = cash and not _may_post_now(actor, fa)
    move = DealMove(deal=deal, seq=_next_seq(deal), kind=kind, amount=qty, date=when, partner=partner, account=fa, recorded_by=actor,
                    note=services.text(d.get("note"), "the note", required=False), status=M.WAITING if waits else M.RECORDED)
    if not waits:
        posting.post_move(deal, move, actor)
    elif charges.typed(d.get("charge")):
        move.charge, move.charge_movement = charges.check(fa, charges.typed(d["charge"]), qty), str(d.get("charge_movement") or "")[:16]
        charge_scope.later()
    move.save()
    if waits:
        services.tell(_confirmers(fa), deal, f"{people.who(actor)} recorded {deal.currency} {qty}{f' + {move.charge} charge' if move.charge else ''} for {deal.name}",
                      "Confirm it if the money really moved.", "A deal money record waits for you")
    return move


def _owed_to(deal, partner) -> Decimal:
    from .closing import payouts

    pos = money.position(deal)
    waiting = sum((m.amount for m in deal.moves.filter(kind=K.SHARE_PAID, partner=partner, status=M.WAITING)), Decimal(0))
    return payouts(deal).get(partner.id, Decimal(0)) - pos.paid.get(partner.id, Decimal(0)) - waiting


# --- a partner holds the money: it is one investment ----------------------------------------------------------------------


def _record_held(actor, deal, kind, qty, when, partner, d) -> DealMove:
    from apps.departments.finance import investments as inv_s
    from apps.departments.finance.models import Investment, InvestmentActivity

    posting.check_book(deal)
    if kind not in (K.PUT_IN, K.MONEY_BACK):
        raise ValidationPlatformError("A partner holds this deal's money, so only what we put in and what comes back is recorded here.")
    if kind == K.PUT_IN and partner is not None and not partner.ours:
        raise ValidationPlatformError("A partner holds the money, so only our own money goes in.")
    fa = _account_for(deal, d, True)
    A = InvestmentActivity.Kind
    if kind == K.PUT_IN and deal.investment_id is None:
        holder = deal.partners.filter(ours=False).first()
        private = access.is_private(deal)
        who = deal.owner_person if private else getattr(deal.run_by, "person", None) or actor.person
        if who is None:
            raise ValidationPlatformError("Choose who runs this deal first: the money is recorded as theirs to follow.")
        name = "A private deal" if private else deal.name  # its book may be open to people who may not know the deal
        inv = inv_s.create_investment(actor=actor, entity=deal.entity, data={
            "name": name, "kind": Investment.Kind.BUSINESS_STAKE, "platform": money.name_of(holder) if holder and not private else "A partner",
            "amount": str(qty), "invested_on": when, "paid_from_id": str(fa.id), "currency": deal.currency,
            "return_kind": Investment.ReturnKind.PROFIT_SHARE, "notes": "Money put into a deal", "investors": [{"person_id": str(who.id)}]})
        deal.investment = inv
        deal.save(update_fields=["investment", "updated_at"])
        act = inv.activity.filter(kind=A.INVESTED).first()
    elif deal.investment_id is None:
        raise ValidationPlatformError("Nothing has been put in yet, so nothing can come back.")
    else:
        act = inv_s.record(actor=actor, inv=deal.investment, kind=A.TOP_UP if kind == K.PUT_IN else A.WITHDRAWAL,
                           data={"amount": str(qty), "account_id": str(fa.id), "date": when, "note": "From its deal"})
        inv_s.open_for_deal(deal.investment)  # all of it being back doesn't end it: the profit may still come
    move = DealMove.objects.create(deal=deal, seq=_next_seq(deal), kind=kind, amount=qty, date=when, partner=partner or money.ours_row(deal),
                                   account=fa, journal=act.journal, activity=act, recorded_by=actor,
                                   note=services.text(d.get("note"), "the note", required=False))
    return move


# --- the keeper's answer -----------------------------------------------------------------------------------------------------


def _waiting(move_id, family_group):
    move = DealMove.objects.filter(id=move_id, deal__family_group=family_group).select_related("deal").first() if services.uid(move_id) else None
    if move is None:
        raise PermissionDeniedError(services.NOT_FOUND)
    return move


@transaction.atomic  # with its own notices, so nobody hears about the same money twice (money_notices)
def confirm(*, actor, family_group, move_id) -> DealMove:
    """The account's keeper says the money really moved. Only now does it count."""
    move = _waiting(move_id, family_group)
    with transaction.atomic():
        deal = _lock(move.deal_id)
        move = DealMove.objects.select_for_update(of=("self",)).select_related("account", "partner").get(pk=move.pk)
        if move.status != M.WAITING:
            raise ValidationPlatformError("This isn't waiting to be confirmed any more.")
        if not keepers.may_move(actor, move.account):
            raise PermissionDeniedError("Only whoever keeps that account can confirm this.")
        services.not_on_hold(deal, "record")
        _check_state(deal, move.kind)
        posting.post_move(deal, move, actor)
        if move.charge and move.transaction_id:
            charges.attach(move.transaction, move.charge, actor, move.charge_movement)
        move.status, move.answered_by = M.RECORDED, actor
        move.save(update_fields=["journal", "transaction", "status", "answered_by", "updated_at"])
        money.refresh_put_in(deal)
        services.audit(deal, "money_confirmed", f"Money confirmed for {deal.name}", actor)
    services.tell([move.recorded_by] if move.recorded_by_id else [], deal, f"{people.who(actor)} confirmed {deal.currency} {move.amount}", deal.name)
    from . import closing

    closing.after_money(deal, actor)
    return move


def decline(*, actor, family_group, move_id, reason="") -> DealMove:
    move = _waiting(move_id, family_group)
    reason = services.text(reason, "the reason", required=False)
    with transaction.atomic():
        deal = _lock(move.deal_id)
        move = DealMove.objects.select_for_update(of=("self",)).select_related("account").get(pk=move.pk)
        if move.status != M.WAITING:
            raise ValidationPlatformError("This isn't waiting to be confirmed any more.")
        if not keepers.may_move(actor, move.account):
            raise PermissionDeniedError("Only whoever keeps that account can answer this.")
        if not reason:
            raise ValidationPlatformError("Say why, so they know what to do.")
        move.status, move.answered_by, move.reason = M.DECLINED, actor, reason
        move.save(update_fields=["status", "answered_by", "reason", "updated_at"])
        services.audit(deal, "money_declined", f"Money not confirmed for {deal.name}", actor)
    services.tell([move.recorded_by] if move.recorded_by_id else [], deal, f"{people.who(actor)} didn't confirm {deal.currency} {move.amount}", reason)
    return move


def withdraw(*, actor, family_group, move_id) -> DealMove:
    """Whoever recorded it (or runs the deal) takes back a record still waiting for its keeper."""
    move = _waiting(move_id, family_group)
    deal, acts = services.get(actor, family_group, move.deal_id)
    with transaction.atomic():
        move = DealMove.objects.select_for_update().get(pk=move.pk)
        if move.status != M.WAITING:
            raise ValidationPlatformError("This isn't waiting to be confirmed any more.")
        if not (people.same(move.recorded_by, actor) or "run" in acts):
            raise PermissionDeniedError("Only whoever recorded it, or runs the deal, can take it back.")
        move.status, move.answered_by = M.WITHDRAWN, actor
        move.save(update_fields=["status", "answered_by", "updated_at"])
        services.audit(deal, "money_withdrawn", f"Money record taken back for {deal.name}", actor)
    return move


def waiting_for(account, family_group) -> list[DealMove]:
    """Money records waiting for this person, as an account's keeper, in deals they may know about."""
    rows = DealMove.objects.filter(status=M.WAITING, deal__family_group=family_group, deal__is_archived=False).select_related("deal", "account", "partner")
    return [m for m in rows if m.account_id and keepers.may_move(account, m.account) and (
        not access.is_private(m.deal) or access.can_see(account, m.deal) or keepers.holds(account, m.account))]


def bring_over(deal, actor) -> None:
    """A deal with money in it came to a new owner, who has now chosen their book: that book starts from where the deal stands.
    If a partner held the money, what is still out is followed here as money in a deal, all of it ours."""
    from .closing import payouts

    pos = money.position(deal)
    if pos.settled:
        in_deal, owed = Decimal(0), sum((v - pos.paid.get(k, Decimal(0)) for k, v in payouts(deal).items()), Decimal(0))
    else:
        in_deal, owed = pos.in_progress, pos.partners_in
    if deal.holder == "partner":
        deal.holder, deal.investment = "us", None
        deal.profit_split = deal.loss_split = Deal.Split.MONEY
        deal.save(update_fields=["holder", "investment", "profit_split", "loss_split", "updated_at"])
    move = DealMove(deal=deal, seq=_next_seq(deal), kind=K.CARRIED, amount=abs(in_deal), date=timezone.localdate(), recorded_by=actor)
    lines = posting.carried_lines(deal, in_deal, owed)
    move.journal = posting.post(deal, move, actor, lines, posting.WORDS[K.CARRIED]) if lines else None
    move.save()


# --- undo ---------------------------------------------------------------------------------------------------------------------


BEFORE_YOU = "What happened before the deal came to you is in its last owner's book, so it can't be undone here."


def newest(deal) -> DealMove | None:
    return money.live_moves(deal).order_by("-seq").first()


def undo(*, actor, family_group, deal_id, move_id=None, reason="") -> DealMove:
    from . import closing

    deal, acts = services.get(actor, family_group, deal_id)
    services.require(acts, "run", "record", deal=deal, action="record")
    reason = services.text(reason, "the reason", required=False) or "Undone"
    with transaction.atomic():
        deal = _lock(deal.id)
        target = newest(deal)
        if target is None:
            raise ValidationPlatformError("There is nothing to undo.")
        if target.kind == K.CARRIED:
            raise ValidationPlatformError(BEFORE_YOU)
        if services.needs_book(deal) or (target.journal_id and target.journal.entity_id != deal.entity_id):
            raise ValidationPlatformError(BEFORE_YOU)  # its money is in the last owner's book, which is theirs
        if move_id and str(move_id) != str(target.id):
            raise ValidationPlatformError("Only the newest can be undone. Undo the ones after it first.")
        if deal.status in (S.CANCELLED,):
            raise ValidationPlatformError("It was cancelled.")
        if target.kind == K.SETTLE and "run" not in acts:
            raise PermissionDeniedError("Only whoever runs the deal can undo its closing.")
        if target.kind in (K.PUT_IN, K.COST, K.MONEY_BACK) and deal.status != S.OPEN:
            raise ValidationPlatformError("It is being closed. Undo the closing first, or call it off.")
        if deal.entity_id is not None and target.journal_id:
            posting.check_owner(deal)
        back = _reverse(actor, deal, target, reason)
        money.refresh_put_in(deal)
        closing.after_undo(deal, target, actor)
        services.audit(deal, "money_undone", f"{target.get_kind_display()} undone in {deal.name}", actor)
    return back


def _reverse(actor, deal, target, reason) -> DealMove:
    from apps.departments.finance import investments as inv_s
    from apps.departments.finance import ledger
    from apps.departments.finance.models import InvestmentActivity

    if target.activity_id is not None and target.activity.kind == InvestmentActivity.Kind.INVESTED:
        journal = inv_s.undo_start(actor=actor, inv=deal.investment, reason=reason)
        deal.investment = None
        deal.save(update_fields=["investment", "updated_at"])
    elif target.activity_id is not None:
        act = inv_s.record(actor=actor, inv=deal.investment, kind=InvestmentActivity.Kind.REVERSAL, data={"activity_id": str(target.activity_id), "note": reason})
        journal = ledger.JournalEntry.objects.filter(reversal_of=target.journal).first() if target.journal_id else None
        del act
    elif target.journal_id:
        keepers_need = target.account_id and posting.moves_cash(target.kind, target.partner)
        if keepers_need:
            keepers.require_move(actor, target.account, "undo this")
        journal = posting.undo_move(target, actor, reason)
    else:
        journal = None
    back = DealMove.objects.create(deal=deal, seq=_next_seq(deal), kind=K.REVERSE, amount=target.amount, date=timezone.localdate(), partner=target.partner,
                                   account=target.account, journal=journal, reverses=target, recorded_by=actor, note=reason[:255])
    target.undone_by = back
    target.save(update_fields=["undone_by", "updated_at"])
    return back


def history(deal) -> list[DealMove]:
    """Newest first."""
    return list(deal.moves.select_related("partner__person", "account", "recorded_by__person", "transaction").prefetch_related("transaction__charges").order_by("-seq"))


def today() -> datetime.date:
    return timezone.localdate()
