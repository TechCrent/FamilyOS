# D18: Family Application and Service Directory

**Specification Version:** 1.0  
**Date:** 7 November 2026  
**Status:** Approved  

---

## 1. Department Overview

D18 provides a central directory for discovering, documenting, organising and managing information about applications, digital platforms, subscriptions, service providers and services used, recommended, approved or made available across the family ecosystem.

Its purpose is to answer questions such as:

- What applications and digital services does the family use?
- Which applications are officially approved or restricted?
- What subscriptions does a household or business maintain?
- Which service providers are available for particular needs?
- Which internet, utility, medical, educational, legal or professional services can family members access?
- Who is responsible for a particular application or service?
- What alternatives are available?
- How can a family member request access to an application or service?

D18 is primarily a **directory, catalogue and discovery department**. It does not replace the operational departments responsible for purchasing, payments, security, contracts, property maintenance or service delivery.

## 2. Scope

D18 covers two principal catalogues.

### 2.1 Application and Digital Services Catalogue

A central inventory of software applications, platforms and digital services used or potentially useful to the family.

Examples include:

- Web applications and websites.
- Desktop software.
- Mobile applications.
- Cloud platforms and SaaS products.
- Communication and collaboration tools.
- Productivity and document management software.
- Financial and banking applications.
- Educational platforms and learning resources.
- Development tools and technical services.
- Business management software.
- Hosting, domains and infrastructure services.
- Security and privacy applications.
- AI platforms and services.
- Digital subscriptions and memberships.
- APIs, developer platforms and integrations.
- Internal applications developed for the family.

### 2.2 Service Provider and Services Directory

A directory of organisations, professionals and providers that offer services relevant to family members, households, businesses and departments.

Categories may include:

- Utilities and telecommunications.
- Internet service providers.
- Medical and healthcare services.
- Educational institutions and services.
- Legal and accounting professionals.
- Financial institutions.
- Insurance providers.
- Transport and logistics.
- Property maintenance and construction.
- Cleaning and domestic services.
- Catering and food supply.
- Security services.
- Caregiving and support services.
- Travel and accommodation.
- Government and public services.
- Agricultural services.
- Professional consulting.
- Community organisations and other useful services.

The directory may contain providers serving one household, branch, business or individual, as well as providers available to the wider family.

## 3. Catalogue Organisation and Ownership

Every catalogue entry must have an identifiable scope and ownership arrangement.

Supported scopes:

- Personal.
- Household.
- Family-wide.
- Family branch.
- Department.
- Business.
- Property.
- Project.
- Organisation.
- Custom.

An application or service may appear in multiple scopes through linked catalogue records or authorised references.

A family-wide listing does not mean that every member is authorised to use the service. Access, eligibility and permissions remain separate.

### 3.1 Ownership distinctions

The system must distinguish:

- Catalogue owner: responsible for maintaining the listing.
- Service owner: person or organisation responsible for the underlying account or service relationship.
- Account holder: person or entity that legally or practically holds the account.
- Administrator: person authorised to administer the application or service.
- Subscriber: person or entity paying for or subscribed to the service.
- Users: individuals authorised to use it.
- Technical operator: person responsible for its technical configuration or operation.

These roles must not be treated as interchangeable.

## 4. Application Records

Each application listing should support:

- Application name.
- Description and purpose.
- Category and tags.
- Developer, publisher or provider.
- Official website.
- Download and installation links.
- Supported platforms.
- Supported operating systems and device types.
- Current version, where known.
- Release and update information, where available.
- Licence type.
- Subscription model.
- Pricing reference, where available.
- Account ownership.
- Responsible administrator.
- Authorised user groups.
- Intended audience.
- Geographic availability.
- Language support.
- Accessibility information.
- Integration capabilities.
- API availability.
- Documentation and support links.
- Known limitations.
- Alternatives.
- Security and privacy review references.
- Listing source and verification status.
- Date added and last reviewed.

The system must support applications available on multiple platforms without unnecessarily duplicating their identity.

### 4.1 Application categories

Categories should be configurable and hierarchical.

Examples:

- Productivity.
- Communication.
- Finance.
- Education.
- Entertainment.
- Business operations.
- Development.
- Security.
- Administration.
- Property management.
- Household management.
- Health services.
- Artificial intelligence.
- Infrastructure.
- Internal family applications.

Users should be able to browse by category, platform, purpose, scope, approval status and other relevant attributes.

## 5. Application Approval and Recommendation

Applications must have a clear catalogue status.

Proposed statuses:

1. Proposed.
2. Under Review.
3. Approved.
4. Approved with Restrictions.
5. Restricted.
6. Deprecated.
7. Retired.
8. Blocked.

Approval does not automatically install an application, create an account, purchase a subscription or grant access.

### 5.1 Review information

A review may consider:

- Security and privacy.
- Developer reputation.
- Data collection and processing.
- Terms of service.
- Geographic availability.
- Cost and subscription conditions.
- Platform compatibility.
- Accessibility.
- Integration requirements.
- Reliability and service availability.
- Business or family suitability.
- Data export and account termination procedures.

D13 owns security policy and security assessments. D18 maintains catalogue references and displays the resulting authorised status.

### 5.2 Recommendations

Users may recommend applications and provide reviews.

The system should distinguish:

- Personal recommendations.
- User-submitted reviews.
- Family-approved recommendations.
- Department-approved recommendations.
- Independently verified information.
- Official provider information.

A recommendation must not be presented as a guarantee of security, quality or suitability.

Reviews may include ratings, written feedback, advantages, disadvantages, use cases and alternatives. Moderation and visibility must be configurable.

## 6. Subscription and Licence Directory

D18 should catalogue software licences, subscriptions and service memberships.

Information may include:

- Subscription name.
- Provider.
- Account or subscription owner.
- Responsible administrator.
- Applicable household, family, department or business.
- Subscription tier.
- Number of licences or seats.
- Authorised users.
- Renewal frequency.
- Start and end dates.
- Renewal date.
- Cancellation deadline.
- Trial expiry.
- Current subscription status.
- Pricing reference and currency.
- Contract or licence reference.
- Renewal and cancellation instructions.
- Relevant support links.

The system should support:

- Individual subscriptions.
- Family plans.
- Shared subscriptions.
- Department subscriptions.
- Business subscriptions.
- Enterprise licences.
- Free services.
- Trial subscriptions.
- Lifetime licences.
- Time-limited access.
- Multiple subscriptions from one provider.

### 6.1 Financial boundaries

D18 maintains subscription and licence information for discovery and coordination.

D07 remains authoritative for:

- Actual payments.
- Financial transactions.
- Expenses.
- Budget allocation.
- Payment reconciliation.
- Financial reporting.

D18 may link to D07 records and provide renewal reminders, but it must not create duplicate financial ledgers.

A subscription marked active in D18 must not automatically be treated as proof that payment has been completed or that the provider has renewed the service.

## 7. Service Provider Records

Each service provider listing should support:

- Provider name.
- Provider type.
- Description.
- Service categories.
- Official website.
- Contact references.
- Physical addresses and service locations.
- Geographic coverage.
- Operating hours.
- Availability information.
- Languages supported.
- Services offered.
- Eligibility requirements.
- Pricing references, where available.
- Payment methods, where known.
- Professional qualifications and licences, where applicable.
- Verification status.
- Referral source.
- Internal notes.
- Reviews and feedback.
- Related applications or digital platforms.
- Related businesses, properties or households.
- Responsible catalogue owner.
- Last verification date.

### 7.1 Provider identity and contact ownership

D04 owns canonical external contact identities and contact information.

D18 owns the provider's directory listing, service categories, discovery metadata and directory-specific review information.

When a provider already exists in D04, D18 should link to that identity rather than create an unnecessary duplicate.

### 7.2 Verification levels

The system should distinguish:

- Unverified submission.
- Identity checked.
- Contact details checked.
- Business registration checked.
- Professional credentials checked.
- Licence checked.
- Family-referenced provider.
- Independently verified provider.
- Verification expired.
- Verification disputed.

Verification must record what was checked, who checked it, when it was checked and the evidence or source used.

A provider must not be described as fully verified merely because someone has used its services.

## 8. Service Listings

A provider may offer multiple distinct services.

Each service listing should support:

- Service name.
- Provider.
- Description.
- Service category.
- Areas served.
- Eligibility.
- Availability.
- Operating conditions.
- Pricing structure.
- Estimated delivery time.
- Required documentation.
- Booking or request links.
- Service limitations.
- Related applications.
- Related contacts.
- Verification information.
- Reviews and feedback.

Examples include:

- A utility provider offering electricity connections and billing.
- A telecommunications provider offering broadband and mobile services.
- A hospital offering outpatient and specialist services.
- A contractor offering plumbing, electrical and building services.
- An educational institution offering multiple programmes.

The system should allow one provider to offer many services and one service category to contain many providers.

## 9. Discovery and Search

D18 should provide comprehensive directory discovery.

Search should support:

- Exact matching.
- Partial matching.
- Fuzzy matching.
- Semantic search.
- Categories and subcategories.
- Tags.
- Platform.
- Geographic coverage.
- Service type.
- Approval status.
- Verification status.
- Price range, where reliable.
- Scope and availability.
- User permissions.

Results should be permission-filtered before presentation.

Users may save:

- Favourite applications.
- Frequently used services.
- Preferred providers.
- Personal collections.
- Household collections.
- Departmental collections.
- Business-specific collections.
- Custom discovery lists.

Saved collections should respect ownership and sharing permissions.

## 10. Application and Service Requests

Users should be able to request:

- Addition of a new application.
- Review of an existing application.
- Approval to use a restricted application.
- Addition of a new service provider.
- Verification of a provider.
- A new service category.
- Subscription or licence evaluation.
- Replacement of an existing application.
- Removal or retirement of an outdated listing.

Requests should support:

- Requester.
- Reason.
- Intended users.
- Scope.
- Business or operational justification.
- Estimated cost, where applicable.
- Supporting evidence.
- Proposed alternatives.
- Risk considerations.
- Review status.
- Decision.
- Decision rationale.
- History.

D01 may present requests through its unified interface. The relevant authority remains responsible for decisions.

A directory request is not a purchase order, subscription approval, contract approval or permission grant.

## 11. Application Onboarding and Usage Guidance

Application listings should support practical onboarding material.

Examples:

- Getting started guides.
- Installation instructions.
- Account setup guidance.
- Configuration instructions.
- Usage guides.
- Frequently asked questions.
- Troubleshooting instructions.
- Support contacts.
- Training resources.
- Known issues.
- Internal operating procedures.

Documentation may be authored internally or linked from official providers.

D11 owns formal documents and files. D18 owns the directory's descriptive content and references.

Guides should support versioning, review dates, authorship and visibility restrictions.

## 12. Application Lifecycle and Service Lifecycle

The system should preserve the history of applications and services.

### 12.1 Application lifecycle

Support:

- Proposed.
- Under evaluation.
- Approved.
- Active.
- Restricted.
- Deprecated.
- Retired.
- Blocked.

### 12.2 Service provider lifecycle

Support:

- Proposed.
- Under verification.
- Active.
- Temporarily unavailable.
- Suspended.
- Under review.
- Disputed.
- Retired.
- Archived.

A provider or application should not be permanently erased merely because it is no longer in use.

Historical records and links to past subscriptions, contracts, activities or departmental records should remain available to authorised users.

## 13. Service Availability and Incidents

Where reliable information is available, D18 should display:

- Provider operating status.
- Service availability.
- Planned maintenance notices.
- Known outages.
- Service interruptions.
- Reported problems.
- Last confirmed availability.
- Provider status-page references.

Availability information must identify its source and timestamp.

D18 is not the authoritative incident-management system for technical infrastructure or operational services.

D20 owns technical infrastructure incidents. Other departments own incidents relating to their respective operational domains.

D18 may link to those records and display authorised summaries.

## 14. Integrations and External Platforms

D18 should support integration with:

- Official application directories.
- App store listings.
- Software vendor APIs.
- Subscription management systems.
- Service provider portals.
- Documentation platforms.
- Internal family applications.
- Approved third-party directories.
- Relevant departmental APIs.

Integration capabilities should include:

- Importing application metadata.
- Synchronising supported catalogue information.
- Linking external accounts and services.
- Retrieving provider information where authorised.
- Monitoring supported service availability.
- Exporting directory data.
- API access.
- Webhooks.
- External reference links.

External synchronisation must preserve source attribution, timestamps and ownership.

Imported information must not silently overwrite verified internal records.

## 15. Access and Privacy

D18 must support the platform's privacy-by-default model.

Directory visibility may be:

- Personal.
- Household.
- Family-wide.
- Branch-specific.
- Department-specific.
- Business-specific.
- Organisation-specific.
- Publicly shareable where explicitly authorised.

Permissions should distinguish:

- View listing.
- View restricted details.
- Create listing.
- Edit listing.
- Recommend.
- Review.
- Verify provider information.
- Approve catalogue status.
- Manage collections.
- Manage subscriptions metadata.
- Archive listing.
- Export directory data.
- Administer directory policies.

A family administrator must not automatically gain access to private individual subscriptions, private service relationships or private account information.

External service providers must not receive access to the wider family directory merely because they are listed.

## 16. Credentials and Account Information

D18 must never become a secondary password or secrets manager.

It may store non-sensitive account references such as:

- Account owner.
- Service identifier.
- Account type.
- Account management URL.
- Responsible administrator.
- Recovery procedure reference.

Actual credentials, passwords, PINs, recovery codes, API secrets and sensitive authentication information belong in D12.

D18 may provide authorised links to D12 records without revealing their secret values.

## 17. Notifications and Reminders

D18 should support configurable notifications for:

- Subscription renewals.
- Trial expirations.
- Licence expirations.
- Provider verification renewals.
- Application review deadlines.
- Deprecated application notices.
- Service availability changes.
- Provider information updates.
- New recommendations.
- Request decisions.
- Application retirement.
- Relevant security advisories.

Notification delivery should support the platform's available channels:

- In-app.
- Email.
- Push.
- SMS.

Users should control their notification preferences, subject to mandatory security and governance notices.

D10 owns communications and notification delivery infrastructure. D18 owns notification-triggering events and domain-specific rules.

## 18. Reporting and Analytics

D18 should provide reports covering:

- Application inventory.
- Approved and restricted applications.
- Applications by platform and category.
- Active subscriptions and licences.
- Upcoming renewals.
- Unused or potentially redundant subscriptions, where usage information is legitimately available.
- Service provider directory.
- Provider verification status.
- Service coverage.
- User recommendations.
- Application adoption.
- Directory requests.
- Retired and deprecated applications.
- Data completeness.
- Review and verification history.

Reports should support filters, exports and scheduled generation where authorised.

D19 owns consolidated cross-department analytics. D18 remains authoritative for its own catalogue information.

Usage analysis must not become unauthorised monitoring of individuals.

## 19. Administration and Configuration

Authorised administrators should be able to manage:

- Application categories.
- Service categories.
- Tags.
- Catalogue scopes.
- Approval policies.
- Verification requirements.
- Review workflows.
- Provider information standards.
- Required fields.
- Lifecycle statuses.
- Retention policies.
- Duplicate detection.
- Data quality rules.
- Integration settings.
- Import/export permissions.
- Notification policies.
- Directory templates.

Policy administration should be separated from ordinary listing maintenance.

A user who submits an application or provider must not automatically be able to approve their own submission where independent review is required.

## 20. Data Migration and Import

D18 should support importing information from:

- CSV.
- Excel.
- JSON.
- Existing software inventories.
- Subscription spreadsheets.
- Contact directories.
- Provider lists.
- Existing application catalogues.
- Approved external APIs.

Migration must include:

- Field mapping.
- Validation.
- Duplicate detection.
- Source attribution.
- Import previews.
- Error reports.
- Permission checks.
- Unverified-data classification.
- Reconciliation.
- Rollback where technically feasible.

Imported provider details and application recommendations must not automatically acquire verified or approved status.

## 21. Audit and History

Important actions should be recorded, including:

- Listing creation.
- Listing modification.
- Ownership changes.
- Approval decisions.
- Verification decisions.
- Subscription metadata changes.
- Recommendation submissions.
- Reviews and moderation.
- Access-policy changes.
- External integration changes.
- Archival and restoration.
- Exports of restricted information.

Audit records should identify the actor, action, affected record, timestamp, relevant reason and outcome.

Sensitive credentials must never appear in D18 audit records.

D13 defines platform security auditing requirements. D20 manages technical operational logs.

## 22. Departmental Integration and Ownership Boundaries

D18 must integrate with the other departments without taking over their authoritative responsibilities.

| Department | Relationship with D18 |
|---|---|
| D01 Command Centre | Displays authorised directory summaries, requests and alerts |
| D02 Family and Members | Provides authorised family identity and membership references |
| D03 Relationships | Links relevant relationship records without owning them |
| D04 Contacts | Provides canonical external people and organisation identities |
| D05 Estate and Property | Links property service providers, contractors and relevant applications |
| D06 Business Management | Links business applications, vendors, subscriptions and business services |
| D07 Finance | Provides subscription and service-payment references; D07 owns financial records |
| D08 Calendar and Events | Supports relevant service bookings, renewals and scheduled activities |
| D09 Tasks and Responsibilities | Supports application review, verification and renewal tasks |
| D10 Communications | Delivers directory-related communications and notifications |
| D11 Documents and Records | Stores formal documentation, licences, contracts and supporting files |
| D12 Vault and Secrets | Stores credentials, passwords, tokens and other secrets |
| D13 Security and Access | Owns platform security policies and application security governance |
| D14 Governance and Succession | Provides governance and approval authority where required |
| D15 Welfare and Emergency | Links relevant care and emergency service providers |
| D16 Education and Development | Links educational platforms, institutions and learning services |
| D17 Household Management | Links household applications, suppliers and domestic services |
| D18 Application and Service Directory | Owns application/service catalogue metadata and discovery |
| D19 Analytics and Reporting | Receives authorised catalogue data for consolidated reporting |
| D20 Technical Operations | Owns technical deployments, infrastructure, integrations and operational incidents |

### 22.1 Explicit exclusions

D18 does not:

- Store passwords or secret credentials.
- Execute financial payments.
- Own subscription accounting.
- Replace business procurement or contract management.
- Replace property contractor management.
- Replace household inventory or purchasing workflows.
- Provide unrestricted application installation or device administration.
- Own platform security policies.
- Operate the underlying technical infrastructure.
- Guarantee the quality, safety or legitimacy of listed providers.
- Automatically grant access to listed applications or services.
- Automatically create subscriptions or provider relationships.

## 23. Non-Functional Requirements

D18 must satisfy:

- Strong multi-family data isolation.
- Permission-filtered search and discovery.
- Secure API access.
- Auditability.
- Reliable catalogue history.
- Duplicate prevention.
- Scalable category and metadata structures.
- Responsive web and mobile interfaces.
- Accessible navigation.
- Offline viewing of authorised cached directory information where appropriate.
- Safe synchronisation of permitted offline changes.
- Localisation and multilingual metadata.
- Multi-country support.
- Multiple currencies and regional pricing references.
- Configurable date, time and measurement formats.
- Data export and portability.
- Backup and recovery.
- Integration resilience.
- Performance suitable for a large directory.

The system must distinguish stale cached information from recently verified information.

## 24. Key Business Rules

1. A directory listing does not automatically establish ownership, subscription, approval or access rights.
2. Catalogue ownership, service ownership, account ownership and administration are separate.
3. D18 owns directory metadata, not the underlying domain records of other departments.
4. D04 owns canonical external contact identities.
5. D12 owns secrets and credentials.
6. D07 owns financial transactions and accounting.
7. D13 owns platform security governance.
8. D20 owns technical infrastructure and operational deployment.
9. An approved application is not automatically installed or authorised for every user.
10. A verified provider listing must identify exactly what was verified.
11. Reviews and recommendations must remain distinguishable from independently established facts.
12. Subscription reminders do not establish successful renewal or payment.
13. Imported information does not automatically become verified.
14. Personal subscriptions and service relationships remain private unless explicitly shared.
15. Removing a listing must not silently erase linked historical records.
16. External providers receive no automatic access to internal family information.
17. Automated recommendations must not make consequential approval, purchasing or access decisions.
18. Security restrictions cannot be overridden by ordinary catalogue administrators.

## 25. Acceptance Criteria

D18 will be considered functionally ready for its initial release when:

- Applications can be created, edited, categorised, searched and archived.
- Service providers and individual services can be independently catalogued.
- Personal, household, family, branch, department and business scopes are supported.
- Listing ownership and administrative responsibilities are distinct.
- Approval and verification workflows operate correctly.
- Users can submit recommendations and reviews.
- Subscription and licence metadata can be tracked.
- Renewal and review reminders can be generated.
- Directory records can link to canonical contacts, documents, vault references and departmental records.
- Credentials and financial transactions remain in their authoritative departments.
- Search respects all applicable permissions.
- Multi-family isolation is enforced.
- Import and export preserve provenance and validation status.
- Important changes are auditable.
- Archived records retain appropriate historical relationships.
- Web and mobile clients use the same authoritative backend.
- Automated tests cover privacy, permissions, integration and failure cases.

## 26. Proposed Implementation Phases

**Phase 1: Directory Foundation**
- Application catalogue.
- Service provider catalogue.
- Service listings.
- Categories, tags and scopes.
- Ownership and permissions.
- Search and basic administration.

**Phase 2: Governance and Verification**
- Application review and approval.
- Provider verification.
- Recommendations and reviews.
- Request workflows.
- Audit history.

**Phase 3: Subscription and Licence Management**
- Subscription records.
- Licence tracking.
- Renewal dates and reminders.
- D07 integration.

**Phase 4: Discovery and Onboarding**
- Saved collections and favourites.
- Application guides.
- Service discovery.
- Alternatives and recommendations.
- Directory dashboards.

**Phase 5: Integrations and Advanced Capabilities**
- External catalogue integrations.
- APIs and webhooks.
- Import/export.
- Advanced reporting.
- Availability references.
- Advanced localisation and offline support.

## 27. Final Department Position

D18 is the central catalogue and discovery layer for applications, digital platforms, subscriptions, service providers and services relevant to the family ecosystem.

Its principal responsibility is to make useful applications and services discoverable, understandable, reviewable and properly referenced without duplicating the operational authority of other departments.

It must function as a shared directory infrastructure while preserving personal privacy, independent business workspaces, departmental ownership and the security boundaries of the wider platform.
