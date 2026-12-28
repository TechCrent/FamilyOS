"""Phone actions (FamilyAI stage 3F; ADR 0004). Like every action, the AI only prepares a card. The server runs
nothing on the phone: Confirm returns what the phone should do ("phone"), the FamilyAI app does it with Android's
own apps, and reports back how it went. Only offered, and only confirmed, in the FamilyAI app.

None of them sends or calls by itself: a call opens the dialer with the number (the person presses Call), a message
opens SMS or WhatsApp with the text (the person presses Send), a calendar event opens the phone's calendar filled in
(the person saves it). An alarm or timer is set straight away: the card was the confirmation."""

from __future__ import annotations

import datetime
import re

from django.conf import settings
from django.utils import timezone

from . import Action, ActionError, Field, Prepared, later_end, moment, text, when

PHONE_TYPES = ("mobile", "personal_mobile", "phone", "landline", "whatsapp", "sms")

# Apps FamilyAI may open, by the words people use. The phone opens each through Android's own intent for that
# kind of app, or the named package (listed in the app's manifest queries): never any app it finds.
APPS = {
    "whatsapp": "WhatsApp", "camera": "Camera", "clock": "Clock", "calendar": "Calendar", "maps": "Maps",
    "gallery": "Gallery", "browser": "Browser", "settings": "Settings", "phone": "Phone", "messages": "Messages",
    "email": "Email", "music": "Music", "youtube": "YouTube", "calculator": "Calculator", "family": "Family app",
}
APP_WORDS = {
    "photos": "gallery", "pictures": "gallery", "chrome": "browser", "internet": "browser", "dialer": "phone",
    "sms": "messages", "texts": "messages", "mail": "email", "gmail": "email", "alarm": "clock", "alarms": "clock",
    "timer": "clock", "google maps": "maps", "family app": "family", "family family": "family",
    "family family os": "family", "yt": "youtube",
}
NAMED = "name:"  # any other app, by the name under its icon: the phone finds it


def app_choice(app) -> tuple[str, str] | None:
    """(what the phone opens, the name shown) for an app as the person called it."""
    said = " ".join(str(app or "").split())[:60]
    word = re.sub(r"^(?:the|my) | app$", "", said.lower()).strip()
    key = word if word in APPS else APP_WORDS.get(word) or APP_WORDS.get(f"{word} app")
    if key:
        return key, APPS[key]
    name = re.sub(r"^(?:the|my) | app$", "", said, flags=re.IGNORECASE).strip()
    return (NAMED + name, name) if len(re.sub(r"\W", "", name)) >= 2 else None


def _digits(number: str) -> str:
    return re.sub(r"\D", "", number or "")


def looks_like_number(value: str) -> bool:
    return bool(re.fullmatch(r"\+?[\d\s().-]{6,20}", (value or "").strip())) and len(_digits(value)) >= 6


def dial_number(value: str) -> str:
    """A number as the dialer takes it: digits, with a leading + kept."""
    v = (value or "").strip()
    return ("+" if v.startswith("+") else "") + _digits(v)


def international(value: str) -> str:
    """For WhatsApp, digits with the country code: a local number (0...) gets HOME_DIAL_CODE, if it is set."""
    d = _digits(value)
    if (value or "").strip().startswith("00"):
        d = d[2:]
    elif d.startswith("0") and settings.HOME_DIAL_CODE:
        d = settings.HOME_DIAL_CODE + d[1:]
    return d


def contact_number(*, account, family_group, name: str, prefer: str = "", types=PHONE_TYPES,
                   what: str = "phone number") -> tuple[str, str] | None:
    """(display name, number) of a family-app contact this person can see, by name; None if there is none, so the
    phone looks in its own contacts. Several matches: ask which one. `types`: the kind of channel wanted."""
    from apps.departments.contacts.services import serialize_record, visible_contact_records

    words = " ".join(str(name or "").split()).lower().split()
    if not words:
        raise ActionError("Say who it is for.")
    found = []
    for r in visible_contact_records(account=account, family_group=family_group, include_inactive=False)[:2000]:
        shown = (r.identity.display_name or "").lower()
        if all(w in shown for w in words):
            found.append(r)
    if not found:
        return None
    exact = [r for r in found if (r.identity.display_name or "").lower() == " ".join(words)]
    if len(found) > 1 and len(exact) != 1:
        names = ", ".join(sorted({r.identity.display_name for r in found})[:5])
        raise ActionError(f"More than one contact matches {name}: {names}. Ask which one.")
    record = exact[0] if exact else found[0]
    channels = [c for c in serialize_record(record=record, account=account, family_group=family_group)["channels"]
                if c["channel_type"] in types and c.get("status", "current") == "current" and c["value"]]
    if not channels:
        raise ActionError(f"{record.identity.display_name} has no {what} you can see.")

    def rank(c):
        return (c["channel_type"] != prefer, not c.get("is_preferred"), not c.get("is_primary"))

    return record.identity.display_name, sorted(channels, key=rank)[0]["value"]


def _who(*, account, family_group, to: str, prefer: str = "") -> dict:
    to = text(to, what="person or number", limit=120)
    if looks_like_number(to):
        return {"name": "", "number": to.strip(), "lookup": ""}
    hit = contact_number(account=account, family_group=family_group, name=to, prefer=prefer)
    if hit:
        return {"name": hit[0], "number": hit[1], "lookup": ""}
    return {"name": to, "number": "", "lookup": to}  # the phone looks in its own contacts


def _number_row(who: dict) -> tuple[str, str]:
    if who["number"]:
        return ("Number", who["number"])
    return ("Number", "From your phone's contacts")


def _to(values) -> Field:
    return Field("to", "To", values["name"] or values["number"], required=True)


class PhoneAction(Action):
    phone = True

    def phone_step(self, values) -> dict:
        raise NotImplementedError

    def run(self, *, account, family_group, values) -> dict:
        return {"phone": self.phone_step(values), "label": self.label}


class Call(PhoneAction):
    code = "phone_call"
    label = "Call someone"
    done = "Dialer opened"

    def prepare(self, *, account, family_group, to="", **kw) -> Prepared:
        who = _who(account=account, family_group=family_group, to=to)
        return Prepared(title="Call this person?", values=who,
                        rows=[("To", who["name"] or who["number"]), _number_row(who),
                              ("Note", "The phone app opens with the number. You press Call.")])

    def fields(self, *, account, family_group, inputs, values) -> list[Field]:
        return [_to(values)]

    def phone_step(self, values) -> dict:
        return {"do": "call", "name": values["name"], "number": dial_number(values["number"]),
                "lookup": values["lookup"]}


class SetAlarm(PhoneAction):
    code = "set_alarm"
    label = "Set an alarm"
    easy = "always"
    done = "Alarm set"

    def prepare(self, *, account, family_group, time="", label="", **kw) -> Prepared:
        m = re.fullmatch(r"\s*(\d{1,2})[:.](\d{2})\s*", str(time or ""))
        if not m or int(m.group(1)) > 23 or int(m.group(2)) > 59:
            raise ActionError("The alarm time must be like 06:30, in 24-hour time.")
        hour, minute = int(m.group(1)), int(m.group(2))
        name = text(label, what="alarm label", limit=60, required=False)
        return Prepared(title="Set this alarm?", values={"hour": hour, "minute": minute, "label": name},
                        rows=[("Time", f"{hour:02d}:{minute:02d}")] + ([("Label", name)] if name else [])
                        + [("Note", "It's set in your phone's clock app straight away.")])

    def fields(self, *, account, family_group, inputs, values) -> list[Field]:
        return [Field("time", "Time", f"{values['hour']:02d}:{values['minute']:02d}", "time", required=True),
                Field("label", "Label", values["label"])]

    def phone_step(self, values) -> dict:
        return {"do": "alarm", "hour": values["hour"], "minute": values["minute"], "label": values["label"]}


class SetAlarms(PhoneAction):
    """Many alarms on one card (stage 4: one Confirm, each checked on the phone where it can be,
    and the card says how many worked."""

    code = "set_alarms"
    label = "Set several alarms"
    easy = "always"
    done = "Alarms sent to the clock app"
    MOST = 30

    def prepare(self, *, account, family_group, times=None, label="", **kw) -> Prepared:
        if not isinstance(times, list) or not times:
            raise ActionError("Say the alarm times, like 06:00 and 06:30.")
        found = set()
        for t in times:
            m = re.fullmatch(r"\s*(\d{1,2})[:.](\d{2})\s*", str(t or ""))
            if not m or int(m.group(1)) > 23 or int(m.group(2)) > 59:
                raise ActionError(f"\"{str(t)[:20]}\" isn't a time like 06:30, in 24-hour time.")
            found.add((int(m.group(1)), int(m.group(2))))
        if len(found) < 2:
            raise ActionError("For one alarm, use a single alarm card.")
        if len(found) > self.MOST:
            raise ActionError(f"At most {self.MOST} alarms on one card. Ask for the rest after.")
        name = text(label, what="alarm label", limit=60, required=False)
        alarms = [{"hour": h, "minute": m} for h, m in sorted(found)]
        shown = ", ".join(f"{a['hour']:02d}:{a['minute']:02d}" for a in alarms)
        return Prepared(title=f"Set these {len(alarms)} alarms?", values={"alarms": alarms, "label": name},
                        rows=[("Times", shown)] + ([("Label", name)] if name else [])
                        + [("Note", "They're set in your phone's clock app straight away, and the card says how "
                                    "many worked.")])

    def fields(self, *, account, family_group, inputs, values) -> list[Field]:
        return [Field("times", "Times", [f"{a['hour']:02d}:{a['minute']:02d}" for a in values["alarms"]], "lines", required=True),
                Field("label", "Label", values["label"])]

    def phone_step(self, values) -> dict:
        return {"do": "alarms", "alarms": values["alarms"], "label": values["label"]}


class SetTimer(PhoneAction):
    code = "set_timer"
    label = "Set a timer"
    easy = "always"
    done = "Timer sent to the clock app"

    def prepare(self, *, account, family_group, minutes=0, seconds=0, label="", **kw) -> Prepared:
        try:
            total = int(round(float(minutes or 0) * 60 + float(seconds or 0)))
        except (TypeError, ValueError) as exc:
            raise ActionError("Say how long the timer is.") from exc
        if not 1 <= total <= 24 * 3600:
            raise ActionError("A timer can be from 1 second to 24 hours.")
        name = text(label, what="timer label", limit=60, required=False)
        h, rest = divmod(total, 3600)
        mins, secs = divmod(rest, 60)
        length = " ".join(p for p in (f"{h} h" if h else "", f"{mins} min" if mins else "", f"{secs} s" if secs else "") if p)
        return Prepared(title="Start this timer?", values={"seconds": total, "label": name},
                        rows=[("Length", length)] + ([("Label", name)] if name else [])
                        + [("Note", "It starts in your phone's clock app straight away.")])

    def fields(self, *, account, family_group, inputs, values) -> list[Field]:
        return [Field("minutes", "Minutes", str(values["seconds"] // 60), "number"),
                Field("seconds", "Seconds", str(values["seconds"] % 60), "number"),
                Field("label", "Label", values["label"])]

    def phone_step(self, values) -> dict:
        return {"do": "timer", "seconds": values["seconds"], "label": values["label"]}


class PhoneCalendarEvent(PhoneAction):
    code = "phone_calendar_event"
    label = "Add to the phone's calendar"
    easy = "always"
    done = "Calendar opened"

    def prepare(self, *, account, family_group, title="", starts_at="", ends_at="", location="", description="",
                **kw) -> Prepared:
        name = text(title, what="event title", limit=200)
        start = moment(starts_at, what="start")
        end = moment(ends_at, what="end") if ends_at else start + datetime.timedelta(hours=1)
        if end <= start:
            raise ActionError("The end must be after the start.")
        place = text(location, what="place", limit=200, required=False)
        notes = text(description, what="details", limit=1000, required=False)
        return Prepared(
            title="Add this to your phone's calendar?",
            values={"title": name, "begin": int(start.timestamp() * 1000), "end": int(end.timestamp() * 1000),
                    "location": place, "description": notes},
            rows=[("Title", name), ("When", when(start))] + ([("Place", place)] if place else [])
            + [("Note", "Your phone's calendar opens with this filled in. You save it there. "
                        "Family calendars are in the family app.")])

    @staticmethod
    def _at(ms: int) -> str:
        return f"{datetime.datetime.fromtimestamp(ms / 1000, tz=timezone.get_current_timezone()):%Y-%m-%dT%H:%M}"

    def fields(self, *, account, family_group, inputs, values) -> list[Field]:
        return [Field("title", "Title", values["title"], required=True),
                Field("starts_at", "Starts", self._at(values["begin"]), "moment", required=True),
                Field("ends_at", "Ends", self._at(values["end"]), "moment", required=True),
                Field("location", "Place", values["location"], extra=not values["location"]),
                Field("description", "Details", values["description"], "long", extra=not values["description"])]

    def corrected(self, inputs, values) -> dict:
        return later_end(inputs, {"starts_at": self._at(values["begin"]), "ends_at": self._at(values["end"])})

    def phone_step(self, values) -> dict:
        return {"do": "calendar", **{k: values[k] for k in ("title", "begin", "end", "location", "description")}}


class StartMessage(PhoneAction):
    code = "start_message"
    label = "Start a text message"
    done = "Message ready to send"

    def prepare(self, *, account, family_group, to="", text_="", app="sms", **kw) -> Prepared:
        app = "whatsapp" if str(app or "").lower() == "whatsapp" else "sms"
        body = text(text_ or kw.get("message", ""), what="message", limit=1000)
        who = _who(account=account, family_group=family_group, to=to, prefer="whatsapp" if app == "whatsapp" else "")
        values = {**who, "app": app, "text": body}
        return Prepared(title=f"Start this {'WhatsApp message' if app == 'whatsapp' else 'text message'}?",
                        values=values,
                        rows=[("To", who["name"] or who["number"]), _number_row(who), ("Message", body),
                              ("Note", f"{'WhatsApp' if app == 'whatsapp' else 'Messages'} opens with this text, "
                                       "and you press Send. If their message is waiting in your notifications, "
                                       "this is sent as a reply there.")])

    def fields(self, *, account, family_group, inputs, values) -> list[Field]:
        return [_to(values), Field("text_", "Message", values["text"], "long", required=True),
                Field("app", "With", values["app"], "choice", (("sms", "Text message"), ("whatsapp", "WhatsApp")), required=True)]

    def phone_step(self, values) -> dict:
        number = international(values["number"]) if values["app"] == "whatsapp" else dial_number(values["number"])
        return {"do": "message", "app": values["app"], "name": values["name"], "number": number,
                "lookup": values["lookup"], "text": values["text"]}


# Android's own hand-over for a few more things. The phone builds each address itself from these checked words, with fixed
# templates (never from an address or app name the AI supplies); everything is encoded there.
EMAIL = re.compile(r"[^@\s<>,;\"'\\()\[\]]{1,64}@[A-Za-z0-9](?:[A-Za-z0-9.-]{0,188}[A-Za-z0-9])?\.[A-Za-z]{2,24}")
CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")


def clean(value, *, what: str, limit: int, required: bool = True) -> str:
    """Words for the phone: no control characters, never longer than `limit`."""
    return text(CONTROL.sub(" ", str(value or "")), what=what, limit=limit, required=required)


def email_address(value) -> str:
    v = str(value or "").strip()
    return v if EMAIL.fullmatch(v) else ""


class Maps(PhoneAction):
    code = "show_on_map"
    label = "Show on the map"
    easy = "always"
    done = "Maps opened"

    def prepare(self, *, account, family_group, place="", **kw) -> Prepared:
        where = clean(place, what="place", limit=200)
        return Prepared(title="Open this on the map?", values={"place": where}, rows=[("Place", where)])

    def fields(self, *, account, family_group, inputs, values) -> list[Field]:
        return [Field("place", "Place", values["place"], required=True)]

    def phone_step(self, values) -> dict:
        return {"do": "maps", "place": values["place"]}


class WebSearch(PhoneAction):
    code = "web_search"
    label = "Search the web"
    easy = "always"
    done = "Search opened"

    def prepare(self, *, account, family_group, query="", site="web", **kw) -> Prepared:
        words = clean(query, what="search", limit=200)
        where = "youtube" if str(site or "").strip().lower() == "youtube" else "web"
        return Prepared(title="Search YouTube?" if where == "youtube" else "Search the web?",
                        values={"query": words, "site": where}, rows=[("Search", words)])

    def fields(self, *, account, family_group, inputs, values) -> list[Field]:
        return [Field("query", "Search", values["query"], required=True)]

    def phone_step(self, values) -> dict:
        return {"do": "search", "query": values["query"], "site": values["site"]}


class WriteEmail(PhoneAction):
    code = "write_email"
    label = "Write an email"
    done = "Email ready to send"

    def prepare(self, *, account, family_group, to="", subject="", body="", **kw) -> Prepared:
        who = clean(to, what="person or email address", limit=120)
        address, shown = email_address(who), ""
        if not address:
            hit = contact_number(account=account, family_group=family_group, name=who, types=("email",),
                                 what="email address")
            if hit is None or not email_address(hit[1]):
                raise ActionError(f"I don't have an email address for {who}. Ask for their address.")
            shown, address = hit[0], hit[1].strip()
        title = clean(subject, what="subject", limit=200, required=False)
        message = clean(body, what="email", limit=3000)
        return Prepared(title="Write this email?", values={"name": shown, "email": address, "subject": title,
                                                           "body": message},
                        rows=[("To", shown or address)] + ([("Subject", title)] if title else [])
                        + [("Email", message), ("Note", "Your mail app opens with this written. You press Send.")])

    def fields(self, *, account, family_group, inputs, values) -> list[Field]:
        return [Field("to", "To", values["name"] or values["email"], required=True),
                Field("subject", "Subject", values["subject"], extra=not values["subject"]),
                Field("body", "Email", values["body"], "long", required=True)]

    def phone_step(self, values) -> dict:
        return {"do": "email", "to": values["email"], "subject": values["subject"], "body": values["body"]}


class SaveContact(PhoneAction):
    code = "save_contact"
    label = "Save a contact"
    done = "Contact ready to save"

    def prepare(self, *, account, family_group, name="", number="", email="", **kw) -> Prepared:
        who = clean(name, what="name", limit=100)
        digits = ""
        if str(number or "").strip():
            if not looks_like_number(str(number)):
                raise ActionError("That isn't a phone number.")
            digits = dial_number(str(number))
        mail = ""
        if str(email or "").strip():
            mail = email_address(email)
            if not mail:
                raise ActionError("That isn't an email address.")
        if not digits and not mail:
            raise ActionError("Give a phone number or an email address to save.")
        return Prepared(title="Save this contact?", values={"name": who, "number": digits, "email": mail},
                        rows=[("Name", who)] + ([("Number", digits)] if digits else [])
                        + ([("Email", mail)] if mail else [])
                        + [("Note", "Your contacts app opens with this filled in. You press Save.")])

    def fields(self, *, account, family_group, inputs, values) -> list[Field]:
        return [Field("name", "Name", values["name"], required=True),
                Field("number", "Number", values["number"], extra=not values["number"]),
                Field("email", "Email", values["email"], extra=not values["email"])]

    def phone_step(self, values) -> dict:
        return {"do": "contact", "name": values["name"], "number": values["number"], "email": values["email"]}


class OpenApp(PhoneAction):
    code = "open_app"
    label = "Open an app"
    easy = "always"
    done = "App opened"

    def prepare(self, *, account, family_group, app="", **kw) -> Prepared:
        from ..use_apps import blocked

        chosen = app_choice(app)
        if chosen is None:
            raise ActionError("Say which app to open.")
        if chosen[0].startswith(NAMED) and blocked(chosen[1].replace(" ", "")):
            # The same apps the phone greys out: money, passwords.
            raise ActionError(f"FamilyAI never opens {chosen[1]}.")
        return Prepared(title=f"Open {chosen[1]}?", values={"app": chosen[0]}, rows=[("App", chosen[1])])

    def fields(self, *, account, family_group, inputs, values) -> list[Field]:
        return [Field("app", "App", APPS.get(values["app"]) or values["app"].removeprefix(NAMED), required=True)]

    def phone_step(self, values) -> dict:
        return {"do": "open", "app": values["app"]}


# Stage 7c: never acted inside, besides the blocked apps (C26): Settings and the family app.
NOT_USED = {"settings", "family"}


class UseApps(PhoneAction):
    """Stage 7c (ADR 0005 C23-C29): one card for the plan; after Confirm the FamilyAI app does the steps itself
    and asks again on screen before anything final (use_apps.py)."""

    code = "use_apps"
    label = "Use an app for you"
    done = "Done in the app"

    def prepare(self, *, account, family_group, app="", goal="", steps=None, kind="", fill=None, **kw) -> Prepared:
        from ..use_apps import blocked, route_kind, route_fill

        chosen = app_choice(app)
        if chosen is None:
            raise ActionError("Say which app to use.")
        key, name = chosen
        if key in NOT_USED or (key.startswith(NAMED) and blocked(name.replace(" ", ""))):
            raise ActionError(f"FamilyAI never works inside {name}.")
        goal = text(goal, what="task", limit=300)
        steps = [text(s, what="step", limit=200) for s in (steps or []) if str(s or "").strip()][:10]
        if not steps:
            raise ActionError("List the steps.")
        return Prepared(title=f"Use {name} for you?", values={"app": key, "app_name": name, "goal": goal,
                                                                   "steps": steps, "kind": route_kind(kind),
                                                                   "fill": route_fill(fill)},
                        rows=[("App", name), ("Task", goal), ("Steps", "; ".join(steps)),
                              ("Note", "FamilyAI does the steps while a banner shows; tap Stop on it any time. "
                                       "Before anything final, like sending, it asks you again.")])

    def fields(self, *, account, family_group, inputs, values) -> list[Field]:
        return [Field("app", "App", values["app_name"], required=True),
                Field("goal", "Task", values["goal"], "long", required=True),
                Field("steps", "Steps", values["steps"], "lines", required=True)]

    def phone_step(self, values) -> dict:
        # `kind` and `fill` let the phone replay a route it remembers (use_apps.py); `goal` lets it keep names out.
        return {"do": "use_apps", "app": values["app"], "app_name": values["app_name"], "goal": values["goal"],
                "kind": values.get("kind", ""), "fill": values.get("fill", [])}

    def run(self, *, account, family_group, values) -> dict:
        now = timezone.now().isoformat()
        return {"phone": self.phone_step(values), "label": self.label,
                "agent": {"started": now, "last_at": now, "acted": 0, "count": 0, "package": "", "history": [],
                          "final": None, "ended": False}}


PANELS = {"wifi": "Wi-Fi", "internet": "Mobile data and Wi-Fi", "bluetooth": "Bluetooth", "nfc": "NFC",
          "volume": "Volume"}


class QuickPanel(PhoneAction):
    """Stage 7c (C29): Android no longer lets apps switch Wi-Fi and the like; its own quick panel opens and the
    person taps the switch."""

    code = "quick_panel"
    label = "Open a quick switch"
    easy = "always"
    done = "Switch opened"

    def prepare(self, *, account, family_group, panel="", **kw) -> Prepared:
        key = {"mobile data": "internet", "data": "internet", "wi-fi": "wifi", "wifi": "wifi"}.get(
            str(panel or "").strip().lower(), str(panel or "").strip().lower())
        if key not in PANELS:
            raise ActionError(f"FamilyAI can open these switches: {', '.join(PANELS.values())}.")
        return Prepared(title=f"Open the {PANELS[key]} switch?", values={"panel": key},
                        rows=[("Switch", PANELS[key]), ("Note", "Android's own switch opens. You tap it.")])

    def phone_step(self, values) -> dict:
        return {"do": "panel", "panel": values["panel"]}


# Steps whose last move (placing the call, pressing Send or Save) the phone makes itself in Easy mode; outside Easy
# mode the person makes it. Paying, transferring money and deleting are never here: they always ask.
FINISHING = frozenset({"call", "message", "email", "contact"})


def finish_in_easy_mode(result, *, card, account, family_group) -> None:
    """Called by Confirm. Easy mode is checked here again, never taken from the AI or only from the card."""
    step = result.get("phone") if isinstance(result, dict) else None
    if not isinstance(step, dict) or step.get("do") not in FINISHING or not card.get("easy"):
        return
    from ..pending import easy_mode

    if easy_mode(account, family_group):
        step["finish"] = True


PHONE_ACTIONS = (Call(), SetAlarm(), SetAlarms(), SetTimer(), PhoneCalendarEvent(), StartMessage(), OpenApp(),
                 QuickPanel(), Maps(), WebSearch(), WriteEmail(), SaveContact())
APP_ACTIONS = (UseApps(),)
