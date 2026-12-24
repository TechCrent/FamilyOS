# FamilyOS
## Department 3: Relationships and Social Connections

**Specification Version:** 1.0  
**Date:** 1 November 2026  
**Status:** Consolidated and approved for product-definition purposes  
**Department:** 02 of FamilyOS

---

# 1. Department Overview

## 1.1 Purpose

The Relationships and Social Connections department manages the personal, social, professional, institutional and organisational relationships surrounding individual family members and the family as a collective entity.

It provides a structured way to preserve and maintain important connections, understand relationship histories, record interactions, manage entrusted responsibilities and ensure continuity when important individuals become unavailable.

The department extends beyond formal family relationships. It should support the recording and management of relationships with:

- Friends and acquaintances.
- Childhood friends and long-standing associates.
- Business partners and professional contacts.
- Lawyers, accountants, consultants and other advisers.
- Teachers, mentors and former colleagues.
- Religious and community leaders.
- Traditional authorities.
- Connected families.
- Schools, universities and other institutions.
- Government agencies and public institutions.
- NGOs, foundations and associations.
- Other individuals and organisations relevant to family affairs.

The department is not intended to become a surveillance system, a public directory of private relationships or a mechanism for ranking people's trustworthiness.

Its purpose is to preserve useful relationship information while respecting the privacy and autonomy of individuals.

## 1.2 Core objectives

1. Preserve important personal and collective relationships.
2. Provide a structured relationship directory beyond the formal family tree.
3. Maintain relationship histories and manually recorded interactions.
4. Support family, professional, institutional and business networks.
5. Record specific responsibilities entrusted to external individuals.
6. Provide relationship visualisation and connection discovery.
7. Support continuity through explicitly designated relationship handovers.
8. Protect private and sensitive relationship information.
9. Integrate relationship information with other FamilyOS departments.
10. Prevent the loss of important connections when family members die, become incapacitated or are otherwise unavailable.

---

# 2. Foundational Decisions and Principles

The following decisions are approved requirements.

| Area | Approved decision |
|---|---|
| Personal relationship ownership | Each individual's personal relationships are private by default and owned by that individual. |
| Personal relationship creation | Only the individual concerned may create their personal relationship records, subject to authorised representation. |
| Collective family relationships | Managed by authorised family representatives. |
| Business relationships | Managed by authorised representatives of the relevant business. |
| Institutional relationships | Managed by authorised representatives of the relevant family or organisation. |
| Relationship sharing | Individuals may share selected records with selected people. |
| Interaction logging | Manual logging only. |
| Trusted relationships | Must have specific responsibilities, defined scope, authorisation and expiry where applicable. |
| Sensitive relationship records | Accessible only to explicitly authorised individuals. |
| Administrative access | Family administrators do not automatically receive access to private personal or sensitive relationship records. |
| Relationship handover | Only explicitly designated relationships and information are released through authorised handover procedures. |
| Relationship visualisation | Support visual maps for individuals, families and organisations. |
| Representative management | Explicitly authorised representatives may manage records for individuals unable to manage their own records. |

## 2.1 General design principles

- Privacy by default.
- Explicit ownership of every relationship record.
- Least-privilege access.
- Resource-level permissions.
- Separation of personal, family and organisational information.
- Manual rather than automatic interaction tracking.
- Transparent and auditable delegation.
- Accurate historical preservation.
- Clear distinction between recorded facts, reported information and derived connections.
- No automatic inference of trust, endorsement, authority or influence.
- No unrestricted access simply because someone holds a family administrative role.

---

# 3. Department Structure

The department consists of the following twelve functional components.

1. Personal Relationships.
2. Family Social Networks.
3. Professional and Business Networks.
4. Institutional and Community Relationships.
5. Trusted Relationships and Delegated Responsibilities.
6. Relationship History.
7. Interaction and Engagement History.
8. Relationship Maintenance and Reminders.
9. Sensitive Relationship Records.
10. Relationship Mapping and Intelligence.
11. Relationship Handover and Continuity.
12. Relationship Administration and Data Management.

These components should operate as a unified department while retaining distinct ownership, permission and workflow boundaries.

---

# 4. Relationship Ownership and Entity Model

## 4.1 Supported relationship entities

The department must support relationships involving:

- Person to person.
- Person to organisation.
- Family group to family group.
- Family group to institution.
- Individual to family group.
- Organisation to organisation.
- Business to person.
- Business to organisation.

The connected entity should reference the appropriate global person identity or organisational record where available.

## 4.2 Ownership categories

Every relationship record must have an explicit ownership category.

### A. Personal relationships

Owned by an individual.

Examples:

- Personal friends.
- Childhood friends.
- Mentors.
- Personal advisers.
- Professional acquaintances.
- Social connections.
- Personal business associates.

Only the individual concerned may create their personal relationship records unless an explicitly authorised representative is acting within an approved scope.

Personal records are private by default.

### B. Collective family relationships

Owned by the family group.

Examples:

- Long-standing family friends.
- Connected families.
- Community relationships maintained by the family.
- Traditional family connections.
- Collective social and institutional relationships.

These records are created and managed by authorised family representatives.

A personal relationship must not be misclassified as a collective family relationship merely to bypass the owner's privacy.

### C. Business and organisational relationships

Owned by the relevant business or organisation.

Examples:

- Suppliers.
- Customers.
- Business partners.
- Consultants.
- Corporate advisers.
- Institutional partners.
- Employees and representatives, where relevant.

These records are managed by authorised representatives of the relevant organisation.

An individual's personal relationship with someone must remain distinct from the business's relationship with that person.

### D. Institutional relationships

Owned by the relevant family group or organisation.

Examples:

- Relationships with schools.
- Universities.
- Religious institutions.
- Government agencies.
- Community organisations.
- Professional associations.
- NGOs and foundations.

Authorised representatives of the relevant family or organisation manage these records.

### E. Trusted responsibilities

Represent specific duties entrusted to an individual or organisation.

These are responsibility records rather than ordinary relationship labels.

Examples:

- Holding keys for a particular property.
- Supervising a specified property.
- Safeguarding documents.
- Representing the family at a specified meeting.
- Acting as an emergency contact.
- Collecting specified documents.
- Coordinating a family event.

The existence of a personal relationship does not automatically create a trusted responsibility, and a trusted responsibility does not establish personal friendship or trustworthiness.

## 4.3 Relationship record structure

Each relationship should support:

- Unique relationship identifier.
- Ownership category.
- Owner entity.
- Connected entities.
- Associated family members.
- Relationship category and type.
- Description and context.
- Relationship origin.
- Start date.
- End date.
- Current status.
- Importance or significance.
- Source attribution.
- Verification status.
- Responsible manager, where applicable.
- Sharing permissions.
- Supporting documents.
- Relevant interactions.
- Related events, tasks and organisations.
- Handover designation.
- Creation and modification history.

One person may have multiple distinct relationship records with the same entity.

For example, an individual may simultaneously have a personal friendship, business relationship and professional advisory relationship with the same person. Ending one relationship must not automatically terminate the others.

---

# 5. Personal Relationships

## 5.1 Purpose

Maintain an individual's personal and professional network independently of the collective family directory.

## 5.2 Functional requirements

An individual should be able to:

- Add personal relationships.
- Categorise relationships.
- Describe how the relationship originated.
- Record when the relationship began.
- Record relationship milestones.
- Maintain private notes.
- Link relationships to global person identities.
- Link relationships to organisations.
- Record interactions.
- Set reminders.
- Share selected relationship records.
- Designate relationships for handover.
- Archive former relationships.
- Correct inaccurate information.

## 5.3 Relationship categories

Suggested built-in categories include:

- Friend.
- Childhood friend.
- Acquaintance.
- Mentor.
- Mentee.
- Adviser.
- Professional associate.
- Former colleague.
- Business associate.
- Neighbour.
- Community connection.
- Religious connection.
- Social connection.
- Other custom relationship.

Users should be able to create additional categories without modifying the core system.

## 5.4 Privacy

Personal relationships are private by default.

An individual can share selected records with specific people or authorised family roles.

Sharing one relationship must not expose the individual's entire network.

---

# 6. Family Social Networks

## 6.1 Purpose

Maintain relationships belonging to the family collectively rather than to individual members.

## 6.2 Functional requirements

Authorised family representatives should be able to:

- Create collective family relationship records.
- Record connected families and individuals.
- Identify the family members involved.
- Maintain a history of collective relationships.
- Record family interactions and engagements.
- Link relationships to family events.
- Maintain important family connections.
- Identify responsible representatives.
- Record relationship milestones.
- Create follow-up tasks.
- Share appropriate information with family members.

## 6.3 Connected family records

The system should support relationships between separate family groups.

A connected family record may contain:

- Family group identity.
- Description.
- Known representatives.
- Associated individuals.
- Nature of the connection.
- Historical background.
- Important events.
- Interaction history.
- Supporting documents.
- Relevant contact references.

Membership in one family group must not grant access to the private records of another family group.

---

# 7. Professional and Business Networks

## 7.1 Purpose

Maintain professional, commercial and advisory relationships associated with individuals, family groups and businesses.

## 7.2 Supported relationship types

- Business partners.
- Suppliers.
- Customers.
- Contractors.
- Investors.
- Consultants.
- Legal advisers.
- Financial advisers.
- Accountants.
- Architects and engineers.
- Property professionals.
- Professional mentors.
- Former colleagues.
- Institutional partners.

## 7.3 Functional requirements

- Record professional and commercial relationships.
- Associate relationships with individuals and organisations.
- Record the nature of the engagement.
- Maintain relevant business history.
- Record meetings and consultations.
- Link relationships to businesses and properties.
- Attach contracts and correspondence references.
- Record follow-up requirements.
- Track active and former professional relationships.
- Preserve representative history.
- Support relationship handover where designated.

Business-owned relationships must follow business permissions, not the personal permissions of the employee who created them.

---

# 8. Institutional and Community Relationships

## 8.1 Supported institution categories

- Schools and universities.
- Religious institutions.
- Community associations.
- Traditional authorities.
- Professional associations.
- Government agencies.
- Financial institutions.
- Hospitals and healthcare institutions.
- NGOs and foundations.
- Clubs and social organisations.
- Charitable organisations.
- Other public or private institutions.

## 8.2 Institution profiles

An institutional record should support:

- Institution name.
- Institution type.
- Description.
- Physical location.
- Contact references.
- Website.
- Associated family group.
- Associated individuals.
- Representatives.
- Nature of the relationship.
- Relationship history.
- Important dates.
- Meetings and engagements.
- Agreements.
- Supporting documents.
- Follow-up activities.

Representatives should be linked to global person identities where possible.

Changes in institutional representatives must be historically preserved rather than overwriting previous representatives.

---

# 9. Trusted Relationships and Delegated Responsibilities

## 9.1 Purpose

Record specific responsibilities entrusted to individuals or organisations.

This is an operational authorisation system, not a generic trust-rating system.

## 9.2 Responsibility categories

- Property access.
- Property supervision.
- Key custody.
- Document custody.
- Physical record safeguarding.
- Emergency assistance.
- Emergency contact responsibilities.
- Family representation.
- Business representation.
- Witness responsibilities.
- Collection and delivery of specified items.
- Confidential instruction handling.
- Event coordination.
- Other custom responsibilities.

## 9.3 Responsibility record

Each responsibility should support:

- Unique responsibility ID.
- Responsible person or organisation.
- Granting authority.
- Responsibility category.
- Exact scope.
- Associated property, business, event or entity.
- Start date.
- Expiry date.
- Applicable conditions.
- Authorisation evidence.
- Recipient acknowledgement.
- Current status.
- Review schedule.
- Delegation permissions.
- Supporting documents.
- Completion notes.
- Incident reports.
- Audit history.

## 9.4 Responsibility lifecycle

Suggested lifecycle:

1. Proposed.
2. Authorisation pending.
3. Authorised.
4. Accepted or acknowledged, where required.
5. Active.
6. Under review.
7. Renewed, reassigned, completed or revoked.
8. Expired.
9. Archived.

## 9.5 Operational capabilities

- Responsibility acceptance.
- Renewal.
- Expiry notifications.
- Revocation.
- Reassignment.
- Delegation where explicitly permitted.
- Multiple responsible people.
- Supporting documentation.
- Completion evidence.
- Incident reporting.
- Responsibility history.

Recording a responsibility does not automatically confer legal authority.

For example, permission to represent the family in a property-related meeting does not replace a legally valid power of attorney or other required authorisation.

The platform must distinguish its internal operational records from legal authority.

---

# 10. Relationship History

## 10.1 Purpose

Preserve the history and evolution of relationships without losing important historical information.

## 10.2 Historical information

The system should maintain:

- Relationship creation date.
- Origin of the relationship.
- Start and end dates.
- Changes in relationship type.
- Changes in status.
- Significant milestones.
- Historical notes.
- Important interactions.
- Disputes and resolutions.
- Former relationships.
- Re-established relationships.
- Source attribution.
- Changes in permissions.
- Changes in responsible representatives.

## 10.3 Relationship statuses

Suggested statuses:

- Active.
- Inactive.
- Former.
- Suspended.
- Deceased, where applicable to a person entity.
- Unknown.
- Archived.

The system must distinguish a relationship's status from the status of the connected person or organisation.

## 10.4 Historical preservation

Ending a relationship should not automatically delete its history.

A former relationship may be re-established, but its previous history should remain intact.

Changes should be recorded with timestamps and the identity of the person making them.

---

# 11. Interaction and Engagement History

## 11.1 Purpose

Provide a structured manual record of interactions between individuals, families and organisations.

## 11.2 Approved tracking approach

Interaction logging is manual only.

The department must not automatically monitor communications or activities.

It must not automatically read messages, record calls, monitor emails, track locations or inspect social-media activity.

## 11.3 Interaction categories

- Phone calls.
- Messages.
- Emails.
- Letters.
- Meetings.
- Visits.
- Business engagements.
- Professional consultations.
- Family engagements.
- Social engagements.
- Gifts and acknowledgements.
- Other custom interactions.

## 11.4 Interaction record

Each interaction should support:

- Unique interaction ID.
- Title.
- Participants.
- Related relationship.
- Related person or organisation.
- Date and time.
- Interaction type.
- Location or communication channel.
- Purpose.
- Agenda, where relevant.
- Summary.
- Outcome.
- Follow-up requirements.
- Related tasks.
- Related events.
- Related properties or businesses.
- Attachments.
- Contributor.
- Visibility and permissions.
- Creation and modification history.

## 11.5 Interaction capabilities

- Relationship-specific timelines.
- Individual interaction timelines.
- Organisation interaction timelines.
- Search and filtering.
- Private notes.
- Shared summaries.
- Follow-up task creation.
- Document attachments.
- Links to other departments.
- Correction history.

A private note must not automatically become visible merely because the general interaction summary is shared.

A lack of logged interactions must not be interpreted as evidence that a relationship has deteriorated.

---

# 12. Relationship Maintenance and Reminders

## 12.1 Purpose

Help individuals and authorised representatives maintain important relationships.

## 12.2 Supported reminders

- Follow-up reminders.
- Scheduled calls.
- Planned visits.
- Meetings.
- Important birthdays.
- Anniversaries.
- Important relationship dates.
- Recurring engagements.
- Custom reminders.

## 12.3 Functional requirements

- Set one-time reminders.
- Set recurring reminders.
- Associate reminders with relationships.
- Assign reminders to individuals.
- Create follow-up tasks.
- Track completed and overdue reminders.
- Configure notification preferences.
- Review upcoming engagements.
- Maintain reminder history.

Personal reminders remain private unless explicitly shared.

Family-owned reminders should follow family permissions.

Organisational reminders should follow the permissions of the relevant organisation.

---

# 13. Sensitive Relationship Records

## 13.1 Purpose

Provide a controlled environment for recording sensitive relationship matters requiring restricted access.

## 13.2 Examples

- Business disputes.
- Conflicts of interest.
- Financial disagreements.
- Formal complaints.
- Documented misconduct.
- Safety concerns.
- Unresolved personal disputes.
- Legal conflicts.
- Other sensitive relationship matters.

## 13.3 Record structure

Sensitive records should support:

- Record identifier.
- Subject.
- Associated individuals and organisations.
- Record category.
- Description.
- Date of incident or matter.
- Date recorded.
- Creator.
- Explicit authorised access list.
- Assigned reviewers.
- Supporting evidence.
- Source attribution.
- Review history.
- Dispute and correction history.
- Resolution notes.
- Retention requirements.
- Access history.

## 13.4 Information classification

The system should distinguish:

- Firsthand observations.
- Information reported by another person.
- Documentary evidence.
- Official findings.
- Unverified allegations.
- Disputed claims.

The platform must not present allegations as established facts.

## 13.5 Record statuses

Suggested statuses:

- Draft.
- Submitted.
- Under review.
- Confirmed.
- Disputed.
- Resolved.
- Archived.

These statuses describe the handling of the record, not a permanent judgement about the person concerned.

## 13.6 Security requirements

- Explicit individual access grants.
- Separate viewing, editing, reviewing and export permissions.
- No automatic access through family administration.
- No unrestricted ordinary family search visibility.
- Restricted supporting evidence.
- Revocable access.
- Access logging.
- Modification history.
- Controlled exports.
- Separate succession-release procedures.

The platform must not create public blacklists, trustworthiness scores or automated character assessments.

## 13.7 External-person privacy

People recorded in this department may not be members of FamilyOS.

The system should therefore support:

- Limited external-person profiles.
- Data minimisation.
- Source and purpose attribution.
- Restricted visibility.
- Correction mechanisms.
- Appropriate retention and deletion policies.

Recording information about an external person does not automatically grant permission to distribute it.

---

# 14. Relationship Mapping and Intelligence

## 14.1 Purpose

Provide visual representations of social, professional, family and institutional connections.

The approved scope includes three principal map types.

### A. Individual relationship maps

Show an individual's permitted connections.

Examples:

- Friends.
- Professional associates.
- Mentors.
- Advisers.
- Business partners.
- Organisations.
- Institutions.

### B. Family relationship maps

Show collective family connections.

Examples:

- Connected families.
- Family friends.
- Community connections.
- Institutional relationships.
- Collective representatives.

### C. Organisation relationship maps

Show an organisation's network.

Examples:

- Business partners.
- Suppliers.
- Customers.
- Employees and representatives.
- Professional advisers.
- Institutions.
- Other organisations.

## 14.2 Map functionality

- Interactive nodes and connections.
- Search within the network.
- Filter by relationship category.
- Filter by relationship status.
- Filter by associated family member.
- Filter by organisation.
- Navigate between connected entities.
- View permitted relationship details.
- Discover mutual connections.
- Discover connection paths.
- Display relationship source and verification status.
- Historical network views.
- Hide restricted connections.
- Export authorised network views.

## 14.3 Connection classification

Visualisations must distinguish:

- Directly recorded relationships.
- Derived relationships.
- Reported relationships.
- Verified relationships.
- Historical relationships.

A derived connection must not overwrite an explicitly recorded relationship.

A connection does not imply endorsement, trust, influence, legal authority or approval.

## 14.4 Visualisation security

The graph must apply the same access-control rules as the underlying records.

A user must not discover a private relationship through:

- A mutual-connection result.
- A network graph.
- Search suggestions.
- Connection-path discovery.
- Statistics or network summaries.
- Exported maps.

Restricted connections should be excluded from results for unauthorised users rather than merely hidden visually.

---

# 15. Relationship Handover and Continuity

## 15.1 Purpose

Preserve designated relationships when an individual dies, becomes incapacitated or is otherwise unavailable.

This component integrates with Governance, Administration and Succession.

## 15.2 Approved handover principle

Only relationships explicitly designated for handover may be released.

Neither family administration nor succession authority should automatically grant access to an individual's entire personal relationship network.

## 15.3 Handover designation

An individual should be able to designate:

- Specific relationships.
- Specific recipients.
- Information to be released.
- Applicable release conditions.
- Supporting instructions.
- Effective dates.
- Expiry conditions.
- Replacement recipients.
- Related responsibilities.

## 15.4 Handover information packages

The owner may designate different portions of a relationship record for release:

- Basic identity and contact information.
- Relationship context.
- Relevant relationship history.
- Selected interaction summaries.
- Outstanding follow-up actions.
- Supporting documents.
- Trusted responsibilities.
- Institutional connections.
- Instructions for maintaining the relationship.

The system must support partial information release.

For example, an individual may designate a person's contact details and business relationship history for a successor without releasing private personal observations or unrelated sensitive information.

## 15.5 Release conditions

Possible release conditions include:

- Verified death.
- Verified incapacity.
- Another explicitly configured and authorised condition.

Temporary unavailability must not automatically trigger permanent handover.

Death, incapacity and temporary unavailability must have separate procedures.

## 15.6 Handover process

1. A qualifying event is reported.
2. The event is verified using the approved succession process.
3. The designated release conditions are evaluated.
4. The recipient's authority is confirmed.
5. Only designated information is released.
6. Access and release actions are logged.
7. Relevant recipients are notified.
8. Outstanding designated responsibilities are reviewed.

## 15.7 Handover dashboard

Authorised users should be able to view:

- Relationships designated for handover.
- Designated recipients.
- Relationships without designated recipients.
- Active trusted responsibilities.
- Expiring responsibilities.
- Pending handover instructions.
- Completed handovers.

The dashboard must only be accessible to the appropriate owner and authorised governance personnel.

## 15.8 Privacy preservation

- Undesignated relationships remain restricted.
- Sensitive relationship records are not automatically released.
- Previously shared relationships retain their existing permissions unless an authorised change occurs.
- Successors receive only designated information.
- All exceptional access and release actions are audited.

---

# 16. Relationship Administration and Data Management

## 16.1 Relationship directory

Provide searchable and filterable directories for:

- Personal relationships.
- Family relationships.
- Business relationships.
- Institutional relationships.
- Trusted responsibilities.
- Former relationships.
- Sensitive records, for authorised users only.

## 16.2 Search and filtering

Support filters such as:

- Name.
- Relationship category.
- Ownership category.
- Associated individual.
- Family group.
- Organisation.
- Relationship status.
- Location.
- Date range.
- Importance.
- Verification status.
- Responsible representative.

All search results must respect record-level permissions.

## 16.3 Duplicate management

The department should detect potential duplicate relationship records and connected entities.

It should support:

- Potential duplicate identification.
- Manual review.
- Relationship correction.
- Authorised merging where appropriate.
- Preservation of relationship history.
- Preservation of ownership and permission boundaries.

No automatic merge should occur solely because two records have similar names or contact information.

## 16.4 Data import and export

Support authorised import and export of:

- Relationship records.
- Organisation connections.
- Interaction histories.
- Trusted responsibilities.
- Relationship metadata.
- Relationship maps.

Import processes should include validation, duplicate detection and error reporting.

Exports must respect the user's permissions and sensitive-record restrictions.

## 16.5 Archiving

Former relationships and completed responsibilities should be archivable.

Archiving must not silently remove the historical information required by authorised users.

Retention and deletion should follow the platform's broader records-management and privacy policies.

---

# 17. Representative and Delegated Management

## 17.1 Purpose

Allow an appropriately authorised representative to manage relationship records for an individual who cannot manage their own records.

This is particularly relevant for:

- Children.
- Individuals without application accounts.
- Older relatives who cannot reasonably use the platform.
- Individuals with relevant disabilities or limitations.
- Individuals who are incapacitated.
- Other individuals requiring assistance.

## 17.2 Approved principle

Explicitly authorised representatives may manage records on behalf of such individuals.

Representation must not create unrestricted access to the individual's private information.

This representative-authority record is the platform's shared `DelegatedAuthority` primitive (see `specs/platform-delegated-authority-and-emergency-access.md`), scoped to D03 relationship records rather than a D03-specific model. Revoking the underlying delegation revokes this scope along with any other department's scope granted under the same delegation.

## 17.3 Representative authority record

Each representative appointment should support:

- Represented individual.
- Representative identity.
- Granting authority.
- Reason for representation.
- Scope of authority.
- Permitted actions.
- Restricted actions.
- Supporting evidence.
- Approval status.
- Start date.
- Expiry or review date.
- Revocation status.
- Delegation permissions.
- Audit history.

## 17.4 Permitted actions

Depending on the granted scope, a representative may be authorised to:

- Create specified relationship records.
- Correct relationship information.
- Maintain relationship details.
- Record interactions.
- Manage reminders.
- Share designated information.
- Manage designated responsibilities.
- Prepare handover instructions where specifically authorised.

## 17.5 Restrictions

- Representation does not automatically confer access to every private record.
- A representative cannot exceed the documented authority.
- Sensitive relationship access requires separate explicit authorisation.
- Representatives cannot silently replace the represented individual's ownership.
- Representative actions must be attributed to the representative.
- Authority must be reviewable and revocable.
- Where legal guardianship or formal legal authority is required, the platform must support evidence of that authority.

The system should distinguish legal representation from informal assistance and internal family delegation.

---

# 18. Permission and Privacy Architecture

## 18.1 General permission principles

The department must use the platform-wide authorisation architecture:

- Role-based access control (RBAC).
- Attribute-based access control (ABAC).
- Resource-level permissions.
- Explicit sharing grants.
- Field-level visibility where necessary.
- Backend-side authorisation.
- Audit logging.

Frontend visibility alone must never be treated as a security boundary.

## 18.2 Permission dimensions

Access decisions should consider:

- User identity.
- Family membership.
- Relationship ownership.
- Organisation membership.
- Granted representative authority.
- Assigned responsibility.
- Record sensitivity.
- Explicit sharing permissions.
- Requested action.
- Applicable release conditions.

## 18.3 Permission examples

| User | Personal relationship | Collective family relationship | Business relationship |
|---|---|---|---|
| Record owner | Full permitted control | Subject to family role | Subject to business role |
| Other family member | Only if shared | According to family permissions | Only if authorised |
| Family administrator | No automatic access | According to assigned authority | No automatic access |
| Business representative | No automatic access | No automatic access | According to business permissions |
| Designated successor | Only designated released information | According to succession authority | Only designated released information |
| Explicitly appointed representative | Only within granted scope | Only within granted scope | Only within granted scope |

## 18.4 Auditing

Audit events should include:

- Relationship creation.
- Relationship modification.
- Relationship deletion or archival.
- Permission changes.
- Sharing and revocation.
- Sensitive-record access.
- Representative appointment and revocation.
- Responsibility authorisation.
- Handover designation.
- Handover release.
- Export.
- Administrative intervention.

Audit records should identify the actor, affected resource, action, timestamp and relevant authorisation context.

---

# 19. Cross-Department Integrations

Department 3 must integrate with other FamilyOS departments through defined interfaces.

| Department | Integration |
|---|---|
| 02. Family and Members Management | Global person identities, family memberships and family groups. |
| 04. Contacts Directory | Contact details and communication references without creating a duplicate contact database. |
| 05. Estate and Property Management | Property agents, contractors, tenants, supervisors and related contacts. |
| 06. Business Management | Business partners, suppliers, customers, advisers and representatives. |
| 08. Calendar and Events | Meetings, visits, birthdays, anniversaries and engagements. |
| 09. Tasks and Responsibilities | Relationship follow-ups, delegated responsibilities and reminders. |
| 10. Communications and Messaging | Relevant conversations and shared communication references, subject to privacy. |
| 11. Documents and Records | Agreements, correspondence, supporting evidence and relationship documents. |
| 12. Vault and Secrets Management | Designated confidential instructions and authorised handover material. |
| 14. Governance, Administration and Succession | Representation authority, witnesses, succession procedures and relationship handover. |
| 15. Family Welfare and Emergency Management | Emergency contacts and support networks. |
| 19. Analytics and Reporting | Permission-aware relationship and engagement reports. |

## 19.1 Integration principles

- Do not duplicate global person identities.
- Reuse the Contacts Directory for actual contact details.
- Maintain separate ownership for personal, family and organisational relationships.
- Cross-department references must not bypass permissions.
- Changes to a referenced entity should not silently change historical relationship records.
- Each department remains responsible for its own domain-specific rules.

---

# 20. Notifications and Activity Management

The department should integrate with the universal notification and activity systems.

Supported notifications include:

- Upcoming relationship reminders.
- Follow-up deadlines.
- Responsibility acceptance.
- Responsibility expiry.
- Responsibility review.
- Responsibility revocation.
- Assigned interaction follow-ups.
- Representative authority review.
- Handover preparation and completion.
- Relevant approval requests.

Notifications must not disclose sensitive relationship details to unauthorised recipients.

---

# 21. Reporting and Analytics

Provide permission-aware reporting for individuals, families and organisations.

Possible reports include:

- Number of recorded relationships by category.
- Active and former relationships.
- Collective family connections.
- Professional and business networks.
- Institutional relationships.
- Upcoming relationship follow-ups.
- Outstanding trusted responsibilities.
- Expiring responsibilities.
- Designated handover records.
- Relationship history summaries.
- Interaction activity summaries.
- Relationship verification status.

Analytics must not generate automated trustworthiness scores, character assessments or assumptions about relationship quality.

A lack of recorded interactions must not be treated as evidence of a weak relationship.

Sensitive relationship records must be excluded from reports unless the requesting user has explicit access.

---

# 22. Non-Functional Requirements

## 22.1 Security

- Backend-enforced authorisation.
- Least-privilege access.
- Secure session handling.
- MFA/passkey support through the platform authentication system.
- Resource-level permissions.
- Sensitive-record isolation.
- Auditable administrative operations.
- Secure file access.
- Rate limiting.
- Protection against unauthorised data enumeration.

## 22.2 Privacy

- Private-by-default personal relationships.
- Explicit sharing.
- Minimal collection of external-person information.
- Separate sensitive-record controls.
- Controlled data export.
- Appropriate retention and deletion.
- No automatic communications surveillance.

## 22.3 Reliability

- Relationship history preservation.
- Reliable audit logging.
- Transactional updates for critical permission and handover operations.
- Backup and recovery support.
- Consistent cross-department references.

## 22.4 Usability

- Searchable directories.
- Clear ownership indicators.
- Understandable permission controls.
- Interactive network visualisations.
- Accessible interfaces.
- Responsive web and mobile experiences.

## 22.5 Extensibility

- Custom relationship categories.
- Custom responsibility categories.
- Custom institution categories.
- Configurable reminder types.
- Extensible relationship metadata.
- Defined integration boundaries.

---

# 23. Recommended Functional Priorities

These are implementation-planning recommendations, not a decision to begin implementation.

## Essential

- Relationship ownership and categories.
- Personal relationship management.
- Collective family relationship management.
- Business and institutional relationships.
- Global person and organisation references.
- Privacy and sharing controls.
- Manual interaction logging.
- Relationship history.
- Trusted responsibilities.
- Sensitive-record access controls.
- Representative authority.
- Explicit handover designation.
- Audit history.
- Basic relationship directory and search.

## High priority

- Individual relationship maps.
- Family relationship maps.
- Organisation relationship maps.
- Mutual connection discovery.
- Connection-path discovery.
- Relationship reminders.
- Follow-up task integration.
- Responsibility renewal and expiry notifications.
- Handover dashboard.
- Supporting documents.
- Relationship verification and source attribution.
- Historical network views.

## Medium priority

- Advanced network analytics.
- Relationship collections.
- Advanced historical visualisation.
- Advanced reporting.
- Bulk import and export.
- Advanced organisation representative history.
- Advanced relationship intelligence.

These priorities should be revisited when the complete FamilyOS catalogue is available.

---

# 24. Explicitly Excluded or Restricted Capabilities

The following are not approved as ordinary department functionality:

1. Automatic call recording.
2. Automatic message or email monitoring.
3. Automatic location tracking.
4. Automatic social-media monitoring.
5. Automated relationship quality or trustworthiness scores.
6. Public blacklists.
7. Automatic disclosure of private personal relationships to family administrators.
8. Automatic release of all relationships after death or incapacity.
9. Automatic merging of people or relationship records based solely on similarity.
10. Treating internal family responsibility records as substitutes for legal authority.
11. Allowing one family group to access another group's private records through shared connections.
12. Allowing relationship graphs or analytics to expose restricted information.

Any future proposal to introduce these capabilities must undergo a separate product, privacy and security review.

---

# 25. Important Unresolved Design Details for Later Architecture

The department's product-level requirements and operational decisions are consolidated. The following implementation details may be specified during the broader architecture and security-design phase without changing the approved principles:

- Exact database representation of relationship ownership.
- Detailed role and permission matrices.
- Formal delegation and guardianship verification rules.
- Exact relationship and responsibility status transitions.
- Relationship graph storage and query strategy.
- Historical graph reconstruction.
- Data retention schedules.
- Evidence requirements for different representative appointments.
- Handover cryptographic release mechanisms.
- External-person privacy and correction procedures.
- Notification delivery rules.
- Import and export formats.

These details should be resolved consistently with the platform-wide architecture and the law that applies where the family lives.

---

# 26. Final Approved Department Structure

The final Department 3 structure is:

1. Personal Relationships.
2. Family Social Networks.
3. Professional and Business Networks.
4. Institutional and Community Relationships.
5. Trusted Relationships and Delegated Responsibilities.
6. Relationship History.
7. Interaction and Engagement History.
8. Relationship Maintenance and Reminders.
9. Sensitive Relationship Records.
10. Relationship Mapping and Intelligence.
11. Relationship Handover and Continuity.
12. Relationship Administration and Data Management.

Representative and delegated management is a cross-cutting capability that applies wherever an individual is explicitly authorised to act on another person's behalf.

---

# 27. Approval and Scope Status

**Department:** Relationships and Social Connections  
**Specification:** Version 1.0  
**Status:** Consolidated and approved for product-definition purposes.

This document captures the approved ownership model, relationship categories, privacy boundaries, manual interaction approach, trusted responsibilities, sensitive records, visualisation, succession handover and representative-management requirements.

Approval of this specification does not authorise implementation to begin independently of the wider FamilyOS product-definition process.

The department must ultimately be reviewed alongside the other departments to identify overlapping functionality, shared services, permission dependencies and cross-department workflows.

**End of Department 3 Specification.**