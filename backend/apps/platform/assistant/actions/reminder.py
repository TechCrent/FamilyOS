"""A reminder the person asks for (stage 6): after Confirm, a notification at that time. Only offered when the
person has turned reminders on. "Remind me" as a task with a due date is the existing create_task card, and as a
phone alarm (FamilyAI only) the existing set_alarm card."""

from __future__ import annotations

import datetime

from django.utils import timezone

from apps.platform.common import repeats
from apps.platform.notifications import lead

from . import Action, ActionError, Field, Prepared, date, local, moment, text, when

RINGS = (("yes", "Yes"), ("no", "No"))
HOW_OFTEN = (("once", "Once"), ("daily", "Every day"), ("weekly", "Every week"), ("monthly", "Every month"),
             ("yearly", "Every year"))
DAY_NAMES = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")


def _days(weekdays) -> list[int]:
    """The days of the week as numbers (Monday is 0), from numbers or names such as "Mon" or "thursday"."""
    if isinstance(weekdays, (str, int)):
        weekdays = [weekdays]
    out = []
    for d in weekdays or []:
        word = str(d).strip().lower()
        if word.isdigit() and 0 <= int(word) <= 6:
            out.append(int(word))
        elif len(word) >= 3 and (hit := [i for i, n in enumerate(DAY_NAMES) if n.lower().startswith(word[:3])]):
            out.append(hit[0])
        elif word:
            raise ActionError("Choose the days of the week.")
    return sorted(set(out))


def _repeat(*, repeat, every, weekdays, until, first: datetime.date | None) -> dict | None:
    """What was asked for, checked by the shared rule; None for a reminder that comes once."""
    if not repeat or str(repeat).lower() == "once":
        return None
    try:
        return repeats.clean(first=first or datetime.date.min, frequency=str(repeat).lower(), interval=every or 1,
                             weekdays=_days(weekdays), until=date(until, what="last day", allow_past=True))
    except ActionError:
        raise
    except Exception as exc:  # the shared rule's plain reason
        raise ActionError(str(exc)) from exc


def _until(value) -> str:
    return value.isoformat() if isinstance(value, datetime.date) else str(value or "")


def _app(session) -> str:
    """The app whose phone rings: the one the reminder was confirmed in, or the family app from the console."""
    from apps.platform.authn.models import AuthSession

    return "familyai" if session is not None and session.surface == AuthSession.Surface.FAMILYAI else "family"


def _stored(again: dict | None) -> dict | None:
    """The repeat as the card keeps it (JSON: the last day as text)."""
    return None if not again else {**again, "until": _until(again["until"]) or None}


class SetReminder(Action):
    code = "set_reminder"
    label = "Set a reminder"
    done = "Reminder set"
    may_have_blanks = True
    in_session = True  # the app it is confirmed in is the one that rings

    def prepare(self, *, account, family_group, about="", at="", minutes_before=None, place="", ring=True, blanks=False,
                repeat="", every=None, weekdays=None, until="", **kw) -> Prepared:
        from .. import proactive

        if not proactive.reminders_on(account, family_group):
            raise ActionError('Reminders are off. Turn on "Reminders" in the assistant settings first.')
        what = text(about, what="reminder", limit=200)
        if not at:
            if not blanks:
                raise ActionError("Still needed: when it is. Ask the person; never make it up.")
            minutes = lead.times(lead.clean([int(m) for m in minutes_before] if minutes_before else None))
            again = _repeat(repeat=repeat, every=every, weekdays=weekdays, until=until, first=None)
            return Prepared(title="Set this reminder?", rows=[("Remind you", what)], missing=["When"], values={
                "about": what, "at": "", "minutes": minutes, "place": str(place or "").strip()[:300], "ring": ring is True or ring == "yes",
                "repeat": _stored(again)})
        moment_at = moment(at, what="reminder time")
        if moment_at <= timezone.now():
            raise ActionError("The reminder time has already passed.")
        again = _repeat(repeat=repeat, every=every, weekdays=weekdays, until=until, first=None)
        if again:
            moment_at = proactive.first_time(at=moment_at, repeat=again, account=account)
            again = _repeat(repeat=repeat, every=every, weekdays=weekdays, until=until,
                            first=moment_at.astimezone(proactive._zone(account)).date())
        minutes = lead.times(lead.clean([int(m) for m in minutes_before] if minutes_before else None))
        left = [m for m in minutes if moment_at - datetime.timedelta(minutes=m) > timezone.now()]
        if not left:
            raise ActionError("Those reminder times have already passed.")
        where = text(place, what="place", limit=300) if str(place or "").strip() else ""
        ring = ring is True or ring == "yes"
        rows = [("Remind you", what), ("When", when(moment_at)), ("Reminders", lead.said(left).capitalize())]
        if where:
            rows.append(("Place", where))
        if again:
            rows.append(("Repeats", repeats.said(**again)))
        if ring:
            rows.append(("Rings like an alarm", "Yes, at the time"))
        return Prepared(title="Set this reminder?", rows=rows,
                        values={"about": what, "at": moment_at.isoformat(), "minutes": minutes, "place": where, "ring": ring,
                                "repeat": _stored(again)})

    def fields(self, *, account, family_group, inputs, values, **kw) -> list[Field]:
        return [Field("about", "Remind you", values["about"], required=True),
                Field("at", "When", local(values["at"]), "moment", required=True),
                Field("minutes_before", "Reminders", [str(m) for m in values.get("minutes", [0])], "many", required=True,
                      options=tuple((str(m), lead.before(m).capitalize()) for m in sorted({*lead.CHOICES, *values.get("minutes", [])}, reverse=True))),
                Field("place", "Place", values.get("place", "")),
                Field("ring", "Rings like an alarm at the time", "yes" if values.get("ring") else "no", "choice", options=RINGS),
                Field("repeat", "Repeats", (values.get("repeat") or {}).get("frequency", "once"), "choice", options=HOW_OFTEN),
                Field("every", "Every how many", str((values.get("repeat") or {}).get("interval", 1)), "number", extra=True),
                Field("weekdays", "On these days", [str(d) for d in (values.get("repeat") or {}).get("weekdays", [])], "many",
                      options=tuple((str(i), n) for i, n in enumerate(DAY_NAMES)), extra=True),
                Field("until", "Last day", (values.get("repeat") or {}).get("until") or "", "date", extra=True)]

    def run(self, *, account, family_group, values, session=None) -> dict:
        from .. import proactive

        r = proactive.schedule_reminder(account=account, family_group=family_group, about=values["about"],
                                        at=moment(values["at"], what="reminder time"),
                                        minutes=values.get("minutes", [0]), place=values.get("place", ""),
                                        ring=_app(session) if values.get("ring") else "", repeat=values.get("repeat"))
        again = proactive.said_repeat(r)
        return {"type": "AssistantReminder", "id": str(r.id), "label": f"{r.text}, {when(r.remind_at)}" + (f", {again.lower()}" if again else "")}

    def undo(self, *, account, family_group, result) -> None:
        from .. import proactive

        proactive.cancel_reminder(account=account, family_group=family_group, reminder_id=result["id"])
