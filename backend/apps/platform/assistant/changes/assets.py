"""Property, business, money and documents."""

from apps.platform.common.home import home_currency

from .types import ABOUT, CURRENCY, ENDS, NAME, PLACE, REASON, STARTS, Change, F, need

CHANGES = {
    # --- Property ---
    "add_property": Change("property", "Add this property?", "Property sent for review", "properties/", (
        NAME, F("property_type", "Kind", "choice", required=True, choices="properties.Property.property_type"),
        F("ownership", "Owned by", "choice", choices=("individual", "collective"), default="collective"),
        F("owner_person_id", "Owner", "person"), *PLACE, ABOUT)),
    "change_property": Change("property", "Change this property?", "Property changed", "properties/{id}/", (
        F("name", "Name", limit=255), *PLACE, F("condition", "Condition", limit=255), ABOUT), method="PATCH", on="property"),
    "schedule_inspection": Change("property", "Book this inspection?", "Inspection booked", "properties/{id}/inspections/", (
        F("purpose", "What for", required=True), F("scheduled_on", "On", "date", required=True)), on="property",
        fixed=(("timing", "one_off"),)),
    "add_utility": Change("property", "Add this utility?", "Utility added", "properties/{id}/utilities/", (
        F("kind", "Kind", "choice", required=True, choices="properties.UtilityAccount.kind"),
        F("provider_name", "Provider", required=True, limit=255),
        F("account_reference", "Account number", required=True, limit=255), F("notes", "Notes")), on="property"),
    "add_insurance": Change("property", "Add this insurance?", "Insurance added", "properties/{id}/insurance/", (
        F("provider_name", "Insurer", required=True, limit=255), F("policy_reference", "Policy number", required=True, limit=255),
        F("cover", "Covers", required=True), need(STARTS), need(ENDS)), on="property", sensitive=True),
    "add_tenancy": Change("property", "Add this tenancy?", "Tenancy added", "properties/{id}/tenancies/", (
        F("tenant_name", "Tenant", required=True, limit=255), F("rent_amount", "Rent", "money", required=True),
        F("frequency", "Paid", "choice", required=True, choices="properties.Tenancy.frequency"), need(STARTS), ENDS,
        F("deposit_amount", "Deposit", "money"), F("tenant_contact", "Tenant's contact", limit=255)), on="property", sensitive=True),
    "add_valuation": Change("property", "Record this value?", "Value recorded", "properties/{id}/valuations/", (
        F("amount", "Value", "money", required=True), CURRENCY, F("as_of", "As of", "date", required=True),
        F("basis", "How it was valued", required=True, limit=255), F("valued_by", "Valued by", required=True, limit=255)),
        on="property", sensitive=True),
    # --- Business ---
    "add_business": Change("business", "Add this business?", "Business sent for review", "businesses/", (
        NAME, F("structure", "Kind", "choice", choices="businesses.Business.structure"), F("industry", "Industry", limit=128),
        F("country", "Country", limit=64), F("registered_name", "Registered name", limit=255),
        F("registration_number", "Registration number", limit=128), F("established_on", "Started", "date"), ABOUT)),
    "change_business": Change("business", "Change this business?", "Business changed", "businesses/{id}/", (
        F("name", "Name", limit=255), F("industry", "Industry", limit=128), F("sector", "Sector", limit=128),
        F("country", "Country", limit=64), F("registered_name", "Registered name", limit=255),
        F("registration_number", "Registration number", limit=128), F("registered_address", "Registered address"), ABOUT),
        method="PATCH", on="business"),
    "add_customer_or_supplier": Change("business", "Add this customer or supplier?", "Added", "businesses/{id}/parties/", (
        NAME, F("kind", "Kind", "choice", required=True, choices="businesses.CommercialParty.kind")), on="business"),
    "add_business_contract": Change("business", "Add this contract?", "Contract added", "businesses/{id}/contracts/", (
        F("title", "Title", required=True, limit=255), F("kind", "With a", "choice", choices="businesses.CommercialContract.kind", default="customer"),
        F("status", "Status", "choice", choices=("draft", "active"), default="draft"), STARTS, ENDS), on="business"),
    "add_business_project": Change("business", "Add this project?", "Project added", "businesses/{id}/projects/", (
        NAME, F("lead", "Led by", "account"), STARTS, ENDS), on="business"),
    # --- Money: every one asks for the password. None of them pays anyone: they are records and requests. ---
    "add_fund": Change("money", "Add this fund?", "Fund added", "finance/entities/", (
        NAME, F("entity_type", "Kind", "choice", choices=("family_fund", "purpose_fund"), default="family_fund"),
        F("purpose", "For", limit=500), F("primary_currency", "Currency", default=home_currency, limit=3), ABOUT), sensitive=True),
    "add_fund_account": Change("money", "Add this account to the fund?", "Account added", "finance/entities/{id}/accounts/", (
        NAME, F("account_type", "Kind", "choice", choices=("cash", "bank", "savings", "mobile_money", "other"), default="bank"),
        F("keeper", "Kept by", "account", required=True), CURRENCY,
        F("institution_name", "Bank, app or provider", limit=255)), on="fund", sensitive=True),
    "record_money": Change("money", "Record this money?", "Money recorded", "finance/entities/{id}/transactions/", (
        F("kind", "Money", "choice", required=True, choices=("income", "expense", "transfer")),
        F("amount", "Amount", "money", required=True), F("date", "On", "date", required=True),
        F("description", "For", required=True, limit=255), F("account_id", "Account", "fund_account", required=True),
        F("to_account_id", "Into account", "fund_account"), F("category_id", "Category (not for a transfer)", "fund_category"),
        F("counterparty", "From or to", limit=255), F("charge", "Bank or mobile money charge (money out)", "money")), on="fund", sensitive=True),
    "ask_for_money": Change("money", "Send this request for money?", "Request sent", "finance/entities/{id}/requests/", (
        F("amount", "Amount", "money", required=True), F("description", "For", required=True, limit=500),
        F("needed_by", "Needed by", "date"), F("is_loan", "To be paid back", "yes"), F("repay_by", "Pay back by", "date")),
        on="fund", sensitive=True),
    "claim_expense": Change("money", "Send this claim?", "Claim sent", "finance/entities/{id}/claims/", (
        F("amount", "Amount", "money", required=True), F("spent_on", "Spent on", "date", required=True),
        F("description", "For", required=True, limit=500), F("category_id", "Category", "fund_category", required=True)),
        on="fund", sensitive=True),
    "add_contribution_plan": Change("money", "Start these contributions?", "Contributions started", "finance/entities/{id}/plans/", (
        NAME, F("amount", "Each pays", "money", required=True),
        F("frequency", "How often", "choice", required=True, choices="finance.ContributionPlan.frequency"), need(STARTS), ENDS,
        F("contributor_ids", "Who pays", "people", required=True), F("authority", "Agreed by", required=True, limit=255)),
        on="fund", sensitive=True),
    "add_investment": Change("money", "Record this investment?", "Investment recorded", "finance/entities/{id}/investments/", (
        NAME, F("kind", "Kind", "choice", required=True, choices="finance.Investment.kind", without=("other",)),
        F("platform", "Held with", required=True, limit=255), F("amount", "Amount", "money", required=True), CURRENCY,
        F("invested_on", "Bought on", "date", required=True), F("start_on", "Starts on (if not the day bought)", "date"),
        F("term_days", "Term in days (bills and deposits)", "number"), F("maturity_on", "Matures", "date"),
        F("return_value", "Interest rate (% a year)", "decimal"), F("face_value", "Face value (bonds)", "money"),
        F("payout_frequency", "Interest paid (bonds)", "choice", choices="finance.Investment.payout_frequency"),
        F("rollover_kind", "Roll over", "choice", choices=("none", "principal", "principal_interest")),
        F("rollover_for", "Roll over for", "choice", choices=("times", "until", "open")), F("rollover_times", "Roll over this many times", "number"),
        F("rollover_until", "Roll over until", "date"),
        F("paid_from_id", "Paid from", "fund_account"), F("investors", "Whose", "people", required=True)), on="fund", sensitive=True,
        body=lambda id, item, v: {**v, "investors": [{"person_id": p} for p in v["investors"]]}),
    # --- Documents (a file itself can't be added here) ---
    "change_document": Change("documents", "Change this document's details?", "Document changed", "documents/{id}/", (
        F("title", "Title", limit=255), F("document_date", "Dated", "date"), F("originator", "From", limit=255), ABOUT),
        method="PATCH", on="document"),
    "archive_document": Change("documents", "Put this document in the archive?", "Document archived", "documents/{id}/archive/", (
        need(REASON),), on="document", sensitive=True),
    "restore_document": Change("documents", "Bring this document back?", "Document restored", "documents/{id}/restore/", (), on="archived_document"),
    # --- Inside a property ---
    "change_property_status": Change("property", "Change this property's status?", "Status changed", "properties/{id}/actions/status/", (
        F("status", "Now", "choice", required=True, choices="properties.Property.status", without=("proposed", "under_review", "rejected")),
        F("note", "Why", limit=500)), on="property", sensitive=True),
    "add_property_part": Change("property", "Add this part?", "Part added", "properties/{id}/actions/component/", (
        NAME, F("component_type", "Kind", "choice", required=True, choices=("parcel", "building", "floor", "unit", "room", "facility")),
        F("reference", "Reference", limit=255)), on="property"),
    "add_property_claim": Change("property", "Record this claim or loan on the property?", "Recorded", "properties/{id}/actions/encumbrance/", (
        F("kind", "Kind", "choice", required=True, choices="properties.Encumbrance.kind"), need(ABOUT),
        F("holder_name", "Held by", limit=255), F("amount", "Amount", "money"), CURRENCY), on="property", sensitive=True),
    "add_occupant": Change("property", "Add this occupant?", "Occupant added", "properties/{id}/actions/occupancy/", (
        F("category", "As", "choice", required=True, choices="properties.Occupancy.category"), F("occupant_person_id", "Family member", "person"),
        F("occupant_name", "Someone outside the family", limit=255), need(STARTS)), on="property"),
    "end_occupancy": Change("property", "End this occupancy?", "Occupancy ended", "properties/{id}/occupancies/{item}/end/", (
        F("ends_on", "On", "date", required=True), F("note", "Handover", limit=500)), on="property", part="occupancy"),
    "add_upkeep": Change("property", "Add this regular upkeep?", "Upkeep added", "properties/{id}/actions/schedule/", (
        NAME, F("category", "Kind", "choice", required=True, choices="properties.MaintenanceRequest.category"),
        F("every_months", "Every (months)", "number", required=True), F("next_due", "Next", "date", required=True),
        F("responsible", "Done by", "account")), on="property"),
    "plan_repair": Change("property", "Send this estimate?", "Estimate sent", "properties/{id}/maintenance/{item}/plan/", (
        F("estimated_cost", "Estimate", "money", required=True), F("contractor_name", "Contractor", limit=255)),
        on="property", part="repair", sensitive=True),
    "move_repair": Change("property", "Update this repair?", "Repair updated", "properties/{id}/maintenance/{item}/{step}/", (
        F("step", "Do", "choice", required=True, choices=("start", "complete", "cancel")), F("actual_cost", "Cost", "money"),
        F("note", "Note", limit=500)), on="property", part="repair"),
    "move_inspection": Change("property", "Update this inspection?", "Inspection updated", "properties/{id}/inspections/{item}/{step}/", (
        F("step", "Do", "choice", required=True, choices=("start", "complete", "cancel")), F("findings", "Found, or why it's cancelled")),
        on="property", part="inspection"),
    "record_meter_reading": Change("property", "Record this reading?", "Reading recorded", "properties/{id}/utilities/{item}/reading/", (
        F("value", "Reading", "decimal", required=True), F("unit", "Unit", required=True, limit=32), F("read_on", "On", "date", required=True)),
        on="property", part="property_utility"),
    "move_tenancy": Change("property", "Update this tenancy?", "Tenancy updated", "properties/{id}/tenancies/{item}/{step}/", (
        F("step", "Do", "choice", required=True, choices=("activate", "notice", "end")), F("note", "Note", limit=500),
        F("deposit_returned", "Deposit returned", "money")), on="property", part="tenancy", sensitive=True),
    "record_rent": Change("property", "Record this rent?", "Rent recorded", "properties/{id}/tenancies/{item}/payment/", (
        F("amount", "Amount", "money", required=True), F("paid_on", "Paid on", "date", required=True),
        F("kind", "For", "choice", choices=("rent", "deposit"), default="rent"), F("method", "By", limit=64),
        F("reference", "Reference", limit=128)), on="property", part="tenancy", sensitive=True),
    "add_contractor": Change("property", "Add this contractor?", "Contractor added", "properties/contractors/", (
        NAME, F("trade", "Trade", required=True, limit=128), F("contact_reference", "Contact", limit=255))),
    "engage_contractor": Change("property", "Engage this contractor?", "Contractor engaged", "properties/{id}/engagements/", (
        F("contractor_id", "Contractor", "contractor", required=True), F("scope", "To do", required=True), need(STARTS), ENDS), on="property"),
    "add_farm_unit": Change("property", "Add this farm unit?", "Farm unit added", "properties/{id}/farms/", (
        NAME, F("use", "Used for", required=True, limit=255)), on="property"),
    "add_livestock": Change("property", "Add these animals?", "Animals added", "properties/{id}/livestock/", (
        F("species", "Animals", required=True, limit=128), F("count", "How many", "number", required=True),
        F("as_of", "Counted on", "date", required=True)), on="property"),
    "change_livestock": Change("property", "Change this count?", "Count changed", "properties/{id}/livestock/{item}/move/", (
        F("kind", "What", "choice", required=True, choices="properties.LivestockMovement.kind"),
        F("quantity", "How many", "number", required=True), need(REASON)), on="property", part="livestock"),
    # --- Inside a business ---
    "change_business_status": Change("business", "Change this business's status?", "Status changed", "businesses/{id}/actions/status/", (
        F("status", "Now", "choice", required=True, choices="businesses.Business.status", without=("proposed", "rejected")),
        F("note", "Why", limit=500)), on="business", sensitive=True),
    "add_business_branch": Change("business", "Add this branch or unit?", "Added", "businesses/{id}/actions/unit/", (
        NAME, F("kind", "Kind", "choice", choices="businesses.BusinessUnit.kind", default="branch"), F("address", "Address", limit=255)), on="business"),
    "add_business_licence": Change("business", "Add this licence?", "Licence added", "businesses/{id}/actions/licence/", (
        NAME, F("kind", "Kind", "choice", required=True, choices="businesses.Licence.kind"), F("authority", "Issued by", limit=255),
        F("reference", "Number", limit=128), F("issued_on", "Issued", "date"), F("expires_on", "Expires", "date")), on="business"),
    "change_customer_or_supplier": Change("business", "Change this customer or supplier?", "Changed", "businesses/{id}/parties/{item}/", (
        F("name", "Name", limit=255), F("kind", "Kind", "choice", choices="businesses.CommercialParty.kind"),
        F("status", "Status", "choice", choices="businesses.CommercialParty.status")), method="PATCH", on="business", part="party"),
    "change_business_contract": Change("business", "Change this contract?", "Contract changed", "businesses/{id}/contracts/{item}/", (
        F("title", "Title", limit=255), F("status", "Status", "choice", choices="businesses.CommercialContract.status"), STARTS, ENDS),
        method="PATCH", on="business", part="contract"),
    "change_business_project": Change("business", "Change this project?", "Project changed", "businesses/{id}/projects/{item}/", (
        F("name", "Name", limit=255), F("lead", "Led by", "account"),
        F("status", "Status", "choice", choices="businesses.BusinessProject.status", without=("cancelled",)), STARTS, ENDS,
        F("completion_note", "How it went", limit=500)), method="PATCH", on="business", part="business_project"),
    "add_project_milestone": Change("business", "Add this milestone?", "Milestone added", "businesses/{id}/projects/{item}/milestones/", (
        NAME, F("due_on", "Due", "date")), on="business", part="business_project"),
    # --- Inside a fund ---
    "change_fund": Change("money", "Change this fund?", "Fund changed", "finance/entities/{id}/", (
        F("name", "Name", limit=255), F("purpose", "For", limit=500), ABOUT), method="PATCH", on="fund", sensitive=True),
    "change_fund_account": Change("money", "Change this account?", "Account changed", "finance/entities/{id}/accounts/{item}/", (
        F("name", "Name", limit=255), F("institution_name", "Bank or provider", limit=255), F("notes", "Notes")),
        method="PATCH", on="fund", part="fund_account", sensitive=True),
    "add_money_category": Change("money", "Add this category?", "Category added", "finance/entities/{id}/categories/", (
        NAME, F("kind", "Kind", "choice", required=True, choices=("income", "expense"))), on="fund", sensitive=True),
    "add_budget": Change("money", "Add this budget?", "Budget added", "finance/entities/{id}/budgets/", (
        NAME, need(STARTS), need(ENDS), F("lines", "Amounts", "budget", required=True), F("notes", "Notes")), on="fund", sensitive=True),
    "record_borrowing": Change("money", "Record this loan?", "Loan recorded", "finance/entities/{id}/loans/", (
        F("counterparty", "Borrowed from", required=True, limit=255), F("principal", "Amount", "money", required=True),
        F("term_months", "Over (months)", "number", required=True), F("first_due_on", "First payment", "date", required=True),
        F("annual_interest_rate", "Yearly interest %", "decimal", default="0"), F("purpose", "For", limit=500)), on="fund",
        sensitive=True, fixed=(("direction", "borrowed"),)),
    "add_regular_payment": Change("money", "Add this regular payment?", "Regular payment added", "finance/entities/{id}/regular-payments/", (
        NAME, F("payee", "Paid to", required=True, limit=255), F("amount", "Amount", "money", required=True),
        F("frequency", "How often", "choice", required=True, choices="finance.RegularPayment.frequency"), need(STARTS), ENDS,
        F("account_id", "From account", "fund_account"), F("category_id", "Category", "fund_category"), F("note", "Note", limit=255)),
        on="fund", sensitive=True),
    "change_regular_payment": Change("money", "Change this regular payment?", "Regular payment changed",
        "finance/entities/{id}/regular-payments/{item}/", (
            F("name", "Name", limit=255), F("payee", "Paid to", limit=255), F("amount", "Amount", "money"), ENDS,
            F("account_id", "From account", "fund_account"), F("category_id", "Category", "fund_category"), need(REASON)),
        on="fund", part="regular_payment", sensitive=True, fixed=(("action", "change"),)),
    "stop_regular_payment": Change("money", "Stop this regular payment?", "Regular payment stopped",
        "finance/entities/{id}/regular-payments/{item}/", (need(REASON),), on="fund", part="regular_payment", sensitive=True,
        fixed=(("action", "stop"),)),
    "record_exchange_rate": Change("money", "Record this rate?", "Rate recorded", "finance/rates/", (
        F("from_currency", "From", required=True, limit=3), F("to_currency", "To", required=True, limit=3),
        F("rate", "Rate", "decimal", required=True), F("as_of", "On", "date", required=True), F("source", "Source", limit=255)), sensitive=True),
    "prepare_payment": Change("money", "Send this payment for approval?", "Sent for approval", "finance/entities/{id}/payments/", (
        F("payee", "Paid to", required=True, limit=255), F("amount", "Amount", "money", required=True), F("description", "For", required=True, limit=500),
        F("from_account_id", "From account", "fund_account", required=True), F("category_id", "Category", "fund_category", required=True)),
        on="fund", sensitive=True, fixed=(("kind", "vendor"),)),
    "change_investment": Change("money", "Change this investment?", "Investment changed", "finance/investments/{item}/", (
        F("name", "Name", limit=255), F("platform", "Held with", limit=255), F("start_on", "Starts on", "date"), F("maturity_on", "Matures", "date"),
        F("return_value", "Interest rate (% a year)", "decimal"),
        F("return_kind", "The rate is", "choice", choices="finance.Investment.return_kind", without=("percent_total", "amount", "profit_share", "not_agreed")),
        F("term_days", "Term in days", "number"),
        F("rollover_kind", "Roll over", "choice", choices=("none", "principal", "principal_interest")),
        F("rollover_for", "Roll over for", "choice", choices=("times", "until", "open")), F("rollover_times", "Roll over this many times", "number"),
        F("rollover_until", "Roll over until", "date"), F("notes", "Notes")), method="PATCH", on="fund", part="investment", sensitive=True),
    "record_on_investment": Change("money", "Record this on the investment?", "Recorded", "finance/investments/{item}/records/", (
        F("kind", "What", "choice", required=True, choices=("payout", "withdrawal", "top_up", "valuation", "fee")),
        F("amount", "Amount", "money", required=True), F("date", "On", "date", required=True), F("account_id", "Account", "fund_account"),
        F("note", "Note", limit=255), F("charge", "Bank or mobile money charge (money out)", "money")), on="fund", part="investment", sensitive=True),
}
