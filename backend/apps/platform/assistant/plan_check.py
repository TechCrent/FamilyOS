"""Before a plan is shown: can every step be done?

The AI names what each step uses, and this checks it against what a step really gets for this person, on this device,
with their switches as they are now. The steps are then run with exactly those tools (`tools_for`), so a plan that
passed isn't short of a tool later. No AI call is made here. Whether the person may do a particular thing is still
decided by the department, when the step's card is prepared and again when it is confirmed."""

from __future__ import annotations

from decimal import Decimal

from django.utils import timezone

ANSWER = "answer"  # a step that only works something out, or writes it, from the steps before it
# Of no use in a step: what they put under an answer isn't shown there.
_NOT_IN_STEPS = frozenset({"take_me_to", "show_pictures", "open_web_page"})
_LOOK_UP_CHANGES = frozenset({"changes_i_can_prepare", "prepare_change"})
_ONLY_THE_PHONE_HAS = frozenset({"my_texts", "my_calls", "my_notifications"})


def usable(session) -> bool:
    """Whether this signed-in session could open a page now."""
    return bool(session and session.is_active and not session.revoked_at and not session.is_locked
                and (not session.expires_at or session.expires_at > timezone.now()))


def ended(session) -> bool:
    """Signed out, or run out. A locked one isn't: the person unlocks it to confirm a card."""
    return bool(session and (not session.is_active or session.revoked_at
                             or (session.expires_at and session.expires_at <= timezone.now())))


def tools_for(account, family_group, *, phone: bool, session) -> list:
    """The tools one step gets."""
    from . import office, proactive, web
    from .tools import act, all_tools

    offered = all_tools(actions=True, phone=phone, plans=False, reminders=proactive.reminders_on(account, family_group),
                        pages=session is not None, office=office.is_console(account), web=web.allowed(account, family_group))
    return [fn for fn in offered if fn.__name__ not in _NOT_IN_STEPS] + act.STEP_TOOLS


def makes_a_card(uses: str) -> bool:
    from .changes import CHANGES
    from .tools import act

    names = {fn.__name__ for fn in act.ACTION_TOOLS + act.PHONE_TOOLS + act.REMINDER_TOOLS} - _LOOK_UP_CHANGES
    return uses in CHANGES or uses in names


def problem(uses: str, *, offered: set[str], account) -> str:
    """Why a step can't be done, in plain words. Empty when it can."""
    from . import office
    from .changes import CHANGES
    from .tools import act, by_name

    if uses in CHANGES:
        if CHANGES[uses].mine and office.is_console(account):
            return "each person does that from their own phone"
        return ""
    if uses in _LOOK_UP_CHANGES:
        return "say which change it is, by its name in changes_i_can_prepare"
    if uses == ANSWER or uses in offered:
        return ""
    if uses in {fn.__name__ for fn in act.REMINDER_TOOLS}:
        return "reminders are turned off"
    if uses in {fn.__name__ for fn in act.PHONE_TOOLS}:
        return "that can only be done from the phone, in FamilyAI"
    if uses in {fn.__name__ for fn in act.APP_TOOLS}:
        return "work inside another app can't be part of a plan: it has to be asked for by itself"
    if uses in _ONLY_THE_PHONE_HAS:
        return "texts, calls and notifications can't be read in a plan: they have to be asked about by themselves"
    if uses in by_name():
        return "that isn't available in a plan"
    return "there is no way to do that here"


def problems(steps: list[dict], *, account, family_group, phone: bool, session) -> list[tuple[int, str, str]]:
    """(step number, its words, why not) of each step that can't be done."""
    offered = {fn.__name__ for fn in tools_for(account, family_group, phone=phone, session=session)}
    found = [(n, s["text"], problem(s["uses"], offered=offered, account=account)) for n, s in enumerate(steps, 1)]
    return [x for x in found if x[2]]


def steps_left(account, family_group) -> int:
    """About how many steps this person's remaining usage covers."""
    from . import allowance

    each = allowance.each_question(account, family_group)
    return int(allowance.left_for(account, family_group) / each) if each > Decimal("0") else 10_000
