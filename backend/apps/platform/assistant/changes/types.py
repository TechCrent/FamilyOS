"""How one change is described (see the package's own note)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace


@dataclass(frozen=True)
class F:
    """One detail. `kind`: text, date, moment, money, decimal (a rate, a reading or a quantity: shown exactly as given), number, yes, choice, words (a list), person, account, accounts,
    people, or a list to choose from (a key of LISTS, or `fund_account`/`fund_category` of the chosen fund)."""

    name: str
    label: str
    kind: str = "text"
    required: bool = False
    choices: str | tuple = ()  # "app.Model.field", or the allowed values
    without: tuple = ()  # choices never offered here
    default: str | Callable[[], str] = ""  # shown on the card like any other detail; a function is asked each time
    limit: int = 2000


@dataclass(frozen=True)
class Change:
    area: str  # which tab, in the words the AI is asked with
    title: str  # the card's question
    done: str
    path: str  # {id} is the record's id; {username} and the like, one of the details
    fields: tuple[F, ...]
    method: str = "POST"
    on: str = ""  # the record it is about: a key of LISTS, or "person"
    part: str = ""  # what inside that record, a key of PARTS: {item} in the path
    mine: bool = False  # a person's own (their reply, their profile, their chats): never the console's
    sensitive: bool = False
    fixed: tuple = ()  # what the page always sends for this
    body: Callable | None = None  # fn(record id, part id, details): the page's own shape, when it isn't just the details


@dataclass(frozen=True)
class Listing:
    what: str
    path: str
    type: str = ""  # our record type, checked against the never-read list
    key: str = ""  # where the rows are, when the page's answer holds more than the list
    query: str = ""
    also: tuple = ()  # (id, name) choices that are not records, such as "Whole family"; the server checks who may use them


@dataclass(frozen=True)
class Part:
    """Something inside a record (a tenancy of a property), chosen by name from the record's own page."""

    what: str
    path: str  # {id} is the record's
    key: str = ""  # where the rows are on it
    inside: str = ""  # one level further in: a milestone, in a project, in a business


LISTS = {
    "task": Listing("task", "tasks/", "Task"), "project": Listing("project", "tasks/projects/"),
    "event": Listing("event", "calendar/events/", "Event"), "calendar": Listing("calendar", "calendar/calendars/", "Calendar"),
    "document": Listing("document", "documents/", "Document"), "property": Listing("property", "properties/", "Property"),
    "business": Listing("business", "businesses/", "Business"), "fund": Listing("fund", "finance/entities/", "FinancialEntity"),
    "household": Listing("household", "households/", "Household", key="households"), "contact": Listing("contact", "contacts/", "ContactRecord"),
    "body": Listing("group", "governance/bodies/", "GovernanceBody"),
    "meeting_body": Listing("group", "governance/bodies/", "GovernanceBody", also=(("family", "Whole family"),)),
    "institution": Listing("school", "education/institutions/"), "branch": Listing("branch", "families/branches/"),
    "connection": Listing("relationship", "social/relationships/", "SocialRelationship"),
    "app": Listing("app", "directory/applications/", "ApplicationListing"),
    "provider": Listing("provider", "directory/providers/", "ServiceProvider"),
    "subscription": Listing("subscription", "directory/subscriptions/", "Subscription"),
    "contractor": Listing("contractor", "properties/contractors/"),
    "meeting": Listing("meeting", "governance/meetings/", "Meeting"),
    "proposal": Listing("proposal", "governance/proposals/", "Proposal"),
    "tie": Listing("family link", "families/relationships/"),
    "archived_calendar": Listing("archived calendar", "calendar/calendars/", "Calendar", query="archived=true"),
    "archived_app": Listing("archived app", "directory/applications/", "ApplicationListing", query="archived=true"),
    "archived_provider": Listing("archived provider", "directory/providers/", "ServiceProvider", query="archived=true"),
    "archived_event": Listing("archived event", "calendar/events/", "Event", query="archived=true"),
    "archived_document": Listing("archived document", "documents/", "Document", query="archived=true"),
    "archived_task": Listing("archived task", "tasks/", "Task", query="archived=true"),
    "conversation": Listing("conversation", "messages/conversations/", "Conversation"),
    "any_conversation": Listing("group", "messages/conversations/", "Conversation", query="archived=true"),
    "archived_contact": Listing("archived contact", "contacts/", "ContactRecord", query="include_inactive=true"),
    "my_loan": Listing("loan", "finance/me/", key="loans"), "my_due": Listing("contribution", "finance/me/", key="dues"),
    "my_request": Listing("request", "finance/me/", key="requests"), "my_claim": Listing("claim", "finance/me/", key="claims"),
    "payment_due": Listing("payment", "finance/payments-due/"),
    "collection": Listing("collection", "directory/collections/"),
    "service_request": Listing("request", "directory/requests/"),
}

_P, _B, _H = "properties/{id}/", "businesses/{id}/", "households/{id}/operations/"
PARTS = {
    "tenancy": Part("tenancy", _P, "tenancies"), "repair": Part("repair", _P, "maintenance"),
    "inspection": Part("inspection", _P, "inspections"), "property_utility": Part("utility", _P, "utilities"),
    "occupancy": Part("occupancy", _P, "occupancies"), "livestock": Part("group of animals", _P, "livestock"),
    "party": Part("customer or supplier", _B + "parties/"), "contract": Part("contract", _B + "contracts/"),
    "business_project": Part("project", _B + "projects/"),
    "fund_account": Part("account", "finance/entities/{id}/", "accounts"),
    "investment": Part("investment", "finance/entities/{id}/investments/"),
    "household_member": Part("household member", "households/{id}/", "members"),
    "house_rule": Part("house rule", "households/{id}/", "rules"), "stock": Part("item", _H, "inventory"),
    "shopping": Part("shopping item", _H, "shopping"), "problem": Part("problem", _H, "requests"),
    "visit": Part("visit", _H, "visits"), "house_utility": Part("utility", _H, "utilities"),
    "vehicle": Part("vehicle", _H, "vehicles"), "checklist_item": Part("checklist item", "tasks/{id}/", "checklist"),
    "repeat": Part("repeat", "tasks/{id}/", "series"), "helper": Part("helper", "tasks/{id}/", "participants"),
    "regular_payment": Part("regular payment", "finance/entities/{id}/regular-payments/", "plans"),
    "enrolment": Part("enrolment", "education/profiles/{id}/", "enrolments"),
    "milestone": Part("milestone", _B + "projects/", inside="milestones"),
    "loan": Part("loan", "finance/entities/{id}/loans/"), "budget": Part("budget", "finance/entities/{id}/budgets/"),
    "organiser": Part("organiser", "calendar/events/{id}/", "organisers"),
    "invitation": Part("invitation", "calendar/events/{id}/invitations/"),
    "dependency": Part("task it waits for", "tasks/{id}/", "dependencies"),
    "message": Part("message", "messages/conversations/{id}/messages/"),
    "scheduled": Part("scheduled message", "messages/conversations/{id}/scheduled/"),
    "app_review": Part("review", "directory/applications/{id}/reviews/"),
    "provider_review": Part("review", "directory/providers/{id}/reviews/"),
}

WHOSE = "whose"  # the family's from the console, the person's own from their phone

NAME = F("name", "Name", required=True, limit=255)
ABOUT = F("description", "Details")
REASON = F("reason", "Reason", limit=500)
STARTS, ENDS = F("starts_on", "Starts", "date"), F("ends_on", "Ends", "date")
CURRENCY = F("currency", "Currency", limit=3)
EVERY = ("daily", "weekly", "monthly", "yearly")
PLACE = (F("country", "Country", limit=64), F("region", "Region", limit=128), F("city", "Town", limit=128),
          F("address_line", "Address", limit=255))


def need(f: F) -> F:
    return replace(f, required=True)
