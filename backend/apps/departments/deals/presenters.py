"""What the API says about a deal, to one particular account. Nothing is sent that this account may not see: a family member
without a part in the deal gets its basics (no partners, no amounts), a partner gets the deal but never the book, and the
server lists in `can` exactly what it would accept. Money is text ("12000.00") and dates are ISO strings."""

from __future__ import annotations

from apps.departments.finance import charges
from apps.departments.places import handover
from apps.departments.places import requests as pr
from apps.surfaces.console import name_of

from . import access, closing, money, moves, services
from .models import Deal, DealMove

S, K, M = Deal.Status, DealMove.Kind, DealMove.Status
STATUS_WORDS = {S.DRAFT: "Draft", S.OPEN: "Open", S.CLOSING: "Being closed", S.CLOSED: "Closed", S.CANCELLED: "Cancelled"}
HOLDER_WORDS = {"us": "We hold the money", "partner": "A partner holds the money"}


def _s(value):
    return str(value) if value is not None else None


def can_of(deal, acts, account, *, frozen) -> list[str]:
    out: list[str] = []
    runs, owner, console = "run" in acts, "owner" in acts, bool(getattr(account, "is_console_holder", False))
    private, open_ = access.is_private(deal), deal.status in (S.DRAFT, S.OPEN)
    rows = access.partner_rows(account, deal) if "partner" in acts else []
    if runs and open_:
        out += ["edit", "add_partner", "cancel"]
    waits_for_book = deal.entity_id is None  # chosen before any money, or again by a new owner
    if runs and waits_for_book and deal.status in services.LIVE:
        out.append("choose_book")
    if ("record" in acts or runs) and deal.status == S.OPEN and not waits_for_book:
        out.append("add_money")
    if ("record" in acts or runs) and not waits_for_book and deal.status == S.CLOSING and money.position(deal).settled and deal.holder == "us":
        out.append("pay_share")
    if runs and deal.status == S.OPEN and not waits_for_book:
        out.append("propose_close")
    if runs and deal.status == S.CLOSING:
        out.append("cancel")  # calls the closing off
    newest = moves.newest(deal) if ("record" in acts or runs) and deal.status != S.CANCELLED else None
    if newest is not None and newest.kind != K.CARRIED and not waits_for_book and (runs or newest.kind != K.SETTLE):
        out.append("undo")
    if not private and (runs or console) and deal.status in services.LIVE:
        out.append("change_runner")
    if runs and deal.status != S.CANCELLED:
        out.append("copy")
    if runs and deal.status != S.CANCELLED and not deal.business_id:
        out.append("to_business")
    if any(p.agreed_at is None for p in rows):
        out += ["agree", "leave"]
    if deal.status == S.CLOSING and not closing.settled(deal):
        if any(p.confirmed_at is None for p in rows):
            out.append("confirm")
        if rows:
            out.append("dispute")
        if private and runs and any(not p.ours and p.confirmed_at is None and not closing.can_answer(deal, p) for p in deal.partners.select_related("person")):
            out.append("confirm")
    if not frozen and deal.status in (S.DRAFT, S.OPEN):
        if owner if private else (runs or console):
            out.append("delete")
        if private and owner:
            out += ["make_family", "successor"]
        if not private and runs and not console:
            out.append("make_private")
    return sorted(set(out))


def partner_row(p, deal, acts, account) -> dict:
    mine = any(r.id == p.id for r in access.partner_rows(account, deal)) if "partner" in acts else False
    out = {"id": str(p.id), "name": money.name_of(p), "ours": p.ours, "person_id": _s(p.person_id), "family": p.person_id is not None,
           "mine": mine, "agreed": p.agreed_at is not None, "confirmed": p.confirmed_at is not None, "needs_proof": not p.ours and access.is_private(deal) and p.confirmed_at is None and not closing.can_answer(deal, p),
           "has_proof": p.proof_document_id is not None,
           "proof_document_id": _s(p.proof_document_id) if ("run" in acts or "owner" in acts) else None, "percent": _s(p.percent),
           "dispute_note": p.dispute_note, "disputed_at": p.disputed_at}
    out["put_in"] = str(p.put_in) if "amounts" in acts else None
    return out


def _charge_of(m):
    """The bank's or network's charge: still waiting with the move, or standing on its money record."""
    if m.status == M.WAITING:
        return m.charge
    child = charges.live(m.transaction) if m.transaction_id else None
    return child.amount if child is not None else None


def move_row(m, deal, acts, account) -> dict:
    from apps.departments.finance import keepers

    newest = moves.newest(deal)
    waits = m.status == M.WAITING
    return {"charge": _s(_charge_of(m)) if "amounts" in acts or (m.account_id and keepers.may_move(account, m.account)) else None, "id": str(m.id), "seq": m.seq, "kind": m.kind, "kind_label": m.get_kind_display(), "status": m.status, "status_label": m.get_status_display(),
            "amount": str(m.amount) if "amounts" in acts else None, "currency": deal.currency, "date": m.date, "partner_id": _s(m.partner_id),
            "partner_ours": m.partner.ours if m.partner_id else None, "partner_name": money.name_of(m.partner) if m.partner_id else None, "note": m.note, "reason": m.reason, "created_at": m.created_at,
            "account_name": m.account.name if m.account_id and ({"run", "record", "owner"} & acts) else None,
            "recorded_by": name_of(m.recorded_by) if m.recorded_by_id else None, "undone": m.undone_by_id is not None, "is_undo": m.kind == K.REVERSE,
            "can_undo": bool(({"run"} if m.kind == K.SETTLE else {"run", "record"}) & acts and m.kind != K.CARRIED and not services.needs_book(deal) and newest is not None and newest.id == m.id),
            "can_confirm": bool(waits and m.account_id and keepers.may_move(account, m.account)),
            "can_withdraw": bool(waits and ("run" in acts or (m.recorded_by_id == account.id)))}


def basic(deal, acts, account) -> dict:
    frozen = handover.frozen_state("deal", deal) if access.is_private(deal) else None
    req = pr.open_for("deal", deal.id)
    owner = deal.owner_person if access.is_private(deal) else None
    d = {"id": str(deal.id), "public_id": deal.public_id, "name": deal.name, "what": deal.what, "ownership": deal.ownership,
         "ownership_choice": deal.ownership, "status": deal.status, "status_label": STATUS_WORDS[deal.status], "currency": deal.currency,
         "starts_on": deal.starts_on, "ends_on": deal.ends_on, "holder": deal.holder, "holder_label": HOLDER_WORDS[deal.holder],
         "run_by_name": name_of(deal.run_by) if deal.run_by_id and not access.is_private(deal) else None,
         "owner_name": owner.display_name if owner is not None else "", "mine": access.owner_standing(account, deal) == "owner",
         "my_access": sorted(acts), "request": pr.brief(req, account) if req is not None else None, "frozen": frozen,
         "can": can_of(deal, acts, account, frozen=bool(frozen)), "amounts_hidden": "amounts" not in acts, "business_id": _s(deal.business_id)}
    if "amounts" in acts:
        pos = money.position(deal)
        d.update({"expected_return": _s(deal.expected_return), "put_in_total": str(pos.capital), "money_back": str(pos.back),
                  "in_progress": str(pos.in_progress) if deal.holder == "us" else "0.00"})
    return d


def detail(deal, acts, account) -> dict:
    d = basic(deal, acts, account)
    d.update({"profit_split": deal.profit_split, "loss_split": deal.loss_split, "notes": deal.notes if "see" in acts else ""})
    if "see" not in acts:
        d["partners"], d["moves"] = [], []
        return d
    d["partners"] = [partner_row(p, deal, acts, account) for p in deal.partners.select_related("person")]
    d["moves"] = [move_row(m, deal, acts, account) for m in moves.history(deal)]
    d["waiting_moves"] = [m for m in d["moves"] if m["status"] == M.WAITING]
    if deal.investment_id and "amounts" in acts:
        inv = deal.investment
        d["investment"] = {"id": str(inv.id), "reference": inv.reference, "name": inv.name, "capital": str(inv.capital), "status": inv.status}
    if "amounts" in acts:
        d["if_closed_now"] = money.figures(deal) if deal.status == S.OPEN else None
        d["closing"] = _closing(deal, acts, account)
    if {"run", "record", "owner"} & acts and deal.entity_id:
        d["book"] = {"id": str(deal.entity_id), "name": deal.entity.name, "account_id": _s(deal.account_id), "account_name": deal.account.name if deal.account_id else ""}
    d["disputes"] = [{"partner": money.name_of(p), "note": p.dispute_note, "at": p.disputed_at} for p in deal.partners.exclude(dispute_note="")]
    return d


def _approver(closing_data) -> str:
    """Who approved the figures, by name. Empty for a private deal, or when there was nobody else to ask."""
    from apps.platform.identity.models import UserAccount

    given = services.uid(closing_data.get("approved_by"))
    found = UserAccount.objects.filter(id=given).select_related("person").first() if given else None
    return name_of(found) if found is not None else ""


def _closing(deal, acts, account) -> dict | None:
    if deal.status not in (S.CLOSING, S.CLOSED) or not deal.closing:
        return None
    c = deal.closing
    pos = money.position(deal)
    owed = closing.payouts(deal)
    return {"figures": c.get("figures"), "proposed_on": c.get("proposed_on"), "approved_by": _approver(c), "posted": pos.settled,
            "payouts": [{"partner_id": str(k), "owed": str(v), "paid": str(pos.paid.get(k, 0)), "left": str(max(v - pos.paid.get(k, 0), 0))} for k, v in owed.items()],
            "waiting_for": [money.name_of(p) for p in closing._asked_to_confirm(deal)] if not pos.settled else []}
