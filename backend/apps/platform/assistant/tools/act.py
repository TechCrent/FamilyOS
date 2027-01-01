"""Tools that prepare a card for the person to confirm (FamilyAI stage 2; ADR 0004). None of them does anything:
each makes a card with the exact values, and the person taps Confirm or Cancel. Offered only when the person has
turned on "Let FamilyAI do things"; the console has that switch too (ADR 0004 A13)."""

from __future__ import annotations

from typing import Literal
from xml.sax.saxutils import escape

from ..pending import prepare


def prepare_task(ctx, title: str, assignee: str = "me", due_date: str = "",
                 priority: Literal["critical", "high", "medium", "low", "optional"] = "medium",
                 description: str = "", category: str = "") -> str:
    """Prepare a card to create a task: work someone has to finish. Never for something people attend (prepare_event) or
    a family or council meeting. Nothing happens unless the person taps Confirm.

    Args:
        title: The task, in a few words.
        assignee: Who it is for: "me", or a family member's name. Several names, separated by commas, when any one of
            them may do it.
        due_date: The due date as YYYY-MM-DD, or empty for none.
        priority: How important it is.
        description: Optional details.
        category: Always the one that fits best: Finance (anything about money), Welfare (health, wellbeing, care),
            Family (family matters, relatives, ceremonies), Household (chores, shopping), Maintenance (repairs),
            Property, Educational (school, courses), Business, Administrative (papers, IDs, forms), Emergency, Project,
            Personal (only when nothing else fits).
    """
    return prepare(ctx.deps, "create_task", dict(title=title, assignee=assignee, due_date=due_date,
                                                 priority=priority, description=description, category=category))


def prepare_event(ctx, title: str, starts_at: str, ends_at: str = "", calendar: str = "", location: str = "",
                  description: str = "", all_day: bool = False, leave_blank: bool = False) -> str:
    """Prepare a card to add a calendar event: something that happens at a time and people attend. Not for work to
    finish (prepare_task), nor for a family, council or committee meeting (schedule_meeting in prepare_change). Nothing
    happens unless the person taps Confirm.

    Args:
        title: The event's title.
        starts_at: Start as YYYY-MM-DDTHH:MM in local time.
        ends_at: End as YYYY-MM-DDTHH:MM; empty means one hour after the start.
        calendar: The calendar's name; may be empty if the person has only one to choose.
        location: Optional place.
        description: Optional details.
        all_day: True for an all-day event.
        leave_blank: True only when they don't know the time yet and said to go ahead: the card leaves it for them.
    """
    return prepare(ctx.deps, "add_event", dict(title=title, starts_at=starts_at, ends_at=ends_at, calendar=calendar,
                                               location=location, description=description, all_day=all_day,
                                               leave_blank=leave_blank))


def prepare_maintenance_report(ctx, property: str, category: str, description: str,
                               priority: Literal["low", "normal", "urgent", "emergency"] = "normal",
                               estimated_cost: str = "") -> str:
    """Prepare a card to report a maintenance problem at a property. Nothing happens unless the person taps Confirm.

    Args:
        property: Words from the property's name or town.
        category: One of structural, roofing, plumbing, electrical, painting, locks, water, air_conditioning,
            cleaning, landscaping, pest_control, waste, or another category the property screen offers.
        description: What's wrong, in the person's words.
        priority: How urgent it is.
        estimated_cost: Optional estimated cost, as a number.
    """
    return prepare(ctx.deps, "report_maintenance", dict(property=property, category=category, description=description,
                                                        priority=priority, estimated_cost=estimated_cost))


def prepare_message(ctx, to: str, text: str) -> str:
    """Prepare a message to a family member. Nothing is sent: if the person taps Confirm, the conversation opens with
    the text filled in and they press Send themselves. Only when the result says "Send this message" is it being sent.

    Args:
        to: The family member's name.
        text: The message.
    """
    return prepare(ctx.deps, "prepare_message", dict(to=to, text_=text))


def prepare_tasks(ctx, titles: list[str], assignee: str = "me", due_date: str = "",
                  priority: Literal["critical", "high", "medium", "low", "optional"] = "medium") -> str:
    """Prepare one card to create several tasks at once (2 to 20), all for the same person, due date and priority.
    Nothing happens unless the person taps Confirm.

    Args:
        titles: The tasks, each in a few words.
        assignee: Who they are for: "me", or a family member's name, or several separated by commas when any of them may do them.
        due_date: The due date as YYYY-MM-DD, or empty for none.
        priority: How important they are.
    """
    return prepare(ctx.deps, "create_tasks", dict(titles=titles, assignee=assignee, due_date=due_date,
                                                  priority=priority))


def prepare_payment_record(ctx, contributor: str, fund: str = "", amount: str = "", into_account: str = "",
                           paid_on: str = "", due_date: str = "", reference: str = "") -> str:
    """Prepare a card to record money already received from someone against their contribution due to a fund the
    person manages. Nothing is paid or sent. It needs the person's password or phone lock to confirm.

    Args:
        contributor: Who the money came from.
        fund: Words from the fund's or contribution's name.
        amount: The amount received; empty means all that's owed on that due.
        into_account: Words from the name of the fund's account it went into.
        paid_on: When it was received, as YYYY-MM-DD; empty means today.
        due_date: The due date of the contribution, as YYYY-MM-DD, when they owe more than one.
        reference: Optional payment reference.
    """
    return prepare(ctx.deps, "record_due_payment", dict(contributor=contributor, fund=fund, amount=amount,
                                                        into_account=into_account, paid_on=paid_on,
                                                        due_date=due_date, reference=reference))


def prepare_document_share(ctx, document: str, with_person: str, access: str = "view") -> str:
    """Prepare a card to share one of the person's documents with another member of their family. Only family
    members can be shared with; sharing outside the family isn't possible. It needs the person's password or phone
    lock to confirm.

    Args:
        document: Words from the document's title.
        with_person: The family member's name.
        access: "view" (view and download) or "edit" (edit details). Default view.
    """
    return prepare(ctx.deps, "share_document", dict(document=document, with_person=with_person, access=access))


def prepare_relationship(ctx, person: str, relation: Literal[
        "parent", "child", "adoptive_parent", "adopted_child", "step_parent", "step_child", "guardian",
        "husband_or_wife", "former_husband_or_wife", "partner", "former_partner", "sibling", "half_sibling_same_mother",
        "half_sibling_same_father", "half_sibling", "adoptive_sibling", "step_sibling"], other: str) -> str:
    """Prepare a card to add how two people on the family list are related, read as "person is the relation of
    other": for "Kofi is Ama's father", person is Kofi, relation is parent, other is Ama. Nothing happens unless the
    person taps Confirm. One card links two people; for a couple who aren't married use partner. Ask when it isn't
    clear which way round it goes, or whether a sibling is full or half. Relationships that follow from others (a
    grandparent, an uncle, a cousin) are worked out by the family tree: link the parents and children instead.

    Args:
        person: The first person's name ("me" for the person asking).
        relation: What the first person is to the second.
        other: The second person's name ("me" for the person asking).
    """
    return prepare(ctx.deps, "add_relationship", dict(person=person, relation=relation, other=other))


def changes_i_can_prepare(ctx, area: str) -> str:
    """What you can prepare a card for on one of the app's pages, and the details each needs. Call this before
    prepare_change. Use it whenever the person wants something added or changed that no other tool here does: a family
    member, household, contact, property, business, fund, meeting, school, project, or a change to a task or event.

    Args:
        area: One of {areas}.
    """
    from ..changes import AREAS, explain
    from ..office import is_console

    ctx.deps.tool_calls += 1
    key = (area or "").strip().lower()
    if key not in AREAS:
        return f"<data tool=\"changes_i_can_prepare\"><empty>The areas are: {', '.join(AREAS)}.</empty></data>"
    return f"<data tool=\"changes_i_can_prepare\">{escape(explain(key, is_console(ctx.deps.account)))}\n(* is needed)</data>"


def prepare_change(ctx, change: str, details: list[str], record: str = "", part: str = "", leave_blank: bool = False) -> str:
    """Prepare a card for one of the changes from changes_i_can_prepare. Nothing happens unless the person taps
    Confirm. Use only what the person said or a record shows: if something needed is missing, ask for it.

    Args:
        change: The change's name, as listed, like add_household.
        details: Each detail as name=value, like ["name=Tema house", "category=family_residence"].
        record: For a change to something that exists: its name, or its id from a page.
        part: Where the list says "part": which one inside that record, by name (the tenant, the account, the item).
        leave_blank: True only when they were asked for what's missing and said to go ahead without it: the card
            leaves those for them to fill in.
    """
    return prepare(ctx.deps, "make_change", dict(change=change, record=record, part=part, details=details,
                                                 leave_blank=leave_blank))


def _with_areas(fn):
    from ..changes import AREAS

    fn.__doc__ = fn.__doc__.replace("{areas}", ", ".join(AREAS))
    return fn


def prepare_several_changes(ctx, change: str, items: list[str], details: list[str] | None = None, record: str = "", part: str = "") -> str:
    """Prepare one card that makes the same change for several people or things at once (2 to 20), like adding three
    occupants to a property or four items to the shopping. One Confirm does them all, or none. Only for these changes:
    add_occupant, add_household_member, add_family_member, add_contact, add_shopping_item. Look the change up with
    changes_i_can_prepare first. Nothing happens unless the person taps Confirm.

    Args:
        change: The change's name, like add_household_member.
        items: One entry for each person or thing, its own details as name=value joined by " | ", like
            "person_id=Ama Mensah | occupancy=relative".
        details: What is the same for all of them, as name=value, like ["starts_on=2026-12-26"].
        record: The household or property they go in, by name.
        part: Where the list says "part": which one inside that record.
    """
    return prepare(ctx.deps, "make_changes", dict(change=change, record=record, part=part, details=details or [], items=items))


def prepare_events(ctx, events: list[str], calendar: str = "") -> str:
    """Prepare one card that adds several calendar events at once (2 to 20). One Confirm adds them all, or none.
    Nothing happens unless the person taps Confirm. The family's Birthdays calendar already holds everyone's birthday
    (day and month only, never the year or age) and cannot be added to: for birthdays, point the person to it instead.

    Args:
        events: One entry for each event, its details as name=value joined by " | ": title, starts_at
            (YYYY-MM-DDTHH:MM), ends_at, location, description, all_day (yes), calendar.
        calendar: The calendar's name for all of them; may be empty if the person has only one to choose.
    """
    return prepare(ctx.deps, "add_events", dict(events=events, calendar=calendar))


def _with_areas(fn):
    from ..changes import AREAS

    fn.__doc__ = fn.__doc__.replace("{areas}", ", ".join(AREAS))
    return fn


def replace_earlier_card(ctx, words: str) -> str:
    """Take back a card you made earlier in this conversation, because a new one corrects it ("no, make it Monday",
    "give it to Yaw instead"). Call it in the same step as the tool that prepares the new card, so the same thing can't
    be done twice. Never when they want something as well as the earlier card.

    Args:
        words: Words shown on the earlier card, enough to tell it from the others: its title and who it was for.
    """
    from ..pending import replace_earlier

    return replace_earlier(ctx.deps, words)


ACTION_TOOLS = [replace_earlier_card, prepare_task, prepare_tasks, prepare_event, prepare_maintenance_report, prepare_message,
                prepare_payment_record, prepare_document_share, prepare_relationship,
                _with_areas(changes_i_can_prepare), prepare_change, prepare_several_changes, prepare_events]


# --- Phone actions (stage 3F): offered only in the FamilyAI app. The phone does them after Confirm. -------------

def phone_call(ctx, to: str) -> str:
    """Prepare a card to call someone. If the person taps Confirm, the phone's dialer opens with the number and they
    press Call themselves.

    Args:
        to: A contact's name, or a phone number.
    """
    return prepare(ctx.deps, "phone_call", dict(to=to))


def set_alarm(ctx, time: str, label: str = "") -> str:
    """Prepare a card to set an alarm in the phone's clock app.

    Args:
        time: The time as HH:MM in 24-hour time, e.g. 06:30 or 18:00. Evening words (tonight, this evening, pm) mean the afternoon hours: "quarter past seven tonight" is 19:15.
        label: Optional label for the alarm.
    """
    return prepare(ctx.deps, "set_alarm", dict(time=time, label=label))


def set_timer(ctx, minutes: float = 0, seconds: int = 0, label: str = "") -> str:
    """Prepare a card to start a timer in the phone's clock app.

    Args:
        minutes: How many minutes.
        seconds: Extra seconds.
        label: Optional label for the timer.
    """
    return prepare(ctx.deps, "set_timer", dict(minutes=minutes, seconds=seconds, label=label))


def phone_calendar_event(ctx, title: str, starts_at: str, ends_at: str = "", location: str = "",
                         description: str = "") -> str:
    """Prepare a card to add an event to the phone's own calendar (not a family calendar: use prepare_event for
    those). If confirmed, the phone's calendar opens with it filled in and the person saves it.

    Args:
        title: The event's title.
        starts_at: Start as YYYY-MM-DDTHH:MM in local time.
        ends_at: End as YYYY-MM-DDTHH:MM; empty means one hour after the start.
        location: Optional place.
        description: Optional details.
    """
    return prepare(ctx.deps, "phone_calendar_event", dict(title=title, starts_at=starts_at, ends_at=ends_at,
                                                          location=location, description=description))


def start_message(ctx, to: str, text: str, app: Literal["sms", "whatsapp"] = "sms") -> str:
    """Prepare a card to start a text or WhatsApp message to a contact. Nothing is sent: if confirmed, the app
    opens with the text and the person presses Send. For a message inside the family app, use prepare_message.

    Args:
        to: A contact's name, or a phone number.
        text: The message.
        app: "sms" for a text message, "whatsapp" for WhatsApp.
    """
    return prepare(ctx.deps, "start_message", dict(to=to, text_=text, app=app))


def open_app(ctx, app: str) -> str:
    """Prepare a card to open any app on the phone. To do something inside the app, use use_app instead.

    Args:
        app: The app's name, as it shows under its icon (or just Camera, Clock, Maps, Browser, Email...).
    """
    return prepare(ctx.deps, "open_app", dict(app=app))


def set_alarms(ctx, times: list[str], label: str = "") -> str:
    """Prepare one card to set several alarms at once (2 to 30) in the phone's clock app.

    Args:
        times: The times as HH:MM in 24-hour time, e.g. ["06:00", "06:10"]. Evening words (tonight, this evening, pm) mean the afternoon hours: "quarter past seven tonight" is 19:15.
        label: Optional label for all of them.
    """
    return prepare(ctx.deps, "set_alarms", dict(times=times, label=label))


def quick_switch(ctx, panel: str) -> str:
    """Prepare a card to open Android's own switch for Wi-Fi, mobile data, Bluetooth, NFC or volume. Apps can't
    turn these on or off themselves: the person taps the switch.

    Args:
        panel: wifi, internet (mobile data), bluetooth, nfc or volume.
    """
    return prepare(ctx.deps, "quick_panel", dict(panel=panel))


def show_on_map(ctx, place: str) -> str:
    """Prepare a card to open a place in the phone's own maps app, where directions to it are one tap away.

    Args:
        place: The place or address, as the person said it.
    """
    return prepare(ctx.deps, "show_on_map", dict(place=place))


def web_search(ctx, query: str, site: Literal["web", "youtube"] = "web") -> str:
    """Prepare a card to open a web search, or a YouTube search, on the phone. To read the web yourself, use
    look_up_online instead.

    Args:
        query: What to search for.
        site: "web" or "youtube".
    """
    return prepare(ctx.deps, "web_search", dict(query=query, site=site))


def write_email(ctx, to: str, body: str, subject: str = "") -> str:
    """Prepare a card to write an email in the phone's mail app. Nothing is sent: the mail app opens with it written
    and the person presses Send.

    Args:
        to: An email address, or a contact's name.
        body: The email's text.
        subject: Optional subject line.
    """
    return prepare(ctx.deps, "write_email", dict(to=to, body=body, subject=subject))


def save_contact(ctx, name: str, number: str = "", email: str = "") -> str:
    """Prepare a card to save a new contact on the phone, with a phone number, an email address or both.

    Args:
        name: The person's name.
        number: Their phone number.
        email: Their email address.
    """
    return prepare(ctx.deps, "save_contact", dict(name=name, number=number, email=email))


PHONE_TOOLS = [phone_call, set_alarm, set_alarms, set_timer, phone_calendar_event, start_message, open_app,
               quick_switch, show_on_map, web_search, write_email, save_contact]


def use_app(ctx, app: str, goal: str, steps: list[str], kind: str = "", fill: list[str] | None = None) -> str:
    """Prepare one card to do a task inside another app on the phone, by tapping and typing for the person, for
    things no other tool does (e.g. "send Ama the photo I took today on WhatsApp", "play Highlife on Spotify"). Any
    app on the phone except banking, mobile money, payment and password apps and Settings. After Confirm the phone does the
    steps; it asks the person again before anything final.

    Args:
        app: The app's name.
        goal: The task in one sentence, with every detail needed (who, what).
        steps: The plan in plain words, 2 to 10 short steps.
        kind: A short name for this kind of task, like play_music or send_photo: the same name each time for the same kind of task. Leave empty if unsure.
        fill: The exact words to type in the app for this task, in order, like the song to search for. Leave empty if none.
    """
    deps = ctx.deps
    if not deps.apps_ready:
        link = {"label": "Let FamilyAI use apps", "area": "use_apps"}
        if link not in deps.links:
            deps.links.append(link)
        deps.tool_calls += 1
        return ("<data tool=\"use_app\"><empty>This isn't set up on the phone yet. A button to set it up will be shown "
                "under the answer: say so in one short sentence.</empty></data>")
    return prepare(deps, "use_apps", dict(app=app, goal=goal, steps=steps, kind=kind, fill=fill or []))


APP_TOOLS = [use_app]


def remind_when_refreshed(ctx) -> str:
    """When what the person asks won't fit in the usage they have left: puts a button under the answer that keeps
    their question and reminds them to ask it again when their usage refreshes. Nothing is set until they tap it."""
    from ..allowance import day_text, refresh_day

    deps = ctx.deps
    deps.tool_calls += 1
    day = day_text(refresh_day())
    link = {"label": f"Remind me on {day}", "area": "usage_later"}
    if link not in deps.links:
        deps.links.append(link)
    return f"<data tool=\"remind_when_refreshed\"><done>A button to be reminded on {day} is under the answer.</done></data>"


USAGE_TOOLS = [remind_when_refreshed]


def offer_background(ctx, minutes: int) -> str:
    """For a question that plainly needs many more lookups, or much longer working out, than one answer allows:
    offers to work on it in the background. Nothing starts until the person says so.

    Args:
        minutes: Your honest estimate of how long it will take, usually 1; at most 15.
    """
    deps = ctx.deps
    deps.tool_calls += 1
    deps.background = max(1, min(15, int(minutes)))
    return (f"<data tool=\"offer_background\"><done>The choices are shown under the answer. Say only that this will take "
            f"about {deps.background} minute{'' if deps.background == 1 else 's'}, and ask whether to do it in the "
            "background. Look nothing up now.</done></data>")


BACKGROUND_TOOLS = [offer_background]


def plan_task(ctx, goal: str, steps: list[str], uses: list[str]) -> str:
    """Show the person a plan for a request that needs several steps, for example "find the document John sent last
    week, summarise it and prepare a message to Ama with the summary". Nothing runs until the person taps Start, and
    each step that changes anything gets its own card then. Use it only when the request needs more than one step
    that depends on another; for a single change, prepare its card directly. Don't prepare cards for the plan's
    steps yourself.

    Before calling this, make sure every step can be done: look up each change with changes_i_can_prepare, and ask the
    person for any needed detail that neither they nor an earlier step will give. Every step is checked: if one can't
    be done, no plan is shown and you are told why.

    Args:
        goal: The request, in a few words of the person's own.
        steps: 2 to 25 steps, in order, each one thing in plain words (for example "Find John's document from last
            week", "Summarise it", "Prepare a message to Ama with the summary"). A step can prepare 3 cards at most.
        uses: For each step, in the same order, the one thing it uses: a tool's name (like search_records or
            prepare_message), a change's name from changes_i_can_prepare (like add_calendar), or "answer" for a step
            that only works out or writes something from the steps before it. For a step nothing here can do, "none".
    """
    from ..multistep import plan

    return plan(ctx.deps, goal, steps, uses)


# --- Offered only while a step of a started plan runs -----------------------------------------------------------

def step_cant_be_done(ctx, why: str) -> str:
    """Stop the plan here, because this step can't be done or something it needs is missing or unclear. Nothing after
    it runs. Call it as soon as you know, and don't try to work around it.

    Args:
        why: The reason in one plain sentence, for the person, with what they could give or do about it.
    """
    ctx.deps.tool_calls += 1
    ctx.deps.stuck = " ".join(str(why or "").split()) or "it can't be done"
    return "<data tool=\"step_cant_be_done\"><done>The plan stops here. Repeat the reason as your answer.</done></data>"


def step_not_needed(ctx, why: str) -> str:
    """Go on to the next step, because there turned out to be nothing for this one to do (for example, no task is
    overdue, so there is none to change). Never for a step that can't be done.

    Args:
        why: The reason in one plain sentence, for the person.
    """
    ctx.deps.tool_calls += 1
    ctx.deps.not_needed = " ".join(str(why or "").split()) or "There was nothing to do."
    return "<data tool=\"step_not_needed\"><done>The plan goes on. Repeat the reason as your answer.</done></data>"


STEP_TOOLS = [step_cant_be_done, step_not_needed]


def prepare_reminder(ctx, about: str, at: str, place: str = "", minutes_before: list[int] | None = None,
                     ring: bool = True, leave_blank: bool = False,
                     repeat: Literal["once", "daily", "weekly", "monthly", "yearly"] = "once", every: int = 1,
                     weekdays: list[str] | None = None, until: str = "") -> str:
    """Prepare a card to remind the person of something. They are reminded the day before, 2 hours before, 10 minutes
    before and at the time itself, whichever are still to come. Nothing happens unless they tap Confirm.

    Args:
        about: What to remind them of, in a few words ("call Dad").
        at: When the thing itself is, not when to be told, as YYYY-MM-DDTHH:MM in local time.
        place: Where it is, if they said; it gives them a Directions button.
        minutes_before: Only when they say how long before: whole minutes, with 0 for the time itself ([60, 0] is an
            hour before and at the time). Leave empty for the usual times.
        ring: The phone rings and shows it over the whole screen at the time. False only when they want it quiet.
        leave_blank: True only when they don't know the time yet and said to go ahead: the card leaves it for them.
        repeat: How often, only when they ask for it to come again ("every day", "every Monday", "monthly"). "once" otherwise.
        every: Every how many days, weeks, months or years: 2 for "every other week".
        weekdays: With weekly only, the days it comes on, such as ["Mon", "Thu"]. Empty means the day of `at`.
        until: The last day as YYYY-MM-DD, only when they say when it stops. Empty means it goes on for good.
    """
    return prepare(ctx.deps, "set_reminder", dict(about=about, at=at, place=place, minutes_before=minutes_before,
                                                  ring=ring, leave_blank=leave_blank, repeat=repeat, every=every,
                                                  weekdays=weekdays, until=until))


REMINDER_TOOLS = [prepare_reminder]
