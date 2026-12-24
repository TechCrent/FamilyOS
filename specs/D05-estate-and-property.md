# FamilyOS
## Department 5: Estate and Property Management

**Specification version:** 1.0  
**Date:** 1 November 2026  
**Status:** Approved for product-definition purposes  
**Scope:** Complete property and estate management across family-related properties, regardless of ownership or location.

---

## 1. Purpose and objectives

Estate and Property Management provides a central system for registering, documenting, managing, monitoring and analysing all properties connected to the family.

It must support properties that are:

- Individually owned.
- Jointly or collectively owned.
- Owned by family businesses or other entities.
- Held through trusteeship or other representative arrangements.
- Leased, rented, occupied or managed by family members.
- Subject to customary, beneficial, contractual or other interests.
- Under acquisition, development, construction or dispute.
- Formerly associated with the family but subsequently transferred or sold.

The department must support both residential and non-residential properties, including commercial buildings, offices, shops, warehouses, agricultural land, farms, plantations, undeveloped land and other relevant property types.

### Objectives

1. Establish a reliable property registry.
2. Maintain ownership and legal-interest histories.
3. Manage property occupants, tenants and leases.
4. Coordinate maintenance, inspections and contractors.
5. Manage property-related financial information.
6. Preserve legal, regulatory and transaction records.
7. Manage property access and security.
8. Monitor property values and investment performance.
9. Support agricultural and undeveloped land operations.
10. Provide geographic and physical property visualisation.
11. Automate reminders, notifications and escalation.
12. Support international property portfolios and data migration.

## 2. Property registration and classification

Every property must have a permanent, unique identifier.

### 2.1 Property information

Records should support:

- Property name and identifier.
- Property type and classification.
- Description and intended use.
- Country, region, district, city and locality.
- Physical address and GPS coordinates.
- Plot, parcel, title and registry references.
- Land and building measurements.
- Number of buildings, floors, units and rooms.
- Acquisition or registration date.
- Acquisition method.
- Current condition and operational status.
- Associated owners and legal interests.
- Occupants and tenancy arrangements.
- Assigned managers and representatives.
- Related financial records.
- Documents, photographs, videos and plans.
- Relevant contacts and external organisations.
- Notes, verification history and audit history.

### 2.2 Property lifecycle

Support statuses including:

- Proposed.
- Under acquisition.
- Acquired, pending verification.
- Verified and active.
- Under development.
- Under construction.
- Occupied.
- Vacant.
- Partially occupied.
- Under maintenance.
- Disputed.
- Abandoned.
- Transferred.
- Sold or disposed of.
- Archived.

Status changes must preserve history.

### 2.3 Property registration workflow

Any active family member may propose a property or submit a correction.

The workflow must support:

1. Submission of property information.
2. Supporting document and evidence upload.
3. Duplicate detection.
4. Identification of the claimed owner or legal-interest holder.
5. Review by an authorised representative.
6. Independent verification where ownership or legal interests are involved.
7. Approval, rejection or request for additional information.
8. Preservation of the submission and decision history.

Submitting a property does not establish ownership or grant management authority.

## 3. Property hierarchy and portfolio organisation

The system must support a flexible hierarchy rather than treating every property as a single flat record.

### 3.1 Hierarchical components

- Portfolio or administrative grouping.
- Land parcel.
- Building.
- Floor.
- Unit or apartment.
- Room or subspace, where useful.

### 3.2 Flexible relationships

The system must accommodate:

- Multiple buildings on one parcel.
- A building occupying multiple parcels.
- Multiple units within one building.
- Independently owned units within a larger building.
- Shared facilities and infrastructure.
- Multiple legally distinct properties within one administrative portfolio.
- Standalone buildings or land parcels without a larger grouping.

Each component must have its own identifier and may have separate ownership, occupancy, maintenance, valuation and document records.

Administrative grouping must never be mistaken for legal ownership.

## 4. Ownership and legal interests

The department must maintain a complete register of ownership and other interests.

### 4.1 Supported interests

- Registered legal ownership.
- Beneficial ownership.
- Joint ownership.
- Co-ownership.
- Family or collective ownership.
- Business or entity ownership.
- Trusteeship.
- Representative or fiduciary interests.
- Customary interests.
- Tenancy and leasehold interests.
- Mortgage and secured lending interests.
- Easements and rights of way.
- Other contractual or legal interests.

### 4.2 Interest records

Each interest should contain:

- Property or component.
- Holder and linked identity.
- Interest category.
- Ownership share or percentage, where applicable.
- Effective and termination dates.
- Supporting evidence.
- Verification status.
- Restrictions and conditions.
- Source and contributor.
- Approval and review history.

The system must support multiple interests in the same property, including overlapping or competing claims.

### 4.3 Encumbrances and competing claims

Record mortgages, liens, caveats, easements, boundary claims, customary claims, restrictions and other encumbrances separately from ownership.

Disputed claims must be retained with their evidence and status. The system must not silently select one competing claim as legally correct.

### 4.4 Ownership verification

Ownership verification must be independent.

- The person submitting an ownership claim cannot independently approve that same claim.
- Designated verifiers review supporting evidence.
- Sensitive or contested changes require additional independent review.
- Verification decisions must identify the reviewer, evidence, date and basis.
- Unverified claims must remain distinguishable from verified interests.
- Rejected or disputed claims must retain their history.

The system records verification decisions; it does not independently establish legal title.

## 5. Property privacy and access control

### 5.1 Individually owned properties

Individually owned property records are private by default.

The owner may selectively share information or delegate specific responsibilities.

### 5.2 Collectively owned properties

Basic property information may be available to active family members under the family-wide visibility policy.

Detailed ownership, legal, financial, security and confidential information requires additional authorisation.

### 5.3 Business and institutional properties

Access must be determined by the relevant business, organisation or institutional ownership and management arrangements.

Family membership alone does not grant access to confidential business or institutional property records.

### 5.4 Delegated access

Access grants must identify:

- Granting authority.
- Recipient.
- Property and permitted components.
- Permitted actions.
- Purpose.
- Effective date and expiry.
- Restrictions.
- Supporting authorisation, where required.
- Revocation and review history.

Possible permissions include viewing, editing, managing tenants, coordinating maintenance, conducting inspections, supervising contractors and submitting financial records.

Management access does not automatically include ownership authority or financial approval authority.

## 6. Property documentation

Integrate with Department 11, Documents and Records.

Supported documents include:

- Title certificates and title searches.
- Indentures and deeds of assignment.
- Allocation documents.
- Survey and site plans.
- Building and architectural drawings.
- Development and construction permits.
- Leases and tenancy agreements.
- Mortgages and financing documents.
- Insurance policies.
- Property rates and tax receipts.
- Inspection and valuation reports.
- Litigation documents.
- Correspondence and legal opinions.
- Utility records and certificates.

Document records must support:

- Property and component association.
- Document type and description.
- Source and contributor.
- Original date and upload date.
- Verification status.
- Expiry or renewal date.
- Version history.
- Access permissions.
- Retention requirements.
- Physical original location and custodian, where applicable.

The property department maintains the relationship between documents and properties. The central document repository remains authoritative for document storage and general document management.

## 7. Occupancy and tenancy management

Occupancy and tenancy must be separate concepts.

### 7.1 Occupancy categories

- Owner-occupied.
- Family-occupied.
- Tenant-occupied.
- Employee or caretaker-occupied.
- Authorised third-party occupation.
- Guest or temporary occupation.
- Vacant.
- Partially occupied.
- Under construction or renovation.
- Temporarily unavailable.
- Disputed or unauthorised occupation.

Support multiple occupants in one property or unit.

### 7.2 Occupancy records

Record:

- Occupant identity.
- Property or unit.
- Occupancy category.
- Start and end dates.
- Authorisation and responsible representative.
- Access arrangements.
- Emergency contacts.
- Relevant documents.
- Handover information.
- Occupancy history.

### 7.3 Full tenancy lifecycle

Support:

1. Tenant application and onboarding.
2. Identity and contact information.
3. Lease preparation and execution.
4. Rent amount and payment schedule.
5. Deposits and advance payments.
6. Rent payment history.
7. Arrears and outstanding balances.
8. Rent reviews and adjustments.
9. Lease renewals and extensions.
10. Notices and communications.
11. Termination and move-out.
12. Final inspection and damage assessment.
13. Deposit settlement.
14. Handover and closure.

Tenancy schedules must be flexible and must not assume that every arrangement is annual.

### 7.4 Rent and payment records

Record:

- Amount due.
- Amount paid.
- Currency.
- Payment date.
- Payment method.
- Reference and receipt.
- Recipient or destination account, where appropriate.
- Outstanding balance.
- Supporting evidence.
- Verification and reconciliation status.

Department 5 maintains property-specific payment records. Department 7, Family Finance and Accounting, remains authoritative for the financial ledger and reconciliation.

No direct rent collection or money transfer functionality is required initially.

## 8. Property maintenance and operations

### 8.1 Maintenance categories

Support:

- Structural repairs.
- Roofing.
- Plumbing.
- Electrical systems.
- Painting.
- Locks and doors.
- Water systems.
- Air conditioning.
- Cleaning.
- Landscaping.
- Pest control.
- Waste management.
- Security systems.
- Fire safety equipment.
- Generators and solar systems.
- General repairs and inspections.

### 8.2 Maintenance requests

Each request should include:

- Property and affected component.
- Description and category.
- Priority and urgency.
- Reporting person.
- Report date.
- Photographs or supporting evidence.
- Assigned manager.
- Estimated cost.
- Approval status.
- Contractor or responsible person.
- Work status.
- Completion evidence.
- Actual cost.
- Verification and closure.

### 8.3 Preventive maintenance

Support recurring maintenance schedules, including:

- Roof inspections.
- Water tank cleaning.
- Electrical safety inspections.
- Pest control.
- Generator servicing.
- Air-conditioning servicing.
- Drainage maintenance.
- Fire equipment inspections.
- General structural checks.

Overdue activities must trigger configured notifications and escalation.

### 8.4 Approval thresholds

Maintenance approvals must be configurable by:

- Property.
- Owner or owning entity.
- Expense category.
- Amount and currency.
- Budget.
- Work type.
- Urgency.
- Requester.
- Approver.

Small expenses may be approved by delegated managers. Larger expenses require approval from the owner or authorised representative.

The system must prevent expense splitting intended to evade approval limits.

Emergency repairs may follow a special process, including retrospective reporting and review.

Track estimated, approved, committed and actual costs separately.

Contractors must not approve their own payments.

## 9. Contractor and service-provider management

Support contractors and service providers such as:

- Artisans.
- Construction companies.
- Architects.
- Engineers.
- Surveyors.
- Property agents.
- Cleaning companies.
- Security companies.
- Maintenance providers.
- Suppliers.

Link identities and contact information to Department 4, Contacts Directory.

Property-specific contractor profiles should support:

- Qualifications and certifications.
- Licences and insurance.
- Service categories.
- Quotations and proposals.
- Contracts and agreements.
- Job assignments.
- Work history.
- Cost and payment history.
- Complaints and disputes.
- Warranty and defect history.
- Verification records.
- Performance documentation.

The system must distinguish verified performance evidence from unverified complaints. It must not automatically create contractor ratings from allegations.

## 10. Property inspections

Support scheduled and on-demand inspections.

### Inspection types

- Routine inspections.
- Pre-tenancy inspections.
- Post-tenancy inspections.
- Structural inspections.
- Maintenance inspections.
- Safety and security inspections.
- Construction progress inspections.
- Contractor work inspections.
- Insurance inspections.
- Incident-triggered inspections.

### Inspection records

Include:

- Property and component.
- Inspection purpose and type.
- Assigned inspector.
- Scheduled and actual dates.
- Checklist.
- Condition assessment.
- Photographs and videos.
- Defects and risks.
- Required corrective actions.
- Follow-up tasks.
- Inspector report.
- Acknowledgement and verification.
- Comparison with previous inspections.

Maintain historical condition records for properties and their components.

## 11. Development and construction projects

Support property development, renovation and construction as structured projects.

Project types include:

- New construction.
- Renovation.
- Extension.
- Land development.
- Infrastructure development.
- Conversion.
- Demolition and reconstruction.

Project records should contain:

- Project scope.
- Associated properties.
- Owners and representatives.
- Consultants and contractors.
- Plans, drawings and permits.
- Budgets and funding.
- Quotations and contracts.
- Milestones and schedules.
- Progress reports and photographs.
- Change requests.
- Expenses and commitments.
- Inspections and approvals.
- Risks and delays.
- Disputes.
- Completion and handover.
- Defects and warranties.

Integrate with Tasks, Finance, Documents and Business Management.

## 12. Legal matters and property disputes

Support property-related legal cases and disputes, including:

- Ownership and title disputes.
- Customary claims.
- Boundary disputes.
- Encroachment.
- Unauthorised occupation.
- Tenant and landlord disputes.
- Contractor disputes.
- Contractual disagreements.
- Mortgage and financing disputes.
- Planning and regulatory disputes.
- Litigation and other formal proceedings.

### Legal matter records

Include:

- Case reference.
- Related properties and components.
- Matter category.
- Parties and representatives.
- Claimant and opposing party.
- Assigned family representative.
- Lawyers and institutions.
- Deadlines and important dates.
- Status and case history.
- Evidence and documents.
- Court or tribunal details.
- Hearings.
- Legal expenses.
- Settlement or judgment.
- Follow-up tasks and actions.

The system must distinguish allegations, claims, filed cases, settlements and established legal outcomes.

## 13. Property access and security

### 13.1 Access management

Manage:

- Physical keys.
- Access cards.
- Codes and credentials.
- Gates and building access.
- Key custody.
- Key assignments.
- Temporary access.
- Contractor and caretaker access.
- Visitor access.
- Lost, stolen or compromised keys.
- Replacements and lock changes.

Each access grant must specify the property, recipient, granting authority, permitted areas, purpose, duration and restrictions.

### 13.2 Security management

Support:

- Security staff and companies.
- Security responsibilities.
- Patrol and inspection records.
- Security equipment inventory.
- CCTV and alarm equipment inventory.
- Fire and emergency equipment.
- Security incidents.
- Theft and vandalism reports.
- Property damage.
- Trespassing and unauthorised occupation.
- Emergency response.
- Incident evidence and resolution.

Recording CCTV equipment does not imply automatic surveillance or unrestricted access to footage. Any future camera integrations require separate privacy, lawful-access and retention decisions.

## 14. Property transactions

Support the complete lifecycle of:

- Acquisition.
- Allocation.
- Sale and disposal.
- Transfer.
- Gift.
- Inheritance.
- Surrender.
- Lease.
- Mortgage and refinancing.
- Easement.
- Assignment.
- Subdivision.
- Other transfers of interests.

### Transaction workflow

1. Proposal.
2. Due diligence.
3. Ownership and title checks.
4. Survey and boundary checks.
5. Valuation.
6. Legal review.
7. Internal authorisation.
8. Negotiation and agreement.
9. Completion evidence.
10. Payment and registration evidence.
11. Possession and handover.
12. Ownership-interest update after required verification.
13. Closure and archival.

Failed, withdrawn or incomplete transactions must preserve their history without modifying established ownership interests.

Inheritance transactions must integrate with Governance, Administration and Succession.

FamilyOS does not establish legal title, replace professional legal advice or independently validate the legal completion of local or international property transactions.

## 15. Valuation and investment management

Support multiple valuation records over time.

### Valuation types

- Acquisition valuation.
- Construction and development cost.
- Professional valuation.
- Market valuation.
- Estimated market value.
- Insurance replacement value.
- Rental valuation.
- Forced-sale valuation, where professionally assessed.

Each valuation should include the property or component, amount, currency, date, valuer, methodology, report, evidence, verification status and limitations.

Support separate land, building and unit valuations, as well as combined valuations.

### Investment analysis

Track:

- Acquisition costs.
- Development costs.
- Maintenance costs.
- Rental income.
- Operating expenses.
- Vacancy.
- Statutory obligations.
- Net operating income.
- Estimated appreciation.
- Realised appreciation.
- Return on investment.

Distinguish actual and estimated figures. Preserve the reporting period, currency, assumptions and source.

Reports must not imply precision where source information is incomplete.

## 16. Insurance management

Support multiple policies per property and policies covering multiple properties.

Record:

- Insurer.
- Policy reference.
- Insured properties and parties.
- Coverage.
- Exclusions.
- Premiums and payment schedules.
- Policy start and expiry.
- Renewal conditions.
- Claims.
- Supporting evidence.
- Loss assessments.
- Correspondence.
- Claim approval and settlement.
- Cancellation and replacement.
- Historical policies.

Integrate with Finance, Documents, Calendar and incident management.

## 17. Geographic and physical property management

Support three related layers.

### 17.1 Geographic information

- GPS coordinates.
- Parcel boundaries and polygons.
- Survey and cadastral references.
- Neighbouring parcels.
- Roads and access routes.
- Easements and rights of way.
- Calculated land area.
- Coordinate reference systems.
- Map imagery references.
- Geotagged photographs.
- Geographic search and filtering.

Preserve the surveyor's original coordinate reference system. Do not assume all local or international surveys use the same system.

### 17.2 Physical structures

Support:

- Buildings and extensions.
- Floors and apartments.
- Rooms.
- Parking.
- Gardens.
- Water tanks.
- Boreholes.
- Roads and gates.
- Walls and fences.
- Utilities.
- Shared facilities.
- Floor plans.
- Architectural drawings.
- Site plans.
- Technical documentation.

### 17.3 Spatial history

Changes to boundaries, subdivisions, mergers, extensions and building configurations must create historical versions rather than overwrite previous records.

Maps are administrative and visual aids. They are not authoritative legal surveys or proof of property boundaries.

## 18. Utilities and infrastructure

Support:

- Electricity.
- Water.
- Internet.
- Telecommunications.
- Gas.
- Waste management.
- Sewerage.
- Boreholes.
- Generators.
- Solar systems.
- Other property services.

### Utility accounts

Record providers, account references, addresses, linked properties, account holders, responsible persons, service status and supporting documents.

### Meters and consumption

Support:

- Meter serial numbers.
- Meter providers.
- Linked property components.
- Reading dates.
- Consumption history.
- Shared meters and submeters.
- Estimated and actual readings.
- Meter replacements.
- Calibration and faults.

### Billing and service management

Support bills, due dates, payment evidence, reconciliation, balances, disconnections, reconnections, service interruptions, complaints and provider correspondence.

Shared-meter allocation may use submeter readings, fixed proportions, occupancy or manual allocation.

Finance remains authoritative for payment reconciliation.

## 19. Regulatory and contractual compliance

Track obligations such as:

- Property rates.
- Ground rent.
- Land payments.
- Taxes and statutory charges.
- Building and development permits.
- Planning and zoning requirements.
- Environmental requirements.
- Fire and safety certificates.
- Occupancy approvals.
- Insurance obligations.
- Lease obligations.
- Maintenance obligations.
- Contractor obligations.
- Mortgage obligations.

Each obligation should contain:

- Obligation category.
- Relevant authority or contracting party.
- Property and component.
- Responsible person.
- Amount and currency, where applicable.
- Due date and recurrence.
- Renewal requirements.
- Supporting evidence.
- Completion status.
- Verification status.
- Reminder and escalation rules.
- Historical records.

Support disputed and under-review compliance records.

Distinguish statutory, contractual and voluntary family obligations.

## 20. Agricultural and undeveloped land management

Provide full agricultural and land-operation capabilities within this department.

### Land use

Support:

- Undeveloped land.
- Agricultural plots.
- Farms.
- Plantations.
- Cultivated and unused land.
- Irrigated and non-irrigated areas.
- Land preparation and development.

### Crop management

Track:

- Crops and varieties.
- Planting schedules.
- Plot assignments.
- Soil tests.
- Irrigation.
- Fertiliser and other inputs.
- Pest and disease management.
- Labour.
- Harvest schedules.
- Harvest quantities.
- Storage and post-harvest operations.
- Crop losses and incidents.

### Livestock management

Support:

- Livestock categories.
- Herd and individual animal records, where appropriate.
- Births and deaths.
- Vaccinations.
- Feeding.
- Veterinary visits.
- Production.
- Health incidents.

### Farm operations

Track:

- Workers and responsibilities.
- Equipment references.
- Operating activities.
- Production.
- Storage.
- Sales and revenue references.
- Operating costs.
- Inspections.
- Weather-related incidents and losses.

Reports should cover cultivated and unused land, production per season, harvest quantities, costs, income, utilisation, irrigation, labour and livestock.

Agricultural operational records belong to Department 5. Financial accounting remains with Department 7.

## 21. International property support

The system must support properties in multiple countries.

### International capabilities

- Multiple countries and administrative regions.
- Country-specific address formats.
- Different land registration systems.
- Jurisdiction-specific ownership and tenure arrangements.
- Multiple currencies.
- Historical exchange rates.
- Local time zones.
- Metric and imperial measurement systems.
- Local property taxes and statutory obligations.
- Country-specific documentation.
- International insurance arrangements.
- Cross-border ownership and management.

### Currency management

Preserve:

- Original transaction amount.
- Original currency.
- Reporting currency.
- Exchange rate.
- Conversion date.
- Exchange-rate source.
- Converted reporting amount.

Historical reporting must retain its applicable conversion basis rather than silently recalculating every historical transaction using the current rate.

### Measurement management

Support square metres, square feet, acres, hectares and other locally relevant units.

Preserve original measurements and units. Converted values must remain distinguishable from original values.

### Jurisdiction profiles

Legal, regulatory and administrative requirements must be configurable by jurisdiction rather than hardcoded into the entire application.

## 22. Data migration, import and export

### Import sources

Support:

- Excel.
- CSV.
- JSON.
- Existing databases.
- Existing property-management systems.
- Scanned documents.
- PDFs.
- Word documents.
- Photographs and videos.
- GIS and spatial datasets.
- Survey and mapping files.

### Migration workflow

1. Upload or select source data.
2. Identify source format.
3. Map source fields to system fields.
4. Preview records.
5. Detect duplicates and conflicts.
6. Validate dates, currencies, measurements and relationships.
7. Identify missing or unsupported information.
8. Review ownership assignments and permissions.
9. Approve migration.
10. Import records.
11. Produce a migration report.

### Migration safeguards

- Preserve source identifiers.
- Preserve original documents.
- Avoid automatic merging of uncertain records.
- Keep imported ownership claims unverified until reviewed.
- Preserve original dates, currencies and units.
- Maintain migration history.
- Provide error and warning reports.
- Support rollback where technically feasible.
- Prevent migration from bypassing access controls and verification requirements.

### Export

Support CSV, Excel, PDF, JSON and relevant GIS formats.

Exports should support individual properties, portfolios, ownership registers, tenancy records, financial summaries, maintenance history, legal matters, geographic records and authorised property archives.

All exports must respect permissions.

## 23. Notifications, reminders and escalation

The department must support configurable notifications across the entire property lifecycle.

### Notification categories

- Property registration and ownership verification.
- Ownership changes and disputes.
- Rent due dates and arrears.
- Lease expiry and renewal.
- Maintenance requests and approvals.
- Overdue maintenance.
- Contractor quotations and contracts.
- Inspections and corrective actions.
- Legal deadlines and hearings.
- Security incidents and access expiry.
- Transaction milestones.
- Valuation reviews.
- Insurance premiums and renewals.
- Utility bills and service interruptions.
- Regulatory obligations.
- Agricultural activities and schedules.

### Notification channels

- In-app notifications.
- Email.
- Mobile push notifications.
- SMS.
- Future supported messaging integrations.

Users may configure notification preferences and quiet periods, subject to mandatory security and emergency notifications.

### Escalation

Configurable escalation workflows must support:

1. Initial notification to the responsible person.
2. Reminder before the deadline.
3. Escalation when overdue.
4. Further escalation to designated supervisors or owners.
5. Acknowledgement and resolution tracking.

Distinguish delivery, acknowledgement, task acceptance, task completion and completion verification.

Receiving a notification does not mean that the recipient has accepted responsibility.

## 24. Emergency access

Support a limited break-glass process for genuine emergencies involving private property records.

The process must include:

- Identified emergency circumstances.
- Verification and justification.
- Authorised emergency requester.
- Defined permitted records and actions.
- Restricted duration.
- Access logging.
- Notifications to appropriate oversight parties where safe and appropriate.
- Subsequent review.
- Revocation or expiry.

Emergency access must not automatically disclose unrelated personal records, private relationships, vault contents or other family members' confidential information.

## 25. Cross-department integrations

| Department | Integration responsibility |
|---|---|
| Family and Members Management | Owners, beneficiaries and family identities |
| Relationships and Social Connections | Delegation and trusted representatives |
| Contacts Directory | Tenants, contractors, lawyers, agents and authorities |
| Business Management | Properties owned or managed by family businesses |
| Family Finance and Accounting | Income, expenses, budgets, liabilities and reconciliation |
| Calendar and Events | Inspections, lease expiry, hearings and renewals |
| Tasks and Responsibilities | Maintenance, legal follow-up and development activities |
| Communications and Messaging | Tenant, contractor and representative communications |
| Documents and Records | Ownership documents, agreements and reports |
| Vault and Secrets Management | Restricted property credentials and designated secrets |
| Security and Access Management | Authentication, permissions and access enforcement |
| Governance, Administration and Succession | Ownership authority, inheritance and administrative succession |
| Family Welfare and Emergency Management | Emergency access, incidents and safety |
| Analytics and Reporting | Portfolio, operational and investment reporting |

Department 5 owns property-specific records. Other departments reference those records through defined interfaces rather than creating competing property registries.

## 26. Audit, security and data integrity

The department must implement:

- Role-based access control.
- Attribute-based access control.
- Resource-level permissions.
- Field-level permissions.
- Backend authorisation for every protected request.
- Audit logging.
- Version and change history.
- Controlled archival and correction.
- Evidence and verification tracking.
- Permission-aware search, maps, analytics and exports.

Important changes must identify the responsible user, timestamp, affected record, previous value, new value and approval information where applicable.

Legally or financially significant records must not be freely deleted. Archival and correction workflows are preferred.

Multi-record transactions must be consistent and must not leave ownership records partially updated.

## 27. Reporting and analytics

The department should support reports covering:

- Total property portfolio.
- Properties by country and location.
- Ownership and interest distribution.
- Property lifecycle and status.
- Occupancy and vacancy.
- Rental income and arrears.
- Maintenance costs.
- Contractor activity.
- Inspection outcomes.
- Outstanding legal matters.
- Insurance coverage.
- Regulatory obligations.
- Utility consumption.
- Property valuations.
- Investment performance.
- Agricultural production and operating performance.
- Upcoming deadlines and unresolved tasks.

Reports must distinguish verified, unverified, estimated, projected, disputed and actual information.

All reports must respect the permissions of the underlying records.

## 28. Local-first and operational requirements

Initial development and testing must be performed locally.

The department must function without requiring online hosting or external cloud storage during the initial development stage.

Initial file storage must be local, with the later possibility of migration to S3-compatible storage.

The system must be designed so that:

- External service outages do not corrupt property records.
- Background notifications can be retried safely.
- Data imports can be interrupted and resumed safely where feasible.
- Backups preserve linked records and relationships.
- Restoration is tested.
- External integrations can be disabled without breaking core property management.
- Local development uses the agreed Docker Compose environment.

The department must integrate with the shared platform rather than implementing independent authentication, financial accounting or document repositories.

## 29. Department structure

The final functional structure is:

1. Property Registry and Classification.
2. Property Hierarchy and Portfolio Management.
3. Ownership and Legal Interests.
4. Property Privacy and Delegated Access.
5. Property Documentation.
6. Occupancy and Tenancy Management.
7. Rent and Property Payment Records.
8. Maintenance and Property Operations.
9. Contractor and Service-Provider Management.
10. Property Inspections.
11. Development and Construction Projects.
12. Legal Matters and Property Disputes.
13. Property Access and Security.
14. Property Transactions.
15. Valuation and Investment Management.
16. Insurance Management.
17. Geographic and Physical Property Management.
18. Utilities and Infrastructure.
19. Regulatory and Contractual Compliance.
20. Agricultural and Undeveloped Land Management.
21. International Property Management.
22. Data Migration, Import and Export.
23. Notifications, Reminders and Escalation.
24. Emergency Property Access.
25. Property Reporting and Analytics.

## 30. Explicit exclusions and boundaries

The initial department does not include:

- Direct rent collection or money transfers.
- Replacement of the authoritative Finance ledger.
- Automatic legal determination of property ownership.
- Replacement of professional surveying or title verification.
- Automatic CCTV surveillance or unrestricted camera access.
- Unrestricted administrator access to individually owned property records.
- Automatic acceptance of imported ownership claims.
- Automatic merging of uncertain property identities.
- A separate agricultural department for the core agricultural functionality already included here.

Future integrations may expand capabilities, but they must preserve the department's ownership, privacy, verification and authority boundaries.

---

## Approval summary

Department 5 is approved for product-definition purposes with the following final governance decisions:

| Decision | Approved position |
|---|---|
| Property scope | All family-related properties, regardless of ownership |
| Ownership model | Multiple legal and beneficial interests |
| Individual property visibility | Private by default |
| Collective property visibility | Basic information available under authorised family-wide policy; sensitive information restricted |
| Ownership verification | Independent |
| Property registration | Any active family member may propose |
| Tenancy | Full lifecycle |
| Payments | Record and reconcile; no direct collection or transfer initially |
| Maintenance approvals | Configurable thresholds |
| Contractor management | Full |
| Inspections | Full |
| Legal matters | Full |
| Access and security | Full |
| Transactions | Full |
| Valuation and investment | Full |
| Insurance | Full |
| Geographic management | Full |
| Utilities | Full |
| Regulatory compliance | Full |
| Agriculture | Full |
| International support | Multi-country |
| Data migration | Full |
| Notifications | Full |
| Emergency access | Limited break-glass process |

**Final status:** Approved for the FamilyOS product feature catalogue.