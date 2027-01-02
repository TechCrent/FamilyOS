"""Closing a deal.

Family deal: whoever runs it proposes the figures -> family partners confirm (or dispute, with a reason: the deal stays open and
everyone who sees it reads why) -> an adult who is not a partner approves (a place request of kind "close_deal") -> the closing
journal is posted -> each partner's share is paid out, and each account's keeper confirms that money as usual. The deal says
"closing" until every share is paid.
Private deal: the owner proposes; family partners confirm their own share; an outside partner needs a proof document, which the
owner attaches. Nobody else approves.

Nobody is ever stuck: when no adult who isn't a partner (or the console) is left to approve, partners' confirmations are enough.
One person never counts twice (people.same): not as proposer and approver, nor as partner and approver, nor as the console and
the family member who holds it."""

from __future__ import annotations

import uuid
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from apps.departments.places import people
from apps.departments.places import requests as pr
from apps.departments.places.models import PlaceRequest
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError

from . import access, money, posting, services
from .models import Deal, DealMove

S, K, M = Deal.Status, DealMove.Kind, DealMove.Status
ZERO = Decimal("0")


def payouts(deal) -> dict:
    """partner id -> what we owe them from the agreed closing figures (partners only; ours stays with us)."""
    rows = ((deal.closing or {}).get("figures") or {}).get("sides") or []
    return {uuid.UUID(r["partner_id"]): Decimal(r["gets"]) for r in rows if not r["ours"] and Decimal(r["gets"]) > 0}


def _fingerprint(deal) -> str:
    return ",".join(str(m.id) for m in money.live_moves(deal).order_by("seq"))


def settled(deal) -> bool:
    return money.position(deal).settled


# --- proposing -----------------------------------------------------------------------------------------------------------


def _need_ready(deal) -> None:
    if deal.status != S.OPEN:
        raise ValidationPlatformError(f"It is {deal.get_status_display().lower()}, so it can't be closed now.")
    if deal.moves.filter(status=M.WAITING).exists():
        raise ValidationPlatformError("Some money records are still waiting for an account's keeper. Wait for them, or take them back.")
    for p in deal.partners.filter(ours=False, person__isnull=False, agreed_at__isnull=True).select_related("person"):
        raise ValidationPlatformError(f"{money.name_of(p)} hasn't said yes to being a partner. Remove them first, or wait for their answer.")


def propose(*, actor, family_group, deal_id) -> Deal:
    deal, acts = services.get(actor, family_group, deal_id)
    services.require(acts, "run", deal=deal, action="close")
    _need_ready(deal)
    pos = money.position(deal)
    if deal.holder == "us" and (deal.entity_id is None) and (pos.capital or pos.back):
        raise ValidationPlatformError("Choose the book and the account this deal uses first.")
    with transaction.atomic():
        deal = _lock(deal.id)
        _need_ready(deal)
        kind = deal.profit_split if pos.back >= pos.capital else deal.loss_split
        money.check_agreed(deal, kind)
        deal.closing = {"figures": money.figures(deal), "proposed_by": str(actor.id), "proposed_on": timezone.now().isoformat(),
                        "moves": _fingerprint(deal), "approved_by": ""}
        deal.status = S.CLOSING
        deal.save(update_fields=["closing", "status", "updated_at"])
        deal.partners.update(confirmed_at=None, confirmed_by=None, dispute_note="", disputed_at=None)
        services.audit(deal, "close_proposed", f"Closing proposed for {deal.name}", actor)
        asked = _asked_to_confirm(deal)
        services.tell([a for p in asked for a in services._accounts_for_partner(deal, p)], deal, f"Confirm the figures for {deal.name}",
                      "Open the deal to see what you get, then confirm or say what is wrong.", "A deal waits for your confirmation")
        advance(deal, actor)
    deal.refresh_from_db()
    return deal


def _lock(deal_id):
    return Deal.objects.select_for_update(of=("self",)).select_related("entity", "account", "owner_person", "investment").get(pk=deal_id)


def can_answer(deal, partner) -> bool:
    """A family partner (or whoever looks after a child partner) who can still open the app. Someone who has died, left or lost
    their account is treated like a partner from outside, so a closing never waits for an answer that can't come."""
    if partner.person_id is None or partner.person.is_deceased:
        return False
    return any(a.is_active and people.is_member(a, deal.family_group) for a in services._accounts_for_partner(deal, partner))


def _asked_to_confirm(deal) -> list:
    """Who has to confirm the figures: family partners always; partners who can't answer only on a private deal (with a proof document)."""
    rows = deal.partners.filter(ours=False, confirmed_at__isnull=True).select_related("person")
    return [p for p in rows if access.is_private(deal) or can_answer(deal, p)]


# --- partners answer ------------------------------------------------------------------------------------------------------


@transaction.atomic
def confirm(*, actor, family_group, deal_id, d: dict) -> Deal:
    deal, acts = services.get(actor, family_group, deal_id)
    deal = _lock(deal.id)
    if deal.status != S.CLOSING or settled(deal):
        raise ValidationPlatformError("There are no figures waiting to be confirmed.")
    services.not_on_hold(deal, "close")
    given = d.get("partner_id")
    mine = {str(p.id) for p in access.partner_rows(actor, deal)}
    if given and "run" in acts and access.is_private(deal) and str(given) not in mine:
        _outside_proof(actor, deal, given, d.get("proof_document_id"))
    else:
        rows = [p for p in access.partner_rows(actor, deal) if p.confirmed_at is None]
        if given:
            rows = [p for p in rows if str(p.id) == str(given)]
        if not rows:
            raise ValidationPlatformError("There is nothing for you to confirm.")
        for p in rows:
            p.confirmed_at, p.confirmed_by = timezone.now(), actor
            p.save(update_fields=["confirmed_at", "confirmed_by", "updated_at"])
    services.audit(deal, "close_confirmed", f"Figures confirmed for {deal.name}", actor)
    advance(deal, actor)
    deal.refresh_from_db()
    return deal


def _outside_proof(actor, deal, partner_id, document_id) -> None:
    from apps.departments.documents.models import Document

    p = deal.partners.filter(id=partner_id, ours=False).select_related("person").first() if services.uid(partner_id) else None
    if p is None or can_answer(deal, p):
        raise ValidationPlatformError("They confirm their own share. Choose a partner from outside the family.")
    doc = Document.objects.filter(id=document_id, family_group=deal.family_group, is_archived=False).first() if services.uid(document_id) else None
    if doc is None:
        raise ValidationPlatformError("Attach the document that proves what they agreed to.")
    from apps.platform.authz.record_visibility import can_view_record

    if not can_view_record(account=actor, family_group=deal.family_group, object_type="Document", object_id=doc.id):
        raise ValidationPlatformError("Attach a document you can open.")
    p.proof_document_id, p.confirmed_at, p.confirmed_by = doc.id, timezone.now(), actor
    p.save(update_fields=["proof_document_id", "confirmed_at", "confirmed_by", "updated_at"])


@transaction.atomic
def dispute(*, actor, family_group, deal_id, reason) -> Deal:
    deal, acts = services.get(actor, family_group, deal_id)
    deal = _lock(deal.id)
    rows = access.partner_rows(actor, deal)
    if deal.status != S.CLOSING or settled(deal) or not rows:
        raise ValidationPlatformError("There are no figures here for you to dispute.")
    services.not_on_hold(deal, "close")
    reason = services.text(reason, "the reason", required=True)
    if len(reason) < 3:
        raise ValidationPlatformError("Say what is wrong, in a few words.")
    call_off(deal, actor, withdraw_note=f"{people.who(actor)} disagrees with the figures.")
    for p in rows:
        p.dispute_note, p.disputed_at = reason, timezone.now()
        p.save(update_fields=["dispute_note", "disputed_at", "updated_at"])
    services.audit(deal, "close_disputed", f"Figures disputed for {deal.name}", actor)
    services.tell(services.runners(deal), deal, f"{people.who(actor)} disputes the figures for {deal.name}", reason, "A deal's figures were disputed")
    return deal


def call_off(deal, actor, withdraw_note="The closing was called off.") -> Deal:
    """Back to open: the figures go, the confirmations go, and a request waiting for approval is closed."""
    if settled(deal):
        raise ValidationPlatformError("The closing is posted already. Undo it from the deal's history first.")
    for req in PlaceRequest.objects.filter(target_type="deal", target_id=deal.id, kind="close_deal", status__in=pr.OPEN):
        pr.finish(req, PlaceRequest.Status.WITHDRAWN, "withdraw", withdraw_note)
    deal.closing, deal.status = {}, S.OPEN
    deal.save(update_fields=["closing", "status", "updated_at"])
    deal.partners.update(confirmed_at=None, confirmed_by=None)
    services.audit(deal, "close_called_off", f"Closing called off for {deal.name}", actor)
    return deal


# --- going on ------------------------------------------------------------------------------------------------------------------


def advance(deal, actor) -> None:
    """After a proposal or a confirmation: if everyone asked has answered, ask for approval (family) or close (private)."""
    if _asked_to_confirm(deal):
        return
    if access.is_private(deal):
        settle(deal, actor)
        return
    if pr.open_for("deal", deal.id, "close_deal") is not None:
        return
    proposer = _proposer(deal) or actor
    approvers = eligible_approvers(deal, proposer)
    if not approvers:  # nobody to ask: the partners' yes is all there is
        deal.closing = {**deal.closing, "approved_by": "nobody else could answer"}
        deal.save(update_fields=["closing", "updated_at"])
        settle(deal, actor)
        return
    name = deal.name
    pr.open_request(actor=proposer, family_group=deal.family_group, kind="close_deal", target_type="deal", record_id=deal.id, name=name,
                    approvers=approvers, title=f"Close the deal {name}"[:255],
                    summary=_summary(deal), need="any", fingerprint=fingerprint_of(deal), reason="Closing figures agreed by the partners.")


def _proposer(deal):
    from apps.platform.identity.models import UserAccount

    given = (deal.closing or {}).get("proposed_by")
    return UserAccount.objects.filter(id=given).first() if services.uid(given) else None


def _summary(deal) -> str:
    f = (deal.closing or {}).get("figures") or {}
    lines = [f"{s['name']}: puts in {deal.currency} {s['put_in']}, gets {deal.currency} {s['gets']}" for s in f.get("sides", [])]
    return f"{deal.name} came to {deal.currency} {f.get('money_back')} back from {deal.currency} {f.get('put_in_total')} put in.\n" + "\n".join(lines)


def fingerprint_of(deal) -> str:
    from .place import fingerprint

    return fingerprint(deal)


def _partner_people(deal) -> list:
    """The accounts that count as partners for answering: each family partner, and whoever looks after a child partner."""
    return services.accounts_of_partners(deal)


def eligible_approvers(deal, proposer) -> list:
    """An adult who isn't a partner (nor looks after one) and isn't the proposer; failing that, the console if it isn't one of
    them either. One person never counts twice."""
    partners = [*_partner_people(deal)]
    for p in deal.partners.filter(ours=False, person__isnull=False).select_related("person"):
        acc = getattr(p.person, "account", None)
        if acc is not None:
            partners.append(acc)

    def clear(a) -> bool:
        return a is not None and not people.same(a, proposer) and not any(people.same(a, q) for q in partners) and not (
            access.is_private(deal) and people.is_console(a))

    adults = [a for a in people.adults_of(deal.family_group) if clear(a)]
    if adults:
        return adults
    console = people.console_account()
    return [console] if console is not None and clear(console) else []


@pr.approvers_for("close_deal", "deal")
def close_approvers(request) -> list:
    deal = Deal.objects.filter(id=request.target_id, family_group=request.family_group).first()
    return eligible_approvers(deal, request.requester) if deal is not None and request.requester is not None else []


@pr.handles("close_deal", "deal")
def carry_out(request, outcome, decided_by, note) -> None:
    deal = Deal.objects.filter(id=request.target_id, family_group=request.family_group).first()
    if deal is None or deal.status != S.CLOSING:
        if outcome == "approve":
            raise ValidationPlatformError("It isn't being closed any more.")
        return
    if outcome == "approve":
        deal.closing = {**deal.closing, "approved_by": str(getattr(decided_by, "id", ""))}
        deal.save(update_fields=["closing", "updated_at"])
        settle(deal, decided_by)
    elif outcome in ("reject", "send_back"):
        who = people.who(decided_by) if decided_by is not None else "An approver"
        services.tell(services.runners(deal), deal, f"The closing of {deal.name} was not approved", note or f"{who} did not approve the figures.")


@transaction.atomic
def settle(deal, decided_by) -> None:
    """Post the closing. Checks again that the money is as it was when the figures were proposed."""
    deal = _lock(deal.id)
    if deal.status != S.CLOSING:
        raise ValidationPlatformError("It isn't being closed any more.")
    if (deal.closing or {}).get("moves") != _fingerprint(deal):
        raise ValidationPlatformError("The money in the deal changed after the figures were proposed. Propose the closing again.")
    figs = deal.closing["figures"]
    from .moves import _next_seq

    move = DealMove(deal=deal, seq=_next_seq(deal), kind=K.SETTLE, amount=abs(Decimal(figs["profit"])), date=timezone.localdate(), recorded_by=decided_by)
    if deal.holder == "us" and deal.entity_id:
        lines = posting.settle_lines(deal, figs)
        move.journal = posting.post(deal, move, decided_by, lines, posting.WORDS[K.SETTLE]) if lines else None
    elif deal.holder == "partner":
        act = _close_investment(deal, decided_by)
        if act is not None:  # undone with the closing
            move.activity, move.journal = act, act.journal
    move.save()
    services.audit(deal, "closed_figures", f"Closing posted for {deal.name}", decided_by)
    owed = payouts(deal) if deal.holder == "us" else {}
    if not owed:
        finish(deal, decided_by)
        return
    services.tell([*services.runners(deal), *_partner_people(deal)], deal, f"{deal.name} is being closed",
                  "The shares are being paid out. It closes when every share is paid.", "A deal is being closed")


def _close_investment(deal, actor):
    """A partner held the money: whatever has not come back is written off, so the investment ends with the deal."""
    from apps.departments.finance import investments as inv_s
    from apps.departments.finance.models import InvestmentActivity

    inv = deal.investment
    if inv is None or inv.status != "active":
        return None
    if inv.capital <= 0:  # everything came back: it only ends
        inv_s.end_with_deal(inv)
        return None
    try:
        return inv_s.record(actor=actor, inv=inv, kind=InvestmentActivity.Kind.WRITTEN_OFF, data={"note": "The deal ended with less back than was put in."})
    except (PermissionDeniedError, ValidationPlatformError):
        deal.closing = {**deal.closing, "investment_left": True}
        deal.save(update_fields=["closing", "updated_at"])
        return None


def finish(deal, actor) -> None:
    deal.status, deal.closed_on = S.CLOSED, timezone.localdate()
    deal.save(update_fields=["status", "closed_on", "updated_at"])
    services.audit(deal, "closed", f"Deal closed: {deal.name}", actor)
    services.tell([*services.runners(deal), *_partner_people(deal)], deal, f"Closed: {deal.name}", "", "A deal is closed")
    services.index(deal)


def after_money(deal, actor) -> None:
    """A share confirmed by a keeper: the deal closes when everything owed has been paid."""
    deal = Deal.objects.select_related("entity", "account").get(pk=deal.pk)
    if deal.status == S.CLOSING and settled(deal):
        pos = money.position(deal)
        if all(pos.paid.get(k, ZERO) >= v for k, v in payouts(deal).items()):
            finish(deal, actor)


def after_undo(deal, target, actor) -> None:
    """The newest record was undone: undoing the closing reopens the deal; undoing a payment reopens a closed one."""
    from apps.departments.finance import investments as inv_s

    if target.kind == K.SETTLE:
        deal.closing, deal.status, deal.closed_on = {}, S.OPEN, None
        deal.save(update_fields=["closing", "status", "closed_on", "updated_at"])
        deal.partners.update(confirmed_at=None, confirmed_by=None)
        if deal.investment_id:
            inv_s.open_for_deal(deal.investment)
    elif target.kind == K.SHARE_PAID and deal.status == S.CLOSED:
        deal.status, deal.closed_on = S.CLOSING, None
        deal.save(update_fields=["status", "closed_on", "updated_at"])
