"""A private business or property whose owner died, left the family or is seriously ill.

Modelled on vault/succession.py. The place freezes. After a death or leaving, 72 hours pass (so a mistake can be corrected), then
it is offered to the first named successor who still qualifies (living, an adult, an active member, not seriously ill), 14 days
each, then the next. With nobody left, the console and one other adult choose together. A serious illness makes the successor a
caretaker instead: day-to-day only, ended when the owner recovers. A temporary suspension only freezes. A corrected death, a
recovery or a return cancels it and gives the place back. The place's own private book goes with it.

What other modules call: `frozen_state`, `caretaker_of`, `blocks`. The daily job is `advance()`: nothing else schedules it."""

from __future__ import annotations

import datetime

from django.db import transaction
from django.utils import timezone

from apps.platform.audit.services import record_audit
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError

from . import registry, successors
from .models import Handover

H = Handover.Status
C = Handover.Cause
OPEN = (H.WAITING, H.OFFERED, H.CHOOSING, H.CARETAKER)
WAIT_HOURS = 72
OFFER_DAYS = 14

CAUSE_LABELS = {C.DEATH: "Its owner has died", C.LEFT: "Its owner has left the family", C.ILLNESS: "Its owner is seriously ill",
                C.SUSPENDED: "Its owner is suspended for now"}
# A caretaker runs the place day to day. These are never theirs.
CARETAKER_NEVER = {"delete", "sell", "share", "share_change", "set_owner", "new_owner", "to_family", "to_private", "make_family", "make_private",
                   "claim", "successor", "choose_private", "choose_family"}
LOOKING = {"view", "read"}


# --- what the rest of the app asks ------------------------------------------------------------------------------------


def open_for(kind_name, record_id) -> Handover | None:
    return Handover.objects.filter(target_type=kind_name, target_id=record_id, status__in=OPEN).select_related("to_person").first()


def _open_of(kind_name, record) -> Handover | None:
    """Its own handover; a property a business owns follows that business, so it is frozen or looked after with it."""
    h = open_for(kind_name, record.id)
    business_id = getattr(record, "business_id", None) if kind_name == "property" else None
    if h is None and business_id and getattr(record, "ownership", "") == "business":
        h = open_for("business", business_id)
    return h


def frozen_state(kind_name, record) -> dict | None:
    """{"cause_label", "caretaker_name"} while the place is frozen or looked after, else None."""
    h = _open_of(kind_name, record)
    if h is None:
        return None
    caretaker = h.to_person if h.status == H.CARETAKER else None
    return {"cause_label": CAUSE_LABELS[h.cause], "caretaker_name": successors.name_of(caretaker) if caretaker else None}


def caretaker_of(kind_name, record):
    """The caretaker's account while one looks after the place, else None."""
    h = _open_of(kind_name, record)
    if h is None or h.status != H.CARETAKER or h.to_person_id is None:
        return None
    return successors.account_of(h.to_person)


def hold_of(kind_name, record, account) -> str | None:
    """How a handover changes what this account may do: "hold" (look only, for everybody), "caretaker" (they run it day to day),
    "looked_after" (someone else does), or None when nothing is going on."""
    h = _open_of(kind_name, record)
    if h is None:
        return None
    if h.status != H.CARETAKER:
        return "hold"
    mine = account is not None and h.to_person_id == getattr(account, "person_id", None) and not getattr(account, "is_console_holder", False)
    return "caretaker" if mine else "looked_after"


def blocks(kind_name, record, action) -> str | None:
    """A plain sentence when `action` may not happen now, else None. Frozen: nothing but looking. Looked after: day-to-day only."""
    return _refusal(_open_of(kind_name, record), action, kind_name)


def _refusal(h, action, kind_name="") -> str | None:
    if h is None or action in LOOKING:
        return None
    label = _label(kind_name or h.target_type)
    if h.status == H.CARETAKER:
        if action in CARETAKER_NEVER:
            return f"Whoever looks after this {label} can run it day to day, but can't sell, share, delete or give it a new owner."
        return None
    return f"This {label} is on hold while things are settled. Nothing can be changed for now."


def _label(kind_name) -> str:
    try:
        return registry.kind_of(kind_name).label
    except ValidationPlatformError:
        return "place"


def _place_book(entity) -> bool:
    """A book made for a business or property. The owner's general personal book is never frozen or handed over with a place."""
    return entity.entity_type in ("business", "property")


def _book_ids(record) -> set:
    """The books that go with a place: its own and those of the properties a business owns."""
    from apps.departments.finance.place_ownership import books_of

    return {b.id for b in books_of(record)}


def book_state(entity):
    """The open handover of the place whose own book this is, or None. Used by finance, so a frozen place's money is frozen too."""
    if entity is None or getattr(entity, "id", None) is None or not _place_book(entity):
        return None
    registry.load()
    for h in Handover.objects.filter(family_group_id=entity.family_group_id, status__in=OPEN).select_related("to_person"):
        record = _find(h)
        if record is not None and entity.id in _book_ids(record):
            return h
    return None


def book_blocks(entity, action) -> str | None:
    h = book_state(entity)
    return _refusal(h, action, h.target_type) if h is not None else None


def book_caretaker(entity):
    h = book_state(entity)
    return successors.account_of(h.to_person) if h is not None and h.status == H.CARETAKER and h.to_person_id else None


# --- small helpers ----------------------------------------------------------------------------------------------------


def _find(h: Handover):
    try:
        return registry.kind_of(h.target_type).find(h.family_group, h.target_id)
    except ValidationPlatformError:
        return None


def _tell(person, title, body, h, *, account=None):
    from apps.platform.notifications.models import Notification
    from apps.platform.notifications.services import create_notification

    account = account or (successors.account_of(person) if person is not None else None)
    if account is None:
        return
    create_notification(recipient=account, department="D06", family_group=h.family_group, title=title[:255], body=body, priority="high",
                        locked_preview="Family update", source_object_type="Handover", source_object_id=str(h.id), tag=Notification.Tag.FAMILY)


def _log(h, action, summary, actor=None):
    # Private: what the audit shows to others never names the place.
    record_audit(department="D06", action=f"handover.{action}", summary=summary[:255], actor=actor, family_group=h.family_group,
                 object_type="Handover", object_id=str(h.id))


def _state(h) -> dict:
    """passed_over holds a list of person ids; while choosing it also holds each chooser's pick, as {"passed": [...], "picks": {...}}."""
    raw = h.passed_over
    if isinstance(raw, dict):
        return {"passed": list(raw.get("passed", [])), "picks": dict(raw.get("picks", {}))}
    return {"passed": list(raw or []), "picks": {}}


def _save_state(h, state) -> None:
    h.passed_over = state["passed"] if not state["picks"] else {"passed": state["passed"], "picks": state["picks"]}


def console_account(family_group=None, *, owner=None):
    """The console, when it can act: its holder is alive, well and not the owner this is about."""
    from apps.departments.families.life_status import is_unavailable
    from apps.platform.identity.models import UserAccount
    from apps.surfaces.console import steward_of

    console = UserAccount.objects.filter(is_console_holder=True, is_active=True).order_by("created_at").first()
    if console is None:
        return None
    steward = steward_of(console)
    if steward is not None and (is_unavailable(steward) or (owner is not None and steward.id == owner.id)):
        return None
    return console


# --- starting and ending ----------------------------------------------------------------------------------------------


def places_of(family_group, person):
    return successors.private_places_of(family_group, person)


@transaction.atomic
def begin(family_group, person, cause, actor=None) -> list[Handover]:
    """Freeze every private place this person owns. Safe to call again: a place already on its way keeps its handover, and a
    suspension or illness that turns into a death or leaving is carried on as that."""
    now = timezone.now()
    made = []
    for kind_name, record in places_of(family_group, person):
        h = Handover.objects.select_for_update().filter(target_type=kind_name, target_id=record.id, status__in=OPEN).first()
        if h is not None:
            if cause in (C.DEATH, C.LEFT) and h.cause in (C.ILLNESS, C.SUSPENDED):
                h.cause, h.status, h.starts_at, h.offered_to, h.offer_ends_at, h.to_person = cause, H.WAITING, now + datetime.timedelta(hours=WAIT_HOURS), None, None, None
                h.passed_over = []
                h.save()
                _log(h, "changed", f"A {h.get_cause_display().lower()} handover began")
                made.append(h)
            continue
        starts = now + datetime.timedelta(hours=WAIT_HOURS) if cause in (C.DEATH, C.LEFT) else now
        h = Handover.objects.create(family_group=family_group, target_type=kind_name, target_id=record.id, target_name=record.name[:255],
                                    from_person=person, cause=cause, status=H.WAITING, starts_at=starts)
        _log(h, "started", f"A {h.get_cause_display().lower()} handover began", actor)
        made.append(h)
        if cause == C.ILLNESS:
            _progress(h)
    return made


@transaction.atomic
def end(family_group, person, causes=None, actor=None) -> int:
    """The death was a mistake, they recovered or they are back: stop the handover, and give back what had already moved."""
    n = 0
    qs = Handover.objects.select_for_update().filter(family_group=family_group, from_person=person)
    qs = qs.filter(cause__in=causes) if causes else qs
    for h in qs.filter(status__in=[*OPEN, H.DONE]):
        if h.status == H.DONE:
            # Only a death recorded by mistake is undone. Someone who left and comes back later doesn't take it from its new owner.
            if h.cause != C.DEATH or not _give_back(h, actor):
                continue
        h.status, h.closed_at = H.CANCELLED, timezone.now()
        h.save(update_fields=["status", "closed_at", "updated_at"])
        _log(h, "cancelled", "A handover was called off", actor)
        for who in (h.offered_to, h.to_person):
            if who is not None and who.id != person.id:
                _tell(who, "A handover was called off", f"{successors.name_of(person)}'s record was corrected, so nothing changes hands.", h)
        n += 1
    return n


def _give_back(h, actor) -> bool:
    """A place already handed over goes back, when it still belongs to the person it was handed to."""
    kind = registry.kind_of(h.target_type)
    record = kind.find(h.family_group, h.target_id)
    if record is None or h.to_person_id is None:
        return False
    owner = kind.owner_person(record)
    if owner is None or owner.id != h.to_person_id:
        return False
    kind.set_owner(record, h.from_person, actor)
    _move_book(record, h.family_group, h.to_person, h.from_person)
    successors.forget_place(h.family_group, h.target_type, h.target_id)
    return True


def on_life_status(report, actor=None) -> None:
    """Called when a death, an illness or a correction is confirmed (families/life_status.py)."""
    fg, person, kind = report.family_group, report.person, report.kind
    if kind == "deceased":
        begin(fg, person, C.DEATH, actor)
    elif kind == "incapacitated":
        begin(fg, person, C.ILLNESS, actor)
    elif kind == "alive":
        end(fg, person, [C.DEATH, C.LEFT], actor)
    elif kind == "recovered":
        end(fg, person, [C.ILLNESS], actor)


def on_membership(family_group, person, old, new, actor=None) -> None:
    """Called when someone's membership changes (families/services.move_membership). Dying is handled by the life status."""
    from apps.departments.families.models import FamilyMembership

    MS = FamilyMembership.MembershipStatus
    if new == MS.SUSPENDED:
        begin(family_group, person, C.SUSPENDED, actor)
    elif new in (MS.INACTIVE, MS.ARCHIVED):
        begin(family_group, person, C.LEFT, actor)
    elif new == MS.DECEASED:
        begin(family_group, person, C.DEATH, actor)
    elif new == MS.ACTIVE and old in (MS.INACTIVE, MS.SUSPENDED, MS.ARCHIVED, MS.DECEASED):
        end(family_group, person, [C.LEFT, C.SUSPENDED, C.DEATH] if old == MS.DECEASED else [C.LEFT, C.SUSPENDED], actor)


# --- offering ---------------------------------------------------------------------------------------------------------


def _line(h) -> list:
    rows, _ = successors.line_for(h.from_person, h.family_group, h.target_type, h.target_id)
    return rows


def _progress(h) -> None:
    """Offer to the next successor who still qualifies; with none, hand the choice to the console and another adult."""
    state = _state(h)
    now = timezone.now()
    for row in _line(h):
        who = row.person
        if str(who.id) in state["passed"] or row.answer == successors.A.NO or who.id == h.from_person_id:
            continue
        if not successors.eligible(who, h.family_group):
            state["passed"].append(str(who.id))
            continue
        h.status, h.offered_to, h.offer_ends_at, h.to_person = H.OFFERED, who, now + datetime.timedelta(days=OFFER_DAYS), None
        _save_state(h, state)
        h.save()
        what = "look after" if h.cause == C.ILLNESS else "take over"
        _tell(who, f"{successors.name_of(h.from_person)} asks you to {what} {h.target_name}",
              f"Open your handovers within {OFFER_DAYS} days to accept. If you don't want it, say no and it goes to the next person.", h)
        _log(h, "offered", "A place was offered to a successor")
        return
    _save_state(h, state)
    h.offered_to, h.offer_ends_at = None, None
    _to_choosing(h)


def _to_choosing(h) -> None:
    if console_account(h.family_group, owner=h.from_person) is None:
        h.status = H.WAITING  # the console's holder is the one concerned: wait for the new one
        h.save()
        return
    if h.status != H.CHOOSING:
        h.status = H.CHOOSING
        h.save()
        for a in _choosers(h):
            _tell(None, "A private place needs someone to take it over",
                  f"{successors.name_of(h.from_person)} named nobody who can take it. The console and one other adult choose together.", h, account=a)
        _log(h, "choosing", "The console and an adult must choose who takes over")
    else:
        h.save()


def _adult_voices(h) -> list:
    """Adults who can be the second voice: eligible, not the owner, and not the person who holds the console."""
    from apps.departments.families.models import FamilyMembership
    from apps.platform.identity.models import Person
    from apps.surfaces.console import same_human

    console = console_account(h.family_group, owner=h.from_person)
    ids = FamilyMembership.objects.filter(family_group=h.family_group, status=FamilyMembership.MembershipStatus.ACTIVE,
                                          is_archived=False).values_list("person_id", flat=True)
    out = []
    for p in Person.objects.filter(id__in=ids).exclude(id=h.from_person_id):
        a = successors.account_of(p)
        if a is not None and successors.eligible(p, h.family_group) and not (console is not None and same_human(a, console)):
            out.append(a)
    return out


def _choosers(h) -> list:
    console = console_account(h.family_group, owner=h.from_person)
    return ([console] if console is not None else []) + _adult_voices(h)


def _complete(h, person, actor) -> None:
    """The place is theirs now, with its book. Called with the handover already closed, so the new owner is not blocked."""
    kind = registry.kind_of(h.target_type)
    record = kind.find(h.family_group, h.target_id)
    h.status, h.to_person, h.closed_at, h.offered_to, h.offer_ends_at = H.DONE, person, timezone.now(), None, None
    h.save()
    if record is None:
        return
    kind.set_owner(record, person, actor)
    _move_book(record, h.family_group, h.from_person, person)
    successors.forget_place(h.family_group, h.target_type, h.target_id)
    _log(h, "done", "A place was handed over", actor)
    _tell(h.from_person, "Your place was handed over", f"{h.target_name} now belongs to {successors.name_of(person)}.", h)


def _move_book(record, family_group, old, new) -> None:
    """The place's own private book moves with it: owned by `old`, it becomes `new`'s, and its access follows."""
    from apps.departments.finance.models import FinancialAccessGrant, FinancialEntity

    new_account = successors.account_of(new)
    old_account = successors.account_of(old)
    for entity in FinancialEntity.all_objects.filter(id__in=_book_ids(record), family_group=family_group, owner_person=old):
        entity.owner_person = new
        entity.save(update_fields=["owner_person", "updated_at"])
        if old_account is not None and new_account is not None:
            FinancialAccessGrant.objects.filter(entity=entity, account=old_account, is_archived=False).update(is_archived=True)
        _let_go(entity, new)


def _let_go(entity, new) -> None:
    """Private deals of the old owner that ran from this book no longer use it: they choose a book again (deals/services.needs_book)."""
    from apps.departments.deals.models import Deal, DealMove

    deals = Deal.objects.filter(entity=entity, ownership="private").exclude(owner_person=new)
    DealMove.objects.filter(deal__in=deals, status=DealMove.Status.WAITING).update(status=DealMove.Status.WITHDRAWN)
    for deal in deals:
        deal.entity = deal.account = None
        deal.save(update_fields=["entity", "account", "updated_at"])


# --- the person answering ---------------------------------------------------------------------------------------------


def _mine(account, handover_id, status) -> Handover:
    h = Handover.objects.select_for_update().filter(id=handover_id if successors._is_uuid(handover_id) else None, status=status).first()
    if h is None or h.offered_to_id != getattr(account, "person_id", None):
        raise PermissionDeniedError("Not found.")
    return h


@transaction.atomic
def accept(*, account, handover_id) -> Handover:
    h = _mine(account, handover_id, H.OFFERED)
    if not successors.eligible(account.person, h.family_group):
        raise ValidationPlatformError("You can't take this on now.")
    if h.cause == C.ILLNESS:
        h.status, h.to_person, h.offered_to, h.offer_ends_at = H.CARETAKER, account.person, None, None
        h.save()
        _log(h, "caretaker", "A caretaker accepted", account)
        _tell(h.from_person, "Someone is looking after your place", f"{successors.name_of(account.person)} will run it day to day.", h)
    else:
        _complete(h, account.person, account)
    return h


@transaction.atomic
def decline(*, account, handover_id) -> Handover:
    h = _mine(account, handover_id, H.OFFERED)
    state = _state(h)
    state["passed"].append(str(h.offered_to_id))
    _save_state(h, state)
    h.offered_to, h.offer_ends_at = None, None
    _progress(h)
    return h


@transaction.atomic
def choose(*, account, handover_id, person_id) -> Handover:
    """The console and one other adult each name the same person. Until they agree, nothing moves."""
    from apps.platform.identity.models import Person
    from apps.surfaces.console import is_console_office, same_human

    h = Handover.objects.select_for_update().filter(id=handover_id if successors._is_uuid(handover_id) else None, status=H.CHOOSING).first()
    if h is None:
        raise PermissionDeniedError("Not found.")
    console = console_account(h.family_group, owner=h.from_person)
    voices = _adult_voices(h)
    if is_console_office(account) and console is not None and account.id == console.id:
        side = "console"
    elif any(a.id == account.id for a in voices):
        side = "adult"
    else:
        raise PermissionDeniedError("Not found.")
    pick = Person.objects.filter(id=person_id).first() if successors._is_uuid(person_id) else None
    if pick is None or pick.id == h.from_person_id or not successors.eligible(pick, h.family_group):
        raise ValidationPlatformError("Choose a living adult in the family who uses the app.")
    state = _state(h)
    if state["picks"].get("adult_by") not in {str(a.id) for a in voices}:  # they left, or now hold the console
        state["picks"].pop("adult", None)
    if console is None or state["picks"].get("console_by") != str(console.id):
        state["picks"].pop("console", None)
    state["picks"][side] = str(pick.id)
    state["picks"][f"{side}_by"] = str(account.id)
    both = state["picks"].get("console") and state["picks"].get("adult")
    alone = side == "console" and not voices  # a small family: no other adult is left to choose with
    if alone or both and state["picks"]["console"] == state["picks"]["adult"]:
        who = Person.objects.get(id=state["picks"]["console"])
        by = state["picks"].get("adult_by")
        if any(same_human(a, console) for a in voices if str(a.id) == by):  # never one person as both
            raise ValidationPlatformError("The console and the other adult have to be two different people.")
        state["picks"] = {}
        _save_state(h, state)
        if h.cause == C.ILLNESS:
            h.status, h.to_person = H.CARETAKER, who
            h.save()
            _tell(who, "You now look after a place", "Run it day to day. You can't sell, share, delete or give it a new owner.", h)
        else:
            _complete(h, who, account)
        return h
    _save_state(h, state)
    h.save()
    others = [console, *voices] if side == "adult" else voices
    for a in others:
        if a.id != account.id:
            _tell(None, "A choice was made for a private place", "Open your handovers to agree on the same person or choose another.", h, account=a)
    return h


# --- reading ----------------------------------------------------------------------------------------------------------


def concerns(account, h) -> bool:
    """May this account open a notice about this handover: its owner, whoever it is offered to or went to, and who chooses."""
    pid = getattr(account, "person_id", None)
    if pid is not None and pid in (h.from_person_id, h.offered_to_id, h.to_person_id):
        return True
    return h.status == H.CHOOSING and any(a.id == account.id for a in _choosers(h))


def serialize(h: Handover, account) -> dict:
    mine = h.offered_to_id == getattr(account, "person_id", None) or (h.status == H.CARETAKER and h.to_person_id == getattr(account, "person_id", None))
    choosing = h.status == H.CHOOSING and any(c.id == account.id for c in _choosers(h))
    picks = _state(h)["picks"] if choosing else {}
    side = "console" if getattr(account, "is_console_holder", False) else "adult"
    return {"id": str(h.id), "target_type": h.target_type, "name": h.target_name if mine else f"A private {_label(h.target_type)}",
            "label": _label(h.target_type), "cause": h.cause, "cause_label": CAUSE_LABELS[h.cause], "status": h.status,
            "status_label": h.get_status_display(), "from": successors.name_of(h.from_person), "offer_ends_at": h.offer_ends_at,
            "caretaker": h.cause == C.ILLNESS,
            "choices": successors.candidates(h.from_person, h.family_group) if choosing else [],
            "my_choice": picks.get(side) if choosing else None,
            "can_accept": h.status == H.OFFERED and mine, "can_choose": choosing}


def for_account(*, account, family_group) -> list[dict]:
    person_id = getattr(account, "person_id", None)
    rows = []
    for h in Handover.objects.filter(family_group=family_group, status__in=OPEN).select_related("from_person", "offered_to", "to_person"):
        if h.offered_to_id == person_id and h.status == H.OFFERED or h.status == H.CARETAKER and h.to_person_id == person_id \
                or h.status == H.CHOOSING and any(c.id == account.id for c in _choosers(h)):
            rows.append(serialize(h, account))
    return rows


# --- every day --------------------------------------------------------------------------------------------------------


def advance(now=None) -> int:
    """The one daily job: end waiting periods, let unanswered offers pass on, replace a caretaker who can no longer do it, and give
    a young person at 18 what their guardian held. Safe to run again and again."""
    now = now or timezone.now()
    moved = 0
    for h in Handover.objects.filter(status=H.WAITING, starts_at__lte=now).exclude(cause=C.SUSPENDED).select_related("from_person", "family_group"):
        with transaction.atomic():
            h = Handover.objects.select_for_update().get(pk=h.pk)
            if h.status == H.WAITING:
                _progress(h)
                moved += h.status != H.WAITING
    for h in Handover.objects.filter(status=H.OFFERED, offer_ends_at__lte=now).select_related("from_person", "offered_to"):
        with transaction.atomic():
            h = Handover.objects.select_for_update().get(pk=h.pk)
            if h.status == H.OFFERED and h.offer_ends_at and h.offer_ends_at <= now:
                state = _state(h)
                state["passed"].append(str(h.offered_to_id))
                _save_state(h, state)
                h.offered_to, h.offer_ends_at = None, None
                _progress(h)
                moved += 1
    for h in Handover.objects.filter(status=H.CARETAKER).select_related("from_person", "to_person"):
        if h.to_person is not None and not successors.eligible(h.to_person, h.family_group):
            with transaction.atomic():
                h = Handover.objects.select_for_update().get(pk=h.pk)
                if h.status != H.CARETAKER or h.to_person is None or successors.eligible(h.to_person, h.family_group):
                    continue  # the owner recovered, or it changed hands, a moment ago
                state = _state(h)
                state["passed"].append(str(h.to_person_id))
                _save_state(h, state)
                h.to_person, h.status = None, H.WAITING
                _progress(h)
                moved += 1
    moved += hand_to_adults()
    return moved


def _businesses_to_adults() -> int:
    """A guardian who registered a child's business ran it as its owner. At 18 the young person takes that place themselves."""
    from apps.departments.businesses.models import Business, BusinessMember
    from apps.departments.businesses.services import _event, active_members
    from apps.platform.authz.authority import is_minor

    n = 0
    owner_role = BusinessMember.Role.OWNER
    for b in Business.objects.filter(ownership="private", owner_person__isnull=False, is_archived=False).select_related("owner_person"):
        account = successors.account_of(b.owner_person)
        if account is None or is_minor(b.owner_person):
            continue
        # Once, and only where a guardian set it up: an adult who later gives the running of it to someone else is left alone.
        if b.proposed_by_id == account.id or b.events.filter(action="came_of_age").exists():
            continue
        runners = active_members(b).filter(role=owner_role)
        if runners.filter(account=account).exists():  # they run it already: people they added themselves stay
            continue
        others = list(runners)
        if not others:
            continue
        with transaction.atomic():
            BusinessMember.objects.update_or_create(business=b, account=account, ended_at=None, defaults={"role": owner_role})
            for m in others:
                m.ended_at, m.end_reason = timezone.now(), "Its owner is now an adult and runs it"
                m.save(update_fields=["ended_at", "end_reason", "updated_at"])
            _event(b, account, "came_of_age", "Its owner is now an adult and runs it.")
        n += 1
    return n


def hand_to_adults() -> int:
    """At 18 what a guardian held for a young person's private places passes to them: running it, the requests and deleted items."""
    from apps.platform.authz.authority import is_minor

    from .models import PlaceRequest

    n = 0
    for r in PlaceRequest.objects.filter(private=True).exclude(status__in=[PlaceRequest.Status.ERASED, PlaceRequest.Status.KEPT]).select_related("requester"):
        try:
            kind = registry.kind_of(r.target_type)
            record = kind.find(r.family_group, r.target_id, deleted=True)
        except ValidationPlatformError:
            continue
        owner = kind.owner_person(record) if record is not None else None
        if owner is None or is_minor(owner) or (r.requester is not None and r.requester.person_id == owner.id):
            continue
        account = successors.account_of(owner)
        if account is not None:
            r.requester = account
            r.save(update_fields=["requester", "updated_at"])
            n += 1
    from apps.departments.finance import coming_of_age

    return n + _businesses_to_adults() + coming_of_age.pass_to_adults()
