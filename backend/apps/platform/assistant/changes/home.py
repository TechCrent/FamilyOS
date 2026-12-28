"""Households, family decisions, education and services."""

from apps.platform.common.home import home_currency

from .types import ABOUT, NAME, REASON, STARTS, WHOSE, Change, F, need

CHANGES = {
    # --- Households ---
    "add_household": Change("households", "Add this household?", "Household added", "households/", (
        NAME, F("category", "Kind", "choice", required=True, choices="households.Household.category"),
        F("location", "Place", limit=255), ABOUT)),
    "change_household": Change("households", "Change this household?", "Household changed", "households/{id}/", (
        F("name", "Name", limit=255), F("location", "Place", limit=255), ABOUT), method="PATCH", on="household"),
    "add_household_member": Change("households", "Add them to the household?", "Added to the household", "households/{id}/members/", (
        F("person_id", "Person", "person", required=True),
        F("occupancy", "Lives there as", "choice", required=True, choices="households.HouseholdMember.occupancy"),
        STARTS, F("expected_end", "Until", "date"), F("responsibilities", "Does")), on="household"),
    "add_household_rule": Change("households", "Draft this house rule?", "Rule drafted", "households/{id}/rules/", (
        F("title", "Rule", required=True, limit=255), F("text", "In full", required=True),
        F("category", "About", "choice", required=True, choices="households.HouseholdRule.category"),
        F("effective_from", "From", "date")), on="household"),
    "add_household_routine": Change("households", "Add this routine?", "Routine added", "households/{id}/operations/responsibility/", (
        NAME, F("area", "Area", "choice", choices="households.Responsibility.area", default="other"),
        F("frequency", "Every", "choice", required=True, choices="households.Responsibility.frequency"),
        F("next_due", "First due", "date", required=True), F("assignee", "Done by", "account")), on="household"),
    "change_household_member": Change("households", "Change this membership?", "Membership changed", "households/{id}/members/{item}/status/", (
        F("status", "Now", "choice", required=True, choices=("active", "temporarily_absent", "departing", "ended")), REASON),
        on="household", part="household_member"),
    "publish_household_rule": Change("households", "Put this rule in force?", "Rule in force", "households/{id}/rules/{item}/", (),
        on="household", part="house_rule", fixed=(("action", "publish"),)),
    "retire_household_rule": Change("households", "Retire this rule?", "Rule retired", "households/{id}/rules/{item}/", (need(REASON),),
        on="household", part="house_rule", sensitive=True, fixed=(("action", "archive"),)),
    "add_shopping_item": Change("households", "Add this to the shopping?", "Added to the shopping", "households/{id}/operations/shopping/", (
        F("name", "What", required=True, limit=255), F("quantity", "How many", "decimal", default="1"), F("unit", "Unit", default="each", limit=32),
        F("estimated_cost", "About how much", "money"), F("note", "Note", limit=500)), on="household"),
    "mark_shopping_bought": Change("households", "Mark this as bought?", "Marked as bought", "households/{id}/operations/shopping-bought/", (
        F("actual_cost", "Cost", "money"),), on="household", part="shopping", body=lambda id, item, v: {**v, "id": item}),
    "add_stock_item": Change("households", "Add this to the store?", "Added to the store", "households/{id}/operations/item/", (
        NAME, F("category", "Kind", "choice", choices="households.InventoryItem.category", default="general"),
        F("quantity", "How many", "decimal", default="0"), F("unit", "Unit", default="each", limit=32),
        F("reorder_level", "Buy more at", "decimal"), F("location", "Kept in", limit=255), F("expires_on", "Expires", "date")), on="household"),
    "change_stock": Change("households", "Change this stock?", "Stock changed", "households/{id}/operations/stock/", (
        F("kind", "What", "choice", required=True, choices=("add", "use", "waste", "count")),
        F("quantity", "How many", "decimal", required=True), F("note", "Note", limit=500)), on="household", part="stock",
        body=lambda id, item, v: {**v, "id": item}),
    "plan_meal": Change("households", "Plan this meal?", "Meal planned", "households/{id}/operations/meal/", (
        F("dish", "Meal", required=True, limit=255), F("date", "On", "date", required=True),
        F("slot", "For", "choice", required=True, choices="households.MealPlan.slot"), F("cook", "Cooked by", "account")), on="household"),
    "report_household_problem": Change("households", "Report this problem?", "Problem reported", "households/{id}/operations/request/", (
        F("description", "Problem", required=True), F("location", "Where", limit=255),
        F("urgency", "How urgent", "choice", choices=("emergency", "urgent", "normal", "low"), default="normal")), on="household"),
    "update_household_problem": Change("households", "Update this problem?", "Problem updated", "households/{id}/operations/request-status/", (
        F("status", "Now", "choice", required=True, choices=("acknowledged", "in_progress", "resolved", "cancelled")),
        F("note", "What happened"), F("contractor", "Done by", limit=255)), on="household", part="problem",
        body=lambda id, item, v: {**v, "id": item}),
    "plan_visit": Change("households", "Plan this visit?", "Visit planned", "households/{id}/operations/visit/", (
        F("guest_name", "Guest", required=True, limit=255), F("arrives_on", "Arrives", "date", required=True),
        F("leaves_on", "Leaves", "date"), F("accommodation", "Stays in", limit=255), F("requirements", "Needs")), on="household"),
    "update_visit": Change("households", "Update this visit?", "Visit updated", "households/{id}/operations/visit-status/", (
        F("status", "Now", "choice", required=True, choices=("arrived", "departed", "cancelled")),), on="household", part="visit",
        body=lambda id, item, v: {**v, "id": item}),
    "add_cleaning_checklist": Change("households", "Add this checklist?", "Checklist added", "households/{id}/operations/checklist/", (
        NAME, F("tasks", "Steps", "words", required=True)), on="household"),
    "add_appliance": Change("households", "Add this appliance?", "Appliance added", "households/{id}/operations/appliance/", (
        NAME, F("location", "Kept in", limit=255), F("purchased_on", "Bought", "date"), F("warranty_until", "Guarantee until", "date"),
        F("notes", "Notes")), on="household"),
    "add_household_utility": Change("households", "Add this utility?", "Utility added", "households/{id}/operations/utility/", (
        F("kind", "Kind", "choice", required=True, choices="households.UtilityAccount.kind"), F("provider", "Provider", required=True, limit=255),
        F("reference", "Account number", limit=255), F("next_reading_on", "Next reading", "date")), on="household"),
    "record_household_reading": Change("households", "Record this reading?", "Reading recorded", "households/{id}/operations/reading/", (
        F("value", "Reading", "decimal", required=True), F("unit", "Unit", required=True, limit=32),
        F("read_on", "On", "date", required=True)), on="household", part="house_utility", body=lambda id, item, v: {**v, "id": item}),
    "add_vehicle": Change("households", "Add this vehicle?", "Vehicle added", "households/{id}/operations/vehicle/", (
        NAME, F("kind", "Kind", "choice", choices="households.HouseholdVehicle.kind", default="car"),
        F("keeper", "Kept by", "account", required=True)), on="household"),
    "add_trip": Change("households", "Add this trip?", "Trip added", "households/{id}/operations/trip/", (
        F("when", "When", "moment", required=True), F("purpose", "For", required=True, limit=255),
        F("driver", "Driver", "account", required=True)), on="household", part="vehicle", body=lambda id, item, v: {**v, "id": item}),
    "add_household_budget": Change("households", "Add this budget?", "Budget added", "households/{id}/operations/budget/", (
        NAME, F("planned_amount", "Amount", "money", required=True), F("currency", "Currency", default=home_currency, limit=3),
        F("period_start", "From", "date", required=True), F("period_end", "To", "date", required=True)), on="household", sensitive=True),
    "link_household_property": Change("households", "Link this property to the household?", "Property linked", "households/{id}/properties/", (
        F("property_id", "Property", "property", required=True),
        F("basis", "Held as", "choice", required=True, choices="households.HouseholdProperty.basis"),
        F("is_primary", "Main home", "yes"), STARTS), on="household"),
    # --- Family decisions: bringing something forward, never voting or deciding ---
    "add_proposal": Change("governance", "Draft this proposal?", "Proposal drafted", "governance/proposals/", (
        F("body_id", "To", "body", required=True), F("title", "Title", required=True, limit=255),
        F("purpose", "Why", required=True), F("proposed_action", "What is proposed", required=True), F("background", "Background"))),
    "schedule_meeting": Change("governance", "Call this meeting?", "Meeting called", "governance/meetings/", (
        F("body_id", "Of", "meeting_body", required=True), F("title", "Title", required=True, limit=255),
        F("starts_at", "Starts", "moment", required=True), F("location", "Place", limit=255),
        F("kind", "Kind", "choice", choices="governance.Meeting.kind", default="ordinary"), F("agenda", "Agenda", "words"))),
    # --- Education ---
    "add_school": Change("education", "Add this school?", "School added", "education/institutions/", (
        NAME, F("kind", "Kind", "choice", choices="education.Institution.kind", default="other"), F("country", "Country", limit=64),
        F("city", "Town", limit=128), F("website", "Website", limit=255))),
    "add_enrolment": Change("education", "Add this enrolment?", "Enrolment added", "education/profiles/{id}/enrolments/", (
        F("institution_id", "At", "institution", required=True), F("programme_name", "Studying", required=True, limit=255),
        F("status", "Status", "choice", choices=("planned", "admitted", "enrolled", "active"), default="planned"),
        F("study_mode", "How", "choice", choices="education.Enrolment.study_mode", default="full_time"),
        F("level", "Level", limit=128), STARTS, F("expected_completion", "Finishes", "date")), on="person"),
    "change_education_profile": Change("education", "Change their education details?", "Details changed", "education/profiles/{id}/", (
        F("current_status", "Now", "choice", choices="education.EducationProfile.current_status"),
        F("learning_interests", "Interests")), method="PATCH", on="person"),
    "consult_on_proposal": Change("governance", "Send this draft out for comments?", "Sent for comments", "governance/proposals/{id}/", (),
        on="proposal", fixed=(("action", "consult"),)),
    "withdraw_proposal": Change("governance", "Withdraw this proposal?", "Proposal withdrawn", "governance/proposals/{id}/", (need(REASON),),
        on="proposal", fixed=(("action", "withdraw"),)),
    "cancel_meeting": Change("governance", "Cancel this meeting?", "Meeting cancelled", "governance/meetings/{id}/", (need(REASON),),
        on="meeting", fixed=(("action", "cancel"),)),
    "write_minutes": Change("governance", "Save these minutes?", "Minutes saved", "governance/meetings/{id}/", (
        F("text", "Minutes", required=True, limit=20000),), on="meeting", fixed=(("action", "minutes"),)),
    "change_school": Change("education", "Change this school?", "School changed", "education/institutions/{id}/", (
        F("name", "Name", limit=255), F("country", "Country", limit=64), F("city", "Town", limit=128), F("website", "Website", limit=255),
        F("notes", "Notes")), method="PATCH", on="institution"),
    "add_programme": Change("education", "Add this programme?", "Programme added", "education/institutions/{id}/programmes/", (
        NAME, F("qualification_type", "Leads to", "choice", choices="education.Programme.qualification_type", default="other"),
        F("department", "Department", limit=255)), on="institution"),
    "change_enrolment": Change("education", "Change this enrolment?", "Enrolment changed", "education/enrolments/{item}/", (
        F("level", "Level", limit=128), F("department", "Department", limit=255), F("campus", "Campus", limit=255), STARTS,
        F("expected_completion", "Finishes", "date"), F("award", "Award", limit=255), F("notes", "Notes")),
        method="PATCH", on="person", part="enrolment"),
    "move_enrolment": Change("education", "Update this enrolment?", "Enrolment updated", "education/enrolments/{item}/status/", (
        F("status", "Now", "choice", required=True, choices="education.Enrolment.status", without=("archived",)),
        REASON, F("on", "Finished", "date")), on="person", part="enrolment"),
    "add_learning_goal": Change("education", "Add this goal?", "Goal added", "education/actions/record/", (
        F("title", "Goal", required=True, limit=255), F("objective", "Aim")), on="person",
        body=lambda id, item, v: {"kind": "goal", "person_id": id, "data": v}),
    # --- Services ---
    "add_app": Change("services", "Add this app or website?", "Added", "directory/applications/", (
        NAME, F("website", "Website", limit=255), ABOUT), fixed=(("scope", "family"),)),
    "add_service_provider": Change("services", "Add this provider?", "Provider added", "directory/providers/", (
        NAME, F("provider_type", "Kind", "choice", required=True, choices="directory.ServiceProvider.provider_type"),
        F("website", "Website", limit=255), ABOUT), fixed=(("scope", "family"),)),
    "restore_app": Change("services", "Bring this app back?", "Restored", "directory/applications/{id}/restore/", (), on="archived_app"),
    "restore_service_provider": Change("services", "Bring this provider back?", "Restored", "directory/providers/{id}/restore/", (),
        on="archived_provider"),
    "review_service_provider": Change("services", "Add this review?", "Review added", "directory/providers/{id}/reviews/", (
        F("rating", "Out of five", "number", required=True), F("body", "Review")), on="provider", mine=True),
    "change_app": Change("services", "Change this app or website?", "Changed", "directory/applications/{id}/", (
        F("name", "Name", limit=255), F("website", "Website", limit=255), ABOUT, F("notes", "Notes")), method="PATCH", on="app"),
    "archive_app": Change("services", "Put this app in the archive?", "Archived", "directory/applications/{id}/archive/", (), on="app", sensitive=True),
    "review_app": Change("services", "Add this review?", "Review added", "directory/applications/{id}/reviews/", (
        F("rating", "Out of five", "number", required=True), F("body", "Review")), on="app", mine=True),
    "change_service_provider": Change("services", "Change this provider?", "Provider changed", "directory/providers/{id}/", (
        F("name", "Name", limit=255), F("website", "Website", limit=255), F("operating_hours", "Open", limit=255),
        F("coverage", "Covers", limit=255), ABOUT, F("notes", "Notes")), method="PATCH", on="provider"),
    "archive_service_provider": Change("services", "Put this provider in the archive?", "Archived", "directory/providers/{id}/archive/", (),
        on="provider", sensitive=True),
    "add_provider_service": Change("services", "Add this service?", "Service added", "directory/providers/{id}/services/", (
        NAME, ABOUT, F("pricing", "Price", limit=255), F("availability", "When", limit=255)), on="provider"),
    "add_subscription": Change("services", "Add this subscription?", "Subscription added", "directory/subscriptions/", (
        NAME, F("scope", "Whose", "choice", choices=("personal", "family"), default=WHOSE), F("tier", "Plan", limit=128),
        F("pricing_reference", "Price", limit=255),
        F("renewal_frequency", "Renews", "choice", choices="directory.Subscription.renewal_frequency", default="none"), F("notes", "Notes"))),
    "change_subscription": Change("services", "Change this subscription?", "Subscription changed", "directory/subscriptions/{id}/", (
        F("name", "Name", limit=255), F("tier", "Plan", limit=128), F("pricing_reference", "Price", limit=255),
        F("status", "Status", "choice", choices="directory.Subscription.status"), F("notes", "Notes")), method="PATCH", on="subscription"),
    "add_service_collection": Change("services", "Add this collection?", "Collection added", "directory/collections/", (
        NAME, F("kind", "Whose", "choice", choices=("personal", "family"), default=WHOSE))),
    "ask_for_service": Change("services", "Send this request?", "Request sent", "directory/requests/", (
        F("request_type", "For", "choice", required=True, choices="directory.DirectoryRequest.request_type"), need(REASON),
        F("estimated_cost", "About how much", "money")), fixed=(("scope", "family"),)),
}
