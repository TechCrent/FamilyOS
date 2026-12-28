"""Family, relationships, contacts, calendar, tasks and messages."""

from .types import ABOUT, EVERY, NAME, REASON, WHOSE, Change, F, need

CHANGES = {
    # --- Family ---
    "add_family_member": Change("family", "Add this person to the family?", "Person added", "families/actions/submit-person/", (
        F("legal_name", "Full name", required=True, limit=255), F("preferred_name", "Known as", limit=255),
        F("date_of_birth", "Born", "date"), F("gender", "Gender", "choice", choices=("female", "male")),
        F("occupation", "Occupation", limit=255), F("branch_id", "Branch", "branch"), F("notes", "Notes"))),
    "add_family_branch": Change("family", "Add this branch?", "Branch added", "families/branches/", (NAME, ABOUT)),
    "add_life_event": Change("family", "Add this to the family timeline?", "Added to the timeline", "families/life-events/", (
        F("event_type", "What", "choice", required=True, choices=(
            "birth", "naming_ceremony", "education_milestone", "graduation", "employment", "marriage", "birth_of_child",
            "relocation", "achievement", "retirement", "contribution")),
        F("title", "Title", required=True, limit=255), F("person_id", "Person", "person"),
        F("occurred_on", "When", "date"), ABOUT)),
    # --- Relationships outside the family ---
    "add_connection": Change("relationships", "Add this connection?", "Connection added", "social/relationships/", (
        F("counterpart_name", "Name", required=True, limit=255),
        F("relationship_category", "What they are", required=True, limit=64),
        F("scope", "Whose", "choice", choices=("personal", "family"), default=WHOSE), ABOUT)),
    "log_contact_with": Change("relationships", "Note this contact?", "Noted", "social/relationships/{id}/interactions/", (
        F("summary", "What happened", required=True), F("occurred_on", "When", "date"),
        F("kind", "How", "choice", choices=("call", "message", "email", "letter", "meeting", "visit")),
        F("follow_up", "Follow up")), on="connection"),
    # --- Contacts ---
    "add_contact": Change("contacts", "Add this contact?", "Contact added", "contacts/", (
        F("display_name", "Name", required=True, limit=255),
        F("channel_type", "Reached by", "choice", choices=("mobile", "landline", "whatsapp", "email", "website"), default="mobile"),
        F("value", "Number or address", required=True, limit=255),
        F("ownership_type", "Whose", "choice", choices=("personal", "family"), default=WHOSE),
        F("organisation_name", "Organisation", limit=255), F("occupation", "Work", limit=255),
        F("shared_notes", "Notes"))),
    "change_contact": Change("contacts", "Change this contact?", "Contact changed", "contacts/actions/update/", (
        F("organisation_name", "Organisation", limit=255), F("title", "Title", limit=128), F("occupation", "Work", limit=255),
        F("availability", "When to reach them", limit=255), F("shared_notes", "Notes")), on="contact",
        body=lambda id, item, v: {"id": id, "changes": v}),
    # --- Calendar ---
    "add_calendar": Change("calendar", "Add this calendar?", "Calendar added", "calendar/calendars/", (
        NAME, F("owner_type", "Whose", "choice", choices=("personal", "family"), default=WHOSE),
        F("visibility", "Seen by", "choice", choices=("private", "family"), default="family"), ABOUT),
        body=lambda id, item, v: {**v, "category": v["owner_type"]}),
    "change_event": Change("calendar", "Change this event?", "Event changed", "calendar/events/{id}/", (
        F("title", "Title", limit=255), F("starts_at", "Starts", "moment"), F("ends_at", "Ends", "moment"),
        F("location", "Place", limit=500), ABOUT, REASON), method="PATCH", on="event"),
    "cancel_event": Change("calendar", "Cancel this event?", "Event cancelled", "calendar/events/{id}/status/", (
        need(REASON),), on="event", fixed=(("status", "cancelled"),)),
    "invite_to_event": Change("calendar", "Invite these people?", "Invitations sent", "calendar/events/{id}/invitations/", (
        F("usernames", "Invite", "accounts", required=True),), on="event"),
    "repeat_event": Change("calendar", "Repeat this event?", "Event repeats", "calendar/events/{id}/repeat/", (
        F("frequency", "Every", "choice", required=True, choices=EVERY), F("until", "Until", "date")), on="event"),
    # --- Tasks ---
    "change_task": Change("tasks", "Change this task?", "Task changed", "tasks/{id}/", (
        F("title", "Title", limit=255), F("due_date", "Due", "date"),
        F("priority", "Priority", "choice", choices="tasks.Task.priority"), ABOUT, REASON), method="PATCH", on="task"),
    "assign_task": Change("tasks", "Give this task to them?", "Task assigned", "tasks/{id}/assign/", (
        F("assignee", "For", "account", required=True), REASON), on="task"),
    "move_task": Change("tasks", "Update this task?", "Task updated", "tasks/{id}/actions/", (
        F("action", "Do", "choice", required=True, choices=("accept", "start", "hold", "block", "submit", "cancel", "reopen")),
        REASON), on="task"),
    "comment_on_task": Change("tasks", "Add this comment?", "Comment added", "tasks/{id}/comments/", (
        F("body", "Comment", required=True),), on="task"),
    "add_to_checklist": Change("tasks", "Add this to the checklist?", "Added", "tasks/{id}/checklist/", (
        F("text", "Item", required=True, limit=255),), on="task"),
    "repeat_task": Change("tasks", "Repeat this task?", "Task repeats", "tasks/{id}/repeat/", (
        F("frequency", "Every", "choice", required=True, choices=EVERY), F("until", "Until", "date")), on="task"),
    "add_project": Change("tasks", "Add this project?", "Project added", "tasks/projects/", (
        NAME, F("objective", "Aim"), F("owner_type", "Whose", "choice", choices=("personal", "family"), default=WHOSE),
        F("manager", "Run by", "account"), F("members", "People", "accounts"), F("start_date", "Starts", "date"),
        F("target_date", "Finish by", "date"))),
    "put_task_in_project": Change("tasks", "Put this task in the project?", "Task moved", "tasks/{id}/project/", (
        F("project_id", "Project", "project", required=True),), on="task"),
    # --- Messages (nothing is ever sent for anyone: prepare_message only fills the box) ---
    "start_group_chat": Change("messages", "Start this group?", "Group started", "messages/conversations/", (
        F("title", "Name", required=True, limit=255), F("members", "People", "accounts", required=True), ABOUT)),
    "add_to_group_chat": Change("messages", "Add them to the group?", "Added to the group", "messages/conversations/{id}/members/", (
        F("username", "Add", "account", required=True),), on="conversation"),
    # --- More on the same tabs ---
    "correct_person": Change("family", "Ask for this correction?", "Correction sent for review", "families/actions/correction-submit/", (
        F("field", "What to correct", "choice", required=True, choices=(
            "legal_name", "preferred_name", "date_of_birth", "gender", "place_of_birth", "nationality", "occupation")),
        F("new_value", "To", required=True, limit=255), need(REASON), F("source", "How it's known", limit=255)), on="person",
        body=lambda id, item, v: {**v, "person_id": id}),
    "add_other_name": Change("family", "Add this name?", "Name added", "families/actions/name-add/", (
        NAME, F("name_type", "Kind", "choice", choices=("alias", "nickname", "maiden", "historical", "other"), default="alias")),
        on="person", body=lambda id, item, v: {**v, "person_id": id}),
    "add_family_story": Change("family", "Add this story?", "Story added", "families/actions/account-add/", (
        F("title", "Title", required=True, limit=255), F("text", "Story", required=True, limit=20000),
        F("narrator", "Told by", limit=255)), on="person", body=lambda id, item, v: {**v, "person_id": id}),
    "add_family_collection": Change("family", "Add this collection?", "Collection added", "families/actions/collection-create/", (NAME, ABOUT)),
    "change_family_details": Change("family", "Change the family's details?", "Details changed", "families/actions/family-update/", (
        F("name", "Family name", limit=255), ABOUT, F("history", "History", limit=20000))),
    "change_my_profile": Change("family", "Change your profile?", "Profile changed", "families/actions/profile-update/", (
        F("preferred_name", "Known as", limit=255), F("occupation", "Occupation", limit=255),
        F("residence_town", "Lives in", limit=255), F("nationality", "Nationality", limit=64),
        F("place_of_birth", "Born in", limit=255), F("biography", "About", limit=20000)), mine=True),
    "remove_relationship": Change("family", "Remove this family link?", "Link removed", "families/actions/relationship-remove/", (
        need(REASON),), on="tie", sensitive=True, body=lambda id, item, v: {**v, "id": id}),
    "change_connection": Change("relationships", "Change this relationship?", "Relationship changed", "social/actions/update/", (
        F("counterpart_name", "Name", limit=255), F("relationship_category", "What they are", limit=64), ABOUT), on="connection",
        body=lambda id, item, v: {"id": id, "changes": v}),
    "remind_about_connection": Change("relationships", "Set this reminder?", "Reminder set", "social/actions/reminder/", (
        F("title", "Remind to", required=True, limit=255), F("due_on", "On", "date", required=True),
        F("repeat", "Repeat", "choice", choices=("none", "weekly", "monthly", "yearly"), default="none")), on="connection",
        body=lambda id, item, v: {**v, "id": id}),
    "add_contact_channel": Change("contacts", "Add this to the contact?", "Added to the contact", "contacts/actions/channel/", (
        F("channel_type", "Reached by", "choice", choices=("mobile", "landline", "whatsapp", "email", "website"), default="mobile"),
        F("value", "Number or address", required=True, limit=255)), on="contact", body=lambda id, item, v: {**v, "id": id}),
    "add_contact_address": Change("contacts", "Add this address?", "Address added", "contacts/actions/address/", (
        F("category", "Kind", "choice", choices=("residential", "office", "business", "postal"), default="office"),
        F("line1", "Address", required=True, limit=255), F("city", "Town", limit=128), F("region", "Region", limit=128),
        F("country", "Country", limit=64)), on="contact", body=lambda id, item, v: {**v, "id": id}),
    "put_contact_away": Change("contacts", "Put this contact away?", "Contact put away", "contacts/actions/deactivate/", (
        need(REASON),), on="contact", sensitive=True, body=lambda id, item, v: {**v, "id": id}),
    "add_contact_group": Change("contacts", "Add this group of contacts?", "Group added", "contacts/actions/collection/", (NAME, ABOUT)),
    "change_calendar": Change("calendar", "Change this calendar?", "Calendar changed", "calendar/calendars/{id}/", (
        F("name", "Name", limit=255), ABOUT), method="PATCH", on="calendar"),
    "archive_calendar": Change("calendar", "Put this calendar in the archive?", "Calendar archived", "calendar/calendars/{id}/archive/", (),
        on="calendar", sensitive=True),
    "confirm_event": Change("calendar", "Mark this event as going ahead?", "Event confirmed", "calendar/events/{id}/status/", (),
        on="event", fixed=(("status", "confirmed"),)),
    "archive_event": Change("calendar", "Put this event in the archive?", "Event archived", "calendar/events/{id}/archive/", (),
        on="event", sensitive=True),
    "restore_event": Change("calendar", "Bring this event back?", "Event restored", "calendar/events/{id}/restore/", (), on="archived_event"),
    "remind_before_event": Change("calendar", "Change when everyone is reminded of this event?", "Reminders set", "calendar/events/{id}/reminders/", (
        F("minutes", "Minutes before", "numbers", required=True),), on="event"),
    "answer_invitation": Change("calendar", "Send this reply?", "Reply sent", "calendar/events/{id}/rsvp/", (
        F("response", "Reply", "choice", required=True, choices=("accepted", "declined", "tentative")), F("note", "Note", limit=500)),
        on="event", mine=True),
    "add_subtask": Change("tasks", "Add this step to the task?", "Step added", "tasks/{id}/subtasks/", (
        F("title", "Step", required=True, limit=255), F("assignee", "For", "account"), F("due_date", "Due", "date"), ABOUT), on="task"),
    "add_task_helper": Change("tasks", "Add them to this task?", "Added to the task", "tasks/{id}/participants/", (
        F("username", "Who", "account", required=True),
        F("role", "As", "choice", choices=("support", "reviewer", "verifier", "watcher"), default="support")), on="task"),
    "task_waits_for": Change("tasks", "Make this task wait?", "Task waits", "tasks/{id}/dependencies/", (
        F("depends_on_id", "Until this is done", "task", required=True),), on="task"),
    "snooze_task": Change("tasks", "Snooze this task's reminders?", "Reminders snoozed", "tasks/{id}/snooze/", (
        F("until", "Until", "date", required=True),), on="task"),
    "hand_over_task": Change("tasks", "Hand this task over?", "Task handed over", "tasks/{id}/handover/", (
        F("username", "To", "account", required=True), need(REASON)), on="task"),
    "tick_checklist_item": Change("tasks", "Mark this item?", "Item marked", "tasks/checklist/{item}/", (
        F("done", "Done", "yes", default="yes"),), method="PATCH", on="task", part="checklist_item"),
    "archive_task": Change("tasks", "Put this task in the archive?", "Task archived", "tasks/{id}/actions/", (), on="task",
        sensitive=True, fixed=(("action", "archive"),)),
    "restore_task": Change("tasks", "Bring this task back?", "Task restored", "tasks/{id}/actions/", (), on="archived_task",
        fixed=(("action", "restore"),)),
    "change_project": Change("tasks", "Change this project?", "Project changed", "tasks/projects/{id}/", (
        F("name", "Name", limit=255), F("objective", "Aim"), F("target_date", "Finish by", "date"),
        F("status", "Status", "choice", choices="tasks.Project.status")), method="PATCH", on="project"),
    "stop_repeating_task": Change("tasks", "Stop repeating this task?", "Stopped repeating", "tasks/series/{item}/", (REASON,), on="task",
        part="repeat", fixed=(("action", "stop"),)),
    "remove_checklist_item": Change("tasks", "Remove this item?", "Item removed", "tasks/checklist/{item}/", (), method="DELETE",
        on="task", part="checklist_item", sensitive=True),
    "remove_task_helper": Change("tasks", "Remove them from this task?", "Removed from the task", "tasks/{id}/participants/{item}/", (),
        method="DELETE", on="task", part="helper", sensitive=True),
    "restore_calendar": Change("calendar", "Bring this calendar back?", "Calendar restored", "calendar/calendars/{id}/restore/", (),
        on="archived_calendar"),
    "archive_chat": Change("messages", "Change where this chat is kept?", "Chat updated", "messages/conversations/{id}/archive/", (
        F("archived", "In your archive", "yes", default="yes"),), on="conversation", mine=True),
    "change_group_chat": Change("messages", "Change this group?", "Group changed", "messages/conversations/{id}/", (
        F("title", "Name", limit=255), ABOUT), method="PATCH", on="conversation"),
    "remove_from_group_chat": Change("messages", "Remove them from the group?", "Removed from the group",
        "messages/conversations/{id}/members/{username}/", (F("username", "Remove", "account", required=True),),
        method="DELETE", on="conversation", sensitive=True),
    "mute_chat": Change("messages", "Change this chat's notifications?", "Chat updated", "messages/conversations/{id}/mute/", (
        F("muted", "Muted", "yes", default="yes"),), on="conversation", mine=True),
    "pin_chat": Change("messages", "Change this chat's pin?", "Chat updated", "messages/conversations/{id}/pin/", (
        F("pinned", "Pinned", "yes", default="yes"),), on="conversation", mine=True),
}
