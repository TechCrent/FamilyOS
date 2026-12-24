"""D14 Stage 1 services.

Who may do what:
  - d14.governance.administer: set up bodies, memberships, offices,
    appointments and instruments, and draft versions.
  - d14.instruments.approve: approve or reject proposed instrument versions.
    For constitutions, charters and bylaws the approver must not be the
    version's author (§6.2 independence).
  - an office holder: resign, and delegate the office's named delegable powers.
Holding an office or body seat grants none of these permissions (rule 3).

Who may see what (§18): bodies marked "family" (and their offices, holders
and in-force instruments) are visible to every active member. "Restricted"
ones are visible only to the body's current members and governance
administrators. Drafts and proposals are visible to administrators,
approvers, their author and the responsible body's members.
"""

from __future__ import annotations

import calendar
import datetime

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.platform.audit.services import record_audit
from apps.platform.authz.authority import grant_delegation, has_delegated_authority, revoke_delegation
from apps.platform.authz.services import has_active_membership, has_permission
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError

from .models import (
    Appointment,
    BodyMembership,
    GovernanceBody,
    GovernanceEvent,
    Instrument,
    InstrumentVersion,
    Office,
    OfficeDelegation,
    Visibility,
)

PERM_ADMIN = "d14.governance.administer"
PERM_APPROVE = "d14.instruments.approve"
A = Appointment.Status
V = InstrumentVersion.Status


def today() -> datetime.date:
    return timezone.localdate()


def add_months(day: datetime.date, months: int) -> datetime.date:
    month = day.month - 1 + months
    year = day.year + month // 12
    month = month % 12 + 1
    return datetime.date(year, month, min(day.day, calendar.monthrange(year, month)[1]))


# ---- context and visibility ----------------------------------------------------------


class Ctx:
    def __init__(self, account, family_group):
        self.account = account
        self.family_group = family_group
        self.member = has_active_membership(person=account.person, family_group=family_group)
        self.admin = self.member and has_permission(account=account, family_group=family_group, permission_code=PERM_ADMIN)
        self.approver = self.member and has_permission(account=account, family_group=family_group, permission_code=PERM_APPROVE)
        self._bodies = None

    @property
    def my_bodies(self) -> set:
        """Bodies the account's person currently sits on."""
        if self._bodies is None:
            d = today()
            self._bodies = set(
                BodyMembership.objects.filter(
                    person=self.account.person, body__family_group=self.family_group,
                    starts_on__lte=d, ended_on__isnull=True,
                ).filter(Q(ends_on__isnull=True) | Q(ends_on__gte=d)).values_list("body_id", flat=True)
            ) if self.member else set()
        return self._bodies


def can_see_body(ctx: Ctx, body: GovernanceBody | None) -> bool:
    if not ctx.member:
        return False
    if body is None:
        return True
    if body.family_group_id != ctx.family_group.id:
        return False
    return ctx.admin or body.visibility == Visibility.FAMILY or body.id in ctx.my_bodies


def can_see_instrument(ctx: Ctx, instrument: Instrument) -> bool:
    if not ctx.member or instrument.family_group_id != ctx.family_group.id:
        return False
    if ctx.admin:
        return True
    if instrument.visibility == Visibility.RESTRICTED:
        return instrument.body_id is not None and instrument.body_id in ctx.my_bodies
    return can_see_body(ctx, instrument.body)


def can_see_version(ctx: Ctx, version: InstrumentVersion) -> bool:
    if not can_see_instrument(ctx, version.instrument):
        return False
    if version.status in {V.IN_FORCE, V.SUPERSEDED, V.APPROVED}:
        return True
    return ctx.admin or ctx.approver or version.author_id == ctx.account.id or (
        version.instrument.body_id is not None and version.instrument.body_id in ctx.my_bodies
    )


def _require_admin(ctx: Ctx):
    if not ctx.admin:
        raise PermissionDeniedError("Only governance administrators can do that.")


def _require_member_person(person, family_group, label="That person"):
    if not has_active_membership(person=person, family_group=family_group):
        raise ValidationPlatformError(f"{label} must be an active member of this family group.")


# ---- history ------------------------------------------------------------------------------


def _event(family_group, actor, object_type, obj, action, summary, detail=None):
    GovernanceEvent.objects.create(
        family_group=family_group, object_type=object_type, object_id=str(obj.id), action=action,
        actor=actor, detail=detail or {},
    )
    record_audit(
        department="D14", action=f"{object_type.lower()}.{action}", summary=summary, actor=actor,
        family_group=family_group, object_type=object_type, object_id=str(obj.id), after=detail,
    )


def _clean_text(value, label, required=False, limit=None):
    value = (value or "").strip()
    if required and not value:
        raise ValidationPlatformError(f"{label} is required.")
    return value[:limit] if limit else value


# ---- bodies ------------------------------------------------------------------------------

BODY_FIELDS = {"name", "kind", "purpose", "jurisdiction", "authority", "operating_rules", "visibility", "established_on"}


def create_body(*, account, family_group, data: dict, parent=None) -> GovernanceBody:
    ctx = Ctx(account, family_group)
    _require_admin(ctx)
    try:
        kind = GovernanceBody.Kind(data.get("kind")).value
        visibility = Visibility(data.get("visibility") or Visibility.FAMILY).value
    except ValueError as exc:
        raise ValidationPlatformError("Unknown kind or visibility.") from exc
    if parent is not None and (parent.family_group_id != family_group.id or parent.status != GovernanceBody.Status.ACTIVE):
        raise ValidationPlatformError("The parent body must be an active body of this family group.")
    body = GovernanceBody.objects.create(
        family_group=family_group,
        name=_clean_text(data.get("name"), "A name", True, 255),
        kind=kind,
        # §3: every body has a defined purpose and jurisdiction (rule 1).
        purpose=_clean_text(data.get("purpose"), "A purpose", True),
        jurisdiction=_clean_text(data.get("jurisdiction"), "A jurisdiction", True),
        authority=_clean_text(data.get("authority"), "Authority"),
        operating_rules=_clean_text(data.get("operating_rules"), "Operating rules"),
        parent=parent,
        visibility=visibility,
        established_on=data.get("established_on") or None,
        created_by=account,
    )
    _event(family_group, account, "GovernanceBody", body, "created", f"Governance body created: {body.name}", {"kind": kind})
    _index_body(body)
    return body


def update_body(*, account, body, data: dict) -> GovernanceBody:
    _require_admin(Ctx(account, body.family_group))
    changed = {}
    for field in BODY_FIELDS - {"kind"}:
        if field not in data:
            continue
        value = data[field]
        if field == "visibility":
            try:
                value = Visibility(value).value
            except ValueError as exc:
                raise ValidationPlatformError("Unknown visibility.") from exc
        elif field in {"name", "purpose", "jurisdiction"}:
            value = _clean_text(value, field.capitalize(), True, 255 if field == "name" else None)
        elif field != "established_on":
            value = _clean_text(value, field)
        if getattr(body, field) != value:
            changed[field] = True
            setattr(body, field, value)
    if changed:
        body.save()
        _event(body.family_group, account, "GovernanceBody", body, "updated", f"Governance body updated: {body.name}", {"changed": sorted(changed)})
        _index_body(body)
    return body


def dissolve_body(*, account, body, reason: str) -> GovernanceBody:
    _require_admin(Ctx(account, body.family_group))
    reason = _clean_text(reason, "A reason", True)
    if body.subsidiaries.filter(status=GovernanceBody.Status.ACTIVE).exists():
        raise ValidationPlatformError("Dissolve or move its subsidiary bodies first.")
    body.status = GovernanceBody.Status.DISSOLVED
    body.dissolved_on = today()
    body.save()
    # Each member is told, with the reason.
    for m in BodyMembership.objects.filter(body=body, ended_on__isnull=True).select_related("person"):
        _notify(m.person, body.family_group, f"{body.name} was dissolved: {reason}", body, "GovernanceBody")
    BodyMembership.objects.filter(body=body, ended_on__isnull=True).update(ended_on=today(), end_reason="Body dissolved")
    _event(body.family_group, account, "GovernanceBody", body, "dissolved", f"Governance body dissolved: {body.name}", {"reason": reason})
    _index_body(body)
    return body


def current_members(body, on=None):
    d = on or today()
    return body.memberships.filter(starts_on__lte=d, ended_on__isnull=True).filter(
        Q(ends_on__isnull=True) | Q(ends_on__gte=d)
    ).select_related("person")


def add_body_member(*, account, body, person, role: str, starts_on=None, ends_on=None, basis: str = "") -> BodyMembership:
    _require_admin(Ctx(account, body.family_group))
    if body.status != GovernanceBody.Status.ACTIVE:
        raise ValidationPlatformError("This body has been dissolved.")
    _require_member_person(person, body.family_group)
    try:
        role = BodyMembership.Role(role).value
    except ValueError as exc:
        raise ValidationPlatformError("Unknown role.") from exc
    starts_on = starts_on or today()
    if ends_on and ends_on < starts_on:
        raise ValidationPlatformError("A term must end after it starts.")
    if current_members(body, starts_on).filter(person=person).exists():
        raise ValidationPlatformError("That person is already a member of this body.")
    membership = BodyMembership.objects.create(
        body=body, person=person, role=role, starts_on=starts_on, ends_on=ends_on,
        appointed_by=account, basis=_clean_text(basis, "Basis"),
    )
    _event(body.family_group, account, "GovernanceBody", body, "member_added",
           f"Member added to {body.name}", {"person_id": str(person.id), "role": role})
    return membership


def end_body_membership(*, account, membership, reason: str) -> BodyMembership:
    body = membership.body
    _require_admin(Ctx(account, body.family_group))
    if membership.ended_on:
        raise ValidationPlatformError("This membership has already ended.")
    membership.ended_on = today()
    membership.end_reason = _clean_text(reason, "A reason", True)
    membership.save()
    _event(body.family_group, account, "GovernanceBody", body, "member_removed",
           f"Member left {body.name}", {"person_id": str(membership.person_id), "reason": membership.end_reason})
    _notify(membership.person, body.family_group, f"Your membership of {body.name} ended: {membership.end_reason}", body, "GovernanceBody")
    return membership


# ---- offices and appointments ------------------------------------------------------------

OFFICE_TEXT = {
    "description", "jurisdiction", "responsibilities", "authority", "limitations", "eligibility",
    "reporting_obligations", "removal_procedure",
}


def _clean_powers(powers) -> list[str]:
    if powers in (None, ""):
        return []
    if not isinstance(powers, list) or not all(isinstance(p, str) and p.strip() for p in powers):
        raise ValidationPlatformError("delegable_powers must be a list of names.")
    return sorted({p.strip().lower().replace(" ", "_")[:64] for p in powers})


def create_office(*, account, family_group, data: dict, body=None) -> Office:
    _require_admin(Ctx(account, family_group))
    if body is not None and body.family_group_id != family_group.id:
        raise ValidationPlatformError("Unknown body.")
    try:
        selection = Office.Selection(data.get("selection_method")).value
    except ValueError as exc:
        raise ValidationPlatformError("Choose how the office is filled (selection_method).") from exc
    seats = int(data.get("seats") or 1)
    if seats < 1:
        raise ValidationPlatformError("An office needs at least one seat.")
    office = Office.objects.create(
        family_group=family_group,
        body=body,
        title=_clean_text(data.get("title"), "A title", True, 255),
        selection_method=selection,
        term_months=int(data["term_months"]) if data.get("term_months") else None,
        renewable=bool(data.get("renewable", True)),
        max_consecutive_terms=int(data["max_consecutive_terms"]) if data.get("max_consecutive_terms") else None,
        minimum_age=int(data["minimum_age"]) if data.get("minimum_age") else None,
        seats=seats,
        delegable_powers=_clean_powers(data.get("delegable_powers")),
        created_by=account,
        **{f: _clean_text(data.get(f), f) for f in OFFICE_TEXT},
    )
    _event(family_group, account, "Office", office, "created", f"Office created: {office.title}", {"selection": selection})
    return office


def _age_on(person, day) -> int | None:
    dob = person.date_of_birth
    if dob is None:
        return None
    return day.year - dob.year - ((day.month, day.day) < (dob.month, dob.day))


def is_current(appointment: Appointment, on=None) -> bool:
    """Holding the office right now. An expired term confers nothing, whatever
    the account's state (§5.3)."""
    d = on or today()
    return (
        appointment.status == A.ACTIVE
        and appointment.starts_on <= d
        and (appointment.ends_on is None or d <= appointment.ends_on)
    )


def _occupied(office, on, exclude=None):
    qs = office.appointments.filter(status__in=[A.ACTIVE, A.SUSPENDED], starts_on__lte=on).filter(
        Q(ends_on__isnull=True) | Q(ends_on__gte=on)
    )
    if exclude is not None:
        qs = qs.exclude(id=exclude.id)
    return qs


def appoint(*, account, office, person, kind: str = Appointment.Kind.SUBSTANTIVE, basis: str, starts_on=None, ends_on=None) -> Appointment:
    ctx = Ctx(account, office.family_group)
    _require_admin(ctx)
    if office.status != Office.Status.ACTIVE:
        raise ValidationPlatformError("This office has been abolished.")
    _require_member_person(person, office.family_group)
    basis = _clean_text(basis, "The basis for the appointment (election result, resolution, decision)", True)
    try:
        kind = Appointment.Kind(kind).value
    except ValueError as exc:
        raise ValidationPlatformError("kind must be substantive or acting.") from exc
    starts_on = starts_on or today()
    if office.minimum_age is not None:
        age = _age_on(person, starts_on)
        if age is None or age < office.minimum_age:
            raise ValidationPlatformError(f"This office requires a minimum age of {office.minimum_age}.")
    if ends_on is None and office.term_months and kind == Appointment.Kind.SUBSTANTIVE:
        ends_on = add_months(starts_on, office.term_months) - datetime.timedelta(days=1)
    if ends_on is not None and ends_on < starts_on:
        raise ValidationPlatformError("A term must end after it starts.")
    occupied = _occupied(office, starts_on)
    if occupied.filter(person=person).exists():
        raise ValidationPlatformError("That person already holds this office.")
    if kind == Appointment.Kind.SUBSTANTIVE:
        if occupied.filter(kind=Appointment.Kind.SUBSTANTIVE).count() >= office.seats:
            raise ValidationPlatformError("Every seat in this office is filled.")
        previous = list(office.appointments.filter(person=person, kind=Appointment.Kind.SUBSTANTIVE).order_by("-starts_on"))
        if previous and not office.renewable:
            raise ValidationPlatformError("This office cannot be held again by the same person.")
        if office.max_consecutive_terms and len(previous) >= office.max_consecutive_terms:
            run, expected_end = 0, starts_on - datetime.timedelta(days=1)
            for p in previous:
                end = p.ended_on or p.ends_on
                if end is None or end < expected_end - datetime.timedelta(days=31):
                    break
                run += 1
                expected_end = p.starts_on - datetime.timedelta(days=1)
            if run >= office.max_consecutive_terms:
                raise ValidationPlatformError(f"This office allows at most {office.max_consecutive_terms} consecutive terms.")
    else:
        # Acting holders fill a vacancy or stand in for a suspended holder.
        serving = occupied.filter(status=A.ACTIVE).count()
        if serving >= office.seats:
            raise ValidationPlatformError("No vacancy: an acting appointment fills a vacant or suspended seat.")
    appointment = Appointment.objects.create(
        office=office, person=person, kind=kind, starts_on=starts_on, ends_on=ends_on, basis=basis, appointed_by=account,
    )
    _event(office.family_group, account, "Office", office, "appointed",
           f"Appointed to {office.title}", {"person_id": str(person.id), "kind": kind, "ends_on": str(ends_on) if ends_on else None})
    _notify(person, office.family_group, f"You have been appointed {office.title}" + (" (acting)" if kind == "acting" else ""), office)
    return appointment


def _notify(person, family_group, title, office, source_type="Office"):
    from apps.platform.notifications.services import create_notification

    account = getattr(person, "account", None)
    if account is not None:
        create_notification(
            recipient=account, department="D14", title=title, family_group=family_group,
            source_object_type=source_type, source_object_id=str(office.id),
        )


def _end_delegations(appointment, actor, reason):
    for link in appointment.delegations.select_related("delegation"):
        delegation = link.delegation
        if delegation.status in {"pending", "approved"}:
            delegation.status = "ended"
            delegation.ended_at = timezone.now()
            delegation.ended_by = actor
            delegation.end_reason = f"Appointment ended: {reason}"
            delegation.save()


def end_appointment(*, account, appointment, how: str, reason: str) -> Appointment:
    """how: resigned (the holder, or an administrator recording it), removed or
    ended (administrators). Delegations from the office end with it (§10.2)."""
    office = appointment.office
    ctx = Ctx(account, office.family_group)
    is_holder = account.person_id == appointment.person_id
    if how == "resigned":
        if not (is_holder or ctx.admin):
            raise PermissionDeniedError("Only the holder or an administrator can record a resignation.")
    elif how in {"removed", "ended"}:
        _require_admin(ctx)
    else:
        raise ValidationPlatformError("Say how it ends: they resigned, were removed, or the appointment simply ended.")
    if appointment.status in Appointment.ENDED_STATUSES:
        raise ValidationPlatformError("This appointment has already ended.")
    reason = _clean_text(reason, "A reason", True)
    with transaction.atomic():
        appointment.status = {"resigned": A.RESIGNED, "removed": A.REMOVED, "ended": A.ENDED}[how]
        appointment.ended_on = today()
        appointment.end_reason = reason
        appointment.save()
        _end_delegations(appointment, account, reason)
        _event(office.family_group, account, "Office", office, f"appointment_{how}",
               f"Appointment to {office.title} {how}", {"person_id": str(appointment.person_id), "reason": reason})
    if not is_holder:
        said = {"resigned": "Your resignation as", "removed": "You were removed as", "ended": "Your appointment as"}[how]
        tail = " was recorded" if how == "resigned" else ("" if how == "removed" else " ended")
        _notify(appointment.person, office.family_group, f"{said} {office.title}{tail}: {reason}", office)
    return appointment


def set_suspended(*, account, appointment, suspended: bool, reason: str) -> Appointment:
    office = appointment.office
    _require_admin(Ctx(account, office.family_group))
    reason = _clean_text(reason, "A reason", True)
    if suspended and appointment.status != A.ACTIVE:
        raise ValidationPlatformError("Only an active appointment can be suspended.")
    if not suspended and appointment.status != A.SUSPENDED:
        raise ValidationPlatformError("This appointment is not suspended.")
    appointment.status = A.SUSPENDED if suspended else A.ACTIVE
    appointment.save()
    verb = "suspended" if suspended else "reinstated"
    _event(office.family_group, account, "Office", office, f"appointment_{verb}",
           f"Appointment to {office.title} {verb}", {"person_id": str(appointment.person_id), "reason": reason})
    _notify(appointment.person, office.family_group, f"Your appointment as {office.title} was {verb}: {reason}", office)
    return appointment


def expire_terms(on=None) -> int:
    """Daily: terms that have run out end, and so do their delegations."""
    d = on or today()
    count = 0
    for appointment in Appointment.objects.filter(status__in=[A.ACTIVE, A.SUSPENDED], ends_on__lt=d).select_related("office"):
        with transaction.atomic():
            appointment.status = A.EXPIRED
            appointment.ended_on = appointment.ends_on
            appointment.end_reason = "Term expired"
            appointment.save()
            _end_delegations(appointment, None, "term expired")
            _event(appointment.office.family_group, None, "Office", appointment.office, "appointment_expired",
                   f"Term ended: {appointment.office.title}", {"person_id": str(appointment.person_id)})
        _notify(appointment.person, appointment.office.family_group, f"Your term as {appointment.office.title} has ended", appointment.office)
        count += 1
    return count


def delegate_power(*, account, appointment, recipient, powers, purpose: str, expires_at=None) -> OfficeDelegation:
    """The holder delegates some of the office's named delegable powers, using
    the shared DelegatedAuthority (§10). Never more than the office allows,
    never past the holder's own term, never further delegable (§10.2)."""
    office = appointment.office
    if account.person_id != appointment.person_id:
        raise PermissionDeniedError("Only the office holder can delegate the office's powers.")
    if not is_current(appointment):
        raise PermissionDeniedError("You do not currently hold this office.")
    wanted = set(_clean_powers(powers))
    if not wanted:
        raise ValidationPlatformError("Choose at least one power to delegate.")
    beyond = wanted - set(office.delegable_powers or [])
    if beyond:
        raise PermissionDeniedError(f"These powers can't be delegated from this office: {', '.join(sorted(beyond))}.")
    _require_member_person(recipient, office.family_group, "The recipient")
    purpose = _clean_text(purpose, "A purpose", True)
    term_end = (
        timezone.make_aware(datetime.datetime.combine(appointment.ends_on + datetime.timedelta(days=1), datetime.time.min))
        if appointment.ends_on else None
    )
    if expires_at is None:
        expires_at = term_end
    elif term_end is not None and expires_at > term_end:
        raise ValidationPlatformError("A delegation can't last beyond the holder's own term.")
    with transaction.atomic():
        delegation = grant_delegation(
            family_group=office.family_group,
            represented=appointment.person,
            representative=recipient,
            basis="elected_office",
            scopes=[{"department": "D14", "resource_type": f"Office:{office.id}", "permitted_actions": sorted(wanted)}],
            granted_by=account,
            reason=purpose,
            expires_at=expires_at,
            may_subdelegate=False,
        )
        link = OfficeDelegation.objects.create(appointment=appointment, delegation=delegation, purpose=purpose)
        _event(office.family_group, account, "Office", office, "power_delegated",
               f"Powers of {office.title} delegated", {"to_person_id": str(recipient.id), "powers": sorted(wanted)})
    return link


def revoke_office_delegation(*, account, link: OfficeDelegation, reason: str):
    revoke_delegation(delegation=link.delegation, actor=account, reason=reason)
    office = link.appointment.office
    _event(office.family_group, account, "Office", office, "delegation_revoked",
           f"Delegation from {office.title} revoked", {"reason": reason})


def has_office_power(*, person, office, power: str, on=None) -> bool:
    """Does this person currently hold, or hold by delegation from a current
    holder, this power of this office? Later stages (meetings, proposals)
    use this to check governance authority."""
    holders = [a for a in _occupied(office, on or today()) if is_current(a, on)]
    if any(a.person_id == person.id for a in holders):
        return True
    account = getattr(person, "account", None)
    if account is None:
        return False
    return any(
        has_delegated_authority(
            representative_account=account, represented_person=a.person, family_group=office.family_group,
            department="D14", resource_type=f"Office:{office.id}", action=power,
        )
        for a in holders
    )


# ---- instruments -----------------------------------------------------------------------


def create_instrument(*, account, family_group, data: dict, text: str, body=None) -> Instrument:
    _require_admin(Ctx(account, family_group))
    if body is not None and body.family_group_id != family_group.id:
        raise ValidationPlatformError("Unknown body.")
    try:
        kind = Instrument.Kind(data.get("kind")).value
        visibility = Visibility(data.get("visibility") or Visibility.FAMILY).value
    except ValueError as exc:
        raise ValidationPlatformError("Unknown instrument kind or visibility.") from exc
    with transaction.atomic():
        instrument = Instrument.objects.create(
            family_group=family_group, body=body, kind=kind,
            title=_clean_text(data.get("title"), "A title", True, 255),
            precedence=int(data.get("precedence") or 100),
            amendment_procedure=_clean_text(data.get("amendment_procedure"), "Amendment procedure"),
            visibility=visibility, created_by=account,
        )
        InstrumentVersion.objects.create(
            instrument=instrument, number=1, text=_clean_text(text, "The text", True),
            change_summary="First version", author=account,
        )
        _event(family_group, account, "Instrument", instrument, "created", f"Instrument drafted: {instrument.title}", {"kind": kind})
    return instrument


def _open_version(instrument):
    return instrument.versions.filter(status__in=[V.DRAFT, V.PROPOSED]).first()


def draft_amendment(*, account, instrument, text: str, change_summary: str) -> InstrumentVersion:
    """An amendment is a new version; the version in force stays in force and
    in the record until the amendment is approved and takes effect (§4.2)."""
    _require_admin(Ctx(account, instrument.family_group))
    if instrument.status == Instrument.Status.ARCHIVED:
        raise ValidationPlatformError("This instrument is archived.")
    if _open_version(instrument):
        raise ValidationPlatformError("Finish or withdraw the open draft or proposal first.")
    number = (instrument.versions.order_by("-number").values_list("number", flat=True).first() or 0) + 1
    version = InstrumentVersion.objects.create(
        instrument=instrument, number=number, text=_clean_text(text, "The text", True),
        change_summary=_clean_text(change_summary, "A summary of the changes", True), author=account,
    )
    _event(instrument.family_group, account, "Instrument", instrument, "amendment_drafted",
           f"Amendment drafted: {instrument.title} v{number}", {"version": number})
    return version


def edit_draft(*, account, version, text: str, change_summary: str | None = None) -> InstrumentVersion:
    ctx = Ctx(account, version.instrument.family_group)
    if version.status != V.DRAFT:
        raise ValidationPlatformError("Only drafts can be edited; proposed versions are fixed.")
    if not (ctx.admin or version.author_id == account.id):
        raise PermissionDeniedError("Only the author or an administrator can edit this draft.")
    version.text = _clean_text(text, "The text", True)
    if change_summary is not None:
        version.change_summary = _clean_text(change_summary, "Summary")
    version.save()
    return version


def submit_version(*, account, version) -> InstrumentVersion:
    ctx = Ctx(account, version.instrument.family_group)
    if version.status != V.DRAFT:
        raise ValidationPlatformError("Only a draft can be proposed.")
    if not (ctx.admin or version.author_id == account.id):
        raise PermissionDeniedError("Only the author or an administrator can propose this version.")
    version.status = V.PROPOSED
    version.save()
    _event(version.instrument.family_group, account, "Instrument", version.instrument, "version_proposed",
           f"Proposed: {version.instrument.title} v{version.number}", {"version": version.number})
    return version


def withdraw_version(*, account, version, reason: str) -> InstrumentVersion:
    ctx = Ctx(account, version.instrument.family_group)
    if version.status not in {V.DRAFT, V.PROPOSED}:
        raise ValidationPlatformError("Only a draft or proposal can be withdrawn.")
    if not (ctx.admin or version.author_id == account.id):
        raise PermissionDeniedError("Only the author or an administrator can withdraw this version.")
    version.status = V.WITHDRAWN
    version.decision_reason = _clean_text(reason, "A reason", True)
    version.save()
    _event(version.instrument.family_group, account, "Instrument", version.instrument, "version_withdrawn",
           f"Withdrawn: {version.instrument.title} v{version.number}", {"version": version.number, "reason": version.decision_reason})
    return version


def _require_approver(ctx: Ctx, version):
    if not ctx.approver:
        raise PermissionDeniedError("Only instrument approvers can decide on versions.")
    if version.instrument.kind in Instrument.FOUNDATIONAL and version.author_id == ctx.account.id:
        raise PermissionDeniedError("The author of a constitution, charter or bylaws can't approve it.")


def approve_version(*, account, version, approval_reference: str, effective_from=None, review_due=None) -> InstrumentVersion:
    ctx = Ctx(account, version.instrument.family_group)
    _require_approver(ctx, version)
    if version.status != V.PROPOSED:
        raise ValidationPlatformError("Only a proposed version can be approved.")
    reference = _clean_text(approval_reference, "The approval reference (the resolution, vote or meeting that approved it)", True)
    version.status = V.APPROVED
    version.approval_reference = reference
    version.approved_by = account
    version.approved_at = timezone.now()
    version.effective_from = effective_from or today()
    version.review_due = review_due or None
    version.save()
    _event(version.instrument.family_group, account, "Instrument", version.instrument, "version_approved",
           f"Approved: {version.instrument.title} v{version.number}",
           {"version": version.number, "effective_from": str(version.effective_from), "reference": reference})
    if version.effective_from <= today():
        bring_into_force(version)
    return version


def reject_version(*, account, version, reason: str) -> InstrumentVersion:
    ctx = Ctx(account, version.instrument.family_group)
    _require_approver(ctx, version)
    if version.status != V.PROPOSED:
        raise ValidationPlatformError("Only a proposed version can be rejected.")
    version.status = V.REJECTED
    version.decision_reason = _clean_text(reason, "A reason", True)
    version.approved_by = account
    version.approved_at = timezone.now()
    version.save()
    _event(version.instrument.family_group, account, "Instrument", version.instrument, "version_rejected",
           f"Rejected: {version.instrument.title} v{version.number}", {"version": version.number, "reason": version.decision_reason})
    return version


def bring_into_force(version) -> InstrumentVersion:
    instrument = version.instrument
    with transaction.atomic():
        instrument.versions.filter(status=V.IN_FORCE).exclude(id=version.id).update(status=V.SUPERSEDED)
        version.status = V.IN_FORCE
        version.save()
        if instrument.status == Instrument.Status.DRAFT:
            instrument.status = Instrument.Status.IN_FORCE
            instrument.save()
        _event(instrument.family_group, None, "Instrument", instrument, "version_in_force",
               f"In force: {instrument.title} v{version.number}", {"version": version.number})
    _index_instrument(instrument)
    return version


def activate_due_versions(on=None) -> int:
    """Daily: approved versions whose effective date has arrived come into force."""
    d = on or today()
    due = InstrumentVersion.objects.filter(status=V.APPROVED, effective_from__lte=d).order_by("effective_from", "number")
    count = 0
    for version in due:
        bring_into_force(version)
        count += 1
    return count


def set_instrument_status(*, account, instrument, status: str, reason: str) -> Instrument:
    _require_admin(Ctx(account, instrument.family_group))
    reason = _clean_text(reason, "A reason", True)
    allowed = {
        "suspended": ({Instrument.Status.IN_FORCE}, Instrument.Status.SUSPENDED),
        "reinstated": ({Instrument.Status.SUSPENDED}, Instrument.Status.IN_FORCE),
        "archived": ({Instrument.Status.IN_FORCE, Instrument.Status.SUSPENDED, Instrument.Status.DRAFT}, Instrument.Status.ARCHIVED),
    }
    if status not in allowed or instrument.status not in allowed[status][0]:
        raise ValidationPlatformError(f"This instrument can't be {status} now.")
    instrument.status = allowed[status][1]
    instrument.status_reason = reason
    instrument.save()
    _event(instrument.family_group, account, "Instrument", instrument, status, f"Instrument {status}: {instrument.title}", {"reason": reason})
    _index_instrument(instrument)
    return instrument


# ---- search ---------------------------------------------------------------------------


def _index_body(body):
    from apps.platform.search.models import SearchIndexEntry
    from apps.platform.search.services import upsert_index_entry

    if body.status != GovernanceBody.Status.ACTIVE:
        SearchIndexEntry.objects.filter(family_group=body.family_group, object_type="GovernanceBody", object_id=str(body.id)).delete()
        return
    upsert_index_entry(
        family_group=body.family_group, department="D14", object_type="GovernanceBody", object_id=str(body.id),
        title=body.name, body=body.purpose[:500], indexed_text=f"{body.name}\n{body.purpose}\n{body.jurisdiction}",
    )


def _index_instrument(instrument):
    from apps.platform.search.models import SearchIndexEntry
    from apps.platform.search.services import upsert_index_entry

    current = instrument.versions.filter(status=V.IN_FORCE).first()
    if current is None or instrument.status == Instrument.Status.ARCHIVED:
        SearchIndexEntry.objects.filter(
            family_group=instrument.family_group, object_type="GovernanceInstrument", object_id=str(instrument.id)
        ).delete()
        return
    upsert_index_entry(
        family_group=instrument.family_group, department="D14", object_type="GovernanceInstrument",
        object_id=str(instrument.id), title=instrument.title, body=f"{instrument.get_kind_display()} v{current.number}",
        indexed_text=f"{instrument.title}\n{current.text[:5000]}",
    )
