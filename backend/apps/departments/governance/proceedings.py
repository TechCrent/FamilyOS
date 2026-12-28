"""D14 proceedings: proposals and voting, resolutions, meetings and minutes,
conflicts of interest, elections, and stage 3 (weights, proxies, ranked
elections, disputes, succession).

Rules kept here (spec §25):
  - only current voting members of the deciding body vote (rule 2);
  - the decision rule and the electorate are frozen when voting opens and
    can't be changed while it runs (rule 8);
  - a decision is valid only if its quorum and threshold are met; eligible,
    participating, abstaining and valid votes are counted separately (rule 7);
  - secret ballots keep the choice apart from the voter; each voter gets a
    receipt to check their ballot was counted (§7.2);
  - a declared conflict with recusal removes the person from the electorate;
    a declaration is never a finding (rules 9-10);
  - a recorded decision isn't by itself legally binding (rule 18), and
    carrying it out stays with whoever is responsible (§8);
  - a tie is never broken by the system, and a title grants no platform permission.

Stage 3, and how the spec was read:
  - Weights are optional. They are an explicit list (member, positive weight)
    set before voting opens and copied into rule_snapshot. With no list, or
    when the vote is not opened as weighted, every vote weighs 1 and the
    tally is the same one-person-one-vote count as before. If a list exists
    and the vote is opened as weighted, every eligible voter needs a weight;
    a missing weight is not treated as 0, and that person cannot vote.
  - Quorum still counts people, not weight. §7.1 asks for the number of
    eligible voters, participating voters, abstentions and valid votes, and
    lists quorum separately from voting rights. Weighted approval totals
    (for, against, abstain, valid votes, and an absolute majority of the
    eligible weight) use the frozen weights. Unweighted proposals never
    take that path.
  - On a secret ballot the weight sits on the ballot with the choice. It is
    not stored on the voter row, and no response lists a voter beside a
    choice. Totals are aggregates only, so a unique weight cannot be joined
    back to a person from the API. Very small electorates can still reveal
    a choice from the totals; this stage does not add a finer leak.
  - A voting member may appoint one eligible voter as proxy, with a start
    and an end, only before voting opens. The appointment freezes with the
    rule. A person who has given their vote away cannot hold someone else's,
    and a person who holds a proxy cannot give their own vote away, so
    chains and cycles are rejected. The proxy casts the principal's one
    ballot, marked as proxy, and may still cast their own separate ballot.
    They cannot cast the principal's vote as a second vote of their own.
    If the proxy has already voted, the principal cannot vote personally.
    A proxy confers no platform permission. On an open ballot the public
    line says the choice was cast by proxy; it does not add a story about
    what the principal might have wanted.
  - Elections are plurality, or instant-runoff when the office has one seat.
    A ranked voter submits an ordered list of consenting nominees, with no
    duplicate. A secret ranking is stored on the ballot, not on the voter.
    A candidate wins with a strict majority of ballots that still name a
    remaining candidate. Exhausted ballots are counted apart and are not in
    that majority. A tie for the lead, or a tie for who to eliminate, stops
    the count: the outcome is tied, with no winner and no appointment.
    Certification and appointment stay on the existing path.
  - A voting member may dispute a declared proposal or a certified election.
    An administrator reviews it only if they are not the disputing member,
    not the chair of that body, not the person who declared or certified
    the result, and not a winning candidate. Status runs open, then under
    review, then upheld or dismissed. Upholding flags the result as disputed
    and not settled. It does not change the recorded status or the winners
    field, and it appoints nobody. Dismissal stores the reviewer's reason.
    The dispute text is not a finding of personal misconduct.
  - A succession plan is an ordered list of people for one office, with a
    recorded basis. Activating it appoints nobody and creates no hereditary
    right; a vacancy still needs the ordinary appointment basis. An
    incapacity note records a date and who wrote it. It is not a medical
    determination and it removes nobody. The plan text says the record is
    not by itself a legal act.
"""

from __future__ import annotations

import datetime
import hashlib
import math
import secrets

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.platform.authz.services import has_active_membership
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError

from .models import (
    Appointment,
    Ballot,
    BodyMembership,
    Candidate,
    ConflictDeclaration,
    Dispute,
    Election,
    ElectionBallot,
    ElectionVoteRecord,
    GovernanceBody,
    GovernanceEvent,
    IncapacityNote,
    Meeting,
    MeetingAttendance,
    MinutesVersion,
    Office,
    Proposal,
    Resolution,
    SuccessionPlan,
    SuccessionSuccessor,
    VoteProxy,
    VoteRecord,
    WeightedElectorate,
)
from .services import Ctx, _event, _require_admin, can_see_body, current_members, today

R = BodyMembership.Role
VOTING_ROLES = {R.CHAIR, R.DEPUTY, R.SECRETARY, R.VOTING}
RUNNING_ROLES = {R.CHAIR, R.DEPUTY, R.SECRETARY}
P = Proposal.Status
CHOICES = ("for", "against", "abstain")
NOT_BINDING = "A decision recorded here is not by itself a legally binding act."
EXTERNAL = ["in_app", "email", "push"]


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _accounts(people) -> list:
    out = []
    for person in people:
        account = getattr(person, "account", None)
        if account is not None:
            out.append(account)
    return out


def _notify(people, family_group, title, body="", obj=None):
    from apps.platform.notifications.services import create_notification

    for account in _accounts(people):
        create_notification(recipient=account, department="D14", family_group=family_group, title=title[:255], body=body,
                            locked_preview="Governance update", channels=EXTERNAL,
                            source_object_type=type(obj).__name__ if obj else "", source_object_id=str(obj.id) if obj else "")


def voters_of(body) -> list:
    return [m.person for m in current_members(body) if m.role in VOTING_ROLES]


def _role_in(person, body):
    return next((m.role for m in current_members(body) if m.person_id == person.id), None)


def can_run(ctx: Ctx, body: GovernanceBody) -> bool:
    """Chair, deputy or secretary of the body, or a governance administrator."""
    return ctx.member and (ctx.admin or _role_in(ctx.account.person, body) in RUNNING_ROLES)


def _require_run(ctx, body):
    if not can_run(ctx, body):
        raise PermissionDeniedError("Only the body's chair, deputy, secretary or a governance administrator can do this.")


def _require_see(ctx, body):
    if not can_see_body(ctx, body):
        raise PermissionDeniedError("Not found.")


def _reference(prefix, model):
    year = timezone.localdate().year
    n = model.objects.filter(reference__startswith=f"{prefix}-{year}-").count() + 1
    return f"{prefix}-{year}-{n:03d}"


# --- proposals ------------------------------------------------------------------------------


def create_proposal(*, account, body, data: dict, meeting=None) -> Proposal:
    ctx = Ctx(account, body.family_group)
    _require_see(ctx, body)
    if not (ctx.admin or _role_in(account.person, body)):
        raise PermissionDeniedError("Only members of this body (or a governance administrator) can bring a proposal to it.")
    if body.status != GovernanceBody.Status.ACTIVE:
        raise ValidationPlatformError("This body has been dissolved.")
    title, purpose, action = (data.get("title") or "").strip(), (data.get("purpose") or "").strip(), (data.get("proposed_action") or "").strip()
    if not title or not purpose or not action:
        raise ValidationPlatformError("A proposal needs a title, its purpose and the action proposed.")
    if meeting is not None and meeting.body_id != body.id:
        raise ValidationPlatformError("That meeting belongs to another body.")
    p = Proposal.objects.create(body=body, meeting=meeting, reference=_reference("PROP", Proposal), title=title[:255], purpose=purpose,
                                background=data.get("background") or "", proposed_action=action,
                                financial_implications=data.get("financial_implications") or "", risks=data.get("risks") or "",
                                proposer=account)
    _event(body.family_group, account, "Proposal", p, "created", f"Proposal {p.reference}: {p.title}")
    return p


def start_consultation(*, account, proposal) -> Proposal:
    ctx = Ctx(account, proposal.body.family_group)
    if proposal.proposer_id != account.id and not can_run(ctx, proposal.body):
        raise PermissionDeniedError("Only the proposer or the body's officers can do this.")
    if proposal.status != P.DRAFT:
        raise ValidationPlatformError("Only a draft can go out for consultation.")
    proposal.status = P.CONSULTATION
    proposal.save(update_fields=["status", "updated_at"])
    _event(proposal.body.family_group, account, "Proposal", proposal, "consultation", f"{proposal.reference} out for consultation")
    _notify(voters_of(proposal.body), proposal.body.family_group, f"For your comments: {proposal.title}", obj=proposal)
    return proposal


def declare_conflict(*, account, proposal, nature: str, recused: bool = True, person=None) -> ConflictDeclaration:
    """Declare your own interest; the body's officers can record one for someone
    else (e.g. raised at a meeting). Recusal takes effect only before voting
    opens - after that the electorate is frozen (rule 8)."""
    ctx = Ctx(account, proposal.body.family_group)
    _require_see(ctx, proposal.body)
    person = person or account.person
    if person.id != account.person_id and not can_run(ctx, proposal.body):
        raise PermissionDeniedError("You can declare your own interests; officers record declarations for others.")
    if not (nature or "").strip():
        raise ValidationPlatformError("Describe the interest.")
    if proposal.status not in (P.DRAFT, P.CONSULTATION):
        raise ValidationPlatformError("Declare interests before voting opens.")
    d, _ = ConflictDeclaration.objects.update_or_create(proposal=proposal, person=person,
                                                        defaults={"nature": nature.strip(), "recused": bool(recused), "declared_by": account})
    _event(proposal.body.family_group, account, "Proposal", proposal, "conflict_declared",
           f"Interest declared on {proposal.reference}" + (" (recused)" if recused else ""))
    return d


def _positive_weight(raw):
    if isinstance(raw, bool) or isinstance(raw, float):
        raise ValidationPlatformError("Each weight must be a positive whole number.")
    if isinstance(raw, str) and raw.isdigit():
        raw = int(raw)
    if not isinstance(raw, int) or raw < 1:
        raise ValidationPlatformError("Each weight must be a positive whole number.")
    return raw


def set_weights(*, account, proposal, weights) -> list:
    """Replace the explicit weights for a proposal that is not yet being voted on."""
    _require_run(Ctx(account, proposal.body.family_group), proposal.body)
    if proposal.status not in (P.DRAFT, P.CONSULTATION, P.DEFERRED):
        raise ValidationPlatformError("Set weights before voting opens. The rule is frozen once voting starts.")
    if not isinstance(weights, list):
        raise ValidationPlatformError("Give each voting member a weight.")
    voters = {str(person.id): person for person in voters_of(proposal.body)}
    cleaned = {}
    for row in weights:
        if not isinstance(row, dict):
            raise ValidationPlatformError("Each weight needs a person and a positive number.")
        pid = str(row.get("person_id") or "")
        if pid not in voters:
            raise ValidationPlatformError("Weights are only for this body's voting members.")
        if pid in cleaned:
            raise ValidationPlatformError("Each person has one weight.")
        cleaned[pid] = _positive_weight(row.get("weight"))
    with transaction.atomic():
        proposal.weights.all().delete()
        WeightedElectorate.objects.bulk_create(
            [WeightedElectorate(proposal=proposal, person=voters[pid], weight=weight) for pid, weight in cleaned.items()]
        )
    _event(proposal.body.family_group, account, "Proposal", proposal, "weights_set",
           f"Voting weights set on {proposal.reference}", {"people": len(cleaned)})
    return list(proposal.weights.all())


def appoint_proxy(*, account, proposal, proxy, starts_at, ends_at) -> VoteProxy:
    """The member appoints one eligible voter to cast their single ballot later.
    This grants no platform permission, and it cannot be done once voting is open."""
    ctx = Ctx(account, proposal.body.family_group)
    _require_see(ctx, proposal.body)
    if proposal.status not in (P.DRAFT, P.CONSULTATION, P.DEFERRED):
        raise ValidationPlatformError("Appoint a proxy before voting opens. The rule is frozen once voting starts.")
    if proxy is None:
        raise ValidationPlatformError("Choose a proxy.")
    principal = account.person
    if proxy.id == principal.id:
        raise ValidationPlatformError("You can't appoint yourself as your proxy.")
    voters = {person.id for person in voters_of(proposal.body)}
    if principal.id not in voters:
        raise PermissionDeniedError("Only a voting member can appoint a proxy.")
    if proxy.id not in voters:
        raise ValidationPlatformError("Your proxy must be an eligible voter on this body.")
    recused = set(proposal.conflicts.filter(recused=True).values_list("person_id", flat=True))
    if principal.id in recused or proxy.id in recused:
        raise ValidationPlatformError("Someone who has stepped aside can't give or hold a proxy.")
    if starts_at is None or ends_at is None or starts_at >= ends_at:
        raise ValidationPlatformError("Give a start and an end, with the start first.")
    # A person who has already given their vote away cannot hold this one,
    # and a person who already holds a vote cannot give their own away.
    if proposal.proxies.filter(principal=proxy).exists():
        raise ValidationPlatformError("That person has given their own vote away, so they can't vote for you as well.")
    if proposal.proxies.filter(proxy=principal).exists():
        raise ValidationPlatformError("You hold someone else's vote, so you can't give your own vote away.")
    row, _created = VoteProxy.objects.update_or_create(
        proposal=proposal, principal=principal,
        defaults={"proxy": proxy, "starts_at": starts_at, "ends_at": ends_at, "appointed_by": account},
    )
    _event(proposal.body.family_group, account, "Proposal", proposal, "proxy_appointed",
           f"A proxy was appointed on {proposal.reference}")
    return row


def _freeze_weights(proposal, electorate, weighted: bool):
    rows = list(proposal.weights.all())
    if not weighted or not rows:
        # No explicit weights: every vote weighs 1 and is counted as a person.
        return False, {}
    by_person = {str(row.person_id): int(row.weight) for row in rows}
    missing = [pid for pid in electorate if pid not in by_person]
    if missing:
        raise ValidationPlatformError(
            "Every eligible voter needs a weight before a weighted vote can open. A missing weight is not counted as zero."
        )
    if any(by_person[pid] < 1 for pid in electorate):
        raise ValidationPlatformError("Weights must be positive whole numbers.")
    return True, {pid: by_person[pid] for pid in electorate}


def _freeze_proxies(proposal, electorate):
    now = timezone.now()
    eligible = set(electorate)
    frozen = {}
    for row in proposal.proxies.all():
        if not (row.starts_at <= now <= row.ends_at):
            continue
        principal, holder = str(row.principal_id), str(row.proxy_id)
        if principal not in eligible or holder not in eligible or principal == holder:
            continue
        frozen[principal] = {"proxy_id": holder, "starts_at": row.starts_at.isoformat(), "ends_at": row.ends_at.isoformat()}
    if set(frozen) & {entry["proxy_id"] for entry in frozen.values()}:
        raise ValidationPlatformError("A proxy arrangement here would chain votes, so voting can't open on it.")
    return frozen


def open_voting(*, account, proposal, method: str, closes_at, quorum_percent: int = 50, secret_ballot: bool = False,
                abstentions_count_for_quorum: bool = True, weighted: bool = False) -> Proposal:
    ctx = Ctx(account, proposal.body.family_group)
    _require_run(ctx, proposal.body)
    if proposal.status not in (P.DRAFT, P.CONSULTATION, P.DEFERRED):
        raise ValidationPlatformError("Voting can only open on a proposal that hasn't been decided.")
    if method not in Proposal.Method.values:
        raise ValidationPlatformError("Choose how it's decided.")
    quorum_percent = int(quorum_percent)
    if not 1 <= quorum_percent <= 100:
        raise ValidationPlatformError("Quorum is a percentage from 1 to 100.")
    now = timezone.now()
    if closes_at is None or closes_at <= now or closes_at > now + datetime.timedelta(days=60):
        raise ValidationPlatformError("Voting closes at a future time within 60 days.")
    recused = set(proposal.conflicts.filter(recused=True).values_list("person_id", flat=True))
    electorate = [str(p.id) for p in voters_of(proposal.body) if p.id not in recused]
    if not electorate:
        raise ValidationPlatformError("Nobody is eligible to vote on this.")
    use_weights, frozen_weights = _freeze_weights(proposal, electorate, bool(weighted))
    frozen_proxies = _freeze_proxies(proposal, electorate)
    with transaction.atomic():
        proposal.method, proposal.quorum_percent, proposal.secret_ballot = method, quorum_percent, bool(secret_ballot)
        proposal.abstentions_count_for_quorum = bool(abstentions_count_for_quorum)
        proposal.closes_at, proposal.opened_at, proposal.status = closes_at, now, P.VOTING
        proposal.electorate = electorate
        proposal.rule_snapshot = {"method": method, "quorum_percent": quorum_percent, "secret_ballot": bool(secret_ballot),
                                  "abstentions_count_for_quorum": bool(abstentions_count_for_quorum),
                                  "closes_at": closes_at.isoformat(), "eligible": len(electorate), "recused": len(recused),
                                  "weighted": use_weights, "weights": frozen_weights, "proxies": frozen_proxies}
        proposal.save()
    _event(proposal.body.family_group, account, "Proposal", proposal, "voting_opened",
           f"Voting opened on {proposal.reference}: {proposal.get_method_display()}, quorum {quorum_percent}%", proposal.rule_snapshot)
    from apps.platform.identity.models import Person

    _notify(Person.objects.filter(id__in=electorate), proposal.body.family_group,
            f"Your vote is needed: {proposal.title}", f"Voting closes {closes_at:%d %b %Y %H:%M}.", proposal)
    return proposal


def _as_aware(value):
    from django.utils.dateparse import parse_datetime

    parsed = parse_datetime(str(value or ""))
    if parsed is None:
        return None
    if timezone.is_naive(parsed):
        return timezone.make_aware(parsed, datetime.timezone.utc)
    return parsed


def cast_vote(*, account, proposal, choice: str, principal_id=None) -> dict:
    """Returns {"receipt": ...} for secret ballots (shown once), else {}.

    principal_id, when set, means the caller is casting that person's one
    proxy ballot. It is not a second vote for the caller.
    """
    if choice not in CHOICES:
        raise ValidationPlatformError("Vote for, against, or abstain.")
    with transaction.atomic():
        proposal = Proposal.objects.select_for_update().get(pk=proposal.pk)
        if proposal.status != P.VOTING:
            raise ValidationPlatformError("Voting isn't open on this proposal.")
        if proposal.closes_at and proposal.closes_at <= timezone.now():
            raise ValidationPlatformError("Voting has closed.")
        via_proxy = principal_id not in (None, "")
        snap = proposal.rule_snapshot or {}
        if via_proxy:
            principal_id = str(principal_id)
            entry = (snap.get("proxies") or {}).get(principal_id)
            if not entry or entry.get("proxy_id") != str(account.person_id):
                raise PermissionDeniedError("You aren't their proxy for this vote.")
            start, end = _as_aware(entry.get("starts_at")), _as_aware(entry.get("ends_at"))
            now = timezone.now()
            if start is None or end is None or not (start <= now <= end):
                raise ValidationPlatformError("That proxy appointment isn't in force.")
            from apps.platform.identity.models import Person

            owner = Person.objects.filter(id=principal_id).first()
            if owner is None:
                raise ValidationPlatformError("That proxy appointment isn't in force.")
        else:
            owner = account.person
        if str(owner.id) not in proposal.electorate:
            raise PermissionDeniedError("You aren't eligible to vote on this.")
        if VoteRecord.objects.filter(proposal=proposal, person=owner).exists():
            if via_proxy:
                raise ValidationPlatformError("They've already voted. Votes are final.")
            raise ValidationPlatformError("You've already voted. Votes are final.")
        weight = 1
        if snap.get("weighted"):
            weights = snap.get("weights") or {}
            if str(owner.id) not in weights:
                raise ValidationPlatformError("You have no weight on this vote, so it can't be counted.")
            weight = int(weights[str(owner.id)])
            if weight < 1:
                raise ValidationPlatformError("You have no weight on this vote, so it can't be counted.")
        out = {}
        if proposal.secret_ballot:
            receipt = secrets.token_urlsafe(12)
            # Choice, weight and the proxy label stay on the ballot. The voter
            # row records only that this person has voted.
            VoteRecord.objects.create(proposal=proposal, person=owner)
            Ballot.objects.create(
                proposal=proposal, choice=choice, weight=weight, via_proxy=via_proxy,
                receipt_hash=_hash(f"{proposal.id}:{receipt}"),
            )
            out["receipt"] = receipt
        else:
            VoteRecord.objects.create(
                proposal=proposal, person=owner, choice=choice,
                weight=weight if snap.get("weighted") else 1, via_proxy=via_proxy,
            )
        if via_proxy:
            out["proxy"] = True
        everyone = VoteRecord.objects.filter(proposal=proposal).count() >= len(proposal.electorate)
    _event(proposal.body.family_group, account, "Proposal", proposal, "vote_cast", f"A vote was cast on {proposal.reference}")
    if everyone:
        close_voting(proposal=proposal)
    return out


def verify_ballot(*, proposal, receipt: str) -> dict:
    ballot = Ballot.objects.filter(proposal=proposal, receipt_hash=_hash(f"{proposal.id}:{receipt or ''}")).first()
    if ballot is None:
        return {"counted": False}
    out = {"counted": True, "choice": ballot.choice}
    if ballot.via_proxy:
        out["proxy"] = True
    if (proposal.rule_snapshot or {}).get("weighted"):
        out["weight"] = ballot.weight
    return out


def _tally_weighted(proposal, snap) -> dict:
    """Approval totals are weights. Quorum is still a count of people (§7.1)."""
    eligible = len(proposal.electorate)
    if proposal.secret_ballot:
        rows = list(proposal.ballots.values_list("choice", "weight"))
    else:
        rows = list(proposal.vote_records.values_list("choice", "weight"))

    def total(choice):
        return sum(int(w) for c, w in rows if c == choice)

    def heads(choice):
        return sum(1 for c, _w in rows if c == choice)

    f, a, ab = total("for"), total("against"), total("abstain")
    f_h, a_h, ab_h = heads("for"), heads("against"), heads("abstain")
    participating = f_h + a_h + ab_h
    quorum_base = participating if snap.get("abstentions_count_for_quorum", True) else f_h + a_h
    needed = math.ceil(eligible * snap.get("quorum_percent", 50) / 100)
    quorum_met = quorum_base >= needed and quorum_base > 0
    method = snap.get("method", Proposal.Method.SIMPLE)
    eligible_weight = sum(int(w) for w in (snap.get("weights") or {}).values())
    if method == Proposal.Method.SIMPLE:
        passed = f > a
    elif method == Proposal.Method.ABSOLUTE:
        passed = f > eligible_weight / 2
    elif method == Proposal.Method.TWO_THIRDS:
        passed = (f + a) > 0 and f * 3 >= 2 * (f + a)
    elif method == Proposal.Method.UNANIMOUS:
        passed = f > 0 and a == 0 and ab == 0
    else:
        passed = f > 0 and a == 0
    return {
        "eligible": eligible, "participating": participating, "for": f, "against": a, "abstain": ab,
        "valid_votes": f + a, "did_not_vote": eligible - participating, "quorum_needed": needed,
        "quorum_met": quorum_met, "threshold_met": passed,
        "tied": method == Proposal.Method.SIMPLE and f == a and f > 0, "method": method, "weighted": True,
        "for_people": f_h, "against_people": a_h, "abstain_people": ab_h, "eligible_weight": eligible_weight,
        "note": NOT_BINDING,
    }


def tally(proposal) -> dict:
    snap = proposal.rule_snapshot or {}
    if snap.get("weighted"):
        return _tally_weighted(proposal, snap)
    eligible = len(proposal.electorate)
    if proposal.secret_ballot:
        choices = list(proposal.ballots.values_list("choice", flat=True))
    else:
        choices = list(proposal.vote_records.values_list("choice", flat=True))
    f, a, ab = choices.count("for"), choices.count("against"), choices.count("abstain")
    participating = f + a + ab
    quorum_base = participating if snap.get("abstentions_count_for_quorum", True) else f + a
    needed = math.ceil(eligible * snap.get("quorum_percent", 50) / 100)
    quorum_met = quorum_base >= needed and quorum_base > 0
    method = snap.get("method", Proposal.Method.SIMPLE)
    if method == Proposal.Method.SIMPLE:
        passed = f > a
    elif method == Proposal.Method.ABSOLUTE:
        passed = f > eligible / 2
    elif method == Proposal.Method.TWO_THIRDS:
        passed = (f + a) > 0 and f * 3 >= 2 * (f + a)
    elif method == Proposal.Method.UNANIMOUS:
        passed = f > 0 and a == 0 and ab == 0
    else:  # consensus
        passed = f > 0 and a == 0
    return {"eligible": eligible, "participating": participating, "for": f, "against": a, "abstain": ab, "valid_votes": f + a,
            "did_not_vote": eligible - participating, "quorum_needed": needed, "quorum_met": quorum_met,
            "threshold_met": passed, "tied": method == Proposal.Method.SIMPLE and f == a and f > 0, "method": method,
            "note": NOT_BINDING}


def close_voting(*, proposal, actor=None) -> Proposal:
    with transaction.atomic():
        proposal = Proposal.objects.select_for_update().get(pk=proposal.pk)
        if proposal.status != P.VOTING:
            return proposal
        result = tally(proposal)
        proposal.result = result
        proposal.status = P.NO_QUORUM if not result["quorum_met"] else (P.APPROVED if result["threshold_met"] else P.REJECTED)
        proposal.decided_at = timezone.now()
        proposal.save(update_fields=["result", "status", "decided_at", "updated_at"])
        if proposal.status == P.APPROVED:
            Resolution.objects.create(proposal=proposal, reference=_reference("RES", Resolution), text=proposal.proposed_action,
                                      effective_on=timezone.localdate())
    _event(proposal.body.family_group, actor, "Proposal", proposal, "decided",
           f"{proposal.reference} {proposal.get_status_display().lower()}", result)
    _notify([m.person for m in current_members(proposal.body)], proposal.body.family_group,
            f"Decided: {proposal.title}, {proposal.get_status_display().lower()}",
            f"For {result['for']}, against {result['against']}, abstained {result['abstain']} of {result['eligible']} eligible.", proposal)
    return proposal


def close_due(now=None, family_group=None) -> int:
    now = now or timezone.now()
    n = 0
    proposals = Proposal.objects.filter(status=P.VOTING, closes_at__lte=now)
    elections = Election.objects.filter(status=Election.Status.VOTING, closes_at__lte=now)
    if family_group is not None:
        proposals = proposals.filter(body__family_group=family_group)
        elections = elections.filter(office__family_group=family_group)
    for p in proposals:
        close_voting(proposal=p)
        n += 1
    for e in elections:
        close_election(election=e)
        n += 1
    return n


def change_status(*, account, proposal, action: str, reason: str) -> Proposal:
    """withdraw (proposer, before a decision) | defer (officers, closes voting without a decision)."""
    ctx = Ctx(account, proposal.body.family_group)
    reason = (reason or "").strip()
    if not reason:
        raise ValidationPlatformError("Give a reason.")
    if action == "withdraw":
        if proposal.proposer_id != account.id:
            raise PermissionDeniedError("Only the proposer can withdraw it.")
        if proposal.status not in (P.DRAFT, P.CONSULTATION, P.DEFERRED):
            raise ValidationPlatformError("It can't be withdrawn once voting has opened.")
        proposal.status = P.WITHDRAWN
    elif action == "defer":
        _require_run(ctx, proposal.body)
        if proposal.status not in (P.CONSULTATION, P.VOTING):
            raise ValidationPlatformError("Only a proposal under consultation or voting can be deferred.")
        if proposal.status == P.VOTING and not ctx.admin:
            # Deferring an open vote discards the votes cast; a chair who is losing
            # mustn't be able to do that alone (review finding).
            raise PermissionDeniedError("Only a governance administrator can defer a vote that is already open.")
        if proposal.status == P.VOTING:
            # Votes cast are discarded with a record of how many there were; a new vote starts fresh.
            proposal.result = {"deferred_after_votes": proposal.vote_records.count()}
            proposal.vote_records.all().delete()
            proposal.ballots.all().delete()
        proposal.status = P.DEFERRED
    else:
        raise ValidationPlatformError("Unknown action.")
    proposal.status_reason = reason
    proposal.save()
    _event(proposal.body.family_group, account, "Proposal", proposal, action, f"{proposal.reference} {action}: {reason}")
    return proposal


def update_resolution(*, account, resolution, responsible=None, effective_on=None, review_on=None, implementation=None,
                      create_task=False) -> Resolution:
    body = resolution.proposal.body
    _require_run(Ctx(account, body.family_group), body)
    if responsible is not None:
        if not has_active_membership(person=responsible.person, family_group=body.family_group):
            raise ValidationPlatformError("The responsible person must be a family member.")
        resolution.responsible = responsible
    if effective_on:
        resolution.effective_on = effective_on
    if review_on is not None:
        resolution.review_on = review_on or None
    if implementation:
        if implementation not in Resolution.Implementation.values:
            raise ValidationPlatformError("Unknown implementation status.")
        resolution.implementation = implementation
    if create_task:
        if resolution.responsible is None:
            raise ValidationPlatformError("Name who is responsible before creating their task.")
        if resolution.task_id:
            raise ValidationPlatformError("A task already exists for this resolution.")
        from apps.departments.tasks.services import create_task as make_task

        task = make_task(account=account, family_group=body.family_group, title=f"Carry out {resolution.reference}: {resolution.proposal.title}"[:255],
                         description=resolution.text, assignee=resolution.responsible, due_date=resolution.review_on,
                         originating_department="D14", source_object_type="Resolution", source_object_id=str(resolution.id))
        resolution.task_id = task.id
    resolution.save()
    _event(body.family_group, account, "Resolution", resolution, "updated", f"{resolution.reference} updated")
    return resolution


# --- meetings ---------------------------------------------------------------------------------


WHOLE_FAMILY_WORDS = {"family", "whole family", "the whole family", "the family", "everyone", "everybody", "all"}


def whole_family(meeting) -> bool:
    """A meeting with no body is the whole family's: every active member is invited."""
    return meeting.body_id is None


def family_people(family_group) -> list:
    """Every active member of the family (the console is a virtual member and is not one of them)."""
    from apps.departments.families.models import FamilyMembership

    rows = FamilyMembership.objects.filter(family_group=family_group, status=FamilyMembership.MembershipStatus.ACTIVE,
                                           is_archived=False).select_related("person")
    return [r.person for r in rows]


def invited_people(meeting) -> list:
    """Who a meeting is for: the body's current members, or the whole family."""
    if whole_family(meeting):
        return family_people(meeting.family_group)
    return [x.person for x in current_members(meeting.body)]


def _is_console(account) -> bool:
    return bool(getattr(account, "is_console_holder", False))


def current_office_holder(ctx: Ctx) -> bool:
    """Holds an office right now (an appointment that is active and in term), not one that has ended."""
    if not ctx.member or ctx.account.person_id is None:
        return False
    d = today()
    return Appointment.objects.filter(
        office__family_group=ctx.family_group, person_id=ctx.account.person_id, status=Appointment.Status.ACTIVE,
        starts_on__lte=d, ended_on__isnull=True,
    ).filter(Q(ends_on__isnull=True) | Q(ends_on__gte=d)).exists()


def can_call_family_meeting(ctx: Ctx) -> bool:
    """Who may call a meeting of the whole family: the console, governance administrators and current office holders.
    Someone under 18 never can, whatever they hold; the console and administrators always can."""
    if not ctx.member:
        return False
    if _is_console(ctx.account) or ctx.admin:
        return True
    from apps.platform.authz.authority import is_minor

    if ctx.account.person_id is None or is_minor(ctx.account.person):
        return False
    return current_office_holder(ctx)


def can_run_meeting(ctx: Ctx, meeting) -> bool:
    """Minutes, attendance, agenda and cancelling. A body's meeting: its officers and administrators, as before.
    A whole-family meeting: whoever called it, governance administrators and the console."""
    if not whole_family(meeting):
        return can_run(ctx, meeting.body)
    if not ctx.member or meeting.family_group_id != ctx.family_group.id:
        return False
    return ctx.admin or _is_console(ctx.account) or meeting.created_by_id == ctx.account.id


def _require_run_meeting(ctx, meeting):
    if not can_run_meeting(ctx, meeting):
        if whole_family(meeting):
            raise PermissionDeniedError("Only whoever called this meeting or a governance administrator can do this.")
        raise PermissionDeniedError("Only the body's chair, deputy, secretary or a governance administrator can do this.")


def can_see_meeting(ctx: Ctx, meeting) -> bool:
    if whole_family(meeting):
        return ctx.member and meeting.family_group_id == ctx.family_group.id
    if not can_see_body(ctx, meeting.body):
        return False
    return not meeting.confidential or ctx.admin or meeting.body_id in ctx.my_bodies


def meetings_between(*, account, family_group, start, end) -> list:
    """Meetings starting from `start` to `end` (dates or moments; a date covers its whole day) that this account is
    invited to or may see, soonest first. Cancelled ones are left out.

    Scheduling a meeting makes NO calendar event: the proceedings stay here and the calendar reads them through this
    function, so a meeting never appears twice. Someone who is on no body still gets the whole-family meetings."""
    ctx = Ctx(account, family_group)
    if not ctx.member:
        return []
    if not isinstance(start, datetime.datetime):
        start = timezone.make_aware(datetime.datetime.combine(start, datetime.time.min))
    if not isinstance(end, datetime.datetime):
        end = timezone.make_aware(datetime.datetime.combine(end, datetime.time.max))
    rows = (Meeting.objects.filter(family_group=family_group, starts_at__gte=start, starts_at__lte=end)
            .exclude(status=Meeting.Status.CANCELLED).select_related("body", "family_group").order_by("starts_at"))
    return [m for m in rows if can_see_meeting(ctx, m)]


def _clean_agenda(agenda) -> list:
    return [str(a).strip()[:255] for a in (agenda or []) if str(a).strip()][:40]


def schedule_meeting(*, account, body, title, starts_at, kind="ordinary", location="", virtual_link="", agenda=None,
                     quorum_percent=50, confidential=False, family_group=None) -> Meeting:
    """A body's meeting (body given), or the whole family's (body None, family_group given)."""
    if body is None:
        return call_family_meeting(account=account, family_group=family_group, title=title, starts_at=starts_at, kind=kind,
                                   location=location, virtual_link=virtual_link, agenda=agenda)
    _require_run(Ctx(account, body.family_group), body)
    if not (title or "").strip():
        raise ValidationPlatformError("Give the meeting a title.")
    if kind not in Meeting.Kind.values:
        raise ValidationPlatformError("Unknown meeting type.")
    agenda = _clean_agenda(agenda)
    m = Meeting.objects.create(body=body, family_group=body.family_group, title=title.strip()[:255], kind=kind, starts_at=starts_at,
                               location=location[:500], virtual_link=virtual_link or "", agenda=agenda,
                               quorum_percent=int(quorum_percent), confidential=bool(confidential), created_by=account)
    _event(body.family_group, account, "Meeting", m, "scheduled", f"Meeting scheduled: {m.title}")
    _notify([x.person for x in current_members(body)], body.family_group, f"Meeting: {m.title} on {starts_at:%d %b %H:%M}", obj=m)
    return m


def call_family_meeting(*, account, family_group, title, starts_at, kind="ordinary", location="", virtual_link="", agenda=None) -> Meeting:
    ctx = Ctx(account, family_group)
    if not can_call_family_meeting(ctx):
        raise PermissionDeniedError("Only governance administrators and people who hold an office can call a meeting of the whole family.")
    if not (title or "").strip():
        raise ValidationPlatformError("Give the meeting a title.")
    if kind not in Meeting.Kind.values:
        raise ValidationPlatformError("Unknown meeting type.")
    m = Meeting.objects.create(body=None, family_group=family_group, title=title.strip()[:255], kind=kind, starts_at=starts_at,
                               location=(location or "")[:500], virtual_link=virtual_link or "", agenda=_clean_agenda(agenda),
                               quorum_percent=0, confidential=False, created_by=account)
    _event(family_group, account, "Meeting", m, "scheduled", f"Meeting of the whole family scheduled: {m.title}")
    _notify(family_people(family_group), family_group, f"Meeting: {m.title} on {starts_at:%d %b %H:%M}", obj=m)
    return m


def update_meeting(*, account, meeting, starts_at=None, location=None, virtual_link=None, agenda=None) -> Meeting:
    """Change the time, place, link or agenda of a meeting that hasn't happened. Everyone invited is told when the time
    or place changes; an agenda edit (add, reorder, remove: send the whole list) tells nobody."""
    _require_run_meeting(Ctx(account, meeting.family_group), meeting)
    if meeting.status != Meeting.Status.SCHEDULED or meeting.starts_at <= timezone.now():
        raise ValidationPlatformError("This meeting can no longer be changed.")
    if starts_at is not None and starts_at != meeting.starts_at and starts_at <= timezone.now():
        raise ValidationPlatformError("Choose a time that hasn't passed.")
    fields, moved = ["updated_at"], False
    if agenda is not None:
        meeting.agenda = _clean_agenda(agenda)
        fields.append("agenda")
    if starts_at is not None and starts_at != meeting.starts_at:
        meeting.starts_at, moved = starts_at, True
        fields.append("starts_at")
    for name, value, limit in (("location", location, 500), ("virtual_link", virtual_link, 200)):
        if value is not None and (value or "")[:limit] != getattr(meeting, name):
            setattr(meeting, name, (value or "")[:limit])
            fields.append(name)
            moved = True  # joining online, the link is the place
    if len(fields) == 1:
        return meeting
    meeting.save(update_fields=fields)
    _event(meeting.family_group, account, "Meeting", meeting, "updated", f"Meeting changed: {meeting.title}")
    if moved:
        _notify(invited_people(meeting), meeting.family_group, f"Changed: {meeting.title} on {meeting.starts_at:%d %b %H:%M}", obj=meeting)
    return meeting


def record_attendance(*, account, meeting, entries: list[dict]) -> dict:
    _require_run_meeting(Ctx(account, meeting.family_group), meeting)
    members = {str(p.id): p for p in invited_people(meeting)}
    for e in entries:
        pid, status = str(e.get("person_id")), e.get("status")
        if pid not in members:
            raise ValidationPlatformError("Attendance is recorded for the people invited.")
        if status not in MeetingAttendance.Status.values or status == MeetingAttendance.Status.COMING:
            raise ValidationPlatformError("Present, remote, apologies or absent.")
        MeetingAttendance.objects.update_or_create(meeting=meeting, person=members[pid], defaults={"status": status})
    return quorum_status(meeting)


def rsvp_meeting(*, account, meeting, coming: bool) -> MeetingAttendance:
    """Someone invited says whether they will come. Their own answer only, before the meeting starts; whoever runs it
    still records who was there."""
    if not can_rsvp(account, meeting):
        if meeting.status != Meeting.Status.SCHEDULED or meeting.starts_at <= timezone.now():
            raise ValidationPlatformError("This meeting is no longer open for answers.")
        raise PermissionDeniedError("Only the people invited can answer.")
    status = MeetingAttendance.Status.COMING if coming else MeetingAttendance.Status.APOLOGIES
    row, _ = MeetingAttendance.objects.update_or_create(meeting=meeting, person=account.person, defaults={"status": status})
    return row


def can_rsvp(account, meeting) -> bool:
    if account.person_id is None or meeting.status != Meeting.Status.SCHEDULED or meeting.starts_at <= timezone.now():
        return False
    if whole_family(meeting):
        return any(p.id == account.person_id for p in family_people(meeting.family_group))
    return any(x.person_id == account.person_id for x in current_members(meeting.body))


def quorum_status(meeting) -> dict:
    if whole_family(meeting):  # a family gathering has no quorum
        return {"voting_members": 0, "voting_present": 0, "needed": 0, "quorate": True}
    voters = {p.id for p in voters_of(meeting.body)}
    present = set(meeting.attendance.filter(status__in=["present", "remote"]).values_list("person_id", flat=True))
    voting_present = len(voters & present)
    needed = math.ceil(len(voters) * meeting.quorum_percent / 100)
    return {"voting_members": len(voters), "voting_present": voting_present, "needed": needed,
            "quorate": voting_present >= needed and voting_present > 0}


def save_minutes(*, account, meeting, text: str, note="") -> Meeting:
    _require_run_meeting(Ctx(account, meeting.family_group), meeting)
    if not (text or "").strip():
        raise ValidationPlatformError("The minutes are empty.")
    correcting = meeting.minutes_status == Meeting.MinutesStatus.APPROVED
    with transaction.atomic():
        MinutesVersion.objects.create(meeting=meeting, text=text, author=account,
                                      note=(note or ("Correction to approved minutes" if correcting else "Draft"))[:255])
        meeting.minutes, meeting.minutes_status, meeting.minutes_approved_by = text, Meeting.MinutesStatus.DRAFT, None
        if meeting.status == Meeting.Status.SCHEDULED and meeting.starts_at <= timezone.now():
            meeting.status = Meeting.Status.HELD
        meeting.save()
    _event(meeting.family_group, account, "Meeting", meeting, "minutes_saved",
           f"Minutes {'corrected' if correcting else 'drafted'}: {meeting.title}")
    return meeting


def approve_minutes(*, account, meeting) -> Meeting:
    _require_run_meeting(Ctx(account, meeting.family_group), meeting)
    if meeting.minutes_status != Meeting.MinutesStatus.DRAFT:
        raise ValidationPlatformError("There are no draft minutes to approve.")
    last = meeting.minutes_versions.order_by("-created_at").first()
    if last and last.author_id == account.id:
        raise PermissionDeniedError("Someone other than the person who wrote them must approve the minutes.")
    meeting.minutes_status, meeting.minutes_approved_by = Meeting.MinutesStatus.APPROVED, account
    meeting.save(update_fields=["minutes_status", "minutes_approved_by", "updated_at"])
    _event(meeting.family_group, account, "Meeting", meeting, "minutes_approved", f"Minutes approved: {meeting.title}")
    return meeting


def cancel_meeting(*, account, meeting, reason: str) -> Meeting:
    _require_run_meeting(Ctx(account, meeting.family_group), meeting)
    if not (reason or "").strip():
        raise ValidationPlatformError("Give a reason.")
    meeting.status = Meeting.Status.CANCELLED
    meeting.save(update_fields=["status", "updated_at"])
    _event(meeting.family_group, account, "Meeting", meeting, "cancelled", f"Meeting cancelled: {meeting.title} ({reason})")
    _notify(invited_people(meeting), meeting.family_group, f"Cancelled: {meeting.title}", reason, meeting)
    return meeting


# --- elections ----------------------------------------------------------------------------------


def _ranked_office(office, method):
    if method not in Election.Method.values:
        raise ValidationPlatformError("Choose plurality or a ranked ballot.")
    if method == Election.Method.RANKED and office.seats != 1:
        raise ValidationPlatformError("Ranked voting here is instant-runoff for one seat.")


def create_election(*, account, office: Office, electorate_body: GovernanceBody, secret_ballot=True, method="plurality") -> Election:
    ctx = Ctx(account, office.family_group)
    _require_admin(ctx)
    if office.status != Office.Status.ACTIVE:
        raise ValidationPlatformError("This office has been abolished.")
    if electorate_body.family_group_id != office.family_group_id or electorate_body.status != GovernanceBody.Status.ACTIVE:
        raise ValidationPlatformError("Choose an active body of this family as the electorate.")
    if office.elections.exclude(status__in=[Election.Status.CERTIFIED, Election.Status.CANCELLED]).exists():
        raise ValidationPlatformError("An election for this office is already under way.")
    _ranked_office(office, method)
    e = Election.objects.create(
        office=office, electorate_body=electorate_body, secret_ballot=bool(secret_ballot), method=method, created_by=account,
    )
    _event(office.family_group, account, "Election", e, "created", f"Election called for {office.title}")
    _notify(voters_of(electorate_body), office.family_group, f"Nominations open: {office.title}", obj=e)
    return e


def nominate(*, account, election, person, statement="") -> Candidate:
    ctx = Ctx(account, election.office.family_group)
    if election.status != Election.Status.NOMINATIONS:
        raise ValidationPlatformError("Nominations are closed.")
    if not (ctx.admin or account.person_id in {p.id for p in voters_of(election.electorate_body)}):
        raise PermissionDeniedError("Only voters in this election (or an administrator) can nominate.")
    if not has_active_membership(person=person, family_group=election.office.family_group):
        raise ValidationPlatformError("Nominees must be family members.")
    office = election.office
    if office.minimum_age is not None:
        from .services import _age_on

        age = _age_on(person, today())
        if age is None or age < office.minimum_age:
            raise ValidationPlatformError(f"This office needs someone at least {office.minimum_age}.")
    c, created = Candidate.objects.get_or_create(election=election, person=person,
                                                 defaults={"nominated_by": account, "statement": statement[:2000],
                                                           "accepted": True if person.id == account.person_id else None})
    if not created:
        raise ValidationPlatformError("They're already nominated.")
    if person.id != account.person_id:
        _notify([person], office.family_group, f"You've been nominated for {office.title}", "Accept or decline the nomination.", election)
    return c


def respond_nomination(*, account, candidate, accept: bool, statement="") -> Candidate:
    if candidate.person_id != account.person_id:
        raise PermissionDeniedError("Only the nominee can answer.")
    if candidate.election.status != Election.Status.NOMINATIONS:
        raise ValidationPlatformError("Nominations are closed.")
    candidate.accepted = bool(accept)
    if statement:
        candidate.statement = statement[:2000]
    candidate.save()
    return candidate


def open_election(*, account, election, closes_at, method=None) -> Election:
    _require_admin(Ctx(account, election.office.family_group))
    if election.status != Election.Status.NOMINATIONS:
        raise ValidationPlatformError("This election isn't taking nominations.")
    if method is not None:
        _ranked_office(election.office, method)
        election.method = method
    else:
        _ranked_office(election.office, election.method)
    if not election.candidates.filter(accepted=True).exists():
        raise ValidationPlatformError("No nominee has accepted yet.")
    now = timezone.now()
    if closes_at is None or closes_at <= now or closes_at > now + datetime.timedelta(days=60):
        raise ValidationPlatformError("Voting closes at a future time within 60 days.")
    election.electorate = [str(p.id) for p in voters_of(election.electorate_body)]
    if not election.electorate:
        raise ValidationPlatformError("The electorate body has no voting members.")
    election.candidates.exclude(accepted=True).delete()  # unanswered or declined nominations drop out
    election.status, election.closes_at = Election.Status.VOTING, closes_at
    election.save()
    _event(election.office.family_group, account, "Election", election, "opened", f"Voting opened for {election.office.title}")
    from apps.platform.identity.models import Person

    _notify(Person.objects.filter(id__in=election.electorate), election.office.family_group,
            f"Vote for {election.office.title}", f"Closes {closes_at:%d %b %H:%M}.", election)
    return election


def _clean_ranking(election, ranking) -> list[str]:
    if not isinstance(ranking, list) or not ranking:
        raise ValidationPlatformError("Rank the candidates in order, first preference first.")
    ids = [str(item) for item in ranking]
    if len(ids) != len(set(ids)):
        raise ValidationPlatformError("Rank each candidate at most once.")
    consenting = {str(c.id) for c in election.candidates.all()}
    if any(i not in consenting for i in ids):
        raise ValidationPlatformError("Rank only candidates who are standing.")
    return ids


def cast_election_vote(*, account, election, candidate=None, ranking=None) -> dict:
    with transaction.atomic():
        election = Election.objects.select_for_update().get(pk=election.pk)
        if election.status != Election.Status.VOTING or (election.closes_at and election.closes_at <= timezone.now()):
            raise ValidationPlatformError("Voting isn't open.")
        if str(account.person_id) not in election.electorate:
            raise PermissionDeniedError("You aren't a voter in this election.")
        ranking_ids = None
        if election.method == Election.Method.RANKED:
            ranking_ids = _clean_ranking(election, ranking)
        elif candidate is None or candidate.election_id != election.id:
            raise ValidationPlatformError("That isn't a candidate in this election.")
        if ElectionVoteRecord.objects.filter(election=election, person=account.person).exists():
            raise ValidationPlatformError("You've already voted. Votes are final.")
        out = {}
        if election.method == Election.Method.RANKED:
            if election.secret_ballot:
                receipt = secrets.token_urlsafe(12)
                ElectionVoteRecord.objects.create(election=election, person=account.person)
                ElectionBallot.objects.create(
                    election=election, ranking=ranking_ids, receipt_hash=_hash(f"{election.id}:{receipt}"),
                )
                out["receipt"] = receipt
            else:
                ElectionVoteRecord.objects.create(election=election, person=account.person, ranking=ranking_ids)
        elif election.secret_ballot:
            receipt = secrets.token_urlsafe(12)
            ElectionVoteRecord.objects.create(election=election, person=account.person)
            ElectionBallot.objects.create(election=election, candidate=candidate, receipt_hash=_hash(f"{election.id}:{receipt}"))
            out["receipt"] = receipt
        else:
            ElectionVoteRecord.objects.create(election=election, person=account.person, candidate=candidate)
        everyone = ElectionVoteRecord.objects.filter(election=election).count() >= len(election.electorate)
    if everyone:
        close_election(election=election)
    return out


def verify_election_ballot(*, election, receipt: str) -> dict:
    ballot = ElectionBallot.objects.filter(election=election, receipt_hash=_hash(f"{election.id}:{receipt or ''}")).first()
    if ballot is None:
        return {"counted": False}
    if election.method == Election.Method.RANKED:
        return {"counted": True, "ranking": list(ballot.ranking or [])}
    return {"counted": True, "candidate_id": str(ballot.candidate_id) if ballot.candidate_id else None}


def instant_runoff(ballots: list[list[str]], candidate_ids: list[str]) -> dict:
    """Instant-runoff for one seat.

    A candidate wins with a strict majority of ballots that still name a
    remaining candidate. Exhausted ballots are outside that majority.
    A tie for the lead, or a tie for the lowest first preference, stops
    the count. Nothing here picks a winner out of a tie.
    """
    remaining = set(candidate_ids)
    rounds = []
    if not remaining:
        return {"winners": [], "tie": True, "exhausted": len(ballots), "counts": {}, "rounds": []}
    while remaining:
        counts = {cid: 0 for cid in remaining}
        exhausted = 0
        active = 0
        for ranking in ballots:
            pick = next((c for c in ranking if c in remaining), None)
            if pick is None:
                exhausted += 1
            else:
                counts[pick] += 1
                active += 1
        ordered = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
        round_row = {"counts": {cid: n for cid, n in ordered}, "exhausted": exhausted, "eliminated": None}
        if active == 0:
            rounds.append(round_row)
            return {"winners": [], "tie": True, "exhausted": exhausted, "counts": counts, "rounds": rounds}
        top = ordered[0][1]
        leaders = [cid for cid, n in ordered if n == top]
        if len(leaders) == 1 and top * 2 > active:
            rounds.append(round_row)
            return {"winners": [leaders[0]], "tie": False, "exhausted": exhausted, "counts": counts, "rounds": rounds}
        low = ordered[-1][1]
        lowest = [cid for cid, n in ordered if n == low]
        if len(lowest) > 1:
            rounds.append(round_row)
            return {"winners": [], "tie": True, "exhausted": exhausted, "counts": counts, "rounds": rounds}
        eliminated = lowest[0]
        remaining.remove(eliminated)
        round_row["eliminated"] = eliminated
        rounds.append(round_row)
    return {"winners": [], "tie": True, "exhausted": len(ballots), "counts": {}, "rounds": rounds}


def _store_ranked_result(election):
    if election.secret_ballot:
        ballots = [list(b.ranking or []) for b in election.ballots.all()]
    else:
        ballots = [list(v.ranking or []) for v in election.vote_records.all()]
    candidates = list(election.candidates.select_related("person"))
    candidate_ids = [str(c.id) for c in candidates]
    names = {str(c.id): str(c.person) for c in candidates}
    outcome = instant_runoff(ballots, candidate_ids)
    latest = {cid: 0 for cid in candidate_ids}
    for rnd in outcome["rounds"]:
        for cid, n in rnd["counts"].items():
            latest[str(cid)] = int(n)
    ordered = sorted(latest.items(), key=lambda kv: -kv[1])
    tie = not outcome["winners"]
    election.result = {
        "method": Election.Method.RANKED, "eligible": len(election.electorate), "voted": election.vote_records.count(),
        "exhausted": outcome["exhausted"],
        "counts": [{"candidate": names.get(cid, cid), "candidate_id": cid, "votes": n} for cid, n in ordered],
        "rounds": outcome["rounds"], "winners": [] if tie else [str(cid) for cid in outcome["winners"]],
        "tie": tie, "seats": election.office.seats, "status": "tied" if tie else "elected",
        "note": "A tie is not decided here; it needs a decision under the family's election rules." if tie else NOT_BINDING,
    }
    election.status = Election.Status.CLOSED
    election.save()


def close_election(*, election) -> Election:
    with transaction.atomic():
        election = Election.objects.select_for_update().get(pk=election.pk)
        if election.status != Election.Status.VOTING:
            return election
        if election.method == Election.Method.RANKED:
            _store_ranked_result(election)
            election.refresh_from_db()
        else:
            _store_plurality_result(election)
    _event(election.office.family_group, None, "Election", election, "closed", f"Election closed for {election.office.title}", election.result)
    return election


def _store_plurality_result(election):
    counts = {c.id: 0 for c in election.candidates.all()}
    source = election.ballots.values_list("candidate_id", flat=True) if election.secret_ballot else \
        election.vote_records.values_list("candidate_id", flat=True)
    for cid in source:
        counts[cid] = counts.get(cid, 0) + 1
    ranked = sorted(counts.items(), key=lambda kv: -kv[1])
    seats = election.office.seats
    winners = [cid for cid, _ in ranked[:seats]]
    tie = len(ranked) > seats and ranked[seats - 1][1] == ranked[seats][1]
    names = {c.id: str(c.person) for c in election.candidates.select_related("person")}
    election.result = {"eligible": len(election.electorate), "voted": election.vote_records.count(),
                       "counts": [{"candidate": names[cid], "candidate_id": str(cid), "votes": n} for cid, n in ranked],
                       "winners": [] if tie else [str(cid) for cid in winners], "tie": tie, "seats": seats,
                       "note": "A tie for the last seat needs a decision under the family's election rules." if tie else NOT_BINDING}
    election.status = Election.Status.CLOSED
    election.save()


def certify_election(*, account, election) -> list:
    """An administrator who isn't a winner certifies; the winners are then
    appointed through the normal appointment rules."""
    from .services import appoint

    _require_admin(Ctx(account, election.office.family_group))
    if election.status != Election.Status.CLOSED:
        raise ValidationPlatformError("Close the election first.")
    if election.result.get("tie"):
        raise ValidationPlatformError("The result is tied; it needs a decision under the family's election rules first.")
    votes_by_candidate = {c["candidate_id"]: c["votes"] for c in election.result["counts"]}
    winners = list(Candidate.objects.filter(id__in=election.result.get("winners", [])).select_related("person"))
    if any(c.person_id == account.person_id for c in winners):
        raise PermissionDeniedError("A winning candidate can't certify their own election.")
    appointments = []
    with transaction.atomic():
        for c in winners:
            appointments.append(appoint(account=account, office=election.office, person=c.person,
                                        basis=f"Elected: {votes_by_candidate[str(c.id)]} of {election.result['voted']} votes cast "
                                              f"({election.result['eligible']} eligible), certified {timezone.localdate()}"))
        election.status, election.certified_by = Election.Status.CERTIFIED, account
        election.save()
    _event(election.office.family_group, account, "Election", election, "certified", f"Election certified for {election.office.title}")
    return appointments


# --- stage 3: disputes and succession ----------------------------------------------------------


def _with_disclaimer(body: str) -> str:
    body = (body or "").strip()
    if NOT_BINDING in body:
        return body
    return f"{body}\n\n{NOT_BINDING}"


def can_see_office(ctx: Ctx, office: Office) -> bool:
    if not ctx.member or office.family_group_id != ctx.family_group.id:
        return False
    if office.body_id:
        return can_see_body(ctx, office.body)
    return True


def _dispute_body(dispute):
    if dispute.proposal_id:
        return dispute.proposal.body
    return dispute.election.electorate_body


def _voting_member(account, body) -> bool:
    return _role_in(account.person, body) in VOTING_ROLES


def raise_dispute(*, account, reason: str, proposal=None, election=None) -> Dispute:
    """Open a dispute on a declared proposal or a certified election.
    The reason is the dispute. It is not a finding about anyone's conduct."""
    if (proposal is None) == (election is None):
        raise ValidationPlatformError("Dispute a declared proposal or a certified election.")
    body = proposal.body if proposal is not None else election.electorate_body
    _require_see(Ctx(account, body.family_group), body)
    if not _voting_member(account, body):
        raise PermissionDeniedError("Only a voting member of this body can dispute its decision.")
    reason = (reason or "").strip()
    if not reason:
        raise ValidationPlatformError("Say what is in dispute.")
    if proposal is not None and proposal.status not in (P.APPROVED, P.REJECTED, P.NO_QUORUM):
        raise ValidationPlatformError("Only a declared decision can be disputed.")
    if election is not None and election.status != Election.Status.CERTIFIED:
        raise ValidationPlatformError("Only a certified election can be disputed.")
    dispute = Dispute.objects.create(proposal=proposal, election=election, reason=reason, raised_by=account)
    _event(body.family_group, account, "Dispute", dispute, "opened", "A dispute was opened on the record")
    return dispute


def _declared_by(account, dispute) -> bool:
    if dispute.election_id:
        return dispute.election.certified_by_id == account.id
    return GovernanceEvent.objects.filter(
        object_type="Proposal", object_id=str(dispute.proposal_id), action="decided", actor_id=account.id,
    ).exists()


def review_block(account, dispute) -> str | None:
    """Why this account may not review the dispute, or None when they may."""
    body = _dispute_body(dispute)
    ctx = Ctx(account, body.family_group)
    if not ctx.admin:
        return "Only a governance administrator can review a dispute."
    if dispute.raised_by_id == account.id:
        return "You can't review a dispute you raised."
    if _role_in(account.person, body) == R.CHAIR:
        return "The chair of the body that declared this result can't review the dispute."
    if _declared_by(account, dispute):
        return "The person who declared this result can't review the dispute."
    if dispute.election_id:
        winner_ids = (dispute.election.result or {}).get("winners") or []
        if winner_ids and Candidate.objects.filter(id__in=winner_ids, person_id=account.person_id).exists():
            return "A winning candidate can't review this dispute."
    return None


def _mark_unsettled(record):
    """Flag the result. Do not change its status, its winners, or any appointment."""
    result = dict(record.result or {})
    result["disputed"] = True
    result["settled"] = False
    record.result = result
    record.outcome_disputed = True
    record.save(update_fields=["result", "outcome_disputed", "updated_at"])


def review_dispute(*, account, dispute, action: str, reason: str = "") -> Dispute:
    blocked = review_block(account, dispute)
    if blocked:
        raise PermissionDeniedError(blocked)
    reason = (reason or "").strip()
    with transaction.atomic():
        dispute = Dispute.objects.select_for_update().get(pk=dispute.pk)
        if action == "under_review":
            if dispute.status != Dispute.Status.OPEN:
                raise ValidationPlatformError("Only an open dispute can be taken under review.")
            dispute.status = Dispute.Status.UNDER_REVIEW
            dispute.reviewer = account
            dispute.save(update_fields=["status", "reviewer", "updated_at"])
        elif action == "uphold":
            if dispute.status != Dispute.Status.UNDER_REVIEW:
                raise ValidationPlatformError("Take the dispute under review before deciding it.")
            if dispute.reviewer_id != account.id:
                raise PermissionDeniedError("The administrator who has the dispute under review decides it.")
            dispute.status = Dispute.Status.UPHELD
            if reason:
                dispute.review_reason = reason
            dispute.save(update_fields=["status", "review_reason", "updated_at"])
            _mark_unsettled(dispute.proposal or dispute.election)
        elif action == "dismiss":
            if dispute.status != Dispute.Status.UNDER_REVIEW:
                raise ValidationPlatformError("Take the dispute under review before deciding it.")
            if dispute.reviewer_id != account.id:
                raise PermissionDeniedError("The administrator who has the dispute under review decides it.")
            if not reason:
                raise ValidationPlatformError("Record why the dispute is dismissed.")
            dispute.status = Dispute.Status.DISMISSED
            dispute.review_reason = reason
            dispute.save(update_fields=["status", "review_reason", "updated_at"])
        else:
            raise ValidationPlatformError("Unknown action.")
    body = _dispute_body(dispute)
    _event(body.family_group, account, "Dispute", dispute, action, f"Dispute {dispute.get_status_display().lower()}")
    return dispute


def _replace_successors(plan, successor_ids):
    from apps.platform.identity.models import Person

    if not isinstance(successor_ids, list):
        raise ValidationPlatformError("List the successors in order.")
    seen = []
    people = []
    for raw in successor_ids:
        pid = str(raw or "")
        if not pid or pid in seen:
            raise ValidationPlatformError("Name each successor once, in order.")
        seen.append(pid)
        person = Person.objects.filter(id=pid).first()
        if person is None or not has_active_membership(person=person, family_group=plan.office.family_group):
            raise ValidationPlatformError("Each successor must be an active member of this family.")
        people.append(person)
    with transaction.atomic():
        plan.successors.all().delete()
        SuccessionSuccessor.objects.bulk_create([
            SuccessionSuccessor(plan=plan, person=person, position=index) for index, person in enumerate(people, start=1)
        ])


def create_succession_plan(*, account, office, basis: str, successor_ids=None) -> SuccessionPlan:
    """Draft a plan. This does not appoint anyone and does not create a hereditary right."""
    _require_admin(Ctx(account, office.family_group))
    if office.status != Office.Status.ACTIVE:
        raise ValidationPlatformError("This office has been abolished.")
    basis = (basis or "").strip()
    if not basis:
        raise ValidationPlatformError("Record the basis for this plan.")
    plan = SuccessionPlan.objects.create(office=office, basis=basis, text=_with_disclaimer(basis), created_by=account)
    if successor_ids:
        _replace_successors(plan, successor_ids)
    _event(office.family_group, account, "SuccessionPlan", plan, "drafted",
           f"Succession plan drafted for {office.title}. Nobody was appointed.")
    return plan


def set_successors(*, account, plan, successor_ids) -> SuccessionPlan:
    _require_admin(Ctx(account, plan.office.family_group))
    if plan.status != SuccessionPlan.Status.DRAFT:
        raise ValidationPlatformError("Successors can be changed while the plan is still a draft.")
    _replace_successors(plan, successor_ids or [])
    return plan


def activate_succession_plan(*, account, plan) -> SuccessionPlan:
    """Mark the plan active. A vacancy still needs an ordinary appointment basis."""
    _require_admin(Ctx(account, plan.office.family_group))
    if plan.status != SuccessionPlan.Status.DRAFT:
        raise ValidationPlatformError("Only a draft plan can be activated.")
    if not plan.successors.exists():
        raise ValidationPlatformError("Name at least one successor. Activating the plan still doesn't appoint them.")
    with transaction.atomic():
        SuccessionPlan.objects.filter(office_id=plan.office_id, status=SuccessionPlan.Status.ACTIVE).exclude(pk=plan.pk).update(
            status=SuccessionPlan.Status.SUPERSEDED,
        )
        plan.status = SuccessionPlan.Status.ACTIVE
        plan.save(update_fields=["status", "updated_at"])
    _event(plan.office.family_group, account, "SuccessionPlan", plan, "activated",
           f"Succession plan activated for {plan.office.title}. Nobody was appointed.")
    return plan


def supersede_succession_plan(*, account, plan) -> SuccessionPlan:
    _require_admin(Ctx(account, plan.office.family_group))
    if plan.status != SuccessionPlan.Status.ACTIVE:
        raise ValidationPlatformError("Only an active plan can be superseded.")
    plan.status = SuccessionPlan.Status.SUPERSEDED
    plan.save(update_fields=["status", "updated_at"])
    _event(plan.office.family_group, account, "SuccessionPlan", plan, "superseded",
           f"Succession plan superseded for {plan.office.title}. Nobody was appointed or removed.")
    return plan


def record_incapacity(*, account, office, person, noted_on, note: str, kind: str) -> IncapacityNote:
    """Record the family's note. This is not a medical determination and removes nobody."""
    _require_admin(Ctx(account, office.family_group))
    if kind not in IncapacityNote.Kind.values:
        raise ValidationPlatformError(
            "Record a temporary absence, a specific responsibility, prolonged incapacity, or legally established incapacity. "
            "This is not a medical determination."
        )
    if person is None or not has_active_membership(person=person, family_group=office.family_group):
        raise ValidationPlatformError("The note has to be about a member of this family.")
    text = (note or "").strip()
    if not text:
        raise ValidationPlatformError("Write the note.")
    if noted_on is None:
        raise ValidationPlatformError("Give the date of the note.")
    row = IncapacityNote.objects.create(
        office=office, person=person, kind=kind, noted_on=noted_on, note=_with_disclaimer(text), recorded_by=account,
    )
    _event(office.family_group, account, "IncapacityNote", row, "recorded",
           f"Incapacity note recorded for {office.title}. Nobody was removed.")
    return row
