"""What a deal's money comes to, worked out from its live moves, and how a result is shared. No posting here.

Words used throughout:
- put in: money a side gave to the deal. Ours comes from our account; a partner's is money the deal got from them.
- cost: what we paid for the deal from our account. It is shared like the money put in: it lowers the profit, and we get it
  back first, before profit is shared.
- money back: what the deal brought in, all of it, capital included.
- profit = money back - everything put in - costs. A negative profit is a loss.

Worked example: ours 12,000 and a partner's 6,000 in, 24,000 back, shared equally: profit 6,000, so 3,000 each. We get
12,000 + 3,000 = 15,000, they get 6,000 + 3,000 = 9,000, and our income is 3,000.
Pennies that don't divide go to whoever has the biggest left-over part; a tie goes to the partner listed first, ours last."""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import ROUND_DOWN, Decimal

from apps.platform.common.exceptions import ValidationPlatformError

from .models import Deal, DealMove, DealPartner

ZERO = Decimal("0")
CENT = Decimal("0.01")
K = DealMove.Kind


def live_moves(deal):
    """Moves that count: recorded, not undone, and not themselves an undo."""
    return deal.moves.filter(status=DealMove.Status.RECORDED, undone_by__isnull=True).exclude(kind=K.REVERSE)


def ours_row(deal) -> DealPartner:
    return deal.partners.get(ours=True)


@dataclass
class Position:
    """What the live moves add up to."""

    ours_in: Decimal = ZERO
    costs: Decimal = ZERO
    back: Decimal = ZERO
    put_in: dict = field(default_factory=dict)  # partner id -> what they put in (not ours)
    paid: dict = field(default_factory=dict)  # partner id -> shares paid out so far
    settled: bool = False

    @property
    def partners_in(self) -> Decimal:
        return sum(self.put_in.values(), ZERO)

    @property
    def capital(self) -> Decimal:
        """Everything the deal got from its sides, our costs included."""
        return self.ours_in + self.costs + self.partners_in

    @property
    def in_progress(self) -> Decimal:
        """The "Deals in progress" balance: what is in the deal, less what came back. Negative when more came back than went in."""
        return self.capital - self.back


def position(deal) -> Position:
    pos = Position()
    for m in live_moves(deal).select_related("partner"):
        if m.kind == K.SETTLE:
            pos.settled = True
        elif m.kind == K.COST:
            pos.costs += m.amount
        elif m.kind == K.MONEY_BACK:
            pos.back += m.amount
        elif m.kind == K.PUT_IN:
            if m.partner is None or m.partner.ours:
                pos.ours_in += m.amount
            else:
                pos.put_in[m.partner_id] = pos.put_in.get(m.partner_id, ZERO) + m.amount
        elif m.kind == K.SHARE_PAID and m.partner is not None:
            pos.paid[m.partner_id] = pos.paid.get(m.partner_id, ZERO) + m.amount
    return pos


def refresh_put_in(deal) -> None:
    """Keep each side's `put_in` equal to its live moves (ours includes the costs we paid)."""
    pos = position(deal)
    for p in deal.partners.all():
        total = (pos.ours_in + pos.costs) if p.ours else pos.put_in.get(p.id, ZERO)
        if p.put_in != total:
            p.put_in = total
            p.save(update_fields=["put_in", "updated_at"])


# --- sharing ------------------------------------------------------------------------------------------------------------


def split_amount(total: Decimal, weights: list[Decimal], caps: list[Decimal | None] | None = None) -> list[Decimal]:
    """Share `total` (>= 0) in the ratio of `weights`, to the penny: the pieces add up to exactly `total`.
    A piece never goes above its cap (what a side can lose is what it put in); what a cap cuts off is shared among the rest."""
    n = len(weights)
    caps = caps or [None] * n
    out = [ZERO] * n
    free = list(range(n))
    left = total
    while left > 0 and free:
        part = _largest_remainder(left, [weights[i] for i in free])
        over = [i for j, i in enumerate(free) if caps[i] is not None and out[i] + part[j] > caps[i]]
        if not over:
            for j, i in enumerate(free):
                out[i] += part[j]
            return out
        for i in over:  # these are full: fix them at their cap and share the rest again
            left -= caps[i] - out[i]
            out[i] = caps[i]
            free.remove(i)
    if left > 0:
        raise ValidationPlatformError("That can't be shared out.")
    return out


def _largest_remainder(total: Decimal, weights: list[Decimal]) -> list[Decimal]:
    cents = int((total / CENT).to_integral_value())
    whole = sum(weights, ZERO)
    if whole <= 0:
        weights, whole = [Decimal(1)] * len(weights), Decimal(len(weights))
    exact = [Decimal(cents) * w / whole for w in weights]
    base = [int(x.to_integral_value(rounding=ROUND_DOWN)) for x in exact]
    spare = cents - sum(base)
    order = sorted(range(len(weights)), key=lambda i: (-(exact[i] - base[i]), i))
    for i in order[:spare]:
        base[i] += 1
    return [Decimal(b) * CENT for b in base]


def _weights(deal, sides: list[DealPartner], kind: str, pos: Position) -> list[Decimal]:
    if kind == Deal.Split.EQUAL:
        return [Decimal(1)] * len(sides)
    if kind == Deal.Split.AGREED:
        return [s.percent or ZERO for s in sides]
    return [(pos.ours_in + pos.costs) if s.ours else pos.put_in.get(s.id, ZERO) for s in sides]


def check_agreed(deal, kind: str) -> None:
    if kind != Deal.Split.AGREED:
        return
    sides = list(deal.partners.all())
    if any(s.percent is None for s in sides) or sum((s.percent for s in sides), ZERO) != 100:
        raise ValidationPlatformError("The agreed percentages must be given for everyone and add up to 100.")


def figures(deal) -> dict:
    """The result if the deal closed now, for each side: put in, share of the profit or loss, and what they get back."""
    pos = position(deal)
    sides = sorted(deal.partners.all(), key=lambda p: (p.ours, p.created_at))  # ours last: it gets a tied penny last
    profit = pos.back - pos.capital
    rows = []
    if deal.holder == "partner":
        sides = [s for s in sides if s.ours]
    stakes = [(pos.ours_in + pos.costs) if s.ours else pos.put_in.get(s.id, ZERO) for s in sides]
    if profit >= 0:
        shares = split_amount(profit, _weights(deal, sides, deal.profit_split, pos))
    else:
        shares = [-x for x in split_amount(-profit, _weights(deal, sides, deal.loss_split, pos), caps=stakes)]
    for s, stake, share in zip(sides, stakes, shares):
        rows.append({"partner_id": str(s.id), "name": name_of(s), "ours": s.ours, "put_in": str(stake), "share": str(share),
                     "gets": str(stake + share)})
    return {"money_back": str(pos.back), "put_in_total": str(pos.capital), "profit": str(profit), "currency": deal.currency, "sides": rows,
            "income": str(next((Decimal(r["share"]) for r in rows if r["ours"]), ZERO))}


def name_of(partner: DealPartner) -> str:
    if partner.person_id is not None:
        return partner.person.display_name
    return partner.name or ("The family" if partner.ours else "A partner")
