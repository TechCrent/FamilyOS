"""FamilyAI prepares changes on every tab apart from the very sensitive ones (ADR 0004 A17): each
goes to the page's own address after Confirm, in the person's own session, and the closed areas are never in the list."""

import datetime
from types import SimpleNamespace

import pytest
from django.urls import Resolver404, resolve
from django.utils import timezone

from apps.departments.circle.tests.test_circle import PASSWORD, _member
from apps.departments.documents.tests.test_documents import _file, _upload, private_media  # noqa: F401
from apps.platform.assistant.changes import AREAS, CHANGES, LISTS, PARTS, WHOSE, choices, explain
from apps.platform.assistant.models import PendingAction, PersonalAssistantSetting
from apps.platform.assistant.tools import Ctx, act
from apps.platform.authn.models import AuthSession
from apps.platform.notifications.models import Notification

from .test_console_actions import _ask, _confirm, room  # noqa: F401
from .test_pages import _client, _ctx, setup  # noqa: F401

pytestmark = pytest.mark.django_db

ID = "11111111-1111-1111-1111-111111111111"
SOON = timezone.localdate() + datetime.timedelta(days=20)
LATER = SOON + datetime.timedelta(days=300)
TODAY = timezone.localdate()


# --- The list itself ---

def _filled(c):
    inside = f"{ID}/milestones/{ID}" if c.part and PARTS[c.part].inside else ID
    return c.path.format(id=ID, item=inside, username="ama", step="start", number=1, status="active").split("?")[0]


def _found(path) -> bool:
    try:
        return bool(resolve(f"/api/v1/{path}"))
    except Resolver404:
        return False


def test_every_change_is_a_real_address_that_takes_it_and_none_is_closed():
    closed = {"vault", "welfare", "emergencies", "authz", "auth", "approvals", "assistant", "circle", "guardians", "minors", "roles",
              "permissions", "delegations", "appointments", "votes", "vote", "decide", "decision", "approve", "devices",
              "ownership", "interests", "keepers", "approvers", "access", "operations-room", "admin", "deceased", "export", "imports"}
    for code, c in CHANGES.items():
        assert _found(_filled(c)), f"{code}: {_filled(c)}"
        view = resolve(f"/api/v1/{_filled(c)}").func.cls
        assert hasattr(view, c.method.lower()) and c.method in ("POST", "PATCH", "DELETE"), code
        assert not closed & set(c.path.strip("/").split("/")), code
        assert "{id}" not in c.path or c.on, code
        assert bool(c.part) == ("{item}" in c.path or bool(c.body and c.part)), code
        assert not c.part or c.part in PARTS, code
        assert c.on in ("", "person") or c.on in LISTS, code
        names = [f.name for f in c.fields]
        assert len(names) == len(set(names)), code
        for f in c.fields:
            if f.kind == "choice":
                assert choices(f), (code, f.name)
                assert not f.default or f.default == WHOSE or f.default in choices(f), (code, f.name)
        if c.area == "money":
            assert c.sensitive, code


def test_a_decision_is_never_offered():
    for code, c in CHANGES.items():
        for f in c.fields:
            if f.kind == "choice" and f.name in ("action", "step", "status", "kind"):
                assert not {"approve", "approved", "reject", "rejected", "verify", "verified", "vote"} & set(choices(f)), code
        assert not {"approve", "vote", "open", "close", "verify", "review"} & {v for k, v in c.fixed if k == "action"}, code


def test_each_area_says_what_it_can_do_and_what_each_needs(room, family_group):  # noqa: F811
    console, _, _ = room
    ctx = _ctx(console, family_group, "console")
    for area in AREAS:
        assert act.changes_i_can_prepare(ctx, area).count("\n") >= 2, area
    assert "add_household: name*, category* (family_residence|" in explain("households")
    assert "The areas are:" in act.changes_i_can_prepare(ctx, "vault")


# --- Every change, from the card to the record ---

def _year(n):
    return f"{SOON.replace(year=SOON.year + n)}T13:00"


def _steps():
    """In order: later ones use what earlier ones made."""
    return [
        ("add_family_branch", "", {"name": "Tema"}),
        ("add_family_member", "", {"legal_name": "Esi Mensah", "date_of_birth": "1995-03-04", "gender": "female", "branch_id": "Tema"}),
        ("add_life_event", "", {"event_type": "graduation", "title": "Ama graduates", "person_id": "Ama", "occurred_on": "2020-05-06"}),
        ("add_connection", "", {"counterpart_name": "Mr Boateng", "relationship_category": "family friend"}),
        ("log_contact_with", "Boateng", {"summary": "Came to greet us", "kind": "visit", "occurred_on": str(TODAY)}),
        ("add_contact", "", {"display_name": "Kojo Plumber", "value": "0240000002", "occupation": "Plumber"}),
        ("change_contact", "Kojo", {"availability": "Weekdays"}),
        ("add_calendar", "", {"name": "Farm calendar"}),
        ("change_event", "Family lunch", {"location": "Tema", "starts_at": f"{SOON}T13:00", "ends_at": f"{SOON}T15:00"}),
        ("invite_to_event", "Family lunch", {"usernames": "Ama"}),
        ("repeat_event", "Family lunch", {"frequency": "yearly"}),
        ("skip_event_date", "Family lunch", {"original_start": _year(1), "reason": "Away"}),
        ("move_event_date", "Family lunch", {"original_start": _year(2), "location": "Ho"}),
        ("add_event_date", "Family lunch", {"starts_at": f"{LATER}T13:00"}),
        ("set_event_places", "Family lunch", {"capacity": "20"}),
        ("add_event_organiser", "Family lunch", {"username": "Kofi"}),
        ("remove_event_organiser", "Family lunch", {}, "Kofi"),
        ("change_event_from_date", "Family lunch", {"original_start": _year(3), "title": "Big feast"}),
        ("record_attendance", "Family lunch", {"attendance": "in_person"}, "Ama"),
        ("remove_event_invitation", "Family lunch", {}, "Ama"),
        ("cancel_event", "Family lunch", {"reason": "Rain"}),
        ("add_project", "", {"name": "Roof", "objective": "New roof", "manager": "Ama", "members": "Ama, Kofi", "target_date": str(LATER)}),
        ("change_task", "Buy cement", {"priority": "high", "due_date": str(SOON)}),
        ("assign_task", "Buy cement", {"assignee": "Ama"}),
        ("comment_on_task", "Buy cement", {"body": "Ten bags"}),
        ("add_to_checklist", "Buy cement", {"text": "Get a quote"}),
        ("put_task_in_project", "Buy cement", {"project_id": "Roof"}),
        ("repeat_task", "Buy cement", {"frequency": "monthly", "until": str(LATER)}),
        ("move_task", "Buy cement", {"action": "cancel", "reason": "Not needed"}),
        ("add_household", "", {"name": "Tema house", "category": "family residence", "location": "Tema"}),
        ("change_household", "Tema house", {"description": "By the sea"}),
        ("add_household_member", "Tema house", {"person_id": "Ama", "occupancy": "relative", "starts_on": str(TODAY)}),
        ("add_household_rule", "Tema house", {"title": "Quiet", "text": "Quiet after ten", "category": "quiet_hours"}),
        ("add_household_routine", "Tema house", {"name": "Sweep", "frequency": "weekly", "next_due": str(SOON), "area": "cleaning"}),
        ("add_property", "", {"name": "Tema plot", "property_type": "land", "city": "Tema"}),
        ("change_property", "Accra house", {"condition": "Good"}),
        ("schedule_inspection", "Accra house", {"purpose": "Roof check", "scheduled_on": str(SOON)}),
        ("add_utility", "Accra house", {"kind": "water", "provider_name": "Ghana Water", "account_reference": "W-1"}),
        ("add_insurance", "Accra house", {"provider_name": "Star", "policy_reference": "P-1", "cover": "Fire", "starts_on": str(TODAY), "ends_on": str(LATER)}),
        ("add_tenancy", "Accra house", {"tenant_name": "Mr Addo", "rent_amount": "1,200", "frequency": "monthly", "starts_on": str(TODAY), "ends_on": str(LATER)}),
        ("add_valuation", "Accra house", {"amount": "500000", "currency": "GHS", "as_of": str(TODAY), "basis": "Market", "valued_by": "Addo & Co"}),
        ("add_business", "", {"name": "Mensah Farms", "industry": "Farming", "country": "Ghana"}),
        ("change_business", "Mensah Trading", {"sector": "Retail"}),
        ("add_customer_or_supplier", "Mensah Trading", {"name": "Cement Ltd", "kind": "supplier"}),
        ("add_business_contract", "Mensah Trading", {"title": "Cement supply", "kind": "supplier"}),
        ("add_business_project", "Mensah Trading", {"name": "New shop", "starts_on": str(TODAY)}),
        ("add_fund", "", {"name": "School fund", "entity_type": "purpose_fund", "purpose": "Fees"}),
        ("add_fund_account", "School fund", {"name": "Fees account", "currency": "GHS", "keeper": "Ama"}),
        ("record_money", "School fund", {"kind": "income", "amount": "250", "date": str(TODAY), "description": "Gift", "account_id": "Fees account", "category_id": "Gifts"}),
        ("add_contribution_plan", "School fund", {"name": "Fees 2027", "amount": "100", "frequency": "monthly", "starts_on": str(SOON), "contributor_ids": "Ama, Kofi", "authority": "Family meeting"}),
        ("ask_for_money", "School fund", {"amount": "50", "description": "Books"}),
        ("claim_expense", "School fund", {"amount": "20", "spent_on": str(TODAY), "description": "Pens", "category_id": "Education"}),
        ("add_investment", "School fund", {"name": "T-bill", "kind": "tbill", "platform": "GCB", "amount": "100", "currency": "GHS", "invested_on": str(TODAY), "investors": "Ama"}),
        ("change_document", "Land title", {"originator": "Lands Commission", "document_date": "2019-02-03"}),
        ("archive_document", "Land title", {"reason": "Replaced"}),
        ("add_proposal", "", {"body_id": "council", "title": "New roof", "purpose": "It leaks", "proposed_action": "Replace the roof"}),
        ("schedule_meeting", "", {"body_id": "council", "title": "January meeting", "starts_at": f"{SOON}T10:00", "agenda": "Roof; Fees"}),
        ("start_group_chat", "", {"title": "Roof team", "members": "Ama, Kofi"}),
        ("add_to_group_chat", "Roof team", {"username": "Kwesi"}),
        ("add_school", "", {"name": "Tema School", "kind": "secondary", "city": "Tema"}),
        ("add_enrolment", "Ama", {"institution_id": "Tema School", "programme_name": "Science", "status": "active", "starts_on": str(TODAY)}),
        ("change_education_profile", "Ama", {"current_status": "school"}),
        ("add_app", "", {"name": "MoMo", "website": "https://example.com"}),
        ("add_service_provider", "", {"name": "ECG", "provider_type": "utility"}),
        # Family, relationships, contacts
        ("correct_person", "Kofi", {"field": "legal_name", "new_value": "Kofi Yaw Mensah", "reason": "His full name was left out"}),
        ("add_other_name", "Esi", {"name": "Esi Baby", "name_type": "nickname"}),
        ("add_family_story", "Ama", {"title": "The farm", "text": "Ama grew up on the farm in Tema."}),
        ("add_family_collection", "", {"name": "Old letters"}),
        ("change_family_details", "", {"description": "Our family"}),
        ("change_my_profile", "", {"occupation": "Teacher"}),
        ("remove_relationship", "Ama of Kofi", {"reason": "Entered by mistake"}),
        ("change_connection", "Boateng", {"description": "Neighbour"}),
        ("remind_about_connection", "Boateng", {"title": "Call him", "due_on": str(SOON)}),
        ("add_contact_channel", "Kojo", {"channel_type": "email", "value": "kojo@example.com"}),
        ("add_contact_address", "Kojo", {"line1": "12 Harbour Road", "city": "Tema"}),
        ("put_contact_away", "Kojo", {"reason": "Moved"}),
        ("add_contact_group", "", {"name": "Workmen"}),
        # Calendar
        ("change_calendar", "Farm calendar", {"name": "Farm days"}),
        ("archive_calendar", "Farm days", {}),
        ("restore_calendar", "Farm days", {}),
        ("remind_before_event", "Family prayers", {"minutes": "60, 1440"}),
        ("answer_invitation", "Family prayers", {"response": "accepted"}),
        ("confirm_event", "Family prayers", {}),
        ("archive_event", "Family lunch", {}),
        ("restore_event", "Family lunch", {}),
        # Tasks
        ("add_subtask", "Fix roof", {"title": "Buy nails", "assignee": "Kofi"}),
        ("add_task_helper", "Fix roof", {"username": "Kofi"}),
        ("task_waits_for", "Fix roof", {"depends_on_id": "Buy zinc"}),
        ("snooze_task", "Fix roof", {"until": str(SOON)}),
        ("tick_checklist_item", "Fix roof", {}, "Measure"),
        ("hand_over_task", "Fix roof", {"username": "Kwesi", "reason": "He is there"}),
        ("stop_repeating_task", "Buy cement", {"reason": "Enough"}),
        ("remove_task_helper", "Fix roof", {}, "kofi"),
        ("remove_checklist_item", "Fix roof", {}, "Measure"),
        ("archive_task", "Buy cement", {}),
        ("restore_task", "Buy cement", {}),
        ("change_project", "Roof", {"status": "on_hold"}),
        # Messages
        ("stop_task_waiting", "Fix roof", {}, "Buy zinc"),
        ("start_chat", "", {"username": "Kofi"}),
        ("pin_message", "Roof team", {"action": "pin"}, "Hello all"),
        ("save_message", "Roof team", {}, "Hello all"),
        ("take_back_message", "Roof team", {}, "Hello all"),
        ("cancel_scheduled_message", "Roof team", {}, "Later"),
        ("change_group_chat", "Roof team", {"title": "Roof crew"}),
        ("remove_from_group_chat", "Roof crew", {"username": "Kwesi"}),
        ("mute_chat", "Roof crew", {}),
        ("pin_chat", "Roof crew", {}),
        ("archive_chat", "Roof crew", {}),
        # Households
        ("publish_household_rule", "Tema house", {}, "Quiet"),
        ("retire_household_rule", "Tema house", {"reason": "Not needed"}, "Quiet"),
        ("add_shopping_item", "Tema house", {"name": "Rice", "quantity": "2"}),
        ("mark_shopping_bought", "Tema house", {"actual_cost": "90"}, "Rice"),
        ("add_stock_item", "Tema house", {"name": "Soap", "quantity": "4"}),
        ("change_stock", "Tema house", {"kind": "use", "quantity": "1"}, "Soap"),
        ("plan_meal", "Tema house", {"dish": "Jollof", "date": str(SOON), "slot": "dinner", "cook": "Ama"}),
        ("report_household_problem", "Tema house", {"description": "Tap leaks"}),
        ("update_household_problem", "Tema house", {"status": "in_progress"}, "Tap"),
        ("plan_visit", "Tema house", {"guest_name": "Auntie", "arrives_on": str(SOON)}),
        ("update_visit", "Tema house", {"status": "arrived"}, "Auntie"),
        ("add_cleaning_checklist", "Tema house", {"name": "Saturday", "tasks": "Sweep; Mop"}),
        ("add_appliance", "Tema house", {"name": "Fridge"}),
        ("add_household_utility", "Tema house", {"kind": "electricity", "provider": "ECG", "reference": "E-1"}),
        ("record_household_reading", "Tema house", {"value": "120", "unit": "kWh", "read_on": str(TODAY)}, "ECG"),
        ("add_vehicle", "Tema house", {"name": "Toyota", "keeper": "Ama"}),
        ("add_trip", "Tema house", {"when": f"{SOON}T09:00", "purpose": "Market", "driver": "Ama"}, "Toyota"),
        ("add_household_budget", "Tema house", {"name": "January", "planned_amount": "800", "period_start": str(SOON), "period_end": str(LATER)}),
        ("link_household_property", "Tema house", {"property_id": "Tema plot", "basis": "family_owned"}),
        ("change_household_member", "Tema house", {"status": "temporarily_absent"}, "Ama"),
        # Property
        ("change_property_status", "Accra house", {"status": "occupied"}),
        ("add_property_part", "Accra house", {"name": "Ground floor", "component_type": "floor"}),
        ("add_property_claim", "Accra house", {"kind": "mortgage", "description": "Bank loan"}),
        ("add_occupant", "Accra house", {"category": "caretaker", "occupant_name": "Yaw", "starts_on": str(TODAY)}),
        ("end_occupancy", "Accra house", {"ends_on": str(TODAY)}, "Yaw"),
        ("add_upkeep", "Accra house", {"name": "Paint", "category": "painting", "every_months": "12", "next_due": str(LATER)}),
        ("plan_repair", "Accra house", {"estimated_cost": "100"}, "Broken gate"),
        ("move_repair", "Accra house", {"step": "cancel", "note": "Mended"}, "Broken gate"),
        ("move_inspection", "Accra house", {"step": "cancel", "findings": "Rain"}, "Roof check"),
        ("record_meter_reading", "Accra house", {"value": "10", "unit": "m3", "read_on": str(TODAY)}, "Ghana Water"),
        ("move_tenancy", "Accra house", {"step": "activate"}, "Addo"),
        ("record_rent", "Accra house", {"amount": "1200", "paid_on": str(TODAY)}, "Addo"),
        ("add_contractor", "", {"name": "Mensah Works", "trade": "Roofing"}),
        ("engage_contractor", "Accra house", {"contractor_id": "Mensah Works", "scope": "Roof", "starts_on": str(TODAY)}),
        ("add_farm_unit", "Volta farm", {"name": "North field", "use": "Maize"}),
        ("add_livestock", "Volta farm", {"species": "Goats", "count": "10", "as_of": str(TODAY)}),
        ("change_livestock", "Volta farm", {"kind": "born", "quantity": "2", "reason": "Kids"}, "Goats"),
        # Business
        ("change_business_status", "Mensah Trading", {"status": "dormant"}),
        ("add_business_branch", "Mensah Trading", {"name": "Tema shop"}),
        ("add_business_licence", "Mensah Trading", {"name": "Trading permit", "kind": "licence"}),
        ("change_customer_or_supplier", "Mensah Trading", {"status": "inactive"}, "Cement Ltd"),
        ("change_business_contract", "Mensah Trading", {"status": "active"}, "Cement supply"),
        ("change_business_project", "Mensah Trading", {"status": "active"}, "New shop"),
        ("add_project_milestone", "Mensah Trading", {"name": "Open", "due_on": str(SOON)}, "New shop"),
        # Money
        ("change_fund", "School fund", {"purpose": "School fees"}),
        ("change_fund_account", "School fund", {"institution_name": "GCB"}, "Fees account"),
        ("add_money_category", "School fund", {"name": "Uniforms", "kind": "expense"}),
        ("add_budget", "School fund", {"name": "2027", "starts_on": str(TODAY), "ends_on": str(LATER), "lines": "Uniforms: 100; Education: 1,000"}),
        ("record_borrowing", "School fund", {"counterparty": "GCB", "principal": "500", "term_months": "10", "first_due_on": str(SOON)}),
        ("add_regular_payment", "School fund", {"name": "Lessons", "payee": "Teacher", "amount": "40", "frequency": "monthly", "starts_on": str(SOON), "account_id": "Fees account", "category_id": "Education"}),
        ("prepare_payment", "School fund", {"payee": "Tema School", "amount": "10", "description": "Books", "from_account_id": "Fees account", "category_id": "Education"}),
        ("change_regular_payment", "School fund", {"amount": "45", "reason": "New price"}, "Lessons"),
        ("stop_regular_payment", "School fund", {"reason": "Finished"}, "Lessons"),
        ("record_exchange_rate", "", {"from_currency": "USD", "to_currency": "GHS", "rate": "12.5", "as_of": str(TODAY)}),
        ("change_investment", "School fund", {"platform": "GCB Bank"}, "T-bill"),
        ("change_investment", "School fund", {"return_value": "7.5"}, "T-bill"),  # a "% a year" rate also sets the kind to yearly
        ("record_on_investment", "School fund", {"kind": "payout", "amount": "5", "date": str(TODAY), "account_id": "Fees account"}, "T-bill"),
        ("restore_document", "Land title", {}),
        # Family decisions, education, services
        ("consult_on_proposal", "New roof", {}),
        ("withdraw_proposal", "New roof", {"reason": "Not now"}),
        ("write_minutes", "January meeting", {"text": "We met."}),
        ("cancel_meeting", "January meeting", {"reason": "Rain"}),
        ("change_school", "Tema School", {"website": "https://example.com"}),
        ("add_programme", "Tema School", {"name": "Arts"}),
        ("change_enrolment", "Ama", {"level": "Form 1"}, "Science"),
        ("move_enrolment", "Ama", {"status": "completed", "on": str(TODAY)}, "Science"),
        ("add_learning_goal", "Ama", {"title": "Learn French"}),
        ("change_app", "MoMo", {"notes": "Everyone uses it"}),
        ("review_app", "MoMo", {"rating": "5", "body": "Good"}),
        ("add_provider_service", "ECG", {"name": "Meter repair"}),
        ("change_service_provider", "ECG", {"coverage": "Accra"}),
        ("add_subscription", "", {"name": "DSTV", "renewal_frequency": "monthly"}),
        ("change_subscription", "DSTV", {"tier": "Compact"}),
        ("add_service_collection", "", {"name": "Bills"}),
        ("ask_for_service", "", {"request_type": "add_application", "reason": "For school"}),
        ("change_my_app_review", "MoMo", {"rating": "4"}, "Good"),
        ("add_app_to_collection", "Bills", {"application_id": "MoMo"}),
        ("add_provider_to_collection", "Bills", {"provider_id": "ECG"}),
        ("archive_app", "MoMo", {}),
        ("review_service_provider", "ECG", {"rating": "4", "body": "Fine"}),
        ("change_my_provider_review", "ECG", {"rating": "5"}, "Fine"),
        ("withdraw_service_request", "For school", {}),
        ("close_or_reopen_chat", "Roof crew", {"status": "closed"}),
        ("archive_enrolment", "Ama", {}, "Science"),
        ("restore_enrolment", "Ama", {}, "Science"),
        ("change_contractor_status", "Mensah", {"status": "suspended"}),
        ("mark_project_milestone", "Mensah Trading", {"status": "done"}, "Open"),
        ("revise_budget", "School fund", {"lines": "Uniforms: 200"}, "2027"),
        ("archive_budget", "School fund", {}, "active"),
        ("record_loan_repayment", "School fund", {"amount": "5", "account_id": "Fees account"}, "Active loan"),
        ("mark_payment_not_made", "Lights", {"reason": "Power cut"}),
        ("mark_payment_made", "Water", {"reference": "R1"}),
        ("report_loan_repayment", "To Ama", {"amount": "5"}),
        ("dispute_my_contribution", "Dues plan", {"reason": "Paid already"}),
        ("cancel_expense_claim", "Pens", {}),
        ("dispute_expense_claim", "Books claim", {"reason": "It was more"}),
        ("cancel_money_request", "Books", {"reason": "Not needed"}),
        ("restore_document_version", "Land title", {"number": "1"}),
        ("replace_document", "Land title", {"replacement_id": "New title", "reason": "Newer"}),
        ("bring_back_contact", "Kojo", {}),
        ("archive_service_provider", "ECG", {}),
        ("restore_app", "MoMo", {}),
        ("restore_service_provider", "ECG", {}),
    ]


# Their own, or their own to ask for: the console may not, so Ama does these from the phone.
# Done by Ama, who keeps the School fund's account: only she moves its money.
PERSONAL = {"record_on_investment", "record_loan_repayment", "mark_payment_made", "mark_payment_not_made",
            "ask_for_service", "add_property", "change_property", "schedule_inspection", "add_utility", "add_insurance", "add_tenancy", "add_valuation",
            "add_business", "change_business", "add_customer_or_supplier", "add_business_contract", "add_business_project",
            "ask_for_money", "claim_expense", "change_document", "archive_document", "add_enrolment", "change_education_profile",
            "change_my_profile", "hand_over_task", "answer_invitation", "mute_chat", "pin_chat", "archive_chat", "review_service_provider", "review_app", "add_learning_goal", "restore_document",
            "change_property_status", "add_property_part", "add_property_claim", "add_occupant", "end_occupancy", "add_upkeep",
            "plan_repair", "move_repair", "move_inspection", "record_meter_reading", "move_tenancy", "record_rent",
            "add_contractor", "engage_contractor", "add_farm_unit", "add_livestock", "change_livestock", "change_business_status",
            "add_business_branch", "add_business_licence", "change_customer_or_supplier", "change_business_contract",
            "change_business_project", "add_project_milestone", "change_enrolment", "move_enrolment", "mark_project_milestone",
            "archive_enrolment", "restore_enrolment", "change_contractor_status", "restore_document_version", "replace_document"
            } | {code for code, c in CHANGES.items() if c.mine}


def _just_before(code, family_group, world):
    """What someone else, or another page, did first."""
    from apps.departments.calendars.models import Event
    from apps.departments.documents.lifecycle import add_version
    from apps.departments.documents.models import Document
    from apps.departments.finance import models as fin
    from apps.departments.messaging.models import Conversation, Message, ScheduledMessage

    ama, console = world["ama"][0], world["console"][0]
    if code == "pin_message":
        chat = Conversation.objects.get(title="Roof team")
        Message.objects.create(conversation=chat, author=ama, body="Hello all")
        chat.members.filter(account=ama).update(role="admin")
        ScheduledMessage.objects.create(conversation=chat, author=ama, body="Later", publish_at=timezone.now() + datetime.timedelta(days=1))
    if code == "revise_budget":
        fin.Budget.objects.update(status="active")
    if code == "record_attendance":
        began = timezone.now() - datetime.timedelta(hours=1)
        Event.objects.filter(title="Family lunch").update(starts_at=began, ends_at=began + datetime.timedelta(hours=2))
    if code == "restore_document_version":
        _upload(ama, family_group, title="New title")
        add_version(account=ama, document=Document.objects.get(title="Land title"), upload=_file())
    if code == "record_loan_repayment":
        fund = fin.FinancialEntity.objects.get(name="School fund")
        common = dict(entity=fund, principal=100, principal_outstanding=100, currency=fund.primary_currency, term_months=10,
                      annual_interest_rate=0, status="active", created_by=console, first_due_on=SOON, last_interest_date=TODAY)
        fin.Loan.objects.create(**common, reference="L-9001", direction="borrowed", counterparty="Active loan")
        dues = fin.ContributionPlan.objects.create(entity=fund, name="Dues plan", amount=10, currency="GHS", frequency="monthly",
                                                   starts_on=TODAY, authority="Agreed", created_by=console)
        fin.ContributionDue.objects.create(plan=dues, contributor=ama.person, due_on=SOON, amount_due=10)
        category = fund.ledger_accounts.filter(kind="expense").first()
        fin.ExpenseClaim.objects.create(entity=fund, reference="C-9001", claimant=ama, category=category, amount=5, currency="GHS",
                                        spent_on=TODAY, description="Books claim", status="rejected")
        account = fin.FinancialAccount.objects.filter(entity=fund).first()
        for name in ("Lights", "Water"):
            plan = fin.RegularPayment.objects.create(entity=fund, name=name, payee="ECG", amount=3, currency="GHS", frequency="monthly",
                                                     starts_on=TODAY, account=account, category=category, created_by=console)
            fin.PaymentDue.objects.create(plan=plan, due_on=TODAY, amount_due=3)
        fin.Loan.objects.create(**common, reference="L-9002", direction="lent", counterparty="Ama", counterparty_person=ama.person, purpose="To Ama")


def _phone(account, family_group):
    """A real signed-in family app."""
    from apps.platform.authn.models import RegisteredDevice, hash_token

    from rest_framework.test import APIClient

    device = RegisteredDevice.objects.create(account=account, device_label="Phone", device_fingerprint_hash="p", status="authorised")
    AuthSession.objects.create(account=account, device=device, token_hash=hash_token("phone"), surface="family",
                               family_group=family_group, expires_at=timezone.now() + datetime.timedelta(days=1))
    c = APIClient(SERVER_NAME="localhost")
    c.credentials(HTTP_AUTHORIZATION="Bearer phone")
    c.defaults["HTTP_X_FAMILY_GROUP_ID"] = str(family_group.id)
    return c


@pytest.fixture
def world(room, family_group, private_media):  # noqa: F811
    """What the changes are about."""
    from apps.departments.businesses.models import Business, BusinessMember
    from apps.departments.calendars.models import Calendar, Event, EventInvitation
    from apps.departments.families.models import FamilyRelationship
    from apps.departments.governance.models import BodyMembership, GovernanceBody
    from apps.departments.properties.models import MaintenanceRequest, Property
    from apps.departments.tasks.models import ChecklistItem
    from apps.departments.tasks.services import create_task
    from apps.platform.identity.models import UserAccount

    console, ama, c = room
    PersonalAssistantSetting.objects.update_or_create(account=ama, family_group=family_group, defaults={"enabled": True, "actions_enabled": True})
    for username, name in (("kofi", "Kofi Mensah"), ("kwesi", "Kwesi Mensah")):
        _member(family_group, username, name)
    cal = Calendar.objects.create(family_group=family_group, name="Family", owner_type="family", category="family",
                                  visibility="family", created_by=console)
    starts = timezone.now() + datetime.timedelta(days=10)
    Event.objects.create(family_group=family_group, calendar=cal, title="Family lunch", starts_at=starts,
                         ends_at=starts + datetime.timedelta(hours=2), owner=console, status="confirmed")
    prayers = Event.objects.create(family_group=family_group, calendar=cal, title="Family prayers", starts_at=starts,
                                   ends_at=starts + datetime.timedelta(hours=1), owner=console, status="proposed")
    EventInvitation.objects.create(event=prayers, account=ama)
    for title in ("Buy cement", "Buy zinc", "Fix roof"):
        task = create_task(account=console, family_group=family_group, title=title, owner_type="family",
                           assignee=ama if title == "Fix roof" else None, due_date=SOON if title == "Fix roof" else None)
    ChecklistItem.objects.create(task=task, text="Measure")
    FamilyRelationship.objects.create(family_group=family_group, from_person=ama.person, recorded_by=console,
                                      to_person=UserAccount.objects.get(username="kofi").person, relationship_type="sibling")
    Property.objects.create(family_group=family_group, name="Accra house", ownership="individual", owner_person=ama.person,
                            proposed_by=ama, review_status="approved", status="active")
    MaintenanceRequest.objects.create(property=Property.objects.get(name="Accra house"), category="general",
                                      description="Broken gate", reported_by=ama)
    Property.objects.create(family_group=family_group, name="Volta farm", property_type="farm", ownership="individual",
                            owner_person=ama.person, proposed_by=ama, review_status="approved", status="active")
    b = Business.objects.create(family_group=family_group, name="Mensah Trading", proposed_by=ama, review_status="approved",
                                status="active")
    BusinessMember.objects.create(business=b, account=ama, role="owner")
    _upload(ama, family_group, title="Land title")
    body = GovernanceBody.objects.create(family_group=family_group, name="Family council", kind="family_council", created_by=console)
    BodyMembership.objects.create(body=body, person=ama.person, role="chair", starts_on=TODAY, appointed_by=console)
    return {"console": (console, c), "ama": (ama, _phone(ama, family_group))}


def _prepare(who, family_group, code, record="", details=None, part=""):
    s = AuthSession.objects.filter(account=who, revoked_at__isnull=True).order_by("-created_at").first()
    ctx = SimpleNamespace(deps=Ctx(account=who, family_group=family_group, session=s))
    said = act.prepare_change(ctx, code, [f"{k}={v}" for k, v in (details or {}).items()], record, part)
    return said, PendingAction.objects.get(id=ctx.deps.cards[0]) if ctx.deps.cards else None


def _tap(client, pa, **more):
    return _confirm(client, {"id": pa.id, "fingerprint": pa.fingerprint}, **more)


def test_every_change_goes_from_card_to_record(world, family_group):
    assert {s[0] for s in _steps()} == set(CHANGES)
    from apps.departments.finance.models import FinancialAccessGrant, FinancialEntity
    from apps.departments.households.models import ShoppingItem
    from apps.platform.identity.models import UserAccount

    problems = []
    for code, record, details, *part in _steps():
        _just_before(code, family_group, world)
        if code == "mark_shopping_bought":  # someone approved it on its page: never done here
            ShoppingItem.objects.update(status="approved")
        if code == "ask_for_money":  # Ama was made a member of the fund, on its page
            fund = FinancialEntity.objects.get(name="School fund")
            FinancialAccessGrant.objects.create(entity=fund, account=world["ama"][0], access_level="member", granted_by=world["console"][0])
        if code in ("claim_expense", "prepare_payment"):  # money needs someone else who can approve it, or it is refused at the start
            FinancialAccessGrant.objects.get_or_create(
                entity=FinancialEntity.objects.get(name="School fund"), account=UserAccount.objects.get(username="kofi"),
                access_level="approve", defaults={"granted_by": world["console"][0]})
        who, client = world["ama" if code in PERSONAL else "console"]
        said, pa = _prepare(who, family_group, code, record, details, *part)
        if pa is None:
            problems.append(f"{code}: {said}")
            continue
        assert (pa.kind == "sensitive") == CHANGES[code].sensitive
        card = _tap(client, pa, password=PASSWORD).json()
        if card.get("status") != "done":
            problems.append(f"{code}: {card.get('result') or card}")
    assert not problems, "\n".join(problems)
    from decimal import Decimal

    from apps.departments.finance.models import Investment
    saved = Investment.objects.get(name="T-bill")  # a "7.5% a year" said about a record with no yearly rate really sets the kind
    assert saved.return_kind == "percent_year" and saved.return_value == Decimal("7.5")


# --- Who may, and what stays closed ---

def test_the_phone_and_the_console_have_the_same_changes_and_only_permissions_differ(world, family_group):
    ama, phone = world["ama"]
    console, _ = world["console"]
    assert _prepare(console, family_group, "add_household", "", {"name": "Tema", "category": "family_residence"})[1]
    # The same card is made for Ama, but the page itself refuses her: only household administrators add one.
    pa = _prepare(ama, family_group, "add_household", "", {"name": "Tema", "category": "family_residence"})[1]
    card = _tap(phone, pa).json()
    assert card["status"] == "failed" and "Only household administrators" in card["result"]["reason"]
    for area in AREAS:
        theirs, ours = explain(area), explain(area, console=True)
        assert set(ours.splitlines()) <= set(theirs.splitlines()), area
    assert "change_my_profile" in explain("family") and "change_my_profile" not in explain("family", console=True)


def test_a_persons_own_things_are_never_done_by_the_console(world, family_group):
    said, pa = _prepare(world["console"][0], family_group, "change_my_profile", "", {"occupation": "King"})
    assert pa is None and "from their own phone" in said


def test_money_needs_the_password(world, family_group):
    from apps.departments.finance.models import FinancialEntity

    who, client = world["console"]
    pa = _prepare(who, family_group, "add_fund", "", {"name": "Quiet fund"})[1]
    assert _tap(client, pa).status_code in (400, 403)
    assert _tap(client, pa, password="wrong").status_code in (400, 403)
    assert not FinancialEntity.objects.filter(name="Quiet fund").exists()
    assert _tap(client, pa, password=PASSWORD).json()["status"] == "done"


def test_the_card_shows_every_detail_and_nothing_is_guessed(world, family_group):
    who, _ = world["console"]
    said, pa = _prepare(who, family_group, "add_household", "", {"name": "Tema"})
    assert pa is None and "Still needed: category" in said
    said, pa = _prepare(who, family_group, "add_household", "", {"name": "Tema", "category": "palace"})
    assert pa is None and "must be one of" in said
    said, pa = _prepare(who, family_group, "add_household", "", {"name": "Tema", "category": "shared", "owner": "me"})
    assert pa is None and "can't be set here" in said
    said, pa = _prepare(who, family_group, "change_event", "Family", {"location": "Tema"})
    assert pa is None and "More than one event" in said and "Family lunch" in said and "Family prayers" in said
    _, pa = _prepare(who, family_group, "assign_task", "Buy cement", {"assignee": "Ama"})
    assert pa.card["rows"] == [["Task", "Buy cement"], ["For", "Ama Appiah"]]


def test_a_record_the_ai_may_never_read_cannot_be_changed_either(world, family_group):
    from apps.departments.documents.models import Document

    ama = world["ama"][0]
    Document.objects.filter(title="Land title").update(classification="highly_confidential")
    assert _prepare(ama, family_group, "change_document", "Land title", {"originator": "Someone"})[1] is None


def test_nothing_is_looked_up_once_the_session_has_ended(world, family_group):
    ctx = SimpleNamespace(deps=Ctx(account=world["ama"][0], family_group=family_group, signed_out=True))
    assert "There's no task" in act.prepare_change(ctx, "comment_on_task", ["body=Hello"], "Buy cement")
    assert not ctx.deps.cards


def test_a_page_that_fails_leaves_nothing_behind(world, family_group, monkeypatch):
    from apps.departments.families import services
    from apps.departments.families.models import FamilyBranch

    who, client = world["console"]
    pa = _prepare(who, family_group, "add_family_branch", "", {"name": "Ho"})[1]
    real = services._audit

    def broken(*args, **kwargs):
        real(*args, **kwargs)
        raise RuntimeError("broken")

    monkeypatch.setattr(services, "_audit", broken)
    card = _tap(client, pa).json()
    assert card["status"] == "failed" and card["result"]["reason"] == "It couldn't be done."
    assert not FamilyBranch.objects.filter(name="Ho").exists()


def test_the_family_is_told_once_of_what_the_console_did_and_not_of_a_phones(world, family_group):
    kofi = Notification.objects.filter(recipient__username="kofi")
    who, client = world["console"]
    before = kofi.count()
    _tap(client, _prepare(who, family_group, "add_family_branch", "", {"name": "Ho"})[1])
    assert kofi.count() == before + 1
    said = kofi.order_by("-created_at").first().title
    assert "Ho" in said and "FamilyAI" not in said


def test_the_real_question_gives_the_card(room, family_group):  # noqa: F811
    _, _, c = room
    chat = _ask(c, "Add a household called Tema house", [
        ("changes_i_can_prepare", {"area": "households"}),
        ("prepare_change", {"change": "add_household", "details": ["name=Tema house", "category=family_residence"]})])
    card = chat["messages"][-1]["cards"][0]
    assert card["title"] == "Add this household?" and card["sensitive"] is False
    done = _confirm(c, card).json()
    assert done["status_label"] == "Household added" and done["result"]["type"] == "Household" and done["result"]["id"]
    assert "announce" not in done["result"]


def test_money_starts_in_the_familys_own_currency(world, family_group, settings):
    settings.HOME_CURRENCY = "KES"
    _, pa = _prepare(world["console"][0], family_group, "add_fund", "", {"name": "Roof fund"})
    assert ["Currency", "KES"] in pa.card["rows"]
