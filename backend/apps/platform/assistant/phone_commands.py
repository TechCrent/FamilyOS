"""Phone commands (FamilyAI stage 8: short requests like "timer 10 minutes"
or "open WhatsApp" that need nothing from the family's records, so they may go to a provider that isn't trusted with
family data. Used only when the console gives the "phone" job a provider; until then everything goes the usual way.

What leaves the server is the request itself and the time. Not who is asking, memories, history, records, texts or
notifications. The provider only says which command it is; the card is made here, and nothing about it (a contact's
number, say) goes back. Anything that isn't plainly a command goes to the trusted provider."""

from __future__ import annotations

import re

from django.utils import timezone

MAX_CHARS = 80

_TIME = (r"(?:\d{1,2}(?:[:.]\d{2})?|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|noon|midnight)"
         r"(?: ?(?:am|pm|a\.m\.|p\.m\.|o'?clock))?(?: in the (?:morning|afternoon|evening)| at night| tonight| tomorrow(?: morning)?)?")
_AMOUNT = r"(?:\d{1,4}(?:\.\d)?|a|an|one|two|three|five|ten|fifteen|twenty|thirty|forty|forty-five|sixty|ninety|half an?)"
_LENGTH = rf"{_AMOUNT}[- ]?(?:seconds?|secs?|minutes?|mins?|hours?|hrs?)(?: (?:and )?{_AMOUNT}[- ]?(?:seconds?|secs?|minutes?|mins?))?"
_POLITE = r"(?:(?:please|can you|could you) )?"
_START = r"(?:(?:set|start|put on) )?"
_APPS = r"whatsapp|(?:the )?camera|clock|calendar|maps|gallery|photos|browser|chrome|settings|phone|messages|email|gmail|music|youtube|calculator"
_PANELS = r"wi-?fi|mobile data|data|bluetooth|nfc|(?:the )?volume"

# Whole sentences only: one extra word ("timer for Dad's medicine") and it isn't a plain command.
_COMMANDS = [re.compile(rf"{_POLITE}{body}(?: please)?", re.IGNORECASE) for body in (
    rf"{_START}(?:an? |the |my )?alarm (?:for |at )?{_TIME}",
    rf"wake me(?: up)? at {_TIME}",
    rf"{_START}(?:an? )?(?:timer (?:for |of )?{_LENGTH}|{_LENGTH} timer)",
    rf"(?:open|launch|start) (?:{_APPS})",
    rf"(?:turn|switch) (?:on |off )?(?:{_PANELS})(?: on| off)?",
    r"(?:call|ring|phone) (?:my )?(?:mum|mom|mother|dad|father|wife|husband|brother|sister|grandma|grandpa)",
)]

INSTRUCTIONS = """Turn one short phone request into one command. Reply only with the command and what it needs:
- "set_alarm": "time" as HH:MM in 24-hour time.
- "set_timer": "seconds", the whole length in seconds.
- "open_app": "name", the app.
- "quick_switch": "name", one of wifi, internet (mobile data), bluetooth, nfc, volume.
- "phone_call": "name", who to call, as they said it.
- "none" when it is anything else or you aren't sure.
Leave what a command doesn't use empty, or 0."""

SCHEMA = {
    "type": "object",
    "properties": {
        "command": {"type": "string", "enum": ["set_alarm", "set_timer", "open_app", "quick_switch", "phone_call", "none"]},
        "time": {"type": "string"},
        "seconds": {"type": "integer"},
        "name": {"type": "string"},
    },
    "required": ["command", "time", "seconds", "name"],
    "additionalProperties": False,
}


def is_command(question: str) -> bool:
    q = question.strip().rstrip(".!?").strip()
    return len(q) <= MAX_CHARS and any(c.fullmatch(q) for c in _COMMANDS)


def routed() -> bool:
    """Only when the console has given this job a provider, and that provider can be used now."""
    from .providers import get_provider
    from .providers import routed as route_for

    return route_for("phone") is not None and get_provider("phone").ready()[0]


def prompt(question: str) -> str:
    return f"(Now: {timezone.localtime():%A %H:%M}.) {question}"


def _inputs(data: dict) -> tuple[str, dict] | None:
    command, name = data.get("command"), str(data.get("name") or "").strip()[:60]
    if command == "set_alarm" and re.fullmatch(r"([01]?\d|2[0-3]):[0-5]\d", str(data.get("time") or "")):
        return "set_alarm", {"time": data["time"], "label": ""}
    if command == "set_timer":
        try:
            seconds = int(data.get("seconds") or 0)
        except (TypeError, ValueError):
            return None
        return ("set_timer", {"minutes": seconds // 60, "seconds": seconds % 60, "label": ""}) if seconds > 0 else None
    if command == "open_app" and name:
        return "open_app", {"app": name}
    if command == "quick_switch" and name:
        return "quick_panel", {"panel": name}
    if command == "phone_call" and name:
        return "phone_call", {"to": name}
    return None


def make_card(deps, data: dict | None) -> bool:
    """Makes the card for the command. False when there's none: the question then goes the usual, trusted way."""
    from .pending import prepare

    made = _inputs(data or {})
    if made is None:
        return False
    before = len(deps.cards)
    prepare(deps, *made)
    return len(deps.cards) > before
