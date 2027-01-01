"""What is done to something already there: a milestone ticked off, a loan paid back, one date of a repeating event."""

from __future__ import annotations

from .types import ABOUT, REASON, Change, F, need

_AMOUNT = F("amount", "Amount", "money", required=True)
_ON = F("date", "On", "date")
_CHARGE = F("charge", "Bank or mobile money charge", "money")
_DATE = F("original_start", "The one on", "moment", required=True)

FOLLOWUPS: dict[str, Change] = {
    # --- Business ---
    "mark_project_milestone": Change("business", "Update this milestone?", "Milestone updated", "businesses/{id}/projects/{item}/", (
        F("status", "Now", "choice", required=True, choices=("done", "open")),), method="PATCH", on="business", part="milestone"),
    # --- Money: a person's own side ---
    "report_loan_repayment": Change("money", "Report this repayment?", "Repayment reported", "finance/loans/{id}/repaid/", (
        _AMOUNT, _ON, F("note", "Note", limit=255)), on="my_loan", mine=True, sensitive=True),
    "dispute_my_contribution": Change("money", "Question this contribution?", "Contribution questioned", "finance/dues/{id}/", (
        need(REASON),), on="my_due", mine=True, sensitive=True, fixed=(("action", "dispute"),)),
    "cancel_money_request": Change("money", "Cancel this request for money?", "Request cancelled", "finance/requests/{id}/", (
        need(REASON),), on="my_request", mine=True, sensitive=True, fixed=(("action", "cancel"),)),
    "cancel_expense_claim": Change("money", "Cancel this claim?", "Claim cancelled", "finance/claims/{id}/", (
        REASON,), on="my_claim", mine=True, sensitive=True, fixed=(("action", "cancel"),)),
    "dispute_expense_claim": Change("money", "Question the answer to this claim?", "Claim questioned", "finance/claims/{id}/", (
        need(REASON),), on="my_claim", mine=True, sensitive=True, fixed=(("action", "dispute"),)),
    # --- Money: a fund's ---
    "record_loan_repayment": Change("money", "Record this repayment?", "Repayment recorded", "finance/entities/{id}/loans/{item}/", (
        _AMOUNT, F("account_id", "Account", "fund_account", required=True), _ON, _CHARGE), on="fund", part="loan", sensitive=True,
        fixed=(("action", "repay"),)),
    "mark_payment_made": Change("money", "Mark this payment as made?", "Payment recorded", "finance/payments-due/{id}/", (
        F("amount", "Amount", "money"), _ON, F("reference", "Reference", limit=255), REASON, _CHARGE), on="payment_due", sensitive=True,
        fixed=(("action", "paid"),)),
    "mark_payment_not_made": Change("money", "Mark this payment as not made?", "Marked as not made", "finance/payments-due/{id}/", (
        need(REASON),), on="payment_due", sensitive=True, fixed=(("action", "not_paid"),)),
    "revise_budget": Change("money", "Draft a new version of this budget?", "New version drafted", "finance/entities/{id}/budgets/{item}/", (
        F("lines", "Amounts", "budget"),), on="fund", part="budget", sensitive=True, fixed=(("action", "revise"),)),
    "archive_budget": Change("money", "Archive this budget?", "Budget archived", "finance/entities/{id}/budgets/{item}/", (),
        on="fund", part="budget", sensitive=True, fixed=(("action", "archive"),)),
    # --- Calendar ---
    "skip_event_date": Change("calendar", "Skip this date?", "Date skipped", "calendar/events/{id}/occurrences/", (
        _DATE, REASON), on="event", fixed=(("action", "skip"),)),
    "move_event_date": Change("calendar", "Change this date only?", "Date changed", "calendar/events/{id}/occurrences/", (
        _DATE, F("starts_at", "Starts", "moment"), F("ends_at", "Ends", "moment"), F("title", "Title", limit=255),
        F("location", "Place", limit=255)), on="event", fixed=(("action", "change"),)),
    "add_event_date": Change("calendar", "Add this extra date?", "Date added", "calendar/events/{id}/occurrences/", (
        F("starts_at", "Starts", "moment", required=True), F("ends_at", "Ends", "moment")), on="event", fixed=(("action", "add"),)),
    "change_event_from_date": Change("calendar", "Change this and every later date?", "Dates changed", "calendar/events/{id}/occurrences/", (
        _DATE, F("title", "Title", limit=255), F("location", "Place", limit=255), ABOUT, F("starts_at", "Starts", "moment"),
        F("ends_at", "Ends", "moment")), on="event", fixed=(("action", "split"),)),
    "set_event_places": Change("calendar", "Set how many can come?", "Places set", "calendar/events/{id}/capacity/", (
        F("capacity", "Places", "number", required=True),), on="event"),
    "add_event_organiser": Change("calendar", "Add this organiser?", "Organiser added", "calendar/events/{id}/organisers/", (
        F("username", "Organiser", "account", required=True),), on="event"),
    "remove_event_organiser": Change("calendar", "Remove this organiser?", "Organiser removed", "calendar/events/{id}/organisers/{item}/", (),
        method="DELETE", on="event", part="organiser", sensitive=True),
    "record_attendance": Change("calendar", "Record who came?", "Attendance recorded", "calendar/invitations/{item}/", (
        F("attendance", "Came", "choice", required=True, choices="calendars.EventInvitation.attendance"),), on="event", part="invitation"),
    "remove_event_invitation": Change("calendar", "Take back this invitation?", "Invitation removed", "calendar/invitations/{item}/", (),
        method="DELETE", on="event", part="invitation", sensitive=True),
    # --- Tasks, contacts, messages ---
    "stop_task_waiting": Change("tasks", "Stop this task waiting?", "No longer waiting", "tasks/dependencies/{item}/", (),
        method="DELETE", on="task", part="dependency", sensitive=True),
    "bring_back_contact": Change("contacts", "Bring this contact back?", "Contact restored", "contacts/actions/reactivate/", (),
        on="archived_contact", body=lambda id, item, v: {"id": id}),
    "start_chat": Change("messages", "Start this chat?", "Chat started", "messages/conversations/direct/", (
        F("username", "With", "account", required=True),), mine=True),
    "pin_message": Change("messages", "Pin or unpin this message?", "Done", "messages/conversations/{id}/messages/{item}/", (
        F("action", "Do", "choice", required=True, choices=("pin", "unpin")),), on="conversation", part="message", mine=True),
    "save_message": Change("messages", "Save this message?", "Message saved", "messages/conversations/{id}/messages/{item}/", (),
        on="conversation", part="message", mine=True, fixed=(("action", "bookmark"),)),
    "take_back_message": Change("messages", "Take back this message?", "Message taken back", "messages/conversations/{id}/messages/{item}/", (),
        on="conversation", part="message", mine=True, sensitive=True, fixed=(("action", "retract"),)),
    "cancel_scheduled_message": Change("messages", "Cancel this message?", "Message cancelled", "messages/conversations/{id}/scheduled/?id={item}", (),
        method="DELETE", on="conversation", part="scheduled", mine=True, sensitive=True),
    "close_or_reopen_chat": Change("messages", "Change this group for everyone?", "Group updated", "messages/conversations/{id}/status/", (
        F("status", "Now", "choice", required=True, choices="messaging.Conversation.status"),), on="any_conversation", mine=True, sensitive=True),
    # --- Documents, education, property, services ---
    "replace_document": Change("documents", "Mark this document as replaced?", "Document replaced", "documents/{id}/supersede/", (
        F("replacement_id", "Replaced by", "document", required=True), need(REASON), F("effective", "From", "date")), on="document",
        sensitive=True),
    "restore_document_version": Change("documents", "Go back to this version?", "Version restored", "documents/{id}/versions/{number}/restore/", (
        F("number", "Version", "number", required=True),), on="document", sensitive=True),
    "archive_enrolment": Change("education", "Archive this enrolment?", "Enrolment archived", "education/enrolments/{item}/archive/", (),
        on="person", part="enrolment", sensitive=True),
    "restore_enrolment": Change("education", "Bring this enrolment back?", "Enrolment restored", "education/enrolments/{item}/restore/", (),
        on="person", part="enrolment"),
    "change_contractor_status": Change("property", "Change this contractor?", "Contractor updated", "properties/contractors/{id}/{status}/", (
        F("status", "Now", "choice", required=True, choices=("active", "suspended", "retired")),), on="contractor"),
    "add_app_to_collection": Change("services", "Add this app to the collection?", "Added", "directory/collections/{id}/items/", (
        F("application_id", "App", "app", required=True),), on="collection"),
    "add_provider_to_collection": Change("services", "Add this provider to the collection?", "Added", "directory/collections/{id}/items/", (
        F("provider_id", "Provider", "provider", required=True),), on="collection"),
    "withdraw_service_request": Change("services", "Withdraw this request?", "Request withdrawn", "directory/requests/{id}/withdraw/", (),
        on="service_request", mine=True, sensitive=True),
    "change_my_app_review": Change("services", "Change this review?", "Review changed", "directory/reviews/{item}/revise/", (
        F("rating", "Out of five", "number"), F("body", "Review")), on="app", part="app_review", mine=True),
    "change_my_provider_review": Change("services", "Change this review?", "Review changed", "directory/reviews/{item}/revise/", (
        F("rating", "Out of five", "number"), F("body", "Review")), on="provider", part="provider_review", mine=True),
}
