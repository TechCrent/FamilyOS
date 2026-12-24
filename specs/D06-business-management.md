# FamilyOS
# Department 6: Business Management

**Specification Version:** 1.0  
**Date:** 1 November 2026  
**Status:** Approved functional scope  
**Document Type:** Functional and Architectural Requirements Specification

---

# 1. Department Overview

## 1.1 Purpose

Business Management is responsible for managing, coordinating, monitoring and administering businesses associated with the family.

The department provides a comprehensive business-management environment covering business registration and identity, ownership, investment, governance, administration, accounting, human resources, payroll, procurement, inventory, manufacturing, sales, customer relationships, physical and digital commerce, projects, compliance, performance and business continuity.

It must support businesses of different sizes, industries, ownership structures, legal forms and geographical locations.

The department is intended to support both simple businesses and complex corporate groups containing multiple legal entities, subsidiaries, branches, business units, joint ventures and associated investments.

## 1.2 Core objectives

1. Maintain a comprehensive registry of family-associated businesses.
2. Record ownership, investment interests and corporate governance.
3. Provide independent business-management workspaces.
4. Support complete financial and operational management.
5. Manage employees, recruitment, HR and payroll.
6. Manage customers, suppliers, contracts and commercial relationships.
7. Support manufacturing, inventory, POS and e-commerce.
8. Support businesses operating in multiple countries.
9. Provide consolidated financial reporting for eligible business groups.
10. Enable authorised shared services across participating businesses.
11. Maintain comprehensive business records and audit history.
12. Provide controlled family-level oversight without compromising business confidentiality.
13. Support business continuity, succession and historical record preservation.

## 1.3 Business coverage

The department must cover all businesses associated with the family, regardless of ownership percentage, legal structure or operational status.

This includes:

- Wholly family-owned businesses.
- Partially family-owned businesses.
- Individually owned businesses associated with the family.
- Joint ventures and partnerships.
- Businesses managed by family members but owned by external parties.
- Businesses in which family members hold investments.
- Informal and unincorporated businesses.
- Historical, inactive, dissolved and former businesses.
- Businesses with complex ownership and management arrangements.

Association with the family must not automatically imply ownership, legal control or management authority.

## 1.4 Supported industries

The system should accommodate, but not be limited to:

- Retail and wholesale.
- Agriculture and livestock.
- Manufacturing and processing.
- Property and real estate operations.
- Construction and engineering.
- Consulting and professional services.
- Technology and software.
- Education and training.
- Healthcare administration, subject to applicable regulation.
- Hospitality and food services.
- Transportation and logistics.
- Financial and investment businesses.
- Hospitality and tourism.
- Distribution and supply.
- Maintenance and repair.
- E-commerce and digital services.
- Other current or future industries.

Industry-specific capabilities must be modular.

---

# 2. Fundamental Architecture and Design Principles

## 2.1 Independent business workspaces

Every business must have an independently managed workspace.

Each workspace must support its own:

- Users.
- Administrators.
- Roles and permissions.
- Operational records.
- Accounting records.
- Employees.
- Customers.
- Suppliers.
- Contracts.
- Documents.
- Configuration.
- Workflows.
- Reports.
- Audit history.

A person having access to one business must not automatically receive access to another business.

Family administrators must not automatically have unrestricted access to business-confidential information.

## 2.2 Business and legal-entity distinction

The platform must distinguish:

1. Business: the commercial enterprise or activity.
2. Legal entity: the legally recognised company or organisation.
3. Business unit: a division of an organisation.
4. Branch: an operational or registered location.
5. Ownership relationship: who owns an interest in an entity.
6. Control relationship: who exercises decision-making control.
7. Management relationship: who operates the business.
8. Investment relationship: who provides capital or holds an economic interest.

One legal entity may operate multiple businesses. One business may have multiple branches. Multiple legal entities may participate in one business operation.

These relationships must be independently recorded.

## 2.3 Modular configuration

Businesses should activate the capabilities they require.

The platform must provide:

- Shared core capabilities.
- Optional operational modules.
- Industry-specific modules.
- Configurable business workflows.
- Business-specific reporting.
- Business-specific permissions.

Disabling a module must not delete its historical records. It should normally prevent new operations while retaining authorised access to existing records.

## 2.4 Separation of ownership and authority

Ownership, investment, directorship, employment, management and application permissions are distinct concepts.

A shareholder does not automatically become a director, employee, business administrator or authorised bank signatory.

Likewise, a business administrator does not automatically acquire legal ownership or authority over business assets.

## 2.5 Shared identity and independent relationships

External people and organisations must have shared canonical identities through Department 4: Contacts Directory.

Each business maintains its own commercial relationship with those identities.

Commercial records, including pricing, invoices, contracts, orders, payment terms, correspondence and relationship history, remain business-specific unless explicitly shared.

## 2.6 Security and privacy

The department must enforce:

- Role-based access control.
- Attribute-based access control.
- Resource-level permissions.
- Field-level permissions.
- Business and legal-entity isolation.
- Explicit delegation.
- Auditing of sensitive operations.
- Secure external professional access.
- Restricted access to financial, employee and commercial records.

Permissions must be enforced by the backend on every relevant request.

---

# 3. Business Registry and Identity Management

## 3.1 Business registry

Maintain a central registry of businesses associated with the family.

Each business should have:

- Unique business identifier.
- Business name.
- Trading names.
- Registered name.
- Business description.
- Industry and sector.
- Business classification.
- Registration status.
- Legal structure.
- Country of registration.
- Countries of operation.
- Registration numbers.
- Tax identifiers.
- Registered address.
- Operational addresses.
- Establishment date.
- Ownership relationships.
- Management relationships.
- Associated legal entities.
- Operational status.
- Historical information.

## 3.2 Business classifications

Support:

- Sole proprietorships.
- Partnerships.
- Limited liability companies.
- Private companies.
- Public companies.
- Joint ventures.
- Cooperatives.
- Trusts and investment vehicles.
- Informal businesses.
- Unincorporated enterprises.
- Other jurisdiction-specific legal structures.

## 3.3 Business lifecycle

Support statuses including:

- Proposed.
- Under registration.
- Active.
- Temporarily suspended.
- Dormant.
- Restructuring.
- Under acquisition.
- Under liquidation.
- Dissolved.
- Sold.
- Formerly associated with the family.
- Archived.

Changes in business status must preserve historical records.

## 3.4 Multiple businesses and entities

Support relationships between businesses, legal entities, parent companies, subsidiaries, branches, divisions and business units.

Relationships must have effective dates, supporting documentation and historical records.

---

# 4. Ownership, Investment and Capital Management

## 4.1 Ownership registry

Record:

- Legal owners.
- Beneficial owners.
- Shareholders.
- Partners.
- Investors.
- Trustees.
- Corporate shareholders.
- Joint venture participants.
- Other recognised interests.

Support multiple ownership classes and complex ownership structures.

## 4.2 Ownership interests

Record:

- Ownership percentage.
- Number of shares.
- Share classes.
- Voting rights.
- Economic rights.
- Dividend entitlements.
- Acquisition dates.
- Acquisition costs.
- Capital contributions.
- Ownership restrictions.
- Transfer conditions.
- Supporting legal evidence.

Voting rights and economic interests must not be assumed to be identical.

## 4.3 Investment management

Support:

- Initial investments.
- Additional capital contributions.
- Share purchases.
- Share sales.
- Capital increases.
- Capital reductions.
- Investor loans.
- Convertible investments.
- Dividends.
- Distributions.
- Investment commitments.
- Valuations.
- Realised returns.
- Unrealised returns.
- Investment exits.
- Ownership dilution.

## 4.4 Ownership history

Preserve changes in ownership and investment over time.

Historical records must identify:

- Previous owners.
- New owners.
- Transaction dates.
- Transaction values.
- Supporting documentation.
- Approval records.
- Resulting ownership interests.

Ownership changes must not be inferred solely from an informal transaction entry.

## 4.5 Investment reporting

Provide reports covering:

- Ownership distribution.
- Investment value.
- Capital contributed.
- Dividends and distributions.
- Realised and unrealised gains.
- Investment performance.
- Ownership changes.
- Investment concentration.
- Outstanding commitments.

---

# 5. Corporate Governance and Business Administration

## 5.1 Governance registry

Manage:

- Directors.
- Shareholders.
- Partners.
- Company secretaries.
- Officers.
- Authorised signatories.
- Board members.
- Committee members.
- Senior managers.
- Other governance appointments.

Appointments and removals must retain effective dates and supporting evidence.

## 5.2 Governance activities

Support:

- Board meetings.
- Shareholder meetings.
- Committee meetings.
- Meeting agendas.
- Minutes.
- Resolutions.
- Voting.
- Approvals.
- Delegations.
- Conflicts of interest.
- Governance policies.
- Corporate decisions.
- Appointment and removal records.

## 5.3 Governance authority

Legal authority must be distinguished from application permissions.

An individual having permission to approve an application workflow does not automatically have legal authority to execute a corporate decision.

## 5.4 Business administration

Maintain:

- Registration documents.
- Incorporation records.
- Licences.
- Permits.
- Tax registrations.
- Statutory records.
- Corporate filings.
- Administrative correspondence.
- Registered office information.
- Business-specific policies.
- Administrative history.

---

# 6. Independent Business Workspaces and Administration

## 6.1 Business administrators

Each business independently appoints its administrators and controls its workspace.

Possible roles include:

- Workspace owner.
- Business administrator.
- Finance administrator.
- HR administrator.
- Operations manager.
- Department manager.
- Procurement officer.
- Inventory manager.
- Sales manager.
- Compliance officer.
- Auditor.
- Read-only reviewer.

Roles must be configurable.

## 6.2 Business-specific permissions

Permissions should support:

- Module access.
- Record access.
- Field access.
- Creation.
- Modification.
- Approval.
- Execution.
- Export.
- Delegation.
- Administration.

## 6.3 Shared services

Support a hybrid shared-services model.

Businesses may independently operate their departments or use authorised group-level services.

Supported shared services include:

- Accounting.
- Payroll.
- HR.
- Recruitment.
- Procurement.
- Legal support.
- Compliance support.
- IT.
- Marketing.
- Customer support.
- Administration.
- Internal audit.

Every shared-service arrangement must have explicit business-level authorisation, scope, responsibilities, access rights, review dates and termination procedures.

Shared services must not create unrestricted access to participating businesses.

## 6.4 External professional access

Support scoped professional accounts for:

- Accountants.
- Auditors.
- Lawyers.
- Tax consultants.
- Business advisers.
- Management consultants.
- Other authorised professionals.

Access must be limited by business, legal entity, module, record, permission level and duration.

Support professional identification, appointment records, access expiry, revocation, activity logs and periodic access reviews.

Professional access does not automatically grant authority to approve payments, execute contracts or make corporate decisions.

---

# 7. Business Accounting and Financial Management

## 7.1 Accounting framework

Each legal entity must have configurable accounting policies and standards.

Support relevant frameworks, including:

- IFRS.
- IFRS for SMEs.
- Applicable national accounting standards.
- Other jurisdiction-specific accounting frameworks.

Accounting configurations should be versioned.

## 7.2 Double-entry accounting

Provide:

- Chart of accounts.
- Journal entries.
- General ledger.
- Trial balance.
- Accounts receivable.
- Accounts payable.
- Cash and bank accounts.
- Petty cash.
- Fixed asset accounting.
- Depreciation.
- Accruals.
- Prepayments.
- Opening balances.
- Period closing.
- Financial statements.
- Audit trails.

Every posted journal must balance.

Posted transactions must not be silently rewritten. Corrections should use reversals and authorised adjustment entries.

## 7.3 Financial statements

Generate:

- Income statements.
- Balance sheets.
- Cash-flow statements.
- Trial balances.
- General ledger reports.
- Accounts receivable ageing.
- Accounts payable ageing.
- Bank reconciliation reports.
- Budget versus actual reports.
- Tax reports.
- Other configured financial statements.

## 7.4 Budgeting

Support:

- Annual budgets.
- Quarterly budgets.
- Monthly budgets.
- Departmental budgets.
- Project budgets.
- Branch budgets.
- Operational budgets.
- Capital expenditure budgets.
- Cash-flow forecasts.
- Budget revisions.
- Approval workflows.

## 7.5 Multi-currency accounting

Support:

- Functional currency.
- Transaction currency.
- Reporting currency.
- Historical exchange rates.
- Foreign currency bank accounts.
- Foreign receivables and payables.
- Revaluation.
- Realised and unrealised foreign exchange gains and losses.

Historical transactions must preserve their original currency and exchange-rate information.

## 7.6 Financial integrity

Support:

- Accounting period controls.
- Controlled period reopening.
- Reconciliation.
- Approval workflows.
- Financial corrections.
- Audit history.
- Duplicate transaction detection.
- Financial exception reporting.

Department 6 owns each business's accounting books.

Department 7 owns family-wide finances and receives only authorised business information.

---

# 8. Human Resources and Payroll

## 8.1 Workforce management

Support:

- Permanent employees.
- Temporary employees.
- Contract workers.
- Part-time employees.
- Interns.
- Apprentices.
- Consultants.
- Contractors where appropriate.
- Volunteers.
- Former employees.

Maintain business-specific employment records.

## 8.2 Multiple-business employment

The same individual may have several independent employment relationships.

Each relationship must maintain its own:

- Employer.
- Contract.
- Position.
- Department.
- Reporting manager.
- Compensation.
- Working schedule.
- Benefits.
- Leave.
- Payroll.
- Employment history.

Support secondment, temporary assignments, intercompany staff allocation and transfers.

One global person identity must not grant employers access to one another's employment records.

## 8.3 Recruitment

Support:

- Workforce requisitions.
- Job descriptions.
- Vacancies.
- Applications.
- Candidate profiles.
- Interviews.
- Assessments.
- Offers.
- Employment contracts.
- Background checks where lawful.
- Onboarding.
- Orientation.
- Probation.

## 8.4 Employee administration

Support:

- Organisational structures.
- Departments.
- Teams.
- Grades.
- Promotions.
- Transfers.
- Contract amendments.
- Performance management.
- Discipline.
- Grievances.
- Resignations.
- Terminations.
- Retirement.
- Exit procedures.

## 8.5 Attendance and leave

Support:

- Clock-in and clock-out.
- Shifts.
- Overtime.
- Absence.
- Leave requests.
- Leave balances.
- Leave types.
- Public holidays.
- Attendance reports.

Biometric and location-based attendance must require separate authorisation and appropriate privacy safeguards.

## 8.6 Performance and development

Support:

- Performance objectives.
- Appraisals.
- Competencies.
- Training.
- Certifications.
- Career development.
- Employee benefits.
- Employee welfare.
- Workplace incidents.
- Health and safety records.

Sensitive employee records must have restricted permissions.

## 8.7 Integrated payroll

Payroll must support:

- Salary structures.
- Basic salaries.
- Allowances.
- Benefits.
- Bonuses.
- Commissions.
- Overtime.
- Deductions.
- Loans and advances.
- Tax withholding.
- Statutory pension contributions.
- Social security contributions.
- Other jurisdiction-specific deductions.
- Payroll schedules.
- Payroll periods.
- Payslips.
- Payroll approvals.
- Payroll journals.
- Payment schedules.
- Final settlements.
- Historical payroll.

Payroll workflow:

1. Retrieve authorised employee and compensation information.
2. Calculate gross earnings.
3. Apply allowances and adjustments.
4. Calculate deductions and statutory contributions.
5. Calculate net pay.
6. Validate the payroll.
7. Obtain approvals.
8. Generate payslips and reports.
9. Generate accounting entries.
10. Record payment and reconciliation status.

Payroll preparation and approval must be separable.

Historical payroll runs and corrections must remain traceable.

---

# 9. CRM, Customers and Sales

## 9.1 Customer management

Support individual, corporate, institutional, government, prospective, existing and former customers.

External identities must reference Department 4.

Each business maintains its own customer relationship records.

## 9.2 Lead and opportunity management

Support:

- Lead capture.
- Lead sources.
- Assignment.
- Qualification.
- Opportunities.
- Sales pipelines.
- Deal values.
- Expected closing dates.
- Probability.
- Follow-ups.
- Conversion.
- Lost opportunities.

## 9.3 Sales management

Support:

- Product and service quotations.
- Price lists.
- Discounts.
- Sales orders.
- Fulfilment.
- Delivery.
- Invoices.
- Credit notes.
- Returns.
- Refunds.
- Commissions.
- Receivables.
- Sales targets.
- Sales performance.

## 9.4 Customer support

Support:

- Enquiries.
- Complaints.
- Support tickets.
- Service requests.
- Assignments.
- Escalations.
- Resolution tracking.
- Service-level agreements.
- Feedback.
- Warranties.
- After-sales support.

## 9.5 Customer interaction history

Record authorised business interactions, including:

- Meetings.
- Calls.
- Emails.
- Sales discussions.
- Proposals.
- Negotiations.
- Deliveries.
- Complaints.
- Resolutions.
- Follow-ups.

No automatic monitoring of private communications is permitted. Integrations must be explicit and authorised.

---

# 10. Procurement and Supplier Management

## 10.1 Supplier registry

Support suppliers including:

- Individuals.
- Companies.
- Manufacturers.
- Distributors.
- Wholesalers.
- Service providers.
- Consultants.
- Government organisations.
- Institutions.

Maintain supplier profiles, contact information, registration details, tax identifiers, payment terms, restricted bank information, certifications, contracts, performance and verification history.

## 10.2 Procurement workflow

Support:

1. Purchase requisition.
2. Budget and availability checks.
3. Approval.
4. Request for quotation.
5. Supplier quotations.
6. Quotation comparison.
7. Supplier selection.
8. Purchase order.
9. Delivery.
10. Goods receipt.
11. Quality and quantity inspection.
12. Supplier invoice.
13. Invoice matching.
14. Payment authorisation.
15. Closure and supplier evaluation.

## 10.3 Procurement controls

Support:

- Purchase approval thresholds.
- Budget enforcement.
- Duplicate invoice detection.
- Conflicts of interest.
- Separation of requisition and approval.
- Separation of receipt and payment.
- Emergency procurement.
- Retrospective emergency review.

---

# 11. Inventory and Warehouse Management

## 11.1 Inventory categories

Support:

- Finished goods.
- Raw materials.
- Work in progress.
- Consumables.
- Spare parts.
- Packaging.
- Office supplies.
- Agricultural inputs.
- Equipment and components.

## 11.2 Inventory records

Maintain:

- Product identifiers.
- SKUs.
- Barcodes.
- Serial numbers.
- Batch and lot identifiers.
- Units of measurement.
- Warehouses.
- Storage locations.
- Bins.
- Stock quantities.
- Stock valuation.
- Supplier relationships.
- Product status.

## 11.3 Inventory operations

Support:

- Goods receipt.
- Stock issue.
- Stock transfer.
- Reservation.
- Adjustment.
- Returns.
- Damaged stock.
- Expired stock.
- Stocktaking.
- Reordering.
- Minimum and maximum stock levels.

## 11.4 Advanced inventory

Support:

- FIFO valuation.
- Weighted average valuation.
- Specific identification.
- Batch and lot tracking.
- Expiry tracking.
- Serial-number tracking.
- Product traceability.
- Multi-warehouse fulfilment.
- Consignment.
- Supplier-owned stock.
- Customer returns.
- Demand forecasting.

Inventory movements must integrate with accounting and procurement.

---

# 12. Manufacturing and Production Management

## 12.1 Manufacturing definitions

Support:

- Finished products.
- Semi-finished products.
- Raw materials.
- Components.
- Subassemblies.
- Packaging materials.
- Consumables.
- By-products.
- Waste and scrap.

## 12.2 Bills of materials

Support multi-level Bills of Materials containing:

- Product identifiers.
- Materials.
- Component quantities.
- Units of measurement.
- Alternative materials.
- Expected wastage.
- Production stages.
- Labour requirements.
- Equipment requirements.
- Version history.

## 12.3 Production planning

Support:

- Demand forecasting.
- Production schedules.
- Capacity planning.
- Material availability.
- Work orders.
- Production batches.
- Deadlines.
- Machine allocation.
- Labour allocation.
- Production priorities.
- Resource constraints.

## 12.4 Production execution

Track:

- Work orders.
- Production stages.
- Materials issued.
- Materials consumed.
- Labour hours.
- Machine usage.
- Work in progress.
- Production quantities.
- Rejected products.
- Wastage.
- Rework.
- Finished goods.

## 12.5 Quality control

Support:

- Raw material inspections.
- In-process inspections.
- Finished product inspections.
- Quality specifications.
- Test results.
- Defect categories.
- Non-conformance reports.
- Corrective actions.
- Product recalls.
- Quality approvals.

## 12.6 Production traceability

Where applicable, trace finished products to:

- Raw material batches.
- Suppliers.
- Production dates.
- Work orders.
- Equipment.
- Operators.
- Quality inspections.

## 12.7 Manufacturing costing

Calculate:

- Raw material costs.
- Direct labour.
- Manufacturing overhead.
- Machine costs.
- Wastage.
- Work-in-progress valuation.
- Finished goods valuation.
- Actual versus standard production costs.

Production costing must integrate with inventory and accounting.

---

# 13. Product and Service Catalogue Management

Provide shared core catalogue capabilities for relevant businesses.

Support:

- Product master records.
- Service master records.
- Product categories.
- Service categories.
- SKUs.
- Barcodes.
- Product variants.
- Attributes.
- Units of measurement.
- Product images.
- Documentation.
- Pricing history.
- Product status.
- Version history.
- Bundles and kits.
- Product substitutions.
- Product discontinuation.
- Product recalls.
- Product warranties.

Catalogue information may be reused across sales channels, but individual businesses and storefronts retain control over pricing, descriptions, availability and commercial terms.

---

# 14. Point of Sale

## 14.1 POS infrastructure

Support:

- Multiple POS terminals.
- Multiple registers.
- Multiple branches.
- Cashier accounts.
- Shift management.
- Opening and closing balances.
- Cash drawers.
- Register reconciliation.
- Receipt printing.
- Barcode scanning.
- Product search.
- Discounts and promotions.

## 14.2 Checkout and payment records

Support:

- Cash.
- Cards.
- Mobile money.
- Bank transfers.
- Supported payment gateways.
- Payment links.
- Gift cards.
- Vouchers.
- Split payments.
- Deposits.
- Partial payments.
- Authorised customer credit.

A recorded payment must be distinguishable from a confirmed payment.

## 14.3 Sales operations

Support:

- Product selection.
- Customer identification.
- Pricing.
- Tax calculations.
- Discounts.
- Promotions.
- Sales completion.
- Receipts.
- Returns.
- Exchanges.
- Refunds.
- Voids.
- Cancellations.
- Sales history.

## 14.4 Cashier controls

Support:

- Cashier permissions.
- Supervisor overrides.
- Discount limits.
- Refund thresholds.
- Cash reconciliation.
- Shift handover.
- Cash shortages and overages.
- Transaction alerts.
- Audit history.

## 14.5 POS reporting

Generate:

- Sales by cashier.
- Sales by terminal.
- Sales by branch.
- Sales by product.
- Sales by payment method.
- Discounts.
- Returns.
- Refunds.
- Cash reconciliation.
- Daily sales summaries.
- Gross profit estimates.

## 14.6 Hardware and offline operation

Accommodate supported barcode scanners, receipt printers, cash drawers and payment terminals.

Offline POS must support local transaction identifiers, encrypted storage, duplicate prevention, synchronisation queues and conflict handling.

---

# 15. E-commerce Management

## 15.1 Storefront management

Support multiple independent storefronts per business.

Each storefront should have configurable:

- Branding.
- Domains.
- Catalogues.
- Categories.
- Product descriptions.
- Product images.
- Variants.
- Pricing.
- Promotions.
- Availability.
- Languages.
- Currencies.
- Store-specific settings.

There is no automatic requirement for a shared family-wide marketplace.

## 15.2 Customer shopping experience

Support:

- Customer accounts.
- Guest checkout.
- Shopping carts.
- Wishlists.
- Product search.
- Product filtering.
- Reviews and ratings.
- Promotions.
- Discount codes.
- Gift cards.
- Saved addresses.
- Order history.
- Order tracking.
- Customer support.

## 15.3 Order management

Support:

- Draft orders.
- Submitted orders.
- Awaiting payment.
- Confirmed payment.
- Accepted orders.
- Processing.
- Ready for fulfilment.
- Dispatched.
- Delivered.
- Completed.
- Cancelled.
- Partially fulfilled.
- Returned.
- Refunded.

Support partial shipments, backorders, order amendments and split fulfilment.

## 15.4 Delivery and fulfilment

Support:

- In-house delivery.
- Collection.
- Third-party logistics.
- Courier integrations.
- Delivery zones.
- Delivery fees.
- Dispatch.
- Shipment tracking.
- Proof of delivery.
- Failed delivery handling.
- Returns and exchanges.

## 15.5 Marketplace integrations

Allow integration with external marketplaces and sales channels.

## 15.6 E-commerce integration

Connect storefronts with CRM, inventory, sales, invoicing, payments, tax, fulfilment and accounting.

Orders, invoices, payments and shipments must remain distinct records.

---

# 16. Customer Subscriptions and Recurring Billing

This is an optional module.

Support:

- Subscription plans.
- Recurring billing.
- Subscription periods.
- Start and end dates.
- Trials.
- Introductory pricing.
- Upgrades.
- Downgrades.
- Renewals.
- Suspension.
- Cancellation.
- Proration.
- Recurring invoices.
- Failed payment handling.
- Payment history.
- Customer entitlements.
- Usage-based billing.
- Subscription revenue reporting.

---

# 17. Warranties, Returns and After-Sales Management

This is an optional module integrated with CRM, sales, POS, e-commerce and inventory.

Support:

- Warranty registration.
- Warranty coverage.
- Warranty claims.
- Repairs.
- Replacements.
- Returns authorisation.
- Refunds.
- Exchanges.
- Product servicing.
- Customer complaints.
- Defect records.
- Recall campaigns.
- Service history.
- Warranty cost reporting.

Where relevant, warranty records should reference product serial numbers, batches and original sales transactions.

---

# 18. Business Fleet and Logistics Management

This is an optional module.

Support:

- Vehicle registry.
- Ownership and leasing.
- Vehicle assignments.
- Driver records.
- Registration.
- Insurance.
- Roadworthiness.
- Fuel consumption.
- Mileage.
- Trip history.
- Maintenance.
- Inspections.
- Accidents.
- Delivery fleets.
- Route planning.
- Dispatch.
- Operating costs.
- Vehicle utilisation.

---

# 19. Business Asset and Equipment Management

Maintain a register of:

- Vehicles.
- Machinery.
- Computers.
- Furniture.
- Tools.
- Office equipment.
- Production equipment.
- Agricultural equipment.
- Other business assets.

Record acquisition, cost, currency, ownership, location, custodian, condition, warranty, insurance, maintenance, depreciation, impairment, disposal and supporting documentation.

Support the complete asset lifecycle.

Business land and buildings must reference Department 5 where applicable.

Distinguish owned, leased, borrowed and employee-provided assets.

---

# 20. Business Insurance and Claims

This is an optional module.

Support insurance for:

- Business assets.
- Vehicles.
- Equipment.
- Inventory.
- Employees.
- Business interruption.
- Liability.
- Other business risks.

Maintain:

- Policies.
- Insured entities.
- Coverage.
- Limits.
- Exclusions.
- Premiums.
- Payment schedules.
- Renewals.
- Claims.
- Supporting evidence.
- Insurer correspondence.
- Settlement information.
- Policy history.

Property-specific insurance records may reference Department 5.

---

# 21. Contracts and Commercial Agreements

Support:

- Customer contracts.
- Supplier contracts.
- Employment contracts.
- Partnership agreements.
- Shareholder agreements.
- Investment agreements.
- Distribution agreements.
- Licensing agreements.
- Franchise agreements.
- Service agreements.
- Leases.
- Loans.
- NDAs.
- Joint venture agreements.
- Government contracts.

Record:

- Parties.
- Responsible business.
- Contract owner.
- Manager.
- Effective date.
- Expiry date.
- Renewal date.
- Obligations.
- Payment terms.
- Deliverables.
- Milestones.
- Service levels.
- Termination.
- Breach.
- Disputes.
- Amendments.
- Versions.
- Approval status.
- Signature status.
- Supporting documents.

Support electronic signature integrations where appropriate.

---

# 22. Service Delivery and Service Operations

This is a core capability.

Support businesses that sell and deliver services.

Capabilities include:

- Service catalogue.
- Service descriptions.
- Service categories.
- Packages.
- Pricing.
- Hourly billing.
- Fixed-price billing.
- Milestone billing.
- Recurring services.
- Service proposals.
- Quotations.
- Client engagements.
- Service agreements.
- Statements of work.
- Employee and consultant allocation.
- Deliverables.
- Acceptance.
- Service-level agreements.
- Timesheets.
- Billable hours.
- Recurring service schedules.
- Service completion.
- Customer sign-off.
- Service profitability.
- Performance reporting.
- Post-delivery support.

Integrate with CRM, contracts, projects, tasks, HR and accounting.

---

# 23. Projects, Strategy and Business Development

Support projects such as:

- Branch openings.
- Product launches.
- Acquisitions.
- Service development.
- Production expansion.
- Market entry.
- Technology implementation.
- Facility development.
- Restructuring.

Record:

- Scope.
- Objectives.
- Sponsor.
- Manager.
- Team.
- Budget.
- Funding.
- Milestones.
- Tasks.
- Dependencies.
- Deliverables.
- Risks.
- Issues.
- Procurement.
- Contracts.
- Progress.
- Changes.
- Completion.
- Evaluation.

Integrate with shared Tasks, Calendar, Finance, Documents and Communications departments.

---

# 24. Compliance, Risk and Incident Management

## 24.1 Compliance

Support configurable compliance requirements for:

- Business registration.
- Annual returns.
- Tax.
- Licences.
- Permits.
- Employment.
- Health and safety.
- Environmental obligations.
- Data protection.
- Insurance.
- Regulatory inspections.
- Contractual obligations.
- Certifications.

Requirements must be configurable by jurisdiction, legal structure and industry.

## 24.2 Risk management

Maintain:

- Risk registers.
- Likelihood.
- Impact.
- Risk owners.
- Mitigation.
- Contingency plans.
- Reviews.
- Status.
- Incident history.

## 24.3 Incident management

Support records for:

- Theft.
- Suspected fraud.
- Workplace accidents.
- Equipment failure.
- Data breaches.
- Supplier failures.
- Customer disputes.
- Operational disruptions.
- Regulatory violations.

Preserve evidence and distinguish allegations, observations, confirmed findings and official outcomes.

## 24.4 Conflicts of interest

Support declarations, related-party transaction records, reviews, approvals and resolution history.

---

# 25. Banking and Payment Management

## 25.1 Bank integrations

Where supported, integrate with banking providers for:

- Account connections.
- Transaction feeds.
- Balance retrieval.
- Statement imports.
- Transaction categorisation.
- Bank reconciliation.
- Multiple accounts.
- Multiple banks.
- Foreign-currency accounts.

## 25.2 Payment integrations

Accommodate:

- Bank payment services.
- Mobile money.
- Card processors.
- Payment gateways.
- Payment links.
- Merchant accounts.
- Supported international payment services.

## 25.3 Payment initiation

Support controlled payment initiation where providers and jurisdictions permit.

Payment preparation, approval and execution must be separable.

## 25.4 Maker-checker controls

Support:

- Payment preparers.
- Independent approvers.
- Authorised executors.
- Multiple approvals.
- Configurable limits.
- Beneficiary verification.
- Duplicate-payment detection.
- Payment confirmation.
- Reconciliation.
- Audit history.

A user who prepares a supplier invoice must not automatically have authority to approve and execute its payment.

## 25.5 Credentials

Banking credentials, API keys, payment tokens and other secrets must be protected using appropriate secure storage and access controls, integrating with Department 12 where applicable.

---

# 26. Multi-Business Financial Consolidation

## 26.1 Business group structures

Support:

- Parent companies.
- Holding companies.
- Subsidiaries.
- Associates.
- Joint ventures.
- Branches.
- Business units.
- Other related entities.

## 26.2 Consolidation eligibility

Association with the family does not automatically make a business eligible for consolidation.

Consolidation must reflect documented ownership, control and applicable accounting requirements.

Support the appropriate treatment of:

- Controlled subsidiaries.
- Associates.
- Joint ventures.
- Investee companies.
- Independently managed businesses.

## 26.3 Consolidated reporting

Generate:

- Consolidated income statements.
- Consolidated balance sheets.
- Consolidated cash-flow statements.
- Consolidated trial balances.
- Group budgets.
- Group performance reports.
- Intercompany balances.
- Intercompany revenue and expenses.
- Ownership reports.
- Minority interests where applicable.

## 26.4 Intercompany transactions

Support:

- Intercompany invoices.
- Loans.
- Shared-service charges.
- Asset transfers.
- Management fees.
- Intercompany payments.
- Reconciliation.
- Consolidation eliminations.

## 26.5 Currency translation

Support transaction-date, historical and period-end exchange rates, foreign exchange translation differences and group reporting currencies.

## 26.6 Consolidation history

Preserve consolidation adjustments, underlying records, exchange rates, approvals and reporting periods so historical consolidated reports can be reproduced.

---

# 27. International Business Operations

Support multi-country businesses and entities.

## 27.1 Jurisdiction management

Maintain:

- Country of registration.
- Countries of operation.
- Tax jurisdictions.
- Regulatory authorities.
- Applicable company laws.
- Accounting standards.
- Employment regulations.
- Business licences.
- Permits.
- Local compliance obligations.

## 27.2 Multi-currency support

Support functional, transaction and reporting currencies, historical rates, revaluation and exchange differences.

## 27.3 Localisation

Support jurisdiction-specific:

- Tax rules.
- Payroll.
- Statutory deductions.
- Invoicing.
- Financial reporting.
- Employment documentation.
- Measurement units.
- Date formats.
- Number formats.
- Languages.
- Time zones.

Jurisdictional rules should be configurable and versioned rather than permanently hardcoded.

---

# 28. Business Continuity and Succession

Support:

- Continuity plans.
- Emergency contacts.
- Critical suppliers.
- Critical customers.
- Key-person dependencies.
- Management succession.
- Director and officer replacement.
- Delegated operational authority.
- Emergency access.
- Recovery procedures.
- Handover documentation.

Maintain separate concepts for:

- Legal ownership succession.
- Corporate governance succession.
- Operational succession.
- Business workspace administration succession.
- Emergency delegation.
- Technical platform administration.

Inheritance of shares does not automatically make an inheritor a director, administrator or authorised bank signatory.

---

# 29. Business Analytics and Reporting

## 29.1 Financial analytics

Support:

- Revenue.
- Expenses.
- Profitability.
- Margins.
- Cash flow.
- Receivables.
- Payables.
- Budget performance.
- Financial forecasts.
- Return on investment.

## 29.2 Sales analytics

Support:

- Sales growth.
- Customer acquisition.
- Customer retention.
- Conversion rates.
- Sales pipeline.
- Sales performance.
- Product performance.
- Branch performance.

## 29.3 Operational analytics

Support:

- Inventory turnover.
- Stock availability.
- Production efficiency.
- Production costs.
- Wastage.
- Procurement performance.
- Asset utilisation.
- Employee productivity.
- Project performance.
- Service delivery performance.

## 29.4 Investment analytics

Support:

- Ownership changes.
- Capital contributions.
- Dividends.
- Investment valuation.
- Realised gains.
- Unrealised gains.
- Commitments.
- Investment concentration.

## 29.5 Reporting permissions

Reports must respect business, entity, module, record and field permissions.

Shareholders and family representatives receive only information authorised for them.

---

# 30. Business Records, Documents and Communications

## 30.1 Business documentation

Department 11 owns document storage and records management.

Department 6 manages the business context, relationships, classifications and access requirements of:

- Registration documents.
- Contracts.
- Invoices.
- Receipts.
- Employee documents.
- Payroll records.
- Licences.
- Permits.
- Reports.
- Governance records.
- Audit evidence.
- Operational documents.

## 30.2 Business communications

Support:

- Business announcements.
- Internal communications.
- Meetings.
- Business calendars.
- Approval notifications.
- Task notifications.
- Customer communication integrations.
- Supplier communication records.

Personal communications must not be automatically monitored.

## 30.3 Shared departmental integration

Use Departments 8, 9 and 10 for shared calendar, task and communications capabilities rather than unnecessarily duplicating their core functions.

---

# 31. Offline Operations and Synchronisation

## 31.1 Offline-capable operations

Support selected offline functionality, including:

- POS.
- Product catalogue access.
- Local inventory operations.
- Sales capture.
- Customer information within authorised scope.
- Order capture.
- Field inspections.
- Delivery confirmation.
- Attendance records.
- Task completion.
- Production activity records.
- Selected maintenance records.

## 31.2 Offline architecture requirements

Support:

- Encrypted local storage.
- Local transaction identifiers.
- Synchronisation queues.
- Retry mechanisms.
- Duplicate prevention.
- Conflict detection.
- Conflict resolution.
- Synchronisation logs.
- Recovery after interrupted synchronisation.
- Device revocation.
- Local data protection.

## 31.3 Synchronisation states

Records should distinguish:

- Locally recorded.
- Pending synchronisation.
- Synchronised.
- Rejected.
- Requires review.

## 31.4 Server authority

The server remains authoritative for critical business records.

Payment initiation, ownership changes, banking details and other sensitive operations must not become authoritative merely because they were entered offline.

Unresolved conflicts must be visible and reviewable.

---

# 32. Business Data Migration and Portability

## 32.1 Supported migration sources

Support migration from:

- Spreadsheets.
- CSV.
- Excel.
- Accounting software.
- Payroll software.
- POS platforms.
- CRM platforms.
- Inventory applications.
- ERP systems.
- Business databases.
- Document repositories.
- PDFs.
- Scanned records.
- Images.
- Supported APIs.

## 32.2 Migration lifecycle

1. Source identification.
2. Upload or connection.
3. Extraction.
4. Field mapping.
5. Transformation.
6. Validation.
7. Duplicate detection.
8. Relationship reconstruction.
9. Permission assignment.
10. Migration preview.
11. Approval.
12. Import.
13. Reconciliation.
14. Reporting.

## 32.3 Migration integrity

Preserve:

- Original identifiers.
- Historical dates.
- Source system.
- Import timestamps.
- Relationships.
- Supporting documents.
- Verification status.
- Migration exceptions.

Imported information must not automatically be treated as verified.

Accounting balances and legal records must not be silently overwritten.

## 32.4 Export and portability

Support controlled export of business records, documents, financial reports and other information in appropriate formats.

Data portability must respect legal obligations, confidentiality, business ownership and access permissions.

---

# 33. Business Retention and Archival

Support configurable retention policies based on:

- Record type.
- Jurisdiction.
- Legal obligations.
- Contractual requirements.
- Business circumstances.
- Privacy requirements.

## 33.1 Record lifecycle

Records may be:

- Active.
- Under review.
- Archived.
- Restricted.
- Under legal hold.
- Pending authorised disposal.
- Disposed where legally permitted.

## 33.2 Business lifecycle events

Support archival and access changes for businesses that are:

- Inactive.
- Sold.
- Dissolved.
- Merged.
- Liquidated.
- Transferred.
- No longer associated with the family.

Ownership and access changes must not rewrite historical records.

---

# 34. Audit and Accountability

## 34.1 Comprehensive audit history

Maintain tamper-evident audit history across:

- Financial operations.
- Payroll.
- HR.
- Ownership.
- Governance.
- Procurement.
- Inventory.
- Manufacturing.
- Sales.
- POS.
- E-commerce.
- Banking.
- Payments.
- Compliance.
- Security.
- Administration.
- Data migration.
- Permission changes.

## 34.2 Audit information

Where appropriate, record:

- Actor.
- Affected business.
- Legal entity.
- Action.
- Timestamp.
- Relevant before-and-after values.
- Authorisation context.
- Outcome.
- Related transaction.
- Supporting evidence.

Sensitive information should not be indiscriminately copied into audit logs.

## 34.3 High-risk activity

Record failed and rejected high-risk operations, including unauthorised access attempts, rejected payments, permission changes and sensitive data exports.

Audit access and retention must themselves be controlled.

---

# 35. Group-Level Oversight

Family-level governance and authorised group representatives receive permission-controlled summaries.

Potential information includes:

- Business identity.
- Operational status.
- Ownership information where authorised.
- Approved financial summaries.
- Performance indicators.
- Investment information.
- Significant projects.
- Major business risks.
- Compliance status.
- Important business events.

Detailed employee salaries, customer information, supplier banking information, commercial agreements, internal management discussions and detailed ledgers remain restricted by default.

Group-level access must not bypass business confidentiality.

---

# 36. Cross-Department Integration Boundaries

| Department | Responsibility and integration |
|---|---|
| 1. Family and Members | Family identities and membership information |
| 2. Relationships | Personal and professional relationships and authorised delegates |
| 3. Contacts | Canonical external identities |
| 5. Estate and Property | Land, buildings, units, ownership interests and property management |
| 7. Family Finance | Family-wide finances and authorised business financial information |
| 8. Calendar and Events | Shared scheduling and events |
| 9. Tasks and Responsibilities | Shared tasks and assignments |
| 10. Communications | Shared communications and notifications |
| 11. Documents and Records | Document storage and records management |
| 12. Vault and Secrets | Sensitive credentials and secrets |
| 13. Security and Access | Platform-wide security and permission enforcement |
| 14. Governance and Succession | Family governance, succession and relevant authority frameworks |
| 15. Welfare and Emergency | Relevant emergency and welfare coordination |
| 18. Application and Service Directory | Approved business services |
| 19. Analytics and Reporting | Permission-controlled cross-department reporting |
| 20. Technical Operations | Infrastructure, integration monitoring, backups and recovery |

Department 6 owns its business operational and financial records. Other departments provide shared capabilities or receive explicitly authorised information.

---

# 37. Mandatory Platform-Level Requirements

The following requirements apply across the entire department:

1. Unique identifiers for businesses, entities, transactions and records.
2. Business and legal-entity isolation.
3. Backend-enforced permissions.
4. Role-based and attribute-based access control.
5. Field-level protection for sensitive information.
6. Versioned business configuration.
7. Versioned approval workflows.
8. Comprehensive audit history.
9. Transaction integrity.
10. Controlled financial corrections.
11. Duplicate detection.
12. Data quality validation.
13. Integration monitoring.
14. Secure API access.
15. Configurable retention.
16. Legal holds.
17. Controlled exports.
18. Migration validation.
19. Backup and recovery.
20. Recovery testing.
21. Offline synchronisation safeguards.
22. Business continuity.
23. Internationalisation.
24. Permission-aware reporting.
25. Historical record preservation.

---

# 38. Module Classification

## Shared core capabilities

These provide the foundation of the department:

- Business registry.
- Legal-entity registry.
- Ownership and investment records.
- Governance.
- Business administration.
- Independent workspaces.
- Users and permissions.
- Business contacts and counterparties.
- Product and service catalogue.
- Contracts and documents integration.
- Tasks and calendar integration.
- Notifications.
- Audit.
- Reporting.
- Configuration.

## Core operational capabilities

These form the principal business-management functions:

- Accounting.
- HR.
- Payroll.
- CRM.
- Sales.
- Procurement.
- Inventory.
- Asset management.
- Business operations.
- Service delivery.
- Business compliance.
- Business risk management.
- Business continuity.

## Optional operational modules

Businesses may activate:

- Manufacturing and production.
- POS.
- E-commerce.
- Customer subscriptions and recurring billing.
- Warranties and after-sales management.
- Fleet and logistics management.
- Business insurance and claims.
- Project and advanced strategy management.
- Industry-specific capabilities.

Some businesses will need these capabilities extensively, while others may never use them.

Disabling a module must not destroy its historical information.

---

# 39. Explicit Scope Boundaries and Exclusions

Department 6 is responsible for business management, not unrestricted control of every related family resource.

The following boundaries are mandatory:

1. Business accounting must not replace Department 7's family-wide accounting and financial management.
2. Business property records must reference Department 5 rather than duplicate its authoritative property registry.
3. Global family-member identities belong to Department 2.
4. Global external contact identities belong to Department 4.
5. Document storage belongs to Department 11.
6. Sensitive credentials and secrets belong to Department 12.
7. Security enforcement belongs to Department 13.
8. Family governance and succession frameworks belong to Department 14.
9. Technical platform administration belongs to Department 20.
10. Family association does not establish legal ownership or control.
11. Shareholding does not automatically grant access to confidential business records.
12. Family administrators do not automatically gain unrestricted access to business workspaces.
13. Offline records cannot silently override authoritative financial or legal records.
14. Consolidation cannot be based solely on family association.
15. External professional access does not automatically grant legal authority.
16. A shared contact identity does not expose independent commercial relationships.
17. A business workspace administrator does not automatically gain authority to execute legal or financial transactions.
18. The platform must not silently overwrite posted accounting records.
19. The platform must not automatically classify allegations as confirmed wrongdoing.
20. A business leaving the family group must not automatically lose legally required historical records.

---

# 40. Final Acceptance Criteria

Department 6 should be considered functionally complete when its eventual implementation can demonstrate the following:

- Multiple independently managed businesses can coexist.
- Businesses can have complex legal and ownership structures.
- Businesses can operate in multiple countries.
- Each legal entity can maintain its own accounting books.
- Eligible entities can be consolidated appropriately.
- Employees can work across multiple businesses without compromising employment privacy.
- Payroll can be processed and accounted for.
- Procurement, inventory and manufacturing can operate together.
- Physical POS and e-commerce can share authorised product and inventory information.
- Banking and payments can operate under controlled authorisation.
- Businesses can operate selected functions offline.
- Shared services can work across businesses without unrestricted access.
- External professionals can receive scoped access.
- Customers and suppliers can have shared identities but independent commercial relationships.
- Business information can be migrated and reconciled.
- Historical records can be retained and archived.
- Audit history can establish accountability.
- Group-level reporting can operate without exposing confidential business information.
- Cross-department integrations preserve authoritative ownership of data and enforce permissions.

---

# 41. Final Status

**Department:** 6  
**Name:** Business Management  
**Specification Version:** 1.0  
**Functional Discovery:** Complete  
**Architecture Review:** Complete  
**Approved Feature Scope:** Complete  
**Cross-Department Boundaries:** Defined  
**Implementation:** Not yet authorised by this specification  
**Database Schema Design:** Deferred  
**Technical Implementation Planning:** Deferred until the wider FamilyOS departmental specifications and product architecture are ready.

This specification defines the approved functional and architectural requirements for Business Management within FamilyOS.

It establishes the boundaries, responsibilities, capabilities, security requirements and integration expectations that subsequent technical design and implementation must follow.