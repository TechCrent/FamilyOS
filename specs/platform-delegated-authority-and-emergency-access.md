# Platform primitive: Delegated authority and emergency access

**Document type:** Shared platform specification (not a department — consumed by departments)
**Status:** Approved
**Specification Version:** 1.0
**Implementation:** Built in `backend/apps/platform/authz` — models `DelegatedAuthority`, `DelegatedAuthorityScope`, `EmergencyAccessGrant`; services in `authority.py`; API under `/api/v1/authz/delegations/` and `/api/v1/authz/emergency-access/`. Departments call `has_delegated_authority()` and `has_emergency_access()` before letting someone act.

**Engineering defaults (not set by this spec; change if you disagree):**
- Emergency access lasts at most **24 hours** per grant (`EMERGENCY_ACCESS_MAX_HOURS`).
- Using emergency access needs the permission `d13.emergency_access.request`; reviewing it needs `d13.emergency_access.review`; approving delegations needs `d13.delegations.approve`. No role has these automatically — a family assigns them.
- A delegation an adult grants for themselves is approved immediately (their own consent). Any other delegation waits for approval by someone with `d13.delegations.approve` who is neither the representative nor the person who asked for it.
- Someone born on 29 February becomes an adult on 28 February in non-leap years.
- The coming-of-age check runs hourly; access is also refused the moment someone turns 18, even before it runs.

## 1. Purpose

Five departments each independently specified a "representative" or "delegation" concept with near-identical fields (D03 §17, D04's representative management, D08 §13.3, D14 §10, D17's household representatives), and three departments independently specified an "emergency/break-glass access" concept with near-identical fields (D12 §12, D13 §18, D15 §22.2; D01 §14 defers to D15 for case ownership but still coordinates the access). Built independently, revoking someone's authority in one department would have no defined effect on the others, and emergency-override audit trails would be inconsistent across departments.

This document defines **one shared platform primitive for each**, which the affected departments configure with department-specific scope rather than re-implementing.

Both primitives are owned and enforced by `apps.authz` (per ADR 0001), surfaced through each department's own UI/API as needed.

## 2. Delegated Authority

### 2.1 Record structure

A single `DelegatedAuthority` record (owned by `apps.authz`) has:

- Represented individual (global `Person` reference).
- Representative (global `Person` reference).
- Granting authority / basis (e.g. parental authority, legal guardianship, informal family delegation, elected office).
- **Scope**: one or more `(department, resource_type, permitted_actions)` tuples. A single delegation may carry scopes across multiple departments (e.g. one guardianship grant covering D03 relationship records *and* D08 calendar entries for the same dependant) or be department-specific.
- Restricted actions (explicit denials within an otherwise-granted scope).
- Supporting evidence (optional document reference into D11).
- Approval status, start date, expiry/review date, revocation status.
- Delegation permissions (whether the representative may sub-delegate — default no).
- Audit history (creation, modification, review, revocation — via `apps.audit`).

### 2.2 Rules

- A delegation does not automatically confer authority outside its declared scope. Holding a delegation for D03 relationship records does not grant D08 calendar access unless that scope was separately included.
- Revoking a `DelegatedAuthority` record revokes every scope it granted, platform-wide, in one action — this is the property department-local implementations could not guarantee.
- A representative's actions are attributed to the representative, not silently merged into the represented individual's history.
- Legal authority (guardianship, power of attorney) must be distinguished from informal family delegation via the "granting authority" field; departments may require stronger evidence for the former.
- Departments reference `DelegatedAuthority` by ID; they do not store their own copy of scope/expiry/revocation state.

### 2.3 Consuming departments

D03 (relationship representation), D04 (contact management on behalf of another), D08 (calendar delegation), D14 (governance delegation and authority management), and D17 (household representatives) each configure scopes against this one record type instead of defining their own representative-authority model. See the integration-section amendments made to each.

**Exception: D17 household heads.** Authority over a shared household has no represented person, so it is kept as D17's `HouseholdRole`, not as a `DelegatedAuthority`. `HouseholdRole` carries the same safeguards: named powers, start and expiry, take-back, audit, and never granting more than the granter holds. Acting for one member of a household (for example a child) still uses `DelegatedAuthority`.

## 3. Emergency ("break-glass") Access

### 3.1 Record structure

A single `EmergencyAccessGrant` record (owned by `apps.authz`, enforced jointly with `apps.audit`) has:

- Requesting user.
- Target department and resource scope (e.g. D12 vault entry, D15 welfare case).
- Justification (free text, required).
- Identity and authority verification method used.
- Scope and duration (time-boxed; no indefinite break-glass access).
- Audit record (automatic, created at grant time — not after the fact).
- Notification to relevant parties where appropriate (e.g. the vault owner, a welfare case supervisor).
- Retrospective review outcome and reviewer.

### 3.2 Rules

- Break-glass access is always time-boxed and always creates an audit record at the moment of grant, not only on review.
- Break-glass access to one department's records (e.g. D15 welfare case access) never implies access to another's (e.g. D12 vault contents) — each `EmergencyAccessGrant` is scoped to one department's resources.
- Every break-glass grant requires retrospective review; a grant without a completed review must be visible as outstanding in `apps.audit`.
- Technical administrators (D20) and family leadership (D14) do not receive break-glass authority by virtue of their role — see D01 §2.3 and D15 §22.3, which this record type enforces rather than duplicates.

### 3.3 Consuming departments

D12 (vault emergency access and recovery), D13 (emergency security access), and D15 (welfare emergency access) each raise an `EmergencyAccessGrant` scoped to their own resources instead of defining their own emergency-access workflow. D01's emergency coordination (§14) surfaces outstanding grants and reviews across departments without owning them.

## 4. Minors, consent and coming of age

This is the platform-wide model that D02, D15, D16 §24.1 and D17 rely on.

### 4.1 Age of majority

- A person is an adult from their **18th birthday**. Under 18 they are a minor.
- Age comes from the date of birth on the person's D02 record. It is a single platform-wide rule, not configurable per family.
- **Date of birth is compulsory when an account is created**. An account cannot be created without one, so every account holder always has a known age. People recorded in D02 without an account (for example, ancestors in the genealogy) may still have an unknown date of birth; the minor/adult rules here apply only to account holders.

### 4.2 Consent

- Consent is recorded by the person **typing their full name** against a specific agreement in the app.
- Each consent record stores: the agreement and its version, the typed name, who typed it, the person it applies to, the timestamp and the device/session. It is written to `apps.audit` and cannot be edited afterwards. Withdrawal is a new record, not a deletion.

### 4.3 Guardians of minors

- A guardian acts for a minor through a `DelegatedAuthority` record with "parental authority" (or "legal guardianship") as its granting basis, scoped like any other delegation (§2).
- Every guardian delegation over a minor has its expiry set to the minor's 18th birthday automatically.

### 4.4 Coming of age

On the person's 18th birthday, automatically and with no action by anyone:

1. The account becomes an adult account, with the same rights over their own records and settings as any other adult.
2. Every guardian `DelegatedAuthority` over them ends (it reaches its expiry). From that point a former guardian has no access through the guardianship; anything further needs a new delegation granted by the now-adult person.
3. The person and their former guardians are notified.
4. The change is recorded in `apps.audit`.

"All privileges" means the full rights any adult has over their *own* account. It does not grant family administrative roles (family administrator, council seats, D14 offices) — those are still assigned the normal way.

### 4.5 Consent for minors

For a minor, the guardian types their own full name to consent; where the minor has an account, the minor is also shown the agreement.
