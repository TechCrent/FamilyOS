# FamilyOS
## Department 4: Contacts Directory

**Specification Version:** 1.0  
**Date:** 1 November 2026  
**Status:** Consolidated and approved for product-definition purposes  
**Department:** 03 of FamilyOS

---

# 1. Department Overview

## 1.1 Purpose

The Contacts Directory provides a central, organised and permission-aware system for storing and managing contact information belonging to individuals, families, businesses and institutions.

It serves as the primary contact-information directory for FamilyOS.

It should allow authorised users to locate people and organisations, retrieve appropriate contact details, maintain contact histories, organise contact collections, designate emergency contacts and share information without compromising personal privacy.

The department must support people and organisations that are not members of FamilyOS.

## 1.2 Core objectives

1. Provide a central directory for contact information.
2. Maintain reusable identities for external people and organisations.
3. Support personal, family, business and institutional contact ownership.
4. Prevent unnecessary duplication of contact records.
5. Protect privately owned contact information.
6. Provide a useful shared family contact directory.
7. Maintain accurate contact information and historical changes.
8. Support emergency and important contact designations.
9. Enable controlled contact sharing and delegated management.
10. Support contact import, export and optional external synchronisation.
11. Integrate with other FamilyOS departments.
12. Preserve contact information without creating unnecessary dependencies between departments.

---

# 2. Foundational Decisions and Principles

The following decisions are approved requirements.

| Area | Approved decision |
|---|---|
| Contact ownership | Hybrid ownership model. |
| Global external identities | Supported for external people and organisations. |
| Contact identity | Reusable global identity references. |
| Personal contacts | Privately owned by individuals. |
| Family contacts | Owned by the relevant family group. |
| Business contacts | Owned by the relevant business. |
| Institutional contacts | Owned by the relevant institution or family group. |
| Family-owned contact visibility | All active family members can view basic contact information. |
| Sensitive family contact fields | Require additional permission. |
| Contact creation | Authorised users may propose external person or organisation identities. |
| Duplicate detection | Required before creation, with appropriate review. |
| Identity merging | Requires authorised review. |
| External synchronisation | Optional. |
| Synchronisation providers | Google Contacts, Apple Contacts, Microsoft Outlook and supported device contacts. |
| Synchronisation protection | Protected information must never be silently overwritten. |
| Contact collections | Multiple collections can reference the same contact without duplicating it. |
| Emergency contacts | Integrated with Family Welfare and Emergency Management. |

## 2.1 General design principles

- One reusable global identity per recognised person or organisation.
- Separate contact ownership from global identity.
- Privacy by default for personal contacts.
- Useful shared visibility for family-owned contacts.
- Least-privilege access.
- Resource-level and field-level permissions.
- Source attribution and verification.
- Historical preservation.
- Controlled external synchronisation.
- No automatic merging based solely on similarity.
- No unnecessary duplication across departments.

---

# 3. Department Structure

The department consists of twelve functional components.

1. Contact Profiles.
2. Phone Numbers and Communication Channels.
3. Physical Addresses and Locations.
4. Contact Categories and Classification.
5. Contact Ownership and Privacy.
6. Contact Verification and History.
7. Emergency and Important Contacts.
8. Contact Groups and Collections.
9. Contact Search and Discovery.
10. Contact Sharing and Delegated Access.
11. Contact Import, Export and Synchronisation.
12. Contact Activity and Maintenance.

---

# 4. Global Contact Identity Management

## 4.1 Purpose

Maintain reusable identities for people and organisations independently of their membership in FamilyOS.

A person does not need a platform account or family membership to have a global contact identity.

## 4.2 Supported identity types

- Individual persons.
- Businesses.
- Government agencies.
- Educational institutions.
- Religious institutions.
- NGOs and foundations.
- Community organisations.
- Professional associations.
- Other institutions and organisations.

## 4.3 Global identity structure

A global contact identity should support:

- Unique contact identity ID.
- Entity classification.
- Legal name.
- Preferred name.
- Alternative names and aliases.
- Description.
- Identity references, where appropriate.
- Associated global person record, where applicable.
- Associated organisation records.
- Identity source.
- Verification status.
- Creation and modification history.
- Duplicate detection references.
- Identity correction history.
- Authorised merge history.

## 4.4 Relationship with Department 2

Department 2 owns the authoritative global person identity for registered family persons.

Department 4 must reuse that identity when an existing person is already registered.

For external individuals, Department 4 supports a global external contact identity.

If an external person later becomes a FamilyOS family member, the external identity should be linked to the appropriate Department 2 person identity through a controlled identity-linking process.

This process must preserve existing contact ownership, permissions and history.

## 4.5 Global identity versus accessibility

A global identity is an identity reference, not a universal permission grant.

Multiple family groups and organisations may reference the same external identity without gaining access to each other's:

- Contact details.
- Private notes.
- Interaction histories.
- Relationship records.
- Contact collections.
- Internal classifications.
- Supporting documents.

Membership or association with one family group must not automatically expose information belonging to another.

## 4.6 Identity creation and review

Any authorised user may propose a new external person or organisation identity.

The system should:

1. Accept the proposed identity.
2. Search for potential duplicates.
3. Display possible matches to an authorised reviewer.
4. Allow the user or reviewer to select an existing identity where appropriate.
5. Permit creation of a new identity if no suitable match exists.
6. Preserve the source and creator.
7. Record relevant review decisions.

## 4.7 Duplicate detection and identity merging

Potential duplicates may be identified through:

- Names.
- Alternative names.
- Telephone numbers.
- Email addresses.
- Organisation identifiers.
- Website domains.
- Other available identity attributes.

Similarity must not automatically establish identity.

All consequential identity merges require appropriate review.

Merging must preserve:

- Original identifiers.
- Contact ownership.
- Historical records.
- Source attribution.
- Permissions.
- Audit history.
- Relevant cross-department references.

Where two records represent different people, the system must support correcting an erroneous merge.

---

# 5. Contact Ownership Model

## 5.1 Ownership categories

Every owned contact record must belong to one of the following categories.

### A. Personal contacts

Owned by an individual.

Examples:

- Personal doctors.
- Friends.
- Personal lawyers.
- Personal advisers.
- Colleagues.
- Neighbours.
- Personal service providers.

Private by default.

### B. Family contacts

Owned collectively by a family group.

Examples:

- Family doctors.
- Family lawyers.
- Family electricians.
- Family accountants.
- Family security contacts.
- Shared contractors.
- Family service providers.

Managed by authorised family representatives.

### C. Business contacts

Owned by the relevant business or organisation.

Examples:

- Suppliers.
- Customers.
- Contractors.
- Investors.
- Commercial partners.
- Business advisers.
- Employees and representatives, where appropriate.

Managed by authorised business representatives.

### D. Institutional contacts

Owned by the relevant institution or family group.

Examples:

- School representatives.
- University administrators.
- Government officers.
- Religious institution representatives.
- NGO representatives.

Managed by authorised representatives of the relevant owner.

## 5.2 Ownership requirements

Every owned contact record must have:

- Owner type.
- Owner identifier.
- Linked global identity.
- Responsible manager, where applicable.
- Permissions.
- Contact information.
- Associated collections.
- Verification history.
- Change history.

The global identity must not become the owner of every contact record referencing it.

## 5.3 Multiple ownership records

The same global identity may have multiple independently owned contact records.

For example:

- Father's personal contact record.
- Another family member's personal contact record.
- The family's collective contact record.
- A family business's contact record.

These records may reference the same global person identity but must retain independent ownership and permissions.

---

# 6. Contact Profiles

## 6.1 Purpose

Provide a structured profile for each owned contact record.

## 6.2 Identity information

Support:

- Full name.
- Organisation name.
- Preferred name.
- Alternative names.
- Professional title.
- Photograph or logo.
- Description.
- Occupation.
- Profession.
- Business type.
- Website.
- Relevant identity references.

## 6.3 Communication information

Support:

- Mobile numbers.
- Landline numbers.
- WhatsApp numbers.
- Email addresses.
- Work email addresses.
- Alternative communication channels.
- Social profiles.
- Professional profiles.
- Preferred communication method.
- Communication restrictions.

Each contact may have multiple values in each category.

## 6.4 Location information

Support:

- Residential addresses.
- Office addresses.
- Postal addresses.
- Business locations.
- Branch locations.
- Temporary addresses.
- Other relevant locations.

## 6.5 Additional information

Support:

- Contact categories.
- Associated relationships.
- Associated businesses.
- Associated properties.
- Associated institutions.
- Private notes.
- Shared notes.
- Supporting documents.
- Source information.
- Verification status.
- Historical information.

Profiles should remain flexible. Users must not be forced to populate fields that are irrelevant to a particular contact.

---

# 7. Phone Numbers and Communication Channels

## 7.1 Purpose

Provide structured management of all communication identifiers associated with a contact.

## 7.2 Supported communication channels

- Mobile telephone.
- Landline.
- WhatsApp.
- SMS.
- Email.
- Work email.
- Personal email.
- Website.
- Social-media profile.
- Professional-network profile.
- Other custom channels.

## 7.3 Communication detail fields

Each communication identifier should support:

- Value.
- Type.
- Owner.
- Source.
- Verification status.
- Date recorded.
- Date last verified.
- Preferred status.
- Primary or secondary designation.
- Valid-from date.
- Valid-until date.
- Current or historical status.
- Privacy classification.

## 7.4 Preferred contact method

A contact may have a preferred communication method.

Examples:

- Phone call.
- WhatsApp.
- Email.
- SMS.
- Letter.
- In-person communication.

This is informational. It must not automatically initiate communication.

---

# 8. Physical Addresses and Locations

## 8.1 Purpose

Maintain physical and postal location information for individuals and organisations.

## 8.2 Address categories

- Residential.
- Office.
- Business.
- Postal.
- Branch.
- Temporary.
- Property-related.
- Other custom address types.

## 8.3 Address information

Support:

- Address description.
- Street or locality.
- Area or neighbourhood.
- City or district.
- Region.
- Country.
- Postal code, where applicable.
- Map coordinates, where appropriate.
- Address source.
- Verification status.
- Date recorded.
- Validity period.
- Historical status.

## 8.4 Privacy

Residential addresses and other sensitive location information must be separately permissioned.

A shared work telephone number does not imply permission to expose a residential address.

---

# 9. Contact Categories and Classification

## 9.1 Built-in categories

- Personal.
- Family.
- Friends.
- Professional.
- Business.
- Legal.
- Medical.
- Education.
- Government.
- Religious.
- Community.
- Emergency.
- Property-related.
- Financial.
- Suppliers and service providers.
- Other custom categories.

## 9.2 Custom classification

Authorised owners should be able to create custom categories.

A contact may belong to multiple categories.

Category visibility must follow the contact's ownership and permission rules.

## 9.3 Tags

Support custom tags for additional organisation and search.

Tags should not be treated as security permissions unless explicitly configured as part of the permission system.

---

# 10. Contact Verification and History

## 10.1 Purpose

Maintain accurate information while preserving historical changes.

## 10.2 Verification statuses

- Reported.
- Unverified.
- Verification pending.
- Verified.
- Disputed.
- Outdated.
- Incorrect.
- Archived.

## 10.3 Contact detail history

Each contact detail should support:

- Previous values.
- New values.
- Date changed.
- Contributor.
- Source.
- Verification status.
- Reason for change.
- Validity period.

## 10.4 Historical preservation

When a contact changes their telephone number, the previous value should not simply disappear.

It should be marked outdated or archived, subject to retention rules.

Historical values should only be accessible to authorised users.

## 10.5 Verification workflow

For example, when a user submits a new telephone number for a family lawyer:

1. The value is recorded.
2. The source is identified.
3. It receives an initial reported or unverified status.
4. An authorised user may verify it.
5. The previous value is retained in the appropriate history.
6. The current contact record is updated.

Verification must not silently overwrite independently owned contact information.

---

# 11. Emergency and Important Contacts

## 11.1 Purpose

Maintain designated emergency and important contact information and integrate it with Family Welfare and Emergency Management.

## 11.2 Emergency categories

- Primary emergency contact.
- Secondary emergency contact.
- Medical emergency contact.
- Security contact.
- Property emergency contact.
- Fire and emergency services.
- Police.
- Ambulance.
- Hospital.
- Family emergency coordinator.
- Other custom emergency categories.

## 11.3 Emergency contact record

Support:

- Contact identity.
- Individual or family member being supported.
- Contact information.
- Relationship to the individual.
- Emergency priority.
- Preferred communication method.
- Availability instructions.
- Relevant emergency instructions.
- Designation date.
- Verification date.
- Last review date.
- Designating authority.
- Supporting documents.
- Current status.

## 11.4 Important distinctions

The system must distinguish between:

1. Someone designated to receive an emergency call.
2. Someone authorised to make decisions.
3. Someone authorised to access sensitive information.
4. Someone legally appointed to represent an individual.

These are separate capabilities.

Being an emergency contact does not automatically grant access to private records or decision-making authority.

Emergency access should follow Department 15's authorisation rules.

---

# 12. Contact Groups and Collections

## 12.1 Purpose

Allow users to organise contacts into reusable collections without duplicating contact records.

## 12.2 Examples

- Father's professional contacts.
- Family doctors.
- Family lawyers.
- Property contractors.
- Family business suppliers.
- Emergency contacts.
- University contacts.
- Important community contacts.
- Family friends.
- Event organisers.

## 12.3 Collection functionality

Support:

- Custom collection names.
- Descriptions.
- Collection owners.
- Contact membership.
- Collection permissions.
- Tags.
- Notes.
- Sorting and filtering.
- Search.
- Export subject to permissions.

A contact may belong to multiple collections.

Collections must respect the underlying contact permissions. Being a member of a collection must not expose fields that the viewer is not authorised to access.

---

# 13. Contact Search and Discovery

## 13.1 Purpose

Provide a central search system for locating authorised contact records and global identities.

## 13.2 Search fields

- Name.
- Organisation.
- Telephone number.
- Email address.
- Location.
- Profession.
- Business.
- Category.
- Collection.
- Associated family member.
- Relationship type.

## 13.3 Filters

- Personal versus collective contacts.
- Contact ownership.
- Contact type.
- Verification status.
- Active versus outdated details.
- Country or region.
- Associated organisation.
- Contact category.
- Last verification date.

## 13.4 Duplicate discovery

Support identification of:

- Possible duplicate people.
- Duplicate organisations.
- Repeated telephone numbers.
- Repeated email addresses.
- Duplicate contact details across different owners.

Duplicate discovery must not automatically merge independently owned contact records.

## 13.5 Permission-aware search

Search results must apply the same permissions as direct contact access.

Users must not discover private information through:

- Search suggestions.
- Autocomplete.
- Duplicate warnings.
- Search counts.
- Filters.
- Export results.
- Contact collections.

---

# 14. Contact Sharing and Delegated Access

## 14.1 Purpose

Allow contact owners to share selected contact information without surrendering ownership.

## 14.2 Sharing capabilities

Support:

- Specific-user sharing.
- Role-based sharing.
- Read-only access.
- Editing access.
- Selected-field access.
- Temporary sharing.
- Expiring permissions.
- Revocation.
- Access history.

## 14.3 Personal contact privacy

Personal contact information remains private by default.

An individual may share selected contact records or fields with other family members.

Sharing one contact must not expose the individual's entire personal directory.

## 14.4 Family-owned contact visibility

Approved family-owned contact visibility follows this model:

**All active family members may view basic family-owned contact information.**

Sensitive information requires additional permission.

Basic information may include:

- Contact name.
- Organisation.
- General contact category.
- Approved shared telephone number.
- Approved work email.
- General office address.

Sensitive information may include:

- Personal telephone numbers.
- Residential addresses.
- Private email addresses.
- Private notes.
- Confidential instructions.
- Restricted documents.
- Other owner-designated sensitive fields.

The family must be able to configure the precise classification of fields.

## 14.5 Business and institutional contacts

Business and institutional contact information follows the relevant organisation's permissions.

Family membership does not automatically grant access to confidential business or institutional contact records.

## 14.6 Representative management

An explicitly authorised representative may manage contacts on behalf of someone unable to manage their own records.

This uses the platform's shared `DelegatedAuthority` primitive (see `specs/platform-delegated-authority-and-emergency-access.md`), the same record D03 scopes for relationship representation, scoped here to D04 contact records.

Representation must be documented, scoped, auditable, reviewable and revocable.

---

# 15. Contact Import, Export and Synchronisation

## 15.1 Purpose

Support migration from existing contact systems and controlled interaction with external contact providers.

## 15.2 Supported import formats

- CSV.
- vCard (VCF).
- Excel spreadsheets.
- Supported platform contact exports.
- Structured API imports.

## 15.3 Import functionality

Support:

- Field mapping.
- Import preview.
- Validation.
- Duplicate detection.
- Error reporting.
- Ownership selection.
- Permission-aware import.
- Import history.
- Rollback where technically feasible.

## 15.4 Export formats

- CSV.
- vCard.
- Excel.
- PDF contact lists.
- Structured JSON for authorised integrations.

Exports must respect contact ownership, sharing and sensitive-field restrictions.

## 15.5 Optional external synchronisation

Approved potential integrations:

- Google Contacts.
- Apple Contacts.
- Microsoft Outlook Contacts.
- Supported Android device contacts.
- Other supported contact-management systems.

Synchronisation must remain optional.

## 15.6 Synchronisation rules

- Users explicitly choose which owned contacts to import or synchronise.
- Synchronisation must respect contact ownership.
- Private fields must not become shared automatically.
- Protected information must never be silently overwritten.
- Conflicting changes must be surfaced for review.
- Synchronisation history must be maintained.
- Users must be able to pause or revoke integrations.
- External deletion must not automatically delete protected family records.
- Imported records must undergo validation and duplicate detection.

FamilyOS remains authoritative for its internal ownership, permission and historical-record rules.

---

# 16. Contact Activity and Maintenance

## 16.1 Purpose

Prevent important contact information from becoming outdated.

## 16.2 Functional requirements

- Last verified date.
- Contact review reminders.
- Outdated contact notifications.
- Missing information warnings.
- Duplicate review queues.
- Contact correction requests.
- Contact update history.
- Inactive contact archiving.
- Custom maintenance schedules.

## 16.3 Review schedules

Owners should be able to configure contact review schedules.

Examples:

- Family-owned contacts reviewed every six months.
- Business suppliers reviewed annually.
- Emergency contacts reviewed periodically.
- Critical professional contacts reviewed according to operational requirements.

Schedules must be configurable.

## 16.4 Contact instructions

Support notes such as:

- Call before visiting.
- Contact through the office.
- Do not call outside working hours.
- Use a particular email address for business matters.
- Contact a designated representative first.

Instructions should have source attribution and appropriate visibility.

## 16.5 Contact introduction history

Support recording:

- Who introduced two people.
- When the introduction occurred.
- The context of the introduction.
- Relevant event or organisation.
- Supporting notes.

This should integrate with Department 3's relationship history.

---

# 17. Additional Contact Capabilities

## 17.1 Contact availability

Support optional preferred contact times, working hours and known unavailability.

## 17.2 Contact documents

Allow authorised users to reference or attach relevant materials, including:

- Business cards.
- Professional profiles.
- Official correspondence.
- Service agreements.
- Contact authorisation documents.

Documents should follow the Documents and Records department's storage and permission rules.

## 17.3 Contact deactivation

A contact can be marked inactive without deleting its global identity or historical records.

Examples:

- A person changes jobs.
- A business closes.
- An organisation changes representatives.
- A contact detail becomes obsolete.
- A professional engagement ends.

## 17.4 Organisation representative history

For organisations, preserve:

- Current representatives.
- Former representatives.
- Appointment dates.
- Departure dates.
- Associated contact details.
- Source and verification history.

Changes must not silently overwrite historical representatives.

---

# 18. Cross-Department Integrations

| Department | Integration |
|---|---|
| 02. Family and Members Management | Reuse global person identities and member information. |
| 03. Relationships and Social Connections | Link contacts to personal, family and organisational relationships. |
| 05. Estate and Property Management | Supply contractors, agents, tenants and property contacts. |
| 06. Business Management | Supply customers, suppliers, partners and representatives. |
| 07. Family Finance and Accounting | Reference financial institutions, advisers and authorised contacts. |
| 08. Calendar and Events | Reference attendees, organisers and event contacts. |
| 09. Tasks and Responsibilities | Support contact-related follow-ups and responsibilities. |
| 10. Communications and Messaging | Reference recipients and communication channels. |
| 11. Documents and Records | Link contact-related documents and correspondence. |
| 14. Governance, Administration and Succession | Reference witnesses, representatives and designated successors. |
| 15. Family Welfare and Emergency Management | Supply authorised emergency contact information. |
| 19. Analytics and Reporting | Generate permission-aware contact reports. |

## 18.1 Integration principles

- Department 4 owns contact information.
- Department 2 owns registered family person identities.
- Department 3 owns relationship records.
- Other departments reference contact information rather than creating unnecessary duplicates.
- Cross-department references must not bypass permissions.
- Historical information must remain consistent when referenced entities change.
- Each department remains responsible for its domain-specific business rules.

---

# 19. Notifications and Activity Management

The department should integrate with universal notifications and activity timelines.

Supported notifications include:

- Contact verification requests.
- Contact update requests.
- Outdated contact information.
- Upcoming contact reviews.
- Duplicate identity review requests.
- Representative authority reviews.
- Synchronisation conflicts.
- Synchronisation failures.
- Contact import errors.
- Emergency contact review reminders.

Notifications must not disclose restricted contact details to unauthorised recipients.

---

# 20. Reporting and Analytics

Support permission-aware reporting for individuals, families and organisations.

Suggested reports:

- Total contacts by ownership.
- Contacts by category.
- Active and inactive contacts.
- Verified and unverified contact details.
- Outdated contact information.
- Emergency contact directory.
- Contact information review status.
- Business contact directory.
- Institutional contact directory.
- Contact group summaries.
- Duplicate identity review queue.
- Synchronisation status.
- Contact maintenance activity.

Reports must respect underlying record and field-level permissions.

Sensitive information must not appear in reports unless the requesting user has explicit access.

---

# 21. Non-Functional Requirements

## 21.1 Security

- Backend-enforced authorisation.
- Resource-level permissions.
- Field-level visibility.
- Least-privilege access.
- Secure authentication.
- Secure external integration credentials.
- Audit logging.
- Restricted contact exports.
- Protection against unauthorised data enumeration.

## 21.2 Privacy

- Private personal contacts by default.
- Explicit sharing.
- Restricted family contact fields.
- Data minimisation for external people.
- Controlled synchronisation.
- Appropriate retention and deletion.
- No automatic communication surveillance.

## 21.3 Reliability

- Contact history preservation.
- Reliable identity references.
- Consistent ownership.
- Auditable identity merging.
- Synchronisation conflict handling.
- Backup and recovery support.

## 21.4 Usability

- Fast contact search.
- Clear ownership indicators.
- Clear privacy indicators.
- Accessible contact profiles.
- Responsive web and mobile experiences.
- Simple import and export workflows.

## 21.5 Extensibility

- Custom contact categories.
- Custom communication channels.
- Custom address categories.
- Custom collections.
- Additional synchronisation providers.
- Extensible metadata.
- Defined cross-department interfaces.

---

# 22. Recommended Functional Priorities

These are recommendations for eventual implementation planning.

## Essential

- Global external contact identities.
- Integration with Department 2 person identities.
- Hybrid ownership model.
- Personal contact profiles.
- Family-owned contact profiles.
- Business and institutional contacts.
- Contact details and communication channels.
- Address management.
- Basic family-wide contact visibility.
- Sensitive-field permissions.
- Duplicate detection.
- Verification and historical information.
- Contact search.
- Contact collections.
- Emergency contact designations.
- Sharing and delegated access.
- Audit history.

## High priority

- Advanced contact categorisation.
- Contact maintenance reminders.
- Introduction history.
- Organisation representative history.
- Contact import and export.
- Contact correction workflows.
- Advanced duplicate review.
- Emergency contact integration.
- Contact document references.
- Synchronisation conflict management.

## Medium priority

- Google Contacts synchronisation.
- Apple Contacts synchronisation.
- Outlook synchronisation.
- Device contact synchronisation.
- Advanced contact analytics.
- Advanced collection management.
- Automated review scheduling.
- Advanced integration capabilities.

These priorities should be revisited when the entire FamilyOS feature catalogue is complete.

---

# 23. Explicitly Excluded or Restricted Capabilities

The following are not approved as unrestricted ordinary functionality:

1. Automatic access to another person's private contacts.
2. Automatic exposure of residential addresses.
3. Automatic sharing of private telephone numbers.
4. Automatic merging of contact identities based solely on similarity.
5. Silent overwriting of protected contact information.
6. Automatic deletion of family records following external synchronisation deletion.
7. Automatic access to another family's private contact records.
8. Automatic access to confidential business contact information through family membership.
9. Treating emergency contact designation as legal decision-making authority.
10. Treating global identity as permission to access every associated contact record.
11. Automatic monitoring of calls, emails, messages or location.
12. Unrestricted export of contact information.

Any future proposal to introduce these capabilities requires separate product, privacy and security review.

---

# 24. Important Unresolved Design Details for Later Architecture

The product-level requirements are consolidated. The following implementation details may be specified during the wider architecture and security-design phase:

- Exact global contact identity and organisation identity data structures.
- Linking external identities to Department 2 person identities.
- Contact ownership and permission matrices.
- Detailed field-level privacy classifications.
- Identity matching algorithms.
- Identity merge and reversal procedures.
- External synchronisation conflict-resolution rules.
- Provider-specific integration permissions.
- Data retention schedules.
- Emergency contact access policies.
- Contact verification workflows.
- Import and export validation rules.
- Audit event schemas.
- External-person privacy and correction procedures.

These details must remain consistent with the platform-wide identity, security and privacy architecture.

---

# 25. Final Approved Department Structure

1. Contact Profiles.
2. Phone Numbers and Communication Channels.
3. Physical Addresses and Locations.
4. Contact Categories and Classification.
5. Contact Ownership and Privacy.
6. Contact Verification and History.
7. Emergency and Important Contacts.
8. Contact Groups and Collections.
9. Contact Search and Discovery.
10. Contact Sharing and Delegated Access.
11. Contact Import, Export and Synchronisation.
12. Contact Activity and Maintenance.

---

# 26. Approval and Scope Status

**Department:** Contacts Directory  
**Specification:** Version 1.0  
**Status:** Consolidated and approved for product-definition purposes.

This document captures the approved global identity model, hybrid ownership model, family visibility rules, contact management capabilities, emergency contact requirements, privacy controls, external synchronisation and cross-department integrations.

Approval does not independently authorise implementation.

The department must be reviewed alongside the wider FamilyOS catalogue to identify shared functionality, overlapping responsibilities, permission dependencies and integration boundaries.

**End of Department 4 Specification.**