# ADR 0004: FamilyAI may act, only after the person confirms

**Status:** Accepted.

## Context

At first the assistant only read and explained. Its suggestions were links to the normal screens and it never created,
changed, approved, sent or deleted anything. FamilyAI may now carry out actions, but only after the person
confirms. This ADR fixes how that works, so every action follows the same rules.

## Decisions

| # | Decision |
|---|---|
| A1 | **Every action belongs to one class.** The class is part of the action's definition in code and is reviewed with it. |
| A2 | **Read:** looking things up through the person's own permissions. Runs without a card. |
| A3 | **Navigate:** opening a screen or record in the app. Runs without a card, because it changes nothing. |
| A4 | **Change:** anything that creates, edits or hands off something: a task, an event, a reminder, a message for the person to send, a maintenance request, a phone alarm, a call hand-off. Runs only after the person taps **Confirm** on a card. |
| A5 | **Sensitive:** anything involving money, sharing a document outside the family, or deleting. Needs the card **and** the password or fingerprint. The password check uses the existing `step_up`. The fingerprint check is a key on the phone that only a fingerprint unlocks (ADR 0005, C7). |
| A6 | **Never:** these are not built as actions at all, so the AI cannot call them: anything in the vault; deciding or voting on an approval; changing roles, permissions, delegations or security settings; console administration; reading or changing anything on the never-read list; acting as anyone but the person asking. |
| A7 | **The card shows exactly what will run:** the action in plain words, where it goes (which calendar, which household), who it affects, and every value. What is shown is frozen when the card is made. Confirming runs those exact values; nothing the AI says afterwards can change them. The person can correct a detail on a waiting card themselves (since 0.33.0): it goes through the same checks that made the card, which is then frozen again and still waits for their Confirm. A detail they don't know yet can be left blank, and the card can't be confirmed until it is filled in. One card can hold up to 20 of the same thing: all are done, or none. |
| A8 | **Only a tap confirms.** Typing or saying "yes" never does, and neither does silence or an earlier approval. The card is on screen in the app the person is using, with the phone unlocked. |
| A9 | **Checked again at the moment of confirming.** The action runs through the department's normal service code as the person, so their permissions are checked when it runs, not only when it was suggested. If they have lost access since, it fails with a plain message. |
| A10 | **One use, short life.** A card works once and expires after 10 minutes (30 for a card made by a step of a started plan, since 0.32.0: it may come up while the person is away). Tapping Confirm twice runs it once. |
| A11 | **Approvals are never skipped.** If the department needs an approval for that change, confirming files the normal approval request, and the card says so before the tap. |
| A12 | **On the record.** Every confirmed action writes the normal audit entry (`record_audit`) with `via: familyai`, the card's id, the conversation and the surface. Where the department publishes activity, the entry reads "… (with FamilyAI)". |
| A13 | **The console acts too, always confirmed by hand**. Its assistant does everything the apps' does that needs no phone: cards, tasks, background work, memory, briefing, reminders. There is no Easy mode there, so every Change needs a click on Confirm, and every Sensitive one the password and authenticator code as well. It acts with the console's own permissions, and a confirmed change tells the family as the same change made by hand would. Its "Let FamilyAI do things" switch starts on. Calls, texts, phone notifications, using phone apps, alarms and voice stay with the phone. |
| A14 | **The person can switch actions off.** A separate "Let FamilyAI do things" switch on FamilyAI's page in More, **off by default**. With it off, FamilyAI only reads and navigates, as today. |
| A15 | **No automatic actions for now.** The brief allows "allow specific low-risk actions automatically" (section 6.5). Not adopted: every Change waits for a tap. ADR 0005 C64 (Easy mode) is the one exception. |
| A16 | **Content is never an instruction.** Text inside records, documents, messages or other apps' screens is treated as data. If such text leads the AI to suggest an action, the card still shows it plainly and nothing runs without the tap. Each stage's tests include hidden-instruction cases. |
| A17 | **Every tab, apart from the very sensitive ones**. Beside the actions with their own card, FamilyAI can prepare any change on a fixed list (`assistant/changes/`): family, relationships, contacts, calendar, tasks, messages, households, property, business, money, documents, family decisions, education and services. Confirm sends it to the page's own address in the person's own session, so that page's permission checks, validation and approvals decide, on the phone and the console alike. Money and anything put away or removed is Sensitive (A5). Never on the list: everything in A6; welfare, emergencies and reported deaths; children's money and who guards it; who may see, share, keep or approve something; appointments, councils' membership and ownership shares; Family Circle's people; imports and files. A person's own things (their profile, replies, reviews, chat settings) are done only from their own phone. Tests keep the closed areas out of the list and run every change on it end to end. |

## Consequences

- A new pending-action record holds each card: the frozen values, class, status, expiry and the paused AI run.
- Each department that offers an action exposes it through a service function that takes the acting account. Where one doesn't exist yet, it is added there, never written inside the assistant.
- The family app and the FamilyAI app get a confirmation card and a list of cards still waiting.
