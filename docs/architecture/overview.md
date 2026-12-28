# Architecture overview

FamilyOS is a local-first, multi-family platform with departmental ownership and shared platform services.

## Layers

1. **Department applications** — domain records and rules (D01–D20).
2. **Shared platform services** — identity, authn, authz, audit, activity, notifications, search, commands, approvals, files.
3. **Application infrastructure** — Django REST API, validation, jobs, client apps.
4. **Core technical infrastructure** — PostgreSQL, Redis, Celery, Docker Compose, Next.js, Expo.
5. **Engineering foundation** — conventions, tests, docs, CI (progressive).

## Cross-department integration and shared services

See `docs/adr/0001-cross-department-integration-mechanism.md` for the mechanism (direct FK reads, `services.py` calls, signal fan-out, `apps.platform.authz` permission checks — departments are Django apps in one codebase/database, not separate services).

Search, notifications/activity, analytics ingestion, and audit are **shared platform services** (`apps.platform.search`, `apps.platform.notifications`, `apps.platform.activity`, `apps.platform.audit`, and D19 for consolidated analytics once built). `apps.platform.notifications` is D10's delivery layer; D01 owns only how notifications are presented (ADR 0001). No department — D01-D20 alike — implements its own search index, notification delivery, analytics engine, or audit log; each department's own "Search," "Notifications," "Reports and Analytics," and "Audit" spec sections describe what it feeds into and consumes from these shared services, not a department-local reimplementation. D06 §30.3 states this pattern explicitly for calendar/task/communications; the same pattern applies platform-wide for these four concerns.

Delegated authority (acting on another person's behalf) and emergency/break-glass access are likewise shared primitives, not department-local models — see `specs/platform-delegated-authority-and-emergency-access.md`.

## Canonical department IDs

Use `D01`–`D20` as defined in `apps.platform.common.departments`. Spec file names, headings and cross-references all use these canonical numbers (e.g. `specs/D02-family-and-members.md` is "Department 2").

## Multi-family isolation

- Global `Person` identity is distinct from `UserAccount`.
- `FamilyGroup` + `FamilyMembership` scope family content.
- Permissions are family-scoped; membership in one group never grants another.
- Technical `is_staff` / `is_superuser` does not grant family-content authority.

## D01 role

Command Centre aggregates and coordinates. It does not own departmental records. Dashboards, search indexes, activity feeds and approval queues are derived or coordinating surfaces.

## Surfaces

The system has three surfaces (ADR 0003, `docs/architecture/surfaces.md`):

- **Admin console** (web): the console holder only, acting as the family affairs manager.
- **Family app** (Android): every everyday feature for family members, including leaders' approvals.
- **Outsider app**: people outside the family, limited to what is shared with them.

The console can let chosen family members open the family app in a browser, with a passkey (`docs/adr/0007-family-app-on-the-web.md`). It is off to begin with. The pages are the family app itself, built for browsers (`npm run web:build`).

The backend is one Django project serving them all; each session is tied to the surface it was opened for.

## Client interface

The look and behaviour of the console and the apps: `docs/design/interface.md`.
