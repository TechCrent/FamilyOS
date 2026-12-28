# ADR 0007: The family app on the web

**Status:** Accepted.
**Changes:** ADR 0003, S3. Family members may use the family app in a browser, but only those the console chooses. The console is still for one person only.
**Unchanged:** ADR 0002. The vault isn't on the web.

## Context

Someone with an iPhone, or only a computer, can't use the Android family app.

## Decisions

| # | Decision |
|---|---|
| W1 | The web version is a surface of its own, `family_web`. The console, Family Circle and FamilyAI refuse its sessions, and it refuses theirs. |
| W2 | It is **off for everyone**. The console switches it on, first for the family and then for each person. Under-18s can't be let in. |
| W3 | A family can set a **daily limit** for people who also have the Android app, for everyone or for one person. There is none to begin with. |
| W4 | The server counts the time. Only time in use counts, two open browsers count once, and the day starts at midnight in the family's time zone. |
| W5 | Sign-in is by **passkey only**. The first time also needs a one-time code from the console, and a six-digit number read out to the console. A new browser needs a number too. |
| W6 | It locks after 10 minutes without use and signs out after 12 hours. On a shared computer: 5 minutes and one hour. |
| W7 | It is built from the **family app's own code** (Expo for web), not as a second set of pages. Phone-only parts get a browser version in a `.web` file beside them. |
| W8 | It leaves out the vault, working offline, app updates and the link to the FamilyAI app. |
| W9 | **Money, votes, approvals and private access are signed one by one.** The passkey signs that exact request, so a changed amount or person is refused, and each answer works once. That includes adding what FamilyAI prepared. Exports, private files, deleting, sharing and contact details need a passkey check in the last 5 minutes. The rules are on the server: `backend/apps/platform/family_web/actions.py`. |
| W10 | **Browser notices carry no content.** They only say "You have a new notice". They need a key, `WEB_PUSH_KEY`; without it they can't be switched on. The server only sends them to the browsers' own services. |
| W11 | **The server decides what the web may open** (`backend/apps/platform/family_web/allowed.py`). An address that isn't on the list is refused, so hiding a page is never the only protection. |

## How a session is protected

- The session is in a cookie that the page can't read, tied to the address by its `__Host-` name.
- Every request is also signed with a key the browser made and won't give out, so a copied cookie is useless elsewhere.
- Changes need a check token as well.
- Losing every passkey: a recovery code, then the console's approval again. The old passkeys and sessions end.

## Consequences

- Passkeys belong to one web address. Moving to another means a new code and passkey for everyone.
- The code is shared, so a change made for the web can reach the phones. Test both.
- A new area of the API stays closed to the web until someone adds it to the list. A test fails until that is decided.
