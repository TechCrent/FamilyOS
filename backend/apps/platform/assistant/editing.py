"""Correcting a card before Confirm: a name the voice got wrong, a date, an amount.
Only the person can: the AI has no tool for it. The corrected details go through the same `prepare` that made the
card, with every check it has, and the card gets new frozen values and a new fingerprint. So Confirm still runs only
what the card shows, and a tap on the card as it was before is refused."""

from __future__ import annotations

from django.db import transaction
from django.utils import timezone

from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError

from . import actions, pending, zone
from .models import PendingAction

MOST_TEXT, MOST_ITEMS = 5000, 100
CHOICES = ("choice", "many")


def _open(*, account, family_group, action_id, phone, lock=False):
    """(the card, its action), if it is the person's own, still waiting and can be corrected here."""
    from .rules import _uuid

    if not _uuid(action_id):
        raise PermissionDeniedError("Not found.")
    qs = PendingAction.objects.select_for_update() if lock else PendingAction.objects
    pa = qs.filter(id=action_id, account=account, family_group=family_group).first()
    if pa is None:
        raise PermissionDeniedError("Not found.")
    if pa.status != PendingAction.Status.WAITING:
        raise ValidationPlatformError(f"This card is already {PendingAction.Status(pa.status).label.lower()}.")
    if pa.expires_at < timezone.now():
        raise ValidationPlatformError("This card has expired. Ask again.")
    if not pending.actions_allowed(account, family_group):
        raise PermissionDeniedError("Turn on “Let FamilyAI do things” first.")
    action = actions.get(pa.action)
    if action is None or pa.inputs is None:
        raise ValidationPlatformError("This card can't be changed. Cancel it and ask again.")
    if action.phone and not phone:
        raise ValidationPlatformError("Change this in the FamilyAI app, on the phone that does it.")
    return pa, action


def _more(action, account, family_group, session) -> dict:
    from .tools import Ctx

    return {"deps": Ctx(account=account, family_group=family_group, session=session)} if action.in_session else {}


def _fields(pa, action, more, chosen=None) -> list[actions.Field]:
    return action.fields(account=pa.account, family_group=pa.family_group, inputs=pa.inputs, values=pa.values, **more,
                         **({"chosen": chosen} if chosen else {}))


@zone.run_in_zone
def fields(*, account, family_group, action_id, session=None, phone=False, chosen=None) -> dict:
    """What can be corrected, filled in. `chosen`: another record was picked, so what goes with it is offered."""
    pa, action = _open(account=account, family_group=family_group, action_id=action_id, phone=phone)
    more = _more(action, account, family_group, session)
    found = _fields(pa, action, more)
    chosen = {f.name: chosen[f.name] for f in found if f.reload and (chosen or {}).get(f.name) in dict(f.options)}
    if chosen:
        found = _fields(pa, action, more, chosen)
    return {"fields": [{"name": f.name, "label": f.label, "kind": f.kind, "value": f.value, "required": f.required, "reload": f.reload,
                        "depends": f.depends, "extra": f.extra, "money": f.money, "options": [{"id": i, "label": label} for i, label in f.options]} for f in found]}


def _said(f: actions.Field, value):
    """One corrected detail, checked against what the field takes."""
    if f.kind in ("many", "lines"):
        if not isinstance(value, list) or len(value) > MOST_ITEMS or not all(isinstance(v, str) and len(v) <= MOST_TEXT for v in value):
            raise ValidationPlatformError(f"{f.label} must be a list.")
        value = [v.strip() for v in value if v.strip()]
    elif not isinstance(value, str) or len(value) > MOST_TEXT:
        raise ValidationPlatformError(f"{f.label} is too long.")
    else:
        value = value.strip()
    if not value and f.required:
        raise ValidationPlatformError(f"{f.label} is needed.")
    if value and f.kind in CHOICES and not {*([value] if isinstance(value, str) else value)} <= set(dict(f.options)):
        raise ValidationPlatformError(f"Choose {f.label.lower()} from the list.")
    return value


@zone.run_in_zone
def correct(*, account, family_group, action_id, shown_fingerprint: str, given, session=None, phone=False) -> dict:
    """Make the card again from what the person corrected. Nothing is done: it still waits for Confirm."""
    if not isinstance(given, dict):
        raise ValidationPlatformError("Say what to change.")
    who = dict(account=account, family_group=family_group, action_id=action_id, phone=phone)
    pa, action = _open(**who)
    more = _more(action, account, family_group, session)
    was = {f.name: f for f in _fields(pa, action, more)}
    if not was:
        raise ValidationPlatformError("This card can't be changed. Cancel it and ask again.")
    now, chosen = was, {name: given[name] for name, f in was.items() if f.reload and given.get(name, f.value) != f.value}
    if chosen:
        for name in chosen:
            _said(was[name], given[name])
        now = {f.name: f for f in _fields(pa, action, more, chosen)}
    said = {name: _said(f, given.get(name, f.value)) for name, f in now.items()}
    changed = [f.label for name, f in now.items() if name not in was or said[name] != was[name].value]
    if not changed:
        return pending.present(pa, account)
    inputs = action.corrected(said, pa.values)
    p = action.prepare(account=account, family_group=family_group, **more, **inputs)
    card, kind = pending.make(action, p, account=account, family_group=family_group)
    card["corrected"] = sorted({*pa.card.get("corrected", ()), *changed})
    with transaction.atomic():
        pa, _ = _open(**who, lock=True)
        if shown_fingerprint != pa.fingerprint:
            raise ValidationPlatformError("This card changed after it was shown. Open it again.")
        # Corrected by hand, so it is confirmed by hand: never done by itself, even in Easy mode.
        pa.inputs, pa.values, pa.card, pa.kind = inputs, p.values, card, kind
        pa.fingerprint = pending.fingerprint(action=pa.action, values=p.values, card=card)
        pa.expires_at = max(pa.expires_at, timezone.now() + pending.EXPIRES_AFTER)
        pa.save(update_fields=["inputs", "values", "card", "kind", "fingerprint", "expires_at"])
    return pending.present(pa, account)


def note(pa: PendingAction) -> str:
    """For the AI's later answers and steps: what the person corrected the card to, since its own words say otherwise."""
    if not pa.card.get("corrected"):
        return ""
    rows = [f"{label}: {value}" for label, value in pa.card.get("rows", []) if label not in ("Note", "Approval")]
    return f", corrected by the person to {'; '.join(rows)}"[:400]
