# Surfaces: console, family app, outsider app

How the three surfaces divide the work (ADR 0003).

## 1. The three surfaces

| Surface | Who uses it | Platform | Purpose |
| --- | --- | --- | --- |
| **Admin console** | The console account only (later, a successor after hand-over) | Web, any screen size | Manage the family's affairs and the system: people, accounts, devices, family-shared records, settings, operations |
| **Family app** | Family members | Android. Also a browser, for people the console lets in ([ADR 0007](../adr/0007-family-app-on-the-web.md)) | Everyday family life: every department a member uses, including family leaders' approvals |
| **Outsider app** | People outside the family who need access | Android | Only what has been shared with them |

## 2. Accounts and identity

- A **person** (`identity.Person`) has at most one account. That rule stays.
- The **console account** belongs to its own non-family Person ("Console Admin"). It is never a family member and holds no family membership or roles.
- The console office records its **steward**: the real family member who holds the office (`ConsoleOffice.steward → Person`). That person also has an ordinary **family account** for their own life in the family app.
- **Only the console account can sign in to the console.** No other account can, including the steward's own family account.
- The console account can't sign in to the family app or the outsider app.
- Outsiders have their own accounts (realm `outside`). They are not family members and see only what is shared with them.

## 3. Who can sign in where

| Account | Console | Family app | Outsider app |
| --- | --- | --- | --- |
| Console account | **Yes** | No | No |
| Steward's family account | **No** | Yes | No |
| Family member | **No** | Yes | No |
| Successor | Only after hand-over, through a new console account | Yes (their family account) | No |
| Outsider | No | No | Yes |

The server enforces this. Every session records the surface it was opened for (`console`, `family` or `outsider`), and the API refuses calls that surface may not make. A refused sign-in always says the same thing: "This account can't sign in here."

The rule is built behind a switch (`SURFACE_LOCK_ENABLED`). Now that the family app carries every everyday feature, the switch is on in the environment template and in deployed environments. The code default stays false only so a fresh checkout without a configured environment can still bootstrap.

## 4. Acting from the console

- The console acts as the **manager of family affairs**, not as a family member.
- Records, notifications and history shown to the family read **"Family affairs manager (Ada Appiah)"**: the role, then the steward's name.
- The audit log stores the console account, the steward and the action.
- Nobody approves their own request. The console can't approve a request made by the steward's family account, and vice versa.
- Family decisions stay in the family app with the people who hold that authority. The console oversees them.

## 5. What the console can see

| Kind | Examples | Console |
| --- | --- | --- |
| **Family-shared** (public) | Family directory, family calendar, family property and business registers, family funds, shared documents, households, governance | View and edit |
| **Private** (personal) | Welfare cases, personal finance, education records, personal tasks and calendar, messages, personal documents | Only with a grant (§5.1) or after a vote (§5.2) |
| **Vault** | Passwords and secrets | Never. Encrypted on members' phones (ADR 0002); vault emergency access keeps its own rules |

The console reaches family-shared records through a console branch in the two central checks (`has_permission`, `visible_record_ids`). It needs no family membership. Each department declares which of its records are family-shared.

### 5.1 Private records: permission from the member

1. The console asks for access to one record or one area, with a reason.
2. The member sees the request in the family app and chooses: refuse, allow viewing, or allow viewing and editing.
3. A grant lasts **12 hours** by default.
4. The member can revoke it at any time, and sees every view and edit made under it.
5. Any private area except the Vault can be requested, messages included.

### 5.2 Private records: the family vote (default system)

For when the member can't or won't respond. These are defaults, kept in one settings object so a family can tune them.

| Rule | Default |
| --- | --- |
| Who votes | Active adult family members with family-app accounts. Not the member concerned, and not the steward's family account |
| Passing | More than half of eligible voters approve, with at least 2 approvals |
| Window | 72 hours, ending early once the result can't change. 12 hours if an emergency involving the member is open (D15) |
| The member | Told when the vote opens. They can object; the objection is shown to voters but is not a veto |
| Deceased or incapacitated member | The vote proceeds |
| If it passes | 12 hours of **view-only** access |
| Afterwards | Audited, shown to the member, and reviewed by a second person |
| Vault | Never included |

Built on the existing delegated-authority and emergency-access primitives (`apps.platform.authz.authority`, `specs/platform-delegated-authority-and-emergency-access.md`) and on `apps.platform.approvals`.

## 6. Succession

- The console holder names an ordered successor line in the console.
- **A successor is never told, and can't find out**, until the conditions are met: the current console account is inactive (retired today; later also when the steward is recorded deceased or incapacitated).
- Every refusal looks the same to everyone, so nobody can probe whether they are in the line.
- When the conditions are met, the next successor is told in the family app and a **new console account** is created for them, with them as steward. Their family account is never promoted to the console.
- D14 family-governance succession plans are a separate record and are not the console line.

## 7. Family app scope

Every everyday feature:

| Area | In the family app |
| --- | --- |
| Today | Home briefing, tasks, approvals (including family leaders' decisions), calendar, messages, notifications, search |
| People | Family directory and tree, stories and the archive, relationships, contacts, meetings, elections, offices and family rules |
| Holdings | Property, business, finance (personal and the funds a member can use), documents |
| Care | Households, welfare (including reporting an emergency), education, services (the directory of apps and providers) |
| Personal | Vault, security and devices (their own), answering the console's access requests and family votes |

Stays in the console only: the console office (accounts, phone approvals, succession), Operations, Analytics, and editing family-wide structure and settings.

## 8. Outsider app

- An Android app for anyone outside the family who needs it. Examples from today's features: outside professionals in a business workspace, tenants, contractors and service providers, mentors, welfare volunteers who aren't family, event guests.
- An outsider sees only what has been shared with them, for as long as it is shared.
- Outsiders never appear as family members and never see family-wide lists.

## 9. Repository layout

```
apps/
  console/        Next.js admin console
  family/         Expo family app, Android
  outsider/       Outsider app, Android
backend/          One Django project, arranged by area
docs/  specs/
```

The backend stays one directory, grouped under `backend/apps/`:

- **platform/**: identity, authn, authz, audit, activity, notifications, search, files, approvals, workflows, commands, common.
- **departments/**: families, social, contacts, properties, businesses, finance, calendars, tasks, messaging, documents, vault, governance, welfare, households, education, directory, analytics, ops, dashboards.
- **surfaces/**: what each surface may call and how sessions carry their surface. Domain logic stays in the departments. A plain package, not a Django app, since it has no models:
  - `sessions.py`: the surfaces, the single refusal message, and which surface a new session gets;
  - `permissions.py`: `ConsoleSurfaceOnly`, for endpoints only console sessions may call;
  - `console.py`: the console's manager permissions, steward attribution and the same-person check.

Django app labels stay the same (each `AppConfig` sets `label`), so tables, migrations and data are unaffected. Imports read `apps.platform.<app>` and `apps.departments.<app>`, and Celery task names follow the module path.


## 10. Questions already answered

| # | Question | Answer |
| --- | --- | --- |
| Q1 | Can the console account sign in to the family app? | No. The steward uses a separate family account, and no account but the console account can sign in to the console |
| Q2 | Length of a private-record grant; editing? | 12 hours by default; editing may be allowed; the member can revoke |
| Q3 | Which private areas can be requested? | Everything except the Vault, messages included |
| Q4 | The family vote | The default system in §5.2, to be tuned later |
| Q5 | Outsider app platform | Android only, for now |
| Q6 | Folder names | `apps/console`, `apps/family`, `apps/outsider` |
| Q7 | Does the successor know beforehand? | No, not until the conditions are met |
| Q8 | Does the console see family funds? | Yes, for now: family and purpose funds, at view and manage level. Approving payments stays with each fund's approvers. Personal, household, branch and trust books stay closed to the console |

## Names

The app for people outside the family is called **Family Circle**, and its people are the **wider family**: relatives
and close friends who aren't family members in the system. In code it is still the outsider app: the folder
`apps/outsider`, the surface `outsider`, the realm `outside` and API paths such as `/auth/outside/devices/`. Those
internal names stay; people only ever see "Family Circle".
