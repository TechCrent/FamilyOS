"""A household living in someone's private home.

The household's manager asks a PERSON, never a property, so nothing here (an answer, an error, how long it takes) says whether
that person owns a home. The asked person answers by choosing one of their own homes, and perhaps one part of it, or says no.
The people of the household then see "Your home" and nothing more unless they may see the property themselves: its name,
address, value and id stay with whoever may know it.

The ask shows in "Needs you" as an ordinary approval request (source "HomeAsk") that can only be answered from the ask's own
page, where the home is chosen."""

from __future__ import annotations

import datetime

from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.platform.audit.context import say
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError

from .models import HomeAsk, Household, HouseholdEvent, HouseholdProperty

S = HomeAsk.Status
LAPSE_DAYS = 14
PAGE = 10
MAX_NOTE = 500
NOT_FOUND = "Not found, or you don't have access to it."
OPEN_WORDS = "Open the request itself to answer it."


def _same(a, b) -> bool:
    from apps.surfaces.console import same_human

    return same_human(a, b)


def _name(account) -> str:
    from apps.platform.authz.audience import display_name

    return display_name(account)


def _log(household, actor, action, summary, detail=None):
    """Like services._log, but nothing about the home itself reaches the household's history or the family log. Whoever answers
    is left out too: their name beside "a home was linked" would say whose it is. The home's own history has it."""
    from apps.platform.audit.services import record_audit

    HouseholdEvent.objects.create(household=household, actor=actor, action=action, detail=detail or {})
    record_audit(department="D17", action=f"household.{action}", summary=summary, actor=actor, family_group=household.family_group,
                 object_type="Household", object_id=str(household.id))


def _text(value) -> str:
    return value.strip() if isinstance(value, str) else ""


def _tell(accounts, household, title, body="", ask=None, home=None) -> None:
    """`home`: the property, for the people who decide about it; they may have nothing to do with the household."""
    from apps.platform.notifications.models import Notification
    from apps.platform.notifications.services import create_notification

    seen = []
    for a in accounts:
        if a is None or not a.is_active or any(_same(a, b) for b in seen):
            continue
        seen.append(a)
        theirs = ask if ask is not None and a.id in (ask.asked_id, ask.asked_by_id) else None  # nobody else may open the request
        create_notification(recipient=a, department="D17", family_group=household.family_group, title=title[:255], body=body,
                            locked_preview="Household update", source_object_type="Property" if home else "HomeAsk" if theirs else "Household",
                            source_object_id=str(home.id if home else theirs.id if theirs else household.id), tag=Notification.Tag.APPROVALS if theirs else "")


# --- who may ask whom -------------------------------------------------------------------------------------------------------


def _is_console(account) -> bool:
    from apps.departments.places import people

    return people.is_console(account)


def _may_ask(view) -> bool:
    return view.can("manage_information")


def people_to_ask(household, account) -> list[dict]:
    """The adults of the family, whoever they are: the list says nothing about what any of them owns."""
    from apps.departments.places import people

    out = []
    for a in people.adults_of(household.family_group):
        if _same(a, account) or getattr(a, "is_console_holder", False):
            continue
        out.append({"username": a.username, "name": people.who(a)})
    return out


def _asked_account(household, username):
    from apps.departments.places import people
    from apps.platform.identity.models import UserAccount

    found = UserAccount.objects.filter(username=_text(username), is_active=True).select_related("person").first()
    if found is None or not people.adult_ok(found, household.family_group):
        raise ValidationPlatformError("Choose an adult member of the family.")
    return found


def ask(*, account, household, view, username, basis, note="") -> HomeAsk:
    if not _may_ask(view):
        raise PermissionDeniedError("Your household role doesn't include that.")
    if _is_console(account):
        raise PermissionDeniedError("The console can't ask for a household.")
    if household.status == Household.Status.ARCHIVED:
        raise ValidationPlatformError("This household is closed.")
    asked = _asked_account(household, username)
    if _same(asked, account):
        raise ValidationPlatformError("That is you. Link your own home from the household's page instead.")
    try:
        basis = HouseholdProperty.Basis(basis).value
    except ValueError as exc:
        raise ValidationPlatformError("Say on what basis the household would live there.") from exc
    note = _text(note)
    if len(note) > MAX_NOTE:
        raise ValidationPlatformError(f"Keep the note under {MAX_NOTE} letters.")
    with transaction.atomic():
        try:
            with transaction.atomic():
                made = HomeAsk.objects.create(household=household, asked=asked, asked_by=account, note=note, basis=basis)
        except IntegrityError as exc:
            raise ValidationPlatformError("You have already asked them. Wait for their answer.") from exc
        made.approval = _open_approval(made)
        made.save(update_fields=["approval", "updated_at"])
        _log(household, account, "home_asked", "A household asked someone to link a home")
        _tell([asked], household, f"{_name(account)} asks if the household “{household.name}” can live in a home of yours",
              "Open it to choose a home or say no.", made)
    say("A household asked someone to link a home")
    return made


def _open_approval(made):
    from apps.platform.approvals.models import ApprovalAssignment, ApprovalRequest

    req = ApprovalRequest.objects.create(
        family_group=made.household.family_group, department="D17", policy=None, policy_version=1,
        title=f"{made.household.name}: a home to live in"[:255], summary=made.note or "A household asks to live in a home of yours.",
        requester=made.asked_by, status=ApprovalRequest.Status.IN_REVIEW, source_object_type="HomeAsk", source_object_id=str(made.id),
        metadata={"submitted_at": timezone.now().isoformat(), "no_stand_in": True, "decisions": [], "answer_elsewhere": True, "private": True})
    ApprovalAssignment.objects.create(request=req, assignee=made.asked, assigned_by=made.asked_by, reason="Asked to link a home to a household")
    return req


def _settle_approval(made, status) -> None:
    from apps.platform.approvals.models import ApprovalRequest

    A = ApprovalRequest.Status
    if made.approval_id and made.approval.status in (A.SUBMITTED, A.IN_REVIEW, A.CLARIFICATION):
        made.approval.status = status
        made.approval.save(update_fields=["status", "updated_at"])


# --- the homes the asked person can offer -------------------------------------------------------------------------------------


def homes_of(account, family_group) -> list:
    """Private properties this person decides alone for: their own, or a child's they look after. Never one a caretaker minds,
    and never one on hold."""
    from apps.departments.places import handover
    from apps.departments.properties import privacy as pv
    from apps.departments.properties import services as ps
    from apps.departments.properties.models import Property

    out = []
    for prop in Property.objects.filter(family_group=family_group, is_archived=False).order_by("name"):
        if pv.is_private(prop) and ps.decides_alone(account, prop) in ("owner alone", "guardian alone") and not handover.frozen_state("property", prop):
            out.append(prop)
    return out


def _homes_view(account, family_group) -> list[dict]:
    out = []
    for prop in homes_of(account, family_group):
        parts = prop.components.filter(is_archived=False).order_by("name")[:200]
        out.append({"id": str(prop.id), "name": prop.name, "parts": [{"id": str(c.id), "name": c.name} for c in parts]})
    return out


# --- answering --------------------------------------------------------------------------------------------------------------


def _mine_to_answer(account, ask_id) -> HomeAsk:
    made = HomeAsk.objects.select_for_update(of=("self",)).select_related("household", "approval").filter(id=ask_id).first() if _uuid(ask_id) else None
    if made is None or made.asked_id != account.id:
        raise PermissionDeniedError(NOT_FOUND)
    return made


def _uuid(value) -> bool:
    import uuid

    try:
        uuid.UUID(str(value))
        return True
    except (ValueError, TypeError):
        return False


def _asker_still_may(made) -> bool:
    from .services import Ctx, view_of

    asker = made.asked_by
    if not asker.is_active or made.household.status == Household.Status.ARCHIVED:
        return False
    ctx = Ctx(asker, made.household.family_group)
    return bool(ctx.member) and view_of(ctx, made.household).can("manage_information")


def _must_be_open(made) -> None:
    if made.status == S.CLOSED:
        raise ValidationPlatformError("This request is closed.")
    if made.status != S.WAITING:
        raise ValidationPlatformError("This request has been answered already.")


def _close_if_over(account, ask_id) -> None:
    """Before an answer: close one whose asker may no longer ask. On its own, so the refusal that follows doesn't undo it."""
    with transaction.atomic():
        made = _mine_to_answer(account, ask_id)
        if made.status == S.WAITING and not _asker_still_may(made):
            _close(made, "You can no longer ask for this household.")


def accept(*, account, ask_id, property_id, component_id=None) -> HomeAsk:
    from apps.departments.properties import services as ps
    from apps.departments.properties.models import Property

    _close_if_over(account, ask_id)
    with transaction.atomic():
        made = _mine_to_answer(account, ask_id)
        _must_be_open(made)
        if _uuid(property_id):  # its owner, privacy and hold are read while nobody can change them
            Property.objects.select_for_update().filter(id=property_id).first()
        prop = next((p for p in homes_of(account, made.household.family_group) if str(p.id) == str(property_id)), None)
        if prop is None:
            raise ValidationPlatformError("Choose one of your homes.")
        part = None
        if component_id:
            part = prop.components.filter(id=component_id, is_archived=False).first() if _uuid(component_id) else None
            if part is None:
                raise ValidationPlatformError("Choose a part of that home.")
        household = made.household
        if household.properties.filter(property=prop, component=part, ended_on__isnull=True).exists():
            raise ValidationPlatformError("The household already lives there.")
        primary = not household.properties.filter(ended_on__isnull=True, is_primary=True).exists()
        link = HouseholdProperty.objects.create(household=household, property=prop, component=part, private_home=True, basis=made.basis,
                                                is_primary=primary, starts_on=timezone.localdate())
        made.status, made.answered_at, made.link = S.ACCEPTED, timezone.now(), link
        made.save(update_fields=["status", "answered_at", "link", "updated_at"])
        _settle_approval(made, "approved")
        ps._event(prop, account, "household_moved_in", f"{household.name} lives here" + (f", in {part.name}" if part else ""), audit=False)
        _log(household, None, "home_linked", "A private home was linked to the household")
        _tell([made.asked_by, *_managers(household)], household, "They said yes: the household has a home to live in", "", made)
    return made


def decline(*, account, ask_id, reason="") -> HomeAsk:
    _close_if_over(account, ask_id)
    with transaction.atomic():
        made = _mine_to_answer(account, ask_id)
        _must_be_open(made)
        made.status, made.answered_at, made.answer_note = S.DECLINED, timezone.now(), _text(reason)[:MAX_NOTE]
        made.save(update_fields=["status", "answered_at", "answer_note", "updated_at"])
        _settle_approval(made, "rejected")
        _log(made.household, None, "home_declined", "A request to link a home was turned down")
        _tell([made.asked_by], made.household, "They said no to the household's request", made.answer_note, made)
    return made


def withdraw(*, account, ask_id) -> HomeAsk:
    with transaction.atomic():
        made = HomeAsk.objects.select_for_update(of=("self",)).select_related("household", "approval").filter(id=ask_id).first() if _uuid(ask_id) else None
        if made is None or not _same(made.asked_by, account):
            raise PermissionDeniedError(NOT_FOUND)
        if made.status != S.WAITING:
            raise ValidationPlatformError("This request has been answered already.")
        made.status, made.answered_at = S.WITHDRAWN, timezone.now()
        made.save(update_fields=["status", "answered_at", "updated_at"])
        _settle_approval(made, "withdrawn")
        _log(made.household, account, "home_withdrawn", "A request to link a home was withdrawn")
    return made


def _close(made, why) -> None:
    made.status, made.answered_at, made.answer_note = S.CLOSED, timezone.now(), why[:MAX_NOTE]
    made.save(update_fields=["status", "answered_at", "answer_note", "updated_at"])
    _settle_approval(made, "closed")
    _log(made.household, None, "home_closed", "A request to link a home was closed")
    _tell([made.asked_by], made.household, "Your request for a home was closed", why, made)


def close_stale() -> dict:
    """Daily: a waiting request closes when its household is archived, the person who asked lost the power, or 14 days passed."""
    cutoff = timezone.now() - datetime.timedelta(days=LAPSE_DAYS)
    closed = 0
    for ask_id in list(HomeAsk.objects.filter(status=S.WAITING).values_list("id", flat=True)):
        closed += _close_one(ask_id, cutoff)
    return {"home_asks_closed": closed}


@transaction.atomic
def _close_one(ask_id, cutoff) -> int:
    """Read again and held, so an answer given at the same moment stands."""
    made = HomeAsk.objects.select_for_update(of=("self",)).select_related("household", "asked_by", "approval").filter(id=ask_id, status=S.WAITING).first()
    if made is None:
        return 0
    if made.household.status == Household.Status.ARCHIVED:
        why = "The household was closed."
    elif made.created_at < cutoff:
        why = f"No answer in {LAPSE_DAYS} days."
    elif not _asker_still_may(made):
        why = "You can no longer ask for this household."
    else:
        return 0
    _close(made, why)
    return 1


# --- the link ends ---------------------------------------------------------------------------------------------------------


def _managers(household) -> list:
    from .services import active_roles

    out = []
    for role in household.roles.filter(revoked_at__isnull=True).select_related("account"):
        if "manage_information" in (role.powers or []) and active_roles(household, role.account).exists():
            out.append(role.account)
    return out


def link_ended(*, household, link, actor, by_owner) -> None:
    """Moved out of a private home: the other side is told. The ask that made the link is over."""
    made = HomeAsk.objects.filter(link=link).select_related("asked", "asked_by", "household").first()
    if made is not None and made.status == S.ACCEPTED:
        made.status = S.ENDED
        made.save(update_fields=["status", "updated_at"])
    if by_owner:
        asker = [made.asked_by] if made is not None and _asker_still_may(made) else []
        _tell([*asker, *_managers(household)], household, f"The household “{household.name}” has moved out of the home", "The owner ended it.", made)
    else:
        from apps.departments.properties import privacy as pv
        from apps.departments.properties import services as ps

        owner = pv.owner_of(link.property)
        owners = [getattr(owner, "account", None)] if owner is not None else []
        # Whoever said yes hears it only while the home is still theirs to decide about.
        said_yes = [made.asked] if made is not None and ps.decides_alone(made.asked, link.property) else []
        _tell([*said_yes, *owners], household, f"The household “{household.name}” has moved out of your home", "", home=link.property)


def parts_hold(prop, ids) -> list[str]:
    """For properties.parts: a part a household lives in can't be moved or closed."""
    live = HouseholdProperty.objects.filter(property=prop, ended_on__isnull=True, component__isnull=False).exclude(household__status="archived")
    if ids is None:
        return []  # the whole property is already held by place.blockers
    return ["A household lives there. Mark them as moved out first."] if live.filter(component_id__in=list(ids)).exists() else []


# --- showing them -----------------------------------------------------------------------------------------------------------


def _row(made, account) -> dict:
    mine_to_answer = made.asked_id == account.id
    return {
        "id": str(made.id), "household_id": str(made.household_id), "household": made.household.name, "status": made.status,
        "status_label": made.get_status_display(), "basis": made.basis, "basis_label": HouseholdProperty.Basis(made.basis).label,
        "note": made.note if mine_to_answer or _same(made.asked_by, account) else "", "asked_by": _name(made.asked_by), "asked": _name(made.asked) if _same(made.asked_by, account) else None,
        "created_at": made.created_at, "answered_at": made.answered_at,
        "answer_note": made.answer_note if _same(made.asked_by, account) else "",
        "can_answer": mine_to_answer and made.status == S.WAITING,
        "can_withdraw": _same(made.asked_by, account) and made.status == S.WAITING,
    }


def detail(*, account, ask_id) -> dict:
    made = HomeAsk.objects.select_related("household", "asked", "asked_by").filter(id=ask_id).first() if _uuid(ask_id) else None
    if made is None or not (made.asked_id == account.id or _same(made.asked_by, account)):
        raise PermissionDeniedError(NOT_FOUND)
    out = _row(made, account)
    out["homes"] = _homes_view(account, made.household.family_group) if out["can_answer"] else []
    return out


def mine(*, account, page=1) -> dict:
    """Asks waiting for this person's answer, then the rest, ten a page."""
    qs = HomeAsk.objects.filter(asked=account).select_related("household", "asked", "asked_by")
    return _paged(qs, account, page)


def for_household(*, household, view, account, page=1) -> dict:
    if not _may_ask(view):
        raise PermissionDeniedError("Your household role doesn't include that.")
    out = _paged(household.home_asks.select_related("household", "asked", "asked_by"), account, page)
    out["can_ask"] = household.status != Household.Status.ARCHIVED and not _is_console(account)  # the console sees the state, never asks
    out["people"] = people_to_ask(household, account) if out["can_ask"] else []
    out["bases"] = [{"value": v, "label": label} for v, label in HouseholdProperty.Basis.choices]
    return out


def _paged(qs, account, page) -> dict:
    try:
        page = max(int(page), 1)
    except (TypeError, ValueError):
        page = 1
    total = qs.count()
    rows = qs.order_by("-created_at")[(page - 1) * PAGE:page * PAGE]
    return {"results": [_row(m, account) for m in rows], "page": page, "pages": max((total + PAGE - 1) // PAGE, 1), "count": total}


def summary_for_household(household, view, account) -> dict | None:
    """What the household's detail carries for its managers; None for everyone else."""
    if not _may_ask(view) or household.status == Household.Status.ARCHIVED:
        return None
    return {"can_ask": not _is_console(account), "home_asks": for_household(household=household, view=view, account=account)["results"]}


def is_private_home(link) -> bool:
    """Someone's private home: linked as one, or made private since."""
    from apps.departments.properties import privacy as pv

    return link.private_home or pv.is_private(link.property)


def property_entry(link, view, viewer) -> dict:
    """One linked property as the household page shows it. A private home gives its name and id only to those who may see it."""
    from apps.departments.properties import services as ps

    from .views import _property_name

    private = is_private_home(link)
    base = {"id": str(link.id), "basis": link.basis, "is_primary": link.is_primary, "starts_on": link.starts_on, "private_home": private,
            "component_id": None, "part": None}
    if not private:
        return {"property_id": str(link.property_id), "name": _property_name(link.property, viewer), **base}
    from apps.departments.places import people

    sees = viewer is not None and not people.is_console(viewer) and "basic" in ps.actions_for(viewer, link.property)
    if sees:
        return {"property_id": str(link.property_id), "name": link.property.name, **base,
                "component_id": str(link.component_id) if link.component_id else None, "part": link.component.name if link.component_id else None}
    lives_there = view.membership is not None and view.level != "limited"
    return {"property_id": None, "name": "Your home" if lives_there else "A private home", **base}
