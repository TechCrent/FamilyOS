"""Add a calendar event (Change): runs calendars' own `create_event` as the person. On a shared calendar the person
can only see, the department makes it a proposal; the card says so before the tap."""

from __future__ import annotations

import datetime

from . import Action, ActionError, Field, Prepared, later_end, local, moment, text, when_between


def _calendars(account, family_group):
    """Calendars the person may add to: edit access, or view access on a shared (non-personal) calendar."""
    from apps.departments.calendars.models import Calendar
    from apps.departments.calendars.services import _at_least, visible_calendars

    out = []
    for c, level in visible_calendars(account=account, family_group=family_group):
        if _at_least(level, "edit"):
            out.append((c, False))
        elif level == "view" and c.category != Calendar.Category.PERSONAL:
            out.append((c, True))  # a proposal
    return out


class AddEvent(Action):
    code = "add_event"
    label = "Add a calendar event"
    done = "Event added"
    may_have_blanks = True

    def undo(self, *, account, family_group, result) -> None:
        from apps.departments.calendars.services import change_status, get_event

        change_status(account=account, status="cancelled", reason="Undone in FamilyAI",
                      event=get_event(account=account, event_id=result["id"], family_group=family_group)[0])

    def prepare(self, *, account, family_group, title="", calendar="", starts_at="", ends_at="", location="",
                description="", all_day=False, blanks=False) -> Prepared:
        title = text(title, what="event's title", limit=200)
        location = text(location, what="place", limit=300, required=False)
        description = text(description, what="description", limit=2000, required=False)
        start = end = None
        if starts_at or not blanks:
            if not starts_at:
                raise ActionError("Still needed: when it starts. Ask the person; never make it up.")
            start = moment(starts_at, what="start")
            end = moment(ends_at, what="end") if ends_at else start + datetime.timedelta(hours=1)
            if end <= start:
                raise ActionError("The end must be after the start.")
            if start < datetime.datetime.now(tz=start.tzinfo) - datetime.timedelta(minutes=5):
                raise ActionError("The start is in the past.")
        options = _calendars(account, family_group)
        if calendar:
            words = calendar.lower().split()
            options = ([(c, p) for c, p in options if str(c.id) == calendar]
                       or [(c, p) for c, p in options if all(w in c.name.lower() for w in words)])
        elif len(options) > 1:
            mine = [(c, p) for c, p in options if c.owner_person_id == account.person_id and not p]
            options = mine[:1] if len(mine) == 1 else options
        if not options:
            raise ActionError("There's no calendar with that name this person can add to.")
        if len(options) > 1:
            raise ActionError("Say which calendar: " + ", ".join(c.name for c, _ in options[:8]) + ".")
        cal, proposal = options[0]
        rows = [("Title", title), ("Calendar", cal.name)]
        if start:
            rows.append(("When", f"{start:%a %d %b %Y} (all day)" if all_day else when_between(start, end)))
        if location:
            rows.append(("Place", location))
        if description:
            rows.append(("Details", description))
        if proposal:
            rows.append(("Note", "You can only suggest events on this calendar, so it will be a proposal."))
        return Prepared(title="Add this event?", rows=rows, missing=[] if start else ["When"], values={
            "title": title, "calendar_id": str(cal.id), "starts_at": start.isoformat() if start else "",
            "ends_at": end.isoformat() if end else "",
            "all_day": bool(all_day), "location": location, "description": description})

    def fields(self, *, account, family_group, inputs, values) -> list[Field]:
        return [
            Field("title", "Title", values["title"], required=True),
            Field("calendar", "Calendar", values["calendar_id"], "choice", required=True,
                  options=tuple((str(c.id), c.name) for c, _ in _calendars(account, family_group))),
            Field("starts_at", "Starts", local(values["starts_at"]), "moment", required=True),
            Field("ends_at", "Ends", local(values["ends_at"]), "moment", required=bool(values["ends_at"])),
            Field("all_day", "All day", "yes" if values["all_day"] else "no", "choice", (("no", "No"), ("yes", "Yes")), required=True),
            Field("location", "Place", values["location"], extra=not values["location"]),
            Field("description", "Details", values["description"], "long", extra=not values["description"])]

    def corrected(self, inputs, values) -> dict:
        return {**later_end(inputs, values), "all_day": inputs.get("all_day") == "yes"}

    def run(self, *, account, family_group, values) -> dict:
        from apps.departments.calendars.models import Calendar
        from apps.departments.calendars.services import create_event
        from apps.platform.common.exceptions import PermissionDeniedError

        cal = Calendar.objects.filter(id=values["calendar_id"], family_group=family_group).first()
        if cal is None:
            raise PermissionDeniedError("That calendar is no longer available.")
        event = create_event(account=account, calendar=cal, title=values["title"],
                             starts_at=datetime.datetime.fromisoformat(values["starts_at"]),
                             ends_at=datetime.datetime.fromisoformat(values["ends_at"]), all_day=values["all_day"],
                             location=values["location"], description=values["description"])
        return {"type": "Event", "id": str(event.id), "label": event.title}
