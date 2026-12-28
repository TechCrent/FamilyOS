<p align="center">
  <img src="docs/assets/banner.png" alt="FamilyOS: a private home for your family's shared life, on a server you control. The console's calendar, and Home on a phone" width="100%">
</p>

<p align="center">
  <a href="LICENSE"><img src="https://img.shields.io/badge/licence-Apache_2.0-52B788?style=flat-square" alt="licence Apache 2.0"></a>
  <a href="https://github.com/TechCrent/FamilyOS/releases/latest"><img src="https://img.shields.io/github/v/release/TechCrent/FamilyOS?style=flat-square&label=version&color=52B788" alt="latest version"></a>
  <a href="backend/"><img src="https://img.shields.io/badge/Django-5.2-0b3d2e?style=flat-square&logo=django&logoColor=white" alt="Django 5.2"></a>
  <a href="apps/console/"><img src="https://img.shields.io/badge/Next.js-console-111111?style=flat-square&logo=nextdotjs&logoColor=white" alt="Next.js console"></a>
  <a href="apps/family/"><img src="https://img.shields.io/badge/React_Native-Android-20232a?style=flat-square&logo=react" alt="React Native Android"></a>
  <a href="CONTRIBUTING.md"><img src="https://img.shields.io/badge/contributions-welcome-52B788?style=flat-square" alt="contributions welcome"></a>
</p>

<p align="center">
  <a href="#try-it-on-your-computer"><b>Try it</b></a> ·
  <a href="docs/hosting.md"><b>Host it</b></a> ·
  <a href="docs/README.md"><b>Documentation</b></a> ·
  <a href="CONTRIBUTING.md"><b>Take part</b></a> ·
  <a href="SECURITY.md"><b>Security</b></a>
</p>

FamilyOS keeps tasks, calendar, messages, money, documents, property, education, care, the family tree and a password
vault in one place. Everyone sees only what they are allowed to see. You choose where it runs, so you decide who holds
your family's records.

> [!IMPORTANT]
> **Early release, before 1.0.** It works and has a large test suite, but no outside security auditor has reviewed it. Read
> [what to know first](#what-to-know-first) before you put real records in it.

## A look inside

<picture>
  <source media="(prefers-color-scheme: light)" srcset="docs/assets/family-tree-light.png">
  <img src="docs/assets/family-tree-dark.png" alt="The family tree in the console, five generations of a made-up family" width="100%">
</picture>

<p align="center"><b>The family tree</b>, in the console<br><br></p>

<table>
  <tr>
    <td width="50%" valign="top">
      <picture>
        <source media="(prefers-color-scheme: light)" srcset="docs/assets/calendar-light.png">
        <img src="docs/assets/calendar-dark.png" alt="The calendar for a month, with the family's events, birthdays, due tasks and meetings" width="100%">
      </picture>
      <p align="center"><b>Calendar</b><br>Events, birthdays, due tasks and meetings together, and in your own calendar app too</p>
    </td>
    <td width="50%" valign="top">
      <picture>
        <source media="(prefers-color-scheme: light)" srcset="docs/assets/analytics-light.png">
        <img src="docs/assets/analytics-dark.png" alt="Charts for property, family funds, spending and coming events" width="100%">
      </picture>
      <p align="center"><b>Analytics</b><br>Only from the records you are allowed to see</p>
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <picture>
        <source media="(prefers-color-scheme: light)" srcset="docs/assets/investments-light.png">
        <img src="docs/assets/investments-dark.png" alt="A treasury bill and a bond with progress bars, what was put in, what came back and the next payment" width="100%">
      </picture>
      <p align="center"><b>Investments</b><br>Bills, bonds and deposits that work out their own interest</p>
    </td>
    <td width="50%" valign="top">
      <picture>
        <source media="(prefers-color-scheme: light)" srcset="docs/assets/investment-light.png">
        <img src="docs/assets/investment-dark.png" alt="One treasury bill: day 61 of 182, what it has earned so far, and each person's part" width="100%">
      </picture>
      <p align="center"><b>Each person's part</b><br>Who put in what, what it has earned, and when it comes back</p>
    </td>
  </tr>
</table>

<p align="center"><br><b>The family app</b>, on a phone or in a browser</p>

<picture>
  <source media="(prefers-color-scheme: light)" srcset="docs/assets/phones-light.png">
  <img src="docs/assets/phones-dark.png" alt="Four phone screens: Home with what to do next, the calendar for a month, family stories, and my tasks" width="100%">
</picture>

<p align="center"><br><b>Money</b>, hidden until you ask to see it</p>

<picture>
  <source media="(prefers-color-scheme: light)" srcset="docs/assets/money-light.png">
  <img src="docs/assets/money-dark.png" alt="Four phone screens: the family's totals, debts between two people, a shared cost split three ways, and one fund's month" width="100%">
</picture>

<p align="center"><sub>All with the made-up sample family. The pictures follow your light or dark setting.</sub></p>

## What's in it

| Part | What it is |
|:-:|:--|
| <img src="docs/assets/icon-family.png" width="48" alt=""><br>**Family app**<br>[`apps/family`](apps/family) | Android app for family members: everything from day to day. It can also [open in a browser](docs/setup/web-app.md), for iPhones and computers |
| <img src="docs/assets/icon-outsider.png" width="48" alt=""><br>**Family Circle**<br>[`apps/outsider`](apps/outsider) | Android app for people outside the family, who see only what is shared with them |
| <img src="docs/assets/icon-familyai.png" width="48" alt=""><br>**FamilyAI**<br>[`apps/familyai`](apps/familyai) | Optional Android assistant that answers from the records you may see |
| <img src="docs/assets/icon-console.svg" width="48" alt=""><br>**Console**<br>[`apps/console`](apps/console) | Next.js website for the one person who manages the system |
| <img src="docs/assets/icon-backend.svg" width="48" alt=""><br>**Backend**<br>[`backend`](backend) | The server: Django, Django REST Framework, PostgreSQL, Celery and Redis |

The family app and Family Circle can't be used on the same phone.

### How it fits together

```mermaid
flowchart LR
    F["Family app"] --> S
    B["Family app in a browser"] -.->|"if you open it"| S
    C["Family Circle"] --> S
    A["FamilyAI"] --> S
    W["Console"] --> S
    subgraph H["Your server"]
        S["FamilyOS backend"] --> P[("PostgreSQL")]
        S --> R[("Redis")]
        R --> K["Background jobs"]
        K --> P
    end
    K -.->|"encrypted, every night"| Z["Backup storage"]
    S -.->|"only if you choose"| O["Email, phone alerts, AI, Google Calendar"]
    style S fill:#52B788,color:#0b0f0d,stroke:#2d6a4f
```

## What it does

| For the family | |
|:--|:--|
| 👪&nbsp;**People** | Members, relationships, a drawn family tree, households, welfare and emergencies |
| 📖&nbsp;**History** | Family stories, and an archive with photos and papers |
| 🗳️&nbsp;**Deciding** | Family meetings with an agenda, elections, offices and family rules |
| 📁&nbsp;**Records** | Documents, property, businesses, education, and reports you can export |

| Every day | |
|:--|:--|
| ✅&nbsp;**Tasks** | With subtasks, for one person or several, and step-by-step workflows |
| 💬&nbsp;**Messages** | Photos, files and voice notes, `@all` for a whole group, and quiet hours |
| 📅&nbsp;**Calendar** | Events, due tasks, reminders and meetings together. Birthdays show the day and month only. [Private links](docs/setup/calendar-links.md) put it in any calendar app |
| ⏰&nbsp;**Reminders** | A day, hours or minutes before, in each person's own time zone. They can ring, fill the screen and show the way there ([phone permissions](docs/phone-permissions.md)) |

| Money | |
|:--|:--|
| 🏦&nbsp;**Funds** | A keeper for each account, requests and approvals, loans, and books that add up to the cent ([how it works](docs/finance.md)) |
| 📈&nbsp;**Investments** | Bills, bonds and deposits work out their own interest, and each person sees their part |
| 🤝&nbsp;**Debts** | What the family has borrowed, and debts between two people that nobody else can see, not even the console. Split a shared cost and each person agrees to their part |
| 🏠&nbsp;**Property,&nbsp;business** | Each has its own book, and rent and repairs find their way there |

It is a ledger: it never moves real money. Mistakes are deleted or corrected only when someone else agrees.

| FamilyAI and safety | |
|:--|:--|
| ✨&nbsp;**FamilyAI** | Optional. Ask in your own words, by voice or in a chat with `@ai`. It sees only what you may see, and does nothing until you confirm, unless you switch on Easy mode. It can run on [your own model](docs/local-ai.md) |
| 🔑&nbsp;**Vault** | Passwords and secrets, encrypted on the phone and opened with its own lock. The server can't read them, and it never opens in a browser |
| 📱&nbsp;**Signing&nbsp;in** | A password, two-step codes, or the phone's own lock. Every new phone is approved by hand |
| 🌐&nbsp;**Web&nbsp;app** | Optional. The family app on iPhones and computers, for the people you choose. They sign in with a passkey, and money, votes and approvals need it each time ([how](docs/setup/web-app.md)) |
| 🛠️&nbsp;**Operations** | See what is working, what it costs and when the last backup was made. Backups can leave the server every night, encrypted ([how](docs/backup-recovery.md)) |

**Private by default:** the person managing the system can't open someone's private records without their permission or a family
vote, and both are recorded.

## Your choice, not ours

| Choose | Options |
|---|---|
| Where it runs | One Linux server ([guide](docs/hosting.md)), or any platform that runs containers ([guide](docs/hosting-platforms.md)) |
| Email | Any SMTP server, or one of eight providers ([guide](docs/setup/email.md)) |
| In a browser | Off, or on for the people you choose, on your own server or any web host ([guide](docs/setup/web-app.md)) |
| Backups | Kept on your server, or sent encrypted to any S3-compatible storage ([guide](docs/backup-recovery.md)) |
| Phone alerts | Off, or on with your own Firebase and Expo projects ([guide](docs/setup/push-notifications.md)) |
| Google Calendar | Off, or a two-way link with your own Google project ([guide](docs/setup/google-calendar.md)) |
| Country and currency | Set for the server ([guide](docs/setup/region.md)) |
| AI | Off, a model on your own machine ([guide](docs/local-ai.md)), or a cloud provider with your own key |

## Try it on your computer

You need Python 3.13, Node.js 22.6 or newer, and Docker.

```bash
git clone https://github.com/TechCrent/FamilyOS.git
cd FamilyOS
cp .env.example .env              # Windows: copy .env.example .env
docker compose up -d db redis mailpit
cd backend
python -m venv .venv
. .venv/bin/activate              # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python manage.py migrate
python manage.py seed_dev_data    # a made-up family to explore
python manage.py runserver
```

In a second terminal:

```bash
cd apps/console
npm ci
npm run dev                       # http://localhost:3000
```

The sample accounts and their passwords, running without Docker, and building the Android apps are all in
[docs/setup.md](docs/setup.md). They are for your own computer only: never load the sample family on a real server.

## What to know first

- **How it was made:** almost all of the code was written with an AI assistant, Claude, under the maintainer's direction.
- **Security:** the vault was reviewed by an AI assistant, not by an independent auditor. It shows a "Test data only"
  notice until you decide that is enough for you ([SECURITY.md](SECURITY.md)).
- **You are the administrator.** Backups, updates and the encryption keys are yours to keep. If someone loses every way
  into their vault, nobody can recover it.
- **Phones:** the apps are for Android. They aren't in an app store: you build them, and people install them from you. iPhones
  use the family app in a browser, which hasn't been tried on a real iPhone yet.
- **New on phones:** most of what came after 0.1.1 has been tested by the test suite and in a browser, but not yet on a real phone.
  Alarms, notices and the phone's own lock need that most.
- **Language:** the screens are in English only.
- **FamilyAI's wake word:** starting it by saying "FamilyAI" worked in about 8 of 10 tries with computer voices, and
  hasn't been tried with real people on a phone yet. Its button doesn't need it.

## Documentation

Everything is listed in [docs/README.md](docs/README.md). Good places to start:

- [How it fits together](docs/architecture/overview.md)
- [Set up for development](docs/setup.md)
- [Host it for your family](docs/hosting.md)
- [What changed](CHANGELOG.md), and [how the project got here](https://github.com/TechCrent/FamilyOS/issues/25)

## Taking part

Bug reports, ideas, documentation and code are all welcome.

- [CONTRIBUTING.md](CONTRIBUTING.md): how to make a change
- [docs/git-workflow.md](docs/git-workflow.md): branches, commits and releases
- [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md): how we treat each other
- [SUPPORT.md](SUPPORT.md): where to ask for help
- [SECURITY.md](SECURITY.md): report a vulnerability privately, never in an issue

## Licence

[Apache License 2.0](LICENSE): use it, change it and share it, for any purpose, as long as you keep the notices.
Libraries, voice models and fonts keep their own licences: [docs/third-party.md](docs/third-party.md).

## Why it exists

FamilyOS began at home. After a loss in my own family, we had to learn together how much it takes to keep a household
going, and I built this to help us. I'm sharing it in the hope that it helps your family too.

If something in your life could work better, build it. Software doesn't have to be grand to matter to someone.

<p align="center">
  <b>Merry Christmas and happy holidays, from my family to yours.</b> 🎄<br>
  <sub>Christmas Day, 2026</sub>
</p>
