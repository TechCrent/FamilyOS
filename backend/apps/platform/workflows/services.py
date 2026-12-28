"""Workflows.

A workflow is a checklist across areas, from a template we wrote. A person does every step in the area's
own screen and marks it done here; nothing runs by itself. A step can wait on an approval: the money
request linked to it decides. If that's refused, the workflow stops and the starter is told. Cancelling
needs a reason and lists what was already done, for a person to undo by hand.
"""

from __future__ import annotations

from django.db import transaction
from django.utils import timezone

from apps.platform.authz.services import has_active_membership
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError

from .models import WorkflowDefinition, WorkflowInstance, WorkflowStep
from .templates import TEMPLATES

S = WorkflowStep.Status
I = WorkflowInstance.Status
OPEN = (I.ACTIVE,)
FINISHED = (S.DONE, S.SKIPPED)  # nothing more to do on the step
# Money requests (and other payments) as a gate: still waiting, approved, or turned down.
WAITING_DECISION = ("requested", "pending_approval")
APPROVED = ("approved", "initiated", "settled", "released", "acknowledged")
REFUSED = ("rejected", "failed", "not_released", "cancelled")


def _definition(code):
    t = TEMPLATES.get(code)
    if t is None:
        raise ValidationPlatformError("Unknown workflow.")
    d, _ = WorkflowDefinition.objects.update_or_create(code=code, defaults={
        "title": t["title"], "description": t["description"], "owning_department": t["department"],
        "participating_departments": sorted({s["area"] for s in t["steps"]}), "definition": t, "is_enabled": True})
    return d, t


def _member(account, family_group):
    if not has_active_membership(person=account.person, family_group=family_group):
        raise PermissionDeniedError("Not found.")


def _people(instance) -> set[str]:
    return {str(instance.created_by_id), *(instance.metadata or {}).get("participants", [])}


def may_see(account, instance) -> bool:
    from apps.surfaces.console import manages_family

    return str(account.id) in _people(instance) or manages_family(account, instance.family_group)


def get(*, account, family_group, workflow_id) -> WorkflowInstance:
    w = WorkflowInstance.objects.filter(id=workflow_id, family_group=family_group, is_archived=False).first()
    if w is None or not may_see(account, w):
        raise PermissionDeniedError("Not found.")
    return w


def start(*, account, family_group, template: str, title: str = "", participants=()) -> WorkflowInstance:
    """Anyone in the family may start one: the first steps are things any member can do in their area."""
    from apps.platform.identity.models import UserAccount
    from apps.surfaces.console import is_console_office

    _member(account, family_group)
    definition, t = _definition(template)
    if not isinstance(participants or [], list | tuple) or not all(isinstance(u, str) for u in participants or []):
        raise ValidationPlatformError("Choose who takes part as a list of people.")
    people = []
    for username in dict.fromkeys(participants or []):
        who = UserAccount.objects.filter(username=username, is_active=True).first()
        if who is None or not has_active_membership(person=who.person, family_group=family_group):
            raise ValidationPlatformError(f"{username} isn't in this family.")
        if is_console_office(who):
            raise ValidationPlatformError("The console can't take part. Choose a family member.")
        if who.id != account.id:  # whoever starts it is in it already
            people.append(str(who.id))
    with transaction.atomic():
        w = WorkflowInstance.objects.create(family_group=family_group, definition=definition, created_by=account,
                                            title=(title or t["title"]).strip()[:255], status=I.ACTIVE,
                                            metadata={"template": template, "participants": people})
        for i, step in enumerate(t["steps"]):
            WorkflowStep.objects.create(instance=w, key=step["key"], position=i,
                                        status=S.READY if not step.get("after") else S.WAITING)
    from apps.platform.notifications.services import create_notification
    from apps.surfaces.console import name_of

    for pid in people:
        create_notification(recipient=UserAccount.objects.get(id=pid), department="D01", family_group=family_group,
                            title=f"{name_of(account)} added you to “{w.title}”", body="A step-by-step workflow you can help with.",
                            locked_preview="Workflow update", source_object_type="WorkflowInstance", source_object_id=str(w.id))
    return w


def _template_step(w, key):
    return next(s for s in TEMPLATES[w.metadata["template"]]["steps"] if s["key"] == key)


def _release(w):
    """Steps whose earlier steps are all done become ready; the workflow is done when every step is."""
    steps = {s.key: s for s in w.steps.all()}
    for s in steps.values():
        if s.status == S.WAITING and all(steps[a].status in FINISHED for a in _template_step(w, s.key).get("after", [])):
            s.status = S.READY
            s.save(update_fields=["status", "updated_at"])
    if all(s.status in FINISHED for s in steps.values()):
        w.status = I.DONE
        w.save(update_fields=["status", "updated_at"])


def _stop(w, step, why):
    from apps.platform.notifications.services import create_notification

    step.status = S.REFUSED
    step.save(update_fields=["status", "updated_at"])
    w.status = I.STOPPED
    w.metadata = {**(w.metadata or {}), "stopped_because": why}
    w.save(update_fields=["status", "metadata", "updated_at"])
    if w.created_by_id:
        create_notification(recipient=w.created_by, department="D01", family_group=w.family_group,
                            title=f"Stopped: {w.title}", body=f"{_template_step(w, step.key)['title']}: {why}",
                            locked_preview="Workflow update", source_object_type="WorkflowInstance", source_object_id=str(w.id))


def refresh_gates(w) -> None:
    """Gated steps follow their money request: approved → done, refused → the workflow stops (8.5).
    Locked and re-checked, so two people looking at once can't stop it twice or undo a cancel."""
    from apps.departments.finance.models import PaymentRequest

    if w.status not in OPEN or not w.steps.filter(status=S.WAITING_APPROVAL).exists():
        return
    with transaction.atomic():
        w = WorkflowInstance.objects.select_for_update().get(id=w.id)
        if w.status not in OPEN:
            return
        _refresh_locked(w, PaymentRequest)


def _refresh_locked(w, PaymentRequest) -> None:
    for step in w.steps.filter(status=S.WAITING_APPROVAL):
        pr = PaymentRequest.objects.filter(id=step.linked_id).first()
        if pr is None:
            continue
        if pr.status in APPROVED:
            step.status, step.done_at = S.DONE, timezone.now()
            step.save(update_fields=["status", "done_at", "updated_at"])
        elif pr.status in REFUSED:
            _stop(w, step, {"rejected": "the money request was refused", "cancelled": "the money request was withdrawn",
                            "not_released": "the money wasn't released"}.get(pr.status, "the payment failed"))
            return
    _release(w)


def _step(w, key) -> WorkflowStep:
    s = w.steps.filter(key=key).first()
    if s is None:
        raise ValidationPlatformError("Unknown step.")
    return s


def _check_open(w, account):
    if w.status not in OPEN:
        raise ValidationPlatformError("This workflow isn't running any more.")
    if not may_see(account, w):
        raise PermissionDeniedError("Not found.")


def complete(*, account, w, key, note: str = "") -> WorkflowStep:
    with transaction.atomic():
        w = WorkflowInstance.objects.select_for_update().get(id=w.id)
        _check_open(w, account)
        step = _step(w, key)
        if _template_step(w, key).get("gate"):
            raise ValidationPlatformError("Link the money request; this step is done when it's approved.")
        if step.status != S.READY:
            raise ValidationPlatformError("Earlier steps come first." if step.status == S.WAITING else "This step is already done.")
        step.status, step.done_by, step.done_at, step.note = S.DONE, account, timezone.now(), (note or "").strip()[:300]
        step.save()
        _join(w, account)
        _release(w)
    return step


def skip(*, account, w, key) -> WorkflowStep:
    """Mark an optional step as not needed, so the workflow can finish without it."""
    with transaction.atomic():
        w = WorkflowInstance.objects.select_for_update().get(id=w.id)
        _check_open(w, account)
        step = _step(w, key)
        if not _template_step(w, key).get("optional"):
            raise ValidationPlatformError("This step can't be left out.")
        if step.status != S.READY:
            raise ValidationPlatformError({S.WAITING: "Earlier steps come first.",
                                           S.WAITING_APPROVAL: "This step is waiting for its request to be decided."}
                                          .get(step.status, "This step is already done."))
        step.status, step.done_by, step.done_at = S.SKIPPED, account, timezone.now()
        step.save()
        _join(w, account)
        _release(w)
    return step


def _join(w, account):
    people = set((w.metadata or {}).get("participants", []))
    if str(account.id) != str(w.created_by_id) and str(account.id) not in people:
        w.metadata = {**w.metadata, "participants": sorted(people | {str(account.id)})}
        w.save(update_fields=["metadata", "updated_at"])


def candidates(*, account, w, key) -> list[dict]:
    """Money requests this person made since the workflow started, to link to a gated step."""
    from apps.departments.finance.models import PaymentRequest

    if not _template_step(w, key).get("gate"):
        return []
    rows = PaymentRequest.objects.filter(requester=account, entity__family_group=w.family_group, status__in=WAITING_DECISION,
                                         created_at__gte=w.created_at).select_related("entity").order_by("-created_at")[:20]
    return [{"id": str(r.id), "reference": r.reference, "description": r.description, "amount": str(r.amount),
             "currency": r.currency, "fund": r.entity.name, "status": r.get_status_display()} for r in rows]


def link(*, account, w, key, linked_id) -> WorkflowStep:
    from apps.departments.finance.models import PaymentRequest

    with transaction.atomic():
        w = WorkflowInstance.objects.select_for_update().get(id=w.id)
        _check_open(w, account)
        step = _step(w, key)
        if _template_step(w, key).get("gate") != "PaymentRequest":
            raise ValidationPlatformError("This step doesn't wait on a money request.")
        if step.status != S.READY:
            raise ValidationPlatformError("Earlier steps come first." if step.status == S.WAITING else "This step already has its request.")
        pr = PaymentRequest.objects.filter(id=linked_id, requester=account, entity__family_group=w.family_group).first()
        if pr is None:
            raise ValidationPlatformError("Pick one of your own money requests.")
        if pr.status not in WAITING_DECISION:
            raise ValidationPlatformError("Pick a request that's still waiting for a decision.")
        step.status, step.done_by, step.linked_type, step.linked_id = S.WAITING_APPROVAL, account, "PaymentRequest", str(pr.id)
        step.save()
        _join(w, account)
    refresh_gates(w)
    return step


def cancel(*, account, w, reason: str) -> list[str]:
    """Anyone in it may cancel, with a reason. Nothing is undone automatically: the steps already done
    are listed, for a person to undo by hand (8.6)."""
    reason = (reason or "").strip()
    if not reason:
        raise ValidationPlatformError("Say why, so it's clear later.")
    from apps.surfaces.console import manages_family

    if str(account.id) != str(w.created_by_id) and not manages_family(account, w.family_group):
        raise PermissionDeniedError("Only the person who started it can cancel it.")
    with transaction.atomic():
        w = WorkflowInstance.objects.select_for_update().get(id=w.id)
        _check_open(w, account)
        done = [_template_step(w, s.key)["title"] for s in w.steps.filter(status=S.DONE)]
        w.steps.exclude(status__in=FINISHED).update(status=S.CANCELLED)
        w.status = I.CANCELLED
        w.metadata = {**(w.metadata or {}), "cancelled_because": reason, "cancelled_by": str(account.id)}
        w.save(update_fields=["status", "metadata", "updated_at"])
    return done


# ---- what each person sees ------------------------------------------------------------------------------


def _link_view(account, w, step) -> dict | None:
    """The linked record, if any, as this person may see it; otherwise the step is a "Restricted step" (8.7)."""
    from apps.platform.authz.record_visibility import can_view_record

    if not step.linked_id:
        return {}
    from apps.departments.finance.models import PaymentRequest

    pr = PaymentRequest.objects.filter(id=step.linked_id).select_related("entity").first()
    if pr is None or not can_view_record(account=account, family_group=w.family_group, object_type="FinancialEntity",
                                         object_id=str(pr.entity_id)):
        return None
    return {"type": "PaymentRequest", "id": str(pr.id), "reference": pr.reference, "status": pr.get_status_display(),
            "fund_id": str(pr.entity_id)}


def _people_names(w) -> list[str]:
    """Everyone taking part besides whoever started it."""
    from apps.platform.identity.models import UserAccount
    from apps.surfaces.console import name_of

    ids = [i for i in (w.metadata or {}).get("participants", []) if i != str(w.created_by_id)]
    return sorted((name_of(a) for a in UserAccount.objects.filter(id__in=ids).select_related("person")), key=str.lower)


def present(account, w, refresh: bool = True) -> dict:
    from apps.surfaces.console import name_of

    if refresh:
        refresh_gates(w)
    w.refresh_from_db()
    steps = []
    for s in w.steps.select_related("done_by"):
        t = _template_step(w, s.key)
        link_view = _link_view(account, w, s)
        if link_view is None:
            steps.append({"key": s.key, "title": "Restricted step", "restricted": True, "status": s.status})
            continue
        steps.append({"key": s.key, "title": t["title"], "area": t["area"], "gate": bool(t.get("gate")),
                      "optional": bool(t.get("optional")),
                      "after": t.get("after", []), "status": s.status, "status_label": s.get_status_display(),
                      "done_by": name_of(s.done_by) if s.done_by_id else None, "done_at": s.done_at, "note": s.note,
                      "linked": link_view or None, "restricted": False})
    meta = w.metadata or {}
    return {"id": str(w.id), "title": w.title, "template": meta.get("template"), "status": w.status,
            "status_label": w.get_status_display(), "started_by": name_of(w.created_by) if w.created_by_id else None,
            "started_at": w.created_at, "stopped_because": meta.get("stopped_because"),
            "cancelled_because": meta.get("cancelled_because"), "steps": steps, "people": _people_names(w),
            "done": sum(1 for s in steps if s["status"] in FINISHED), "total": len(steps)}


def mine(*, account, family_group) -> list[dict]:
    rows = WorkflowInstance.objects.filter(family_group=family_group, is_archived=False,
                                           metadata__template__isnull=False).order_by("-created_at")[:50]
    # The list is a light summary: no gate checks here (the workflow's own page does them).
    out = []
    for w in rows:
        if not may_see(account, w):
            continue
        steps = list(w.steps.all())
        out.append({"id": str(w.id), "title": w.title, "status": w.status, "status_label": w.get_status_display(),
                    "done": sum(1 for x in steps if x.status in FINISHED), "total": len(steps),
                    "started_by": None})
    return out
