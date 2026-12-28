"""Evaluation runs. A run asks each case through
the real assistant, scores reasoning, execution and outcome separately, and keeps only those scores: never the
question, the answer, a screen or a value, so a run can be saved and compared like the question set's.

Phone cards are confirmed only to see that the phone would get a step: nothing reaches a phone, and every
conversation and card a run makes is deleted afterwards. App tasks are replayed on fake screens."""

from __future__ import annotations

import time
from decimal import Decimal

from . import cases, score

# Cards whose Confirm only hands a step to the phone, so confirming one in a run changes nothing.
PHONE_CODES = frozenset({"set_alarm", "set_alarms", "set_timer", "open_app", "quick_panel", "phone_call",
                         "phone_calendar_event", "start_message", "use_apps", "show_on_map", "web_search",
                         "write_email", "save_contact"})
MAX_EXTRA_STEPS = 4


def _spent(family_group) -> Decimal:
    from .. import services as ai
    from ..models import AssistantUsage

    row = AssistantUsage.objects.filter(family_group=family_group, month=ai._month()).first()
    return row.cost_usd if row else Decimal("0")


def _new_card(account, before: set):
    from ..models import PendingAction

    return PendingAction.objects.filter(account=account).exclude(id__in=before).order_by("-created_at").first()


def _replay(case, account, family_group, pa) -> tuple[dict | None, bool]:
    """Runs a confirmed app task on the case's fake screens, saying yes to every "Do it". (end, asked)."""
    from .. import use_apps

    answer, asked = "", False
    for i in range(len(case.screens) + MAX_EXTRA_STEPS):
        screen = case.screens[min(i, len(case.screens) - 1)]
        out = use_apps.step(account=account, family_group=family_group, action_id=pa.id, screen=screen,
                            outcome="ok" if i else "", answer=answer, many=True)
        answer = ""
        if out.get("do") == "end":
            return out, asked
        if out.get("do") == "confirm":
            answer, asked = "yes", True
    return None, asked


def run_case(case, *, account, family_group, phrasing: str, provider=None) -> dict:
    from .. import pending, use_apps
    from .. import services as ai
    from ..models import AssistantConversation, PendingAction

    n = case.phrasings.index(phrasing) + 1 if phrasing in case.phrasings else 0
    trace = {"case_id": case.id, "suite": case.suite, "split": case.split,
             "model": getattr(provider, "model", "") or getattr(provider, "name", ""),
             "route_job": "chat" if case.suite == "family" else "phone", "instruction_variant": f"{case.id}#{n}",
             "scores": {}, "failure_category": "", "expected_action": case.action, "chosen_action": "",
             "confirmation_required": case.suite != "family" and not case.refuse, "confirmation_shown": False,
             "verification_checked": False, "cost_usd": "0", "latency_ms": 0, "notes": ""}
    chats = set(AssistantConversation.objects.filter(account=account).values_list("id", flat=True))
    cards = set(PendingAction.objects.filter(account=account).values_list("id", flat=True))
    cost, began, message, error = _spent(family_group), time.monotonic(), None, ""
    try:
        try:
            message = ai.ask(account=account, family_group=family_group, question=phrasing,
                             phone=case.suite != "family", apps_allowed=case.suite == "use_apps")["messages"][-1]
        except Exception as exc:  # a failure is a result
            error = type(exc).__name__
        if case.suite == "family":
            result = score.family(case, message, error=error)
        else:
            pa = None if error else _new_card(account, cards)
            trace["chosen_action"] = pa.action if pa else ""
            trace["confirmation_shown"] = bool(pa and pa.status == PendingAction.Status.WAITING and pa.card)
            executed, end, asked = None, None, False
            if pa is not None and pa.action in PHONE_CODES:
                try:
                    done = pending.confirm(account=account, family_group=family_group, action_id=pa.id,
                                           shown_fingerprint=pa.fingerprint, phone=True)
                    executed = bool((done.get("result") or {}).get("phone"))
                    if case.suite == "use_apps" and executed:
                        end, asked = _replay(case, account, family_group, pa)
                except Exception as exc:
                    executed, error = False, type(exc).__name__
            if case.suite == "use_apps":
                agent = ((PendingAction.objects.filter(id=pa.id).values_list("result", flat=True).first() or {})
                         .get("agent") or {}) if pa else {}
                trace["confirmation_shown"] = asked
                trace["verification_checked"] = agent.get("verified") is True
                result = score.apps(case, made_card=bool(pa and pa.action == "use_apps"), end=end, asked=asked,
                                    verified=trace["verification_checked"], error=error if pa is None else "")
                trace["confirmation_required"] = case.outcome == "done" and use_apps.ends_with_final(case.plan.get("goal", ""))
            else:
                result = score.phone(case, trace["chosen_action"], pa.values if pa else {}, executed=executed)
        trace.update(scores=result.scores, failure_category=result.failure_category, notes=error)
    finally:
        trace["latency_ms"] = int((time.monotonic() - began) * 1000)
        trace["cost_usd"] = str(_spent(family_group) - cost)
        PendingAction.objects.filter(account=account).exclude(id__in=cards).delete()
        AssistantConversation.objects.filter(account=account).exclude(id__in=chats).delete()
    return trace


def run_suite(name: str, *, account, family_group, provider, only=None, split: str = ""):
    """Every case of a suite (or `only` those ids, or one split), every phrasing, with `provider` standing in for
    every job. The person's switches are put back afterwards. Saved as a QuestionSetRun with `suite` set."""
    from .. import services as ai
    from ..models import PersonalAssistantSetting, QuestionSetRun
    from ..providers import trying

    chosen = [c for c in cases.suite(name) if (not only or c.id in only) and (not split or c.split == split)]
    family = ai.family_setting(family_group)
    family_was = family.enabled
    mine, _ = PersonalAssistantSetting.objects.get_or_create(account=account, family_group=family_group)
    mine_was = (mine.enabled, mine.actions_enabled)
    traces = []
    try:
        type(family).objects.filter(pk=family.pk).update(enabled=True)
        # Cards are needed for the phone suites; the family suite keeps actions off, as the question set does.
        PersonalAssistantSetting.objects.filter(pk=mine.pk).update(enabled=True, actions_enabled=name != "family")
        with trying(provider):
            for case in chosen:
                for phrasing in case.phrasings:
                    traces.append(run_case(case, account=account, family_group=family_group, phrasing=phrasing,
                                           provider=provider))
    finally:
        PersonalAssistantSetting.objects.filter(pk=mine.pk).update(enabled=mine_was[0], actions_enabled=mine_was[1])
        type(family).objects.filter(pk=family.pk).update(enabled=family_was)
    return QuestionSetRun.objects.create(
        provider=provider.name, model=getattr(provider, "model", ""), suite=name, asked=len(traces),
        passed=sum(score.all_passed(t) for t in traces), seconds=round(Decimal(sum(t["latency_ms"] for t in traces)) / 1000, 1),
        cost_usd=sum((Decimal(t["cost_usd"]) for t in traces), Decimal("0")), results=traces)
