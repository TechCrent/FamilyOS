# FamilyOS
## Department 2: Family and Members Management

**Document type:** Functional Feature Specification  
**Status:** Approved  
**Version:** 1.0  
**Date:** 1 November 2026

---

## 1. Purpose

Family and Members Management is the foundational department responsible for maintaining the identities, membership records, family relationships, genealogy, family history and member directory of FamilyOS.

It serves as the authoritative source of individual identities and family membership information used by other departments.

The department must support multiple independent family groups, with individuals able to belong to more than one family group.

## 2. Approved Architectural Decisions

### 2.1 Global Person Identity

- Every individual should have one canonical global person record.
- Each person receives a unique platform-wide identifier.
- A person may belong to multiple family groups.
- Family groups maintain independent membership records.
- A person's membership in one family must not automatically expose information belonging to another family.
- A person does not need an application account to exist in the registry.
- Account deletion or suspension must not automatically delete the person's historical family records.

### 2.2 Family Group Independence

Each family group maintains its own:
- Membership records.
- Family branches.
- Family relationships.
- Administrative roles.
- Permissions.
- Family-specific notes.
- Historical records.
- Archive collections.

### 2.3 Full Genealogy

The platform must support comprehensive genealogy, including historical generations and archival records.

### 2.4 Integrated Family Archive

Family history preservation and archival functionality are integrated into this department.

### 2.5 Evidence and Verification

Supporting evidence is required for selected sensitive records before those records can be marked verified.

### 2.6 Member Contributions

Any active family member can submit new people and corrections. Families can configure whether submissions require approval or become immediately visible.

### 2.7 Archive Access

- Ordinary historical material is accessible to authorised family members by default.
- Sensitive collections have restricted access.
- Contributors can request restrictions on personal photographs, interviews and other materials.
- Legal, identity and confidential documents require restricted access.
- Sensitive access and modifications must be auditable.

---

## 3. Functional Modules

### 3.1 Global Person Identity

Features:
- Unique person identifier generation.
- Identity information management.
- Account association.
- Name variations and historical names.
- Identity matching.
- Duplicate detection.
- Duplicate identity resolution.
- Authorised identity merging.
- Identity correction requests.
- Identity history and audit records.
- Deceased-person records.

Similar names, birth dates or addresses alone must never trigger automatic identity merging.

### 3.2 Family Group Management

Features:
- Family group registration.
- Family profile management.
- Family descriptions and histories.
- Family administrators.
- Multiple administrators.
- Family branches.
- Family-specific settings.
- Family status management.
- Family membership configuration.
- Family group archiving.

### 3.3 Family Membership Management

Features:
- Add existing individuals to family groups.
- Create new person records.
- Invite members.
- Approve or reject membership requests.
- Record membership dates.
- Assign family branches.
- Assign family roles.
- Suspend or deactivate membership.
- Preserve membership history.
- Support temporary and honorary membership.
- Support authorised non-member participation.

Membership states:
- Pending.
- Active.
- Inactive.
- Suspended.
- Deceased.
- Archived.

Family relationships and application permissions must remain separate concepts.

### 3.4 Member Profiles

Profiles may include:
- Legal and preferred names.
- Photographs.
- Date of birth.
- Gender, where relevant.
- Contact information.
- Addresses.
- Place of birth.
- Nationality.
- Occupation.
- Education.
- Biography.
- Family memberships.
- Family relationships.
- Important dates.
- Emergency information.
- Associated documents and records.

Sensitive information must have appropriate access restrictions.

### 3.5 Family Relationships and Genealogy

Supported relationship types:
- Biological relationships.
- Adoptive relationships.
- Step-family relationships.
- Guardianship.
- Legal dependants.
- Marriage and partnerships.
- Former marriages and partnerships.
- Full and half-sibling relationships.
- Extended family relationships.
- Custom relationship types.

Features:
- Maternal and paternal lineage.
- Ancestor and descendant navigation.
- Multiple family branches.
- Historical generations.
- Relationship history.
- Relationship source attribution.
- Relationship corrections.
- Disputed relationships.
- Unknown ancestors.
- Estimated relationships.
- GEDCOM import and export.

Relationship records should support approximate dates, date ranges and unknown dates.

### 3.6 Family Tree Visualisation

Features:
- Interactive family tree.
- Ancestor view.
- Descendant view.
- Pedigree view.
- Branch-specific views.
- Generation navigation.
- Relationship path discovery.
- Search.
- Printable family trees.
- Export capabilities.

Derived relationships must not override explicitly recorded relationship information.

### 3.7 Family Directory

Search and filtering:
- Name.
- Family branch.
- Generation.
- Relationship.
- Household.
- Location.
- Occupation.
- Education.
- Membership status.
- Account status.
- Deceased members.

Views:
- List view.
- Family tree view.
- Branch view.
- Individual profile view.

All results must respect permissions.

### 3.8 Family Life Events and Timelines

Supported events include:
- Birth.
- Naming ceremonies.
- Education milestones.
- Graduation.
- Employment.
- Marriage.
- Divorce.
- Birth of children.
- Relocation.
- Achievements.
- Retirement.
- Significant family contributions.
- Death.

Features:
- Custom event categories.
- Event dates and estimated dates.
- Locations.
- Descriptions.
- Associated people.
- Photographs and documents.
- Contributors.
- Verification status.
- Privacy settings.
- Connections to other departments.

### 3.9 Family Archive and Collections

Archive categories:
- Family photographs.
- Family videos.
- Audio recordings.
- Historical documents.
- Letters.
- Family biographies.
- Family stories.
- Family events.
- Traditions and culture.
- Genealogy evidence.
- Family publications.

Features:
- Upload and organise media.
- Collections and categories.
- Tags.
- Captions and descriptions.
- Historical dates and approximate dates.
- Contributor and source attribution.
- Associate items with people and family branches.
- Associate items with historical events.
- Search.
- Access restrictions.
- Version history where appropriate.
- Physical original location and custodian records.
- Digitisation status.
- Controlled downloads and sharing.

### 3.10 Oral History and Biographies

Features:
- Record and upload interviews.
- Identify interview participants.
- Record interview dates and subjects.
- Audio and video preservation.
- Transcripts.
- Associate stories with individuals.
- Link stories to historical events.
- Family biography creation.
- Corrections and contextual notes.
- Multiple historical accounts.

Conflicting historical accounts should be preserved with their contributors and sources rather than silently replacing one another.

### 3.11 Evidence and Verification Management

Verification statuses:
- Reported.
- Unverified.
- Evidence submitted.
- Under review.
- Verified.
- Disputed.
- Rejected.
- Corrected.

Features:
- Supporting document submission.
- Source attribution.
- Reviewer assignment.
- Approval and rejection.
- Review comments.
- Evidence history.
- Correction history.
- Audit trails.

Selected sensitive records must require supporting evidence for verified status.

Examples include:
- Birth details.
- Marriage details.
- Death details.
- Adoption.
- Legal guardianship.
- Sensitive legal identity records.
- Historical genealogy claims marked verified.

Property ownership claims are handled by Property Management under its own evidence policies.

### 3.12 Family Data Import and Export

Features:
- Person record import.
- Family membership import.
- Family tree import.
- GEDCOM compatibility.
- Family data export.
- Archive metadata export.
- Duplicate detection during imports.
- Import validation.
- Error reporting.
- Permission-aware exports.

---

## 4. Cross-Department Integrations

| Department | Integration |
|---|---|
| Relationships and Social Connections | Links individuals to friends and external associates. |
| Contacts Directory | Associates contact information with individuals. |
| Property Management | Associates individuals with ownership, tenancy and management records. |
| Business Management | Associates individuals with business roles and interests. |
| Finance | Links authorised financial records to individuals. |
| Calendar | Provides birthdays, anniversaries and milestones. |
| Tasks | Assigns responsibilities to individuals. |
| Communications | Provides member identities and family membership context. |
| Documents | Associates documents with individuals and families. |
| Vault | Links designated secrets and emergency instructions to authorised individuals. |
| Governance | Links administrative roles and succession records. |
| Welfare | Provides dependant, guardian and emergency-contact relationships. |
| Education | Associates educational histories with individuals. |
| Analytics | Provides permission-aware family statistics. |

Other departments should reference canonical person records rather than independently creating duplicate people.

---

## 5. Security and Privacy Requirements

1. Global identity does not imply global visibility.
2. Family membership does not automatically grant access to other family groups.
3. Family-specific information must be independently permissioned.
4. Personal information must have appropriate field-level or resource-level restrictions.
5. Sensitive documents must have separate access controls.
6. Family tree information must respect privacy settings.
7. Account deletion must not automatically erase historical family records.
8. Identity merges and corrections must be auditable.
9. Sensitive access and modifications must be logged.
10. Historical information must preserve source attribution and correction history.

---

## 6. Approved Operational Rules

- Active family members may submit new people.
- Active family members may submit corrections.
- Families configure submission approval policies.
- Sensitive relationship changes receive stronger controls.
- Ordinary historical archive material is accessible to authorised family members by default.
- Sensitive archive collections require restricted access.
- Contributors can request restrictions on personal material.
- Legal, identity and confidential documents require restricted access.

---

## 7. Recommended Features for the Catalogue

The following have been proposed for inclusion in the department's catalogue:

- GEDCOM interoperability.
- Oral history collection.
- Family biography builder.
- Family statistics.
- Family tree printing.
- Historical family timeline.
- Archive collections.
- Duplicate identity detection.
- Family data import and export.
- Advanced genealogy search.

Their detailed implementation priorities will be established during later architecture and roadmap planning.

---

## 8. Department Structure

1. Global Person Identity.
2. Family Membership Management.
3. Family Group and Branch Management.
4. Member Profiles and Directory.
5. Family Relationships and Genealogy.
6. Historical Family Tree.
7. Family Life Events and Timelines.
8. Family Archive and Collections.
9. Oral History and Biographies.
10. Evidence and Verification Management.
11. Identity Corrections and Duplicate Management.
12. Family Data Import and Export.

---

**Approval status:** Approved feature specification.
