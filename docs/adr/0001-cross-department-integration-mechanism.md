# ADR 0001: Cross-department integration mechanism

**Status:** Accepted.

## Context

Every department specification (D01-D20) requires that departments "integrate through defined interfaces," "use stable identifiers," and "reference rather than duplicate" each other's authoritative records. None of them — nor `docs/architecture/overview.md` — defines what a "defined interface" actually *is*: an in-process function call, a REST endpoint, a Django signal, a Celery task, or a direct foreign key. With 20 departments each listing up to 19 others in their integration table, this is the one decision the rest of the architecture silently depends on.

The current implementation is a single Django project (`backend/`) with one department per Django app, sharing one PostgreSQL database. This ADR makes explicit what is already implicit in that choice, so D08-D20 (and any later department) build on the same mechanism D01-D07 already use, instead of each inventing its own.

## Decision

**Departments are Django apps within one codebase and one database — not separate services.** Cross-department integration uses four mechanisms, chosen by what's being done, not by which department is involved:

1. **Synchronous reads of another department's record** use a direct Django foreign key (or a stable identifier such as the global `Person` UUID) plus that department's own query layer — never a duplicate copy of the data. Example already in place: `backend/apps/departments/dashboards` reads `FamilyMembership` from `apps.departments.families` directly.
2. **Synchronous writes or actions that must enforce another department's business rules** go through that department's `services.py` — a small, explicit Python function API, not a generic internal REST layer. This is already the established pattern (`apps/platform/authn/services.py`, `apps/departments/finance/services.py`). A department must never write directly into another department's tables to bypass its service layer.
3. **Fan-out to the four shared cross-cutting platform services** (search, notifications/activity, analytics ingestion, audit) happens via Django signals dispatched from the owning department, consumed by `apps.platform.search`, `apps.platform.notifications`, `apps.platform.activity`, and `apps.platform.audit` respectively. A department never implements its own parallel search index, notification delivery, or audit log — see ADR scope note below and the shared-services amendments made to D08-D20's integration sections.
4. **Permission checks on any cross-department access** go through `apps.platform.authz`'s shared authorisation service. `apps.platform.authz` must support both role/attribute-based checks (the current default) and grant-based checks (the pattern `apps.departments.finance` already uses for `FinancialAccessGrant`) as two first-class, equally-supported modes of the same framework — not a separate parallel system. Any department (including D12 Vault) that needs a bespoke-looking access grant should implement it as a configuration of `apps.platform.authz`'s grant mode, not a new access-control implementation.

**Notification ownership** (decided by). `apps.platform.notifications` is **D10's notification delivery layer** — the channels, queueing, scheduling, retries and delivery states that D01 v1.0 §6.1 and business rule 7 assign to D10. **D01 owns only the presentation** of notifications: the inbox, prioritisation display, and the user's interactions with them (read, acknowledge, snooze, mute, dismiss). Departments raise notifications through `apps.platform.notifications`' service functions; they never deliver directly. This resolves the conflict between D01 v1.0 ("D10 owns notification delivery infrastructure") and the wording above that lists notifications as a shared platform service: the shared service *is* D10's delivery infrastructure.

**Per-record visibility** (decided by). Point 4 above includes *record-level* checks, not only role permission codes. Each department registers, with `apps.platform.authz`, a visibility rule for each record type it owns. Combined surfaces (activity, search, notifications, dashboards) ask `apps.platform.authz` whether a user may see a specific record and never decide that themselves. A record type with no registered rule is treated as **not visible** (fail closed). See `apps/platform/authz/record_visibility.py`.

**Stable identifiers.** Cross-department references always use the referenced department's own canonical identifier (global `Person` ID, `FamilyGroup` ID, `Business` ID, `FinancialEntity` ID, etc.), never a locally-invented duplicate key.

**When to revisit this.** If a department genuinely needs to run as an independently deployed service (most plausibly D20 Technical Operations, or a future integration with a true external system), its `services.py` functions are the seam to extract behind a real API — because callers already go through that function boundary rather than the ORM directly. This ADR does not pre-build that boundary; it only ensures it exists for later.

## Consequences

- No department may call another department's models directly for a write, or maintain its own copy of another department's authoritative data, without going through points 1-4 above.
- The four shared cross-cutting platform services (search, notifications/activity, analytics, audit) are consumed, not reimplemented, by every department — see the amendments applied to D08-D20 following this ADR.
- `apps.platform.authz` is confirmed as the one shared authorisation framework; grant-based access is a supported pattern within it, not a competing implementation. `apps.departments.finance`'s existing grant model is the reference implementation of that pattern and does not need to be migrated away from.
