# ADR 0003: Three surfaces, and the console as the family affairs manager

**Status:** Accepted.
**Detail:** `docs/architecture/surfaces.md`.

## Context

At first the web app was the whole product: any family member could sign in to it and use every department. That mixed the family's everyday life with running the system. So the web app is a management console for one person. Family members use an Android app. People outside the family use a separate app.

## Decisions

| # | Decision |
|---|---|
| S1 | The system has **three surfaces**: the **admin console** (the web app), the **family app** (Android) and the **outsider app**. Every architecture document, specification and plan names which surface a feature belongs to. |
| S2 | The **console is used by one person**: the console holder (the admin). In future, the successor, once succession has been handed over. No other family member can open it on any device: laptop, tablet or phone. |
| S3 | **Family members use the Android family app.** The console can also let chosen people use it in a browser ([ADR 0007](0007-family-app-on-the-web.md)); nobody can until then. The phone-width web layout is part of the console and is for the admin only. |
| S4 | The **family app carries every everyday feature** the web app has today, across all departments, including family leaders' approvals. Operations, the console office and Analytics stay in the console. |
| S5 | The **outsider app** is for anyone outside the family who needs access, and only to what has been shared with them. |
| S6 | The admin has **two separate accounts that are linked**: a console account and an ordinary family account for their own life in the family app. The family account can never sign in to the console. |
| S7 | When the admin acts in the console, records show them as the **manager of family affairs, with their real name**: "Family affairs manager (Ada Appiah)". They do not act as a family member. The audit log keeps the console account and the linked person. |
| S8 | The console can **view and edit public (family-shared) records**. **Private records** are seen only with the member's permission, given in the family app for a limited time. |
| S9 | A **failsafe** lets the admin view a private record without the member's permission, but only after **a vote by other family members**. Mechanism to be designed before it is built. |
| S10 | **Repository layout:** the console, the family app and the outsider app each have their own directory. The backend stays one directory, arranged by area. |

### Answers to the open questions

| # | Decision |
|---|---|
| S11 | **Only the console account can sign in to the console.** The console account has its own non-family Person; the console office records its steward (the real family member). The console account can't use the family or outsider apps. |
| S12 | A **private-record grant** lasts 12 hours by default, can allow viewing or viewing and editing, and the member can revoke it at any time. Any private area except the Vault can be requested, messages included. |
| S13 | The **family vote** starts from the default system in `surfaces.md` §5.2. Its rules live in one settings object so a family can tune them. |
| S14 | The **successor is never told** they are in the line until the conditions are met. Hand-over creates a new console account; the successor's family account is never promoted. |
| S15 | The **outsider app** is Android only for now. The surface lock is built now behind `SURFACE_LOCK_ENABLED` and switched on once the family app has every everyday feature. |

### Signing in on a phone

| # | Decision |
|---|---|
| S16 | A person may sign in and unlock with **the phone's own lock** (fingerprint, face, PIN, pattern or password). The phone makes a key in its secure hardware that works only after its lock is passed, for each use. The server keeps the public half, tied to one person, one approved phone and one app, and checks a fresh signature every time. |
| S17 | The phone's lock is **never weaker than the password**. Two-step sign-in is still asked for. A changed or reset password, a removed phone or an ended session switches it off. The password is asked for again every 30 days, and is still the only way to change a password or email, or to turn two-step off. |

## Consequences

- Sign-in to the web app is for the console holder only, enforced by the server, not only by hiding pages.
- Every department needs a family-app version. The web pages remain the console's working views.
- Records written from the console need an "acting as family affairs manager" attribution that carries the linked person.
- Private-record access needs new consent grants with expiry, and a vote-based override. Both must be audited and visible to the member.
- The Vault stays end-to-end encrypted (ADR 0002). No grant or vote can show its contents to the console; vault emergency access keeps its own rules.
- The existing rule that nobody approves their own request still applies to the console.

## Open questions

None outstanding. The answers are recorded in `docs/architecture/surfaces.md` §11.
