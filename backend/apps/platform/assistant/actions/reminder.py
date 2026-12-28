"""A reminder the person asks for (stage 6): after Confirm, a notification at that time. Only offered when the
person has turned reminders on. "Remind me" as a task with a due date is the existing create_task card, and as a
phone alarm (FamilyAI only) the existing set_alarm card."""

from __future__ import annotations

import datetime

from django.utils import timezone

from apps.platform.notifications import lead

from . import Action, ActionError, Field, Prepared, local, moment, text, when

RINGS = (("yes", "Yes"), ("no", "No"))


def _app(session) -> str:
    """The app whose phone rings: the one the reminder was confirmed in, or the family app from the console."""
    from apps.platform.authn.models import AuthSession

    return "familyai" if session is not None and session.surface == AuthSession.Surface.FAMILYAI else "family"


class SetReminder(Action):
    code = "set_reminder"
    label = "Set a reminder"
    done = "Reminder set"
    may_have_blanks = True
    in_session = True  # the app it is confirmed in is the one that rings

    def prepare(self, *, account, family_group, about="", at="", minutes_before=None, place="", ring=True, blanks=False, **kw) -> Prepared:
        from .. import proactive

        if not proactive.reminders_on(account, family_group):
            raise ActionError('Reminders are off. Turn on "Reminders" in the assistant settings first.')
        what = text(about, what="reminder", limit=200)
        if not at:
            if not blanks:
                raise ActionError("Still needed: when it is. Ask the person; never make it up.")
            minutes = lead.times(lead.clean([int(m) for m in minutes_before] if minutes_before else None))
            return Prepared(title="Set this reminder?", rows=[("Remind you", what)], missing=["When"], values={
                "about": what, "at": "", "minutes": minutes, "place": str(place or "").strip()[:300], "ring": ring is True or ring == "yes"})
        moment_at = moment(at, what="reminder time")
        if moment_at <= timezone.now():
            raise ActionError("The reminder time has already passed.")
        minutes = lead.times(lead.clean([int(m) for m in minutes_before] if minutes_before else None))
        left = [m for m in minutes if moment_at - datetime.timedelta(minutes=m) > timezone.now()]
        if not left:
            raise ActionError("Those reminder times have already passed.")
        where = text(place, what="place", limit=300) if str(place or "").strip() else ""
        ring = ring is True or ring == "yes"
        rows = [("Remind you", what), ("When", when(moment_at)), ("Reminders", lead.said(left).capitalize())]
        if where:
            rows.append(("Place", where))
        if ring:
            rows.append(("Rings like an alarm", "Yes, at the time"))
        return Prepared(title="Set this reminder?", rows=rows,
                        values={"about": what, "at": moment_at.isoformat(), "minutes": minutes, "place": where, "ring": ring})

    def fields(self, *, account, family_group, inputs, values, **kw) -> list[Field]:
        return [Field("about", "Remind you", values["about"], required=True),
                Field("at", "When", local(values["at"]), "moment", required=True),
                Field("minutes_before", "Reminders", [str(m) for m in values.get("minutes", [0])], "many", required=True,
                      options=tuple((str(m), lead.before(m).capitalize()) for m in sorted({*lead.CHOICES, *values.get("minutes", [])}, reverse=True))),
                Field("place", "Place", values.get("place", "")),
                Field("ring", "Rings like an alarm at the time", "yes" if values.get("ring") else "no", "choice", options=RINGS)]

    def run(self, *, account, family_group, values, session=None) -> dict:
        from .. import proactive

        r = proactive.schedule_reminder(account=account, family_group=family_group, about=values["about"],
                                        at=moment(values["at"], what="reminder time"),
                                        minutes=values.get("minutes", [0]), place=values.get("place", ""),
                                        ring=_app(session) if values.get("ring") else "")
        return {"type": "AssistantReminder", "id": str(r.id), "label": f"{r.text}, {when(r.remind_at)}"}

    def undo(self, *, account, family_group, result) -> None:
        from .. import proactive

        proactive.cancel_reminder(account=account, family_group=family_group, reminder_id=result["id"])
