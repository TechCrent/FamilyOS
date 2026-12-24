"""A reminder the person asks for (stage 6): after Confirm, a notification at that time. Only offered when the
person has turned reminders on. "Remind me" as a task with a due date is the existing create_task card, and as a
phone alarm (FamilyAI only) the existing set_alarm card."""

from __future__ import annotations

from django.utils import timezone

from . import Action, ActionError, Prepared, moment, text, when


class SetReminder(Action):
    code = "set_reminder"
    label = "Set a reminder"
    done = "Reminder set"

    def prepare(self, *, account, family_group, about="", at="", **kw) -> Prepared:
        from .. import proactive

        if not proactive.reminders_on(account, family_group):
            raise ActionError('Reminders are off. Turn on "Reminders" in the assistant settings first.')
        what = text(about, what="reminder", limit=200)
        moment_at = moment(at, what="reminder time")
        if moment_at <= timezone.now():
            raise ActionError("The reminder time has already passed.")
        return Prepared(title="Set this reminder?", rows=[
            ("Remind you", what), ("When", when(moment_at)),
            ("Note", "It comes as a notification. Quiet hours can hold it until they end.")],
            values={"about": what, "at": moment_at.isoformat()})

    def run(self, *, account, family_group, values) -> dict:
        from .. import proactive

        r = proactive.schedule_reminder(account=account, family_group=family_group, about=values["about"],
                                        at=moment(values["at"], what="reminder time"))
        return {"type": "AssistantReminder", "id": str(r.id), "label": f"{r.text}, {when(r.remind_at)}"}

    def undo(self, *, account, family_group, result) -> None:
        from .. import proactive

        proactive.cancel_reminder(account=account, family_group=family_group, reminder_id=result["id"])
