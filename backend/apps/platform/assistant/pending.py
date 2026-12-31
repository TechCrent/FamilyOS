"""Cards the assistant prepares, and what happens when the person taps Confirm or Cancel (FamilyAI stage 2;
ADR 0004). The AI never runs an action: it can only make a card. Confirm checks, under a row lock, that the card is
the person's own, still waiting, not expired, unchanged since it was shown (fingerprint), and that the person still
lets the assistant do things; then it runs the department's own function as the person, whose permissions are
checked again at that moment."""

from __future__ import annotations

import datetime
import hashlib
import json
import re

from django.db import transaction
from django.utils import timezone

from apps.platform.common.exceptions import (
    PermissionDeniedError,
    ValidationPlatformError,
)

from . import actions, office
from .models import PendingAction, PersonalAssistantSetting

EXPIRES_AFTER = datetime.timedelta(minutes=10)
MAX_CARDS_PER_QUESTION = 3
EASY_WITHIN = datetime.timedelta(minutes=2)  # the app does an Easy mode action at once, or it becomes a card
UNDO_WITHIN = datetime.timedelta(minutes=10)


def fingerprint(*, action: str, values: dict, card: dict) -> str:
    raw = json.dumps({"action": action, "values": values, "card": card}, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode()).hexdigest()


def _is_console(account) -> bool:
    from apps.surfaces.console import is_console_office

    return bool(getattr(account, "is_console_holder", False)) or is_console_office(account)


def actions_allowed(account, family_group) -> bool:
    """The person's own switch; the console has one too (ADR 0004, A13-A14)."""
    if _is_console(account) and not office.is_console(account):
        return False  # no longer the office's active account
    row = office.settings_row(account, family_group)
    return bool(row and row.enabled and not row.blocked and row.actions_enabled)


def set_actions(*, account, family_group, enabled: bool) -> bool:
    row = office.settings_row(account, family_group) or PersonalAssistantSetting.objects.get_or_create(
        account=account, family_group=family_group)[0]
    if enabled and not row.enabled:
        raise ValidationPlatformError("Turn the assistant on first.")
    row.actions_enabled = bool(enabled)
    row.easy_mode = row.easy_mode and row.actions_enabled
    row.save(update_fields=["actions_enabled", "easy_mode", "updated_at"])
    return row.actions_enabled


def easy_mode(account, family_group) -> bool:
    """Never in the console: each action there is confirmed by hand."""
    return not _is_console(account) and PersonalAssistantSetting.objects.filter(
        account=account, family_group=family_group, enabled=True, blocked=False, actions_enabled=True, easy_mode=True).exists()


def set_easy_mode(*, account, family_group, enabled: bool) -> bool:
    """Easy mode (ADR 0005 C64). On also turns on doing things and reminders; off leaves those as they are."""
    if _is_console(account):
        raise PermissionDeniedError("In the console, every action is confirmed by hand.")
    if enabled:
        set_actions(account=account, family_group=family_group, enabled=True)
    row = PersonalAssistantSetting.objects.filter(account=account, family_group=family_group).first()
    if row is None:
        return False
    row.easy_mode = bool(enabled)
    if enabled:
        row.reminders_enabled = True
    row.save(update_fields=["easy_mode", "reminders_enabled", "updated_at"])
    return row.easy_mode


OUTSIDE_AREAS = {"Messages", "Family Circle"}  # pages holding words written by other people


def heard_outside(deps) -> bool:
    """The question read words anyone may have written: texts, notifications, chats or the internet."""
    return bool(deps.outside or OUTSIDE_AREAS & set(deps.checked))


def held_outside(conversation, message_ids) -> bool:
    """These earlier messages, which the AI is about to read again, may repeat such words: in an answer, or in how a plan
    made with it ended."""
    from . import multistep

    return (conversation.messages.filter(id__in=message_ids, outside=True).exists()
            or any(multistep.heard_outside(t) for t in conversation.tasks.filter(message_id__in=message_ids)))


def private_ones(conversation, message_ids) -> set[str]:
    """Which of these earlier messages may tell something private (C91): an answer drawn from it, or how a plan made
    with it ended."""
    from . import multistep

    return {str(i) for i in conversation.messages.filter(id__in=message_ids, private=True).values_list("id", flat=True)} | {
        str(t.message_id) for t in conversation.tasks.filter(message_id__in=message_ids) if multistep.read_private(t)}


def _runs_easily(deps, action) -> bool:
    """Easy mode, decided here and never by the AI (ADR 0005 C84): in the FamilyAI app everything runs without a card,
    unless words from outside the family's records were read and it isn't one of the simplest things."""
    if not getattr(deps, "phone", False) or not easy_mode(deps.account, deps.family_group):
        return False
    return action.easy == "always" or not heard_outside(deps)


BLANK = "Not filled in yet"


def make(action, p, *, account, family_group) -> tuple[dict, str]:
    """(what the card shows, its kind) of what an action prepared."""
    approval = not p.missing and bool(action.needs_approval(account=account, family_group=family_group, values=p.values))
    rows = [[label, value] for label, value in p.rows]
    if approval:
        rows.append(["Approval", "This will be sent for approval, not done straight away."])
    card = {"title": p.title, "rows": rows, "label": p.label or action.label, "needs_approval": approval}
    if p.done:
        card["done"] = p.done
    if p.missing:
        card["missing"] = list(p.missing)
        card["rows"] += [[label, BLANK] for label in p.missing]
    return card, PendingAction.Kind.SENSITIVE if p.sensitive else action.kind


def for_asker_only(deps, reason: str) -> str:
    """In a family chat (in_chat.py) the reason something can't be done may name the asker's own calendars or people
    others can't see, so the AI, who answers everyone, isn't told it: the asker is, privately."""
    deps.private_note = reason
    return ("<data><empty>That couldn't be done. The person who asked is told why, privately. Say only that you couldn't "
            "do it here.</empty></data>")


def prepare(deps, code: str, inputs: dict) -> str:
    """Called by an AI action tool. Makes a card, or says plainly why it can't. Never runs anything."""
    from xml.sax.saxutils import escape

    deps.tool_calls += 1
    action = actions.get(code)
    if action is None or not actions_allowed(deps.account, deps.family_group) or (
            action.phone and not getattr(deps, "phone", False)):
        return "<data><empty>This can't be done from here.</empty></data>"
    if len(deps.cards) >= MAX_CARDS_PER_QUESTION:
        return "<data><empty>That's enough cards for one question. Ask again for more.</empty></data>"
    inputs = dict(inputs)
    blanks = {"blanks": True} if inputs.pop("leave_blank", False) and action.may_have_blanks else {}
    try:
        p = action.prepare(account=deps.account, family_group=deps.family_group,
                           **({"deps": deps} if action.in_session else {}), **inputs, **blanks)
    except TypeError:
        return "<data><empty>Those details don't fit this action.</empty></data>"
    except (ValidationPlatformError, PermissionDeniedError) as exc:
        if getattr(deps, "audience", None) is not None:
            return for_asker_only(deps, str(exc))
        return f"<data><empty>{escape(str(exc))}</empty></data>"
    card, kind = make(action, p, account=deps.account, family_group=deps.family_group)
    easy = not p.missing and _runs_easily(deps, action)
    if easy and kind == PendingAction.Kind.SENSITIVE:
        easy, card["proof_only"] = False, True  # no card to read: the phone asks for its fingerprint straight away
    if easy:
        p = action.in_easy_mode(p)
        card, kind = make(action, p, account=deps.account, family_group=deps.family_group)
        card["easy"] = True
    pa = PendingAction.objects.create(
        account=deps.account, family_group=deps.family_group, action=code, kind=kind, values=p.values, inputs=inputs,
        card=card, fingerprint=fingerprint(action=code, values=p.values, card=card),
        expires_at=timezone.now() + EXPIRES_AFTER)
    deps.cards.append(pa.id)
    if getattr(deps, "audience", None) is not None:  # a family chat: what the card holds is the asker's, not the chat's
        return (f"<data tool=\"{code}\"><done>A card is ready for the person who asked, and only they see what is on it. "
                "Nothing has been done. Say only that a card is ready for them to check.</done></data>")
    shown = "; ".join(f"{label}: {value}" for label, value in card["rows"])
    if card.get("proof_only"):
        return (f"<data tool=\"{code}\"><doing>{escape(shown)}</doing><done>The phone asks for their fingerprint and then "
                "does it. Say in a few words what you're doing. Don't mention a card.</done></data>")
    if easy:
        return (f"<data tool=\"{code}\"><doing>{escape(p.title.rstrip('?'))}. {escape(shown)}</doing><done>The phone does this by itself as soon as "
                "you answer. Say in a few words what you're doing. Don't mention a card or Confirm.</done></data>")
    if p.missing:
        return (f"<data tool=\"{code}\"><card>{escape(p.title)} {escape(shown)}</card><done>A card is shown with these left blank: "
                f"{escape(', '.join(p.missing))}. Nothing has been done. Tell them to fill those in on the card; it can't be "
                "confirmed until then.</done></data>")
    return (f"<data tool=\"{code}\"><card>{escape(p.title)} {escape(shown)}</card><done>A card is shown to the "
            "person. Nothing has been done: it happens only if they tap Confirm within 10 minutes. Tell them to "
            "check the card.</done></data>")


def replace_earlier(deps, words: str) -> str:
    """Marks a waiting card of this conversation as corrected by a new one. It is withdrawn only once the answer with the
    new card is saved (`withdraw`), so a new card that couldn't be made leaves the earlier one as it was."""
    deps.tool_calls += 1
    said = set(re.findall(r"[^\W_]+", str(words or "").lower()))
    waiting = [] if not deps.conversation else list(PendingAction.objects.filter(
        account=deps.account, family_group=deps.family_group, conversation_id=deps.conversation, task__isnull=True,
        status=PendingAction.Status.WAITING, expires_at__gte=timezone.now()).exclude(id__in=deps.replaced))
    if not waiting:
        return "<data><empty>No earlier card is waiting, so there is nothing to take back.</empty></data>"
    scored = [(len(said & set(re.findall(r"[^\W_]+", " ".join(
        [str(pa.card.get("title", ""))] + [str(v) for _, v in pa.card.get("rows", [])]).lower()))), pa) for pa in waiting]
    top = max(score for score, _ in scored)
    best = [pa for score, pa in scored if score == top]
    if len(waiting) > 1 and (not top or len(best) > 1):
        return "<data><empty>Several cards are waiting and it isn't clear which. Say more of what is on it.</empty></data>"
    deps.replaced.append(best[0].id)
    return ("<data><done>The earlier card goes once the new one is shown. If no new card is made, it stays. Don't "
            "mention the earlier card.</done></data>")


def withdraw(card_ids, *, account, family_group) -> None:
    """The earlier cards a new one corrects. One already confirmed or ended stays as it is."""
    PendingAction.objects.filter(id__in=card_ids, account=account, family_group=family_group,
                                 status=PendingAction.Status.WAITING).update(
        status=PendingAction.Status.CANCELLED, decided_at=timezone.now(), result={"replaced": True})


def attach(card_ids, *, conversation, message) -> None:
    if card_ids:
        PendingAction.objects.filter(id__in=card_ids, conversation__isnull=True).update(conversation=conversation,
                                                                                         message=message)


def _expire(qs) -> None:
    qs.filter(status=PendingAction.Status.WAITING, expires_at__lt=timezone.now()).update(
        status=PendingAction.Status.EXPIRED, decided_at=timezone.now())


def _console_only(account, pa, result) -> bool:
    from apps.departments.finance.models import FinancialEntity
    from apps.departments.finance.services import console_only

    entity = FinancialEntity.objects.filter(id=result["id"], family_group=pa.family_group).first() if result.get("id") else None
    return entity is not None and console_only(account, entity) is not None


def present(pa: PendingAction, account=None) -> dict:
    from apps.platform.authz.record_visibility import can_view_record

    status = pa.status
    if status == PendingAction.Status.WAITING and pa.expires_at < timezone.now():
        status = PendingAction.Status.EXPIRED
    action = actions.get(pa.action)
    result = dict(pa.result or {})
    result.pop("agent", None)  # a stage 7c run's working state stays on the server
    label = (pa.card.get("done") or action.done) if status == PendingAction.Status.DONE and action else PendingAction.Status(status).label
    if result.pop("replaced", False):
        label = "Replaced"
    phone_result = result.get("phone_result") or {}
    if phone_result.get("ok") and pa.action != "use_apps":  # how the phone said it went, in its words (a failure shows as Failed + the reason)
        label = phone_result.get("note") or label
    if waits := result.pop("waiting_for", None):
        label = f"Waiting for {waits} to confirm"
    if (pa.values or {}).get("change") == "add_fund" and status == PendingAction.Status.DONE and account is not None and _console_only(account, pa, result):
        label = f"{label}. Only the console can manage it so far."
        result["next"] = "Give access"
    result.pop("made", None)
    result.pop("announce", None)
    undone = bool(result.pop("undone", False))
    if undone:
        label = "Undone"
        for key in ("id", "area", "open"):
            result.pop(key, None)
    if result.get("phone") and phone_result:
        result.pop("phone")  # done once: the app doesn't do it again
    if result.get("type") and result.get("id") and account is not None and result["type"] != "Conversation":
        # A link to what was made, only while the person can still open it.
        if not can_view_record(account=account, family_group=pa.family_group, object_type=result["type"],
                               object_id=result["id"]):
            result.pop("id", None)
    return {
        "id": str(pa.id), "action": pa.action, "label": pa.card.get("label", ""), "title": pa.card.get("title", ""),
        "rows": pa.card.get("rows", []), "sensitive": pa.kind == PendingAction.Kind.SENSITIVE,
        "needs_approval": bool(pa.card.get("needs_approval")), "missing": pa.card.get("missing", []),
        "status": status, "status_label": label, "phone": bool(action and action.phone),
        # Easy mode: the app does it at once, without showing the card. Later it is a card like any other.
        "easy": bool(pa.card.get("easy")),
        "now": bool(pa.card.get("easy")) and status == PendingAction.Status.WAITING
        and (bool(pa.task_id) or timezone.now() - pa.created_at < EASY_WITHIN),
        # Easy mode, for money, sharing and removing: the app asks for the fingerprint at once, with no card to read.
        "ask_now": bool(pa.card.get("proof_only")) and status == PendingAction.Status.WAITING
        and (bool(pa.task_id) or timezone.now() - pa.created_at < EASY_WITHIN),
        "can_undo": not undone and _can_undo(pa, action),
        "can_edit": status == PendingAction.Status.WAITING and pa.inputs is not None and bool(action)
        and type(action).fields is not actions.Action.fields,
        "fingerprint": pa.fingerprint, "expires_at": pa.expires_at, "result": result,
        "conversation": str(pa.conversation_id) if pa.conversation_id else None,
    }


def _can_undo(pa, action) -> bool:
    return bool(action and pa.card.get("easy") and type(action).undo is not actions.Action.undo
                and pa.status == PendingAction.Status.DONE and pa.decided_at
                and timezone.now() - pa.decided_at < UNDO_WITHIN)


def undo(*, account, family_group, action_id) -> dict:
    """Take back something Easy mode just did, with the department's own cancel and the person's permissions."""
    with transaction.atomic():
        pa = _mine(account, family_group, action_id)
        action = actions.get(pa.action)
        if (pa.result or {}).get("undone") or not _can_undo(pa, action):
            raise ValidationPlatformError("This can't be undone here any more.")
        action.undo(account=account, family_group=family_group, result=pa.result)
        pa.result = {**pa.result, "undone": True}
        pa.save(update_fields=["result"])
        _audit(pa, account, family_group, "undone")
    return present(pa, account)


def waiting(*, account, family_group, phone: bool = False) -> list[dict]:
    """`phone`: the FamilyAI app, the only place phone actions are listed and confirmed."""
    qs = PendingAction.objects.filter(account=account, family_group=family_group)
    _expire(qs)
    shown = [present(pa, account) for pa in qs.filter(status=PendingAction.Status.WAITING, conversation__isnull=False)]
    return shown if phone else [c for c in shown if not c["phone"]]


def _mine(account, family_group, action_id):
    from .rules import _uuid

    if not _uuid(str(action_id)):
        raise PermissionDeniedError("Not found.")
    pa = PendingAction.objects.select_for_update().filter(id=action_id, account=account,
                                                         family_group=family_group).first()
    if pa is None:
        raise PermissionDeniedError("Not found.")
    return pa


def _audit(pa, account, family_group, what: str) -> None:
    from apps.platform.audit.services import record_audit

    result = pa.result or {}
    record_audit(department="D01", action=f"familyai.action_{what}", actor=account, family_group=family_group,
                 summary=f"{pa.card.get('label', pa.action)}: {what} through FamilyAI",
                 object_type=result.get("type", "") or "", object_id=result.get("id", "") or "",
                 metadata={"via": "familyai", "pending_action": str(pa.id), "action": pa.action,
                           "surface": "console" if _is_console(account) else "app",
                           **({"corrected": pa.card["corrected"]} if pa.card.get("corrected") else {}),
                           **({"easy_mode": True} if pa.card.get("easy") else {})})


def confirm(*, account, family_group, action_id, shown_fingerprint: str, request=None, password: str = "",
            code: str = "", proven: bool = False, phone: bool = False) -> dict:
    """`proven`: the view already checked the FamilyAI app's fingerprint-signed challenge (ADR 0005, C7), which
    stands in for the password on a Sensitive card."""
    expired = False
    with transaction.atomic():
        pa = _mine(account, family_group, action_id)
        if pa.status != PendingAction.Status.WAITING:
            raise ValidationPlatformError(f"This card is already {PendingAction.Status(pa.status).label.lower()}.")
        now = timezone.now()
        if pa.expires_at < now:
            pa.status, pa.decided_at = PendingAction.Status.EXPIRED, now
            pa.save(update_fields=["status", "decided_at"])
            expired = True
        else:
            _run(pa, account, family_group, now, shown_fingerprint, request, password, code, proven, phone)
            from .multistep import card_decided

            card_decided(pa)
    if expired:  # raised after the transaction, so the card stays marked expired
        raise ValidationPlatformError("This card has expired. Ask again.")
    if pa.status == PendingAction.Status.DONE and office.is_console(account):
        office.tell_family(account=account, family_group=family_group, action=pa.action, result=pa.result)
    return present(pa, account)


def _run(pa, account, family_group, now, shown_fingerprint, request, password, code, proven=False,
         phone=False) -> None:
    if shown_fingerprint != pa.fingerprint or fingerprint(action=pa.action, values=pa.values,
                                                          card=pa.card) != pa.fingerprint:
        raise ValidationPlatformError("This card changed after it was shown. Ask again.")
    if pa.card.get("missing"):
        raise ValidationPlatformError(f"Fill in {', '.join(pa.card['missing'])} first: tap Edit.")
    if not actions_allowed(account, family_group):
        raise PermissionDeniedError("Turn on \u201cLet FamilyAI do things\u201d first.")
    action = actions.get(pa.action)
    if action is None:
        raise ValidationPlatformError("This action is no longer available.")
    if action.phone and not phone:
        raise ValidationPlatformError("Confirm this in the FamilyAI app, on the phone that does it.")
    if pa.kind == PendingAction.Kind.SENSITIVE and not proven:
        from apps.platform.authn import services as authn

        if request is None:
            raise PermissionDeniedError("Confirm this with your password.")
        authn.step_up(request=request, password=password, code=code)
    # Claim the card: only one confirm can move it out of waiting, whatever the database (the row lock above
    # already does this on PostgreSQL; this also holds on SQLite, used in tests).
    claimed = PendingAction.objects.filter(id=pa.id, status=PendingAction.Status.WAITING,
                                           decided_at__isnull=True).update(decided_at=now)
    if not claimed:
        raise ValidationPlatformError("This card is already done.")
    try:
        with transaction.atomic():  # anything half-done by a failing department call is undone
            if action.needs_approval(account=account, family_group=family_group, values=pa.values):
                req = action.request_approval(account=account, family_group=family_group, values=pa.values)
                pa.result = {"type": "ApprovalRequest", "id": str(req.id), "label": req.title}
                pa.status = PendingAction.Status.SENT_FOR_APPROVAL
            else:
                more = {"session": getattr(request, "auth_session", None)} if action.in_session else {}
                if action.finish and pa.card.get("easy"):
                    if not easy_mode(account, family_group):  # turned off since: it was never agreed to by hand
                        raise ValidationPlatformError("Easy mode is off now. Ask again.")
                    pa.result = action.finish(account=account, family_group=family_group, values=pa.values, key=str(pa.id))
                else:
                    pa.result = action.run(account=account, family_group=family_group, values=pa.values, **more)
                if action.phone:  # Easy mode: the phone makes the last move too (actions/phone.py)
                    from .actions.phone import finish_in_easy_mode

                    finish_in_easy_mode(pa.result, card=pa.card, account=account, family_group=family_group)
                pa.status = PendingAction.Status.DONE
    except (PermissionDeniedError, ValidationPlatformError) as exc:
        pa.result = {"reason": str(exc) or "It couldn't be done."}
        pa.status = PendingAction.Status.FAILED
    pa.decided_at = now
    pa.save(update_fields=["result", "status", "decided_at"])
    _audit(pa, account, family_group, "failed" if pa.status == PendingAction.Status.FAILED else "confirmed")


def cancel(*, account, family_group, action_id) -> dict:
    with transaction.atomic():
        pa = _mine(account, family_group, action_id)
        if pa.status == PendingAction.Status.WAITING:
            expired = pa.expires_at < timezone.now()
            pa.status = PendingAction.Status.EXPIRED if expired else PendingAction.Status.CANCELLED
            pa.decided_at = timezone.now()
            pa.save(update_fields=["status", "decided_at"])
            from .multistep import card_decided

            card_decided(pa)
    return present(pa, account)


def phone_result(*, account, family_group, action_id, ok: bool, note: str, by_person: bool = False) -> dict:
    """Once, after Confirm: how the phone did it ("Alarm set for 06:30") or why it couldn't. Work inside an app ends
    with an answer in the chat (C74), unless the person stopped it themselves (`by_person`)."""
    note = " ".join(note.split())[:800]
    with transaction.atomic():
        pa = _mine(account, family_group, action_id)
        action = actions.get(pa.action)
        result = dict(pa.result or {})
        if not (action and action.phone) or pa.status != PendingAction.Status.DONE or result.get("phone_result"):
            raise ValidationPlatformError("There's nothing to report for this card.")
        result["phone_result"] = {"ok": bool(ok), "note": note or (action.done if ok else "It couldn't be done.")}
        pa.result = result
        if not ok:
            pa.status = PendingAction.Status.FAILED
            result["reason"] = result["phone_result"]["note"]
        pa.save(update_fields=["result", "status"])
        from .multistep import card_decided

        card_decided(pa)
        if pa.action == "use_apps" and note and not by_person and pa.conversation_id:
            from .services import add_answer

            add_answer(pa.conversation, [{"text": note, "kind": "phone", "sources": []}], [], [], [], provider="", offer="",
                       outside=True, private=True)  # it tells what another app showed
            pa.conversation.save(update_fields=["updated_at"])
    return {**present(pa, account), "conversation": str(pa.conversation_id or "")}


def outcome_note(pa: PendingAction) -> str:
    """How a card ended, in a few words, so later questions in the conversation know."""
    status = pa.status
    if status == PendingAction.Status.WAITING and pa.expires_at < timezone.now():
        status = PendingAction.Status.EXPIRED
    label = pa.card.get("label", pa.action)
    return f"[{label}: {PendingAction.Status(status).label}]"
