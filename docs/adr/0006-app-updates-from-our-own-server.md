# ADR 0006: The phone apps update from the family's own server

**Status:** Accepted.

## Context

The three Android apps aren't on the Play Store. Every new version had to be sent to each person by hand.

## Decisions

| # | Decision |
|---|---|
| U1 | **The person checks first.** Me → App update (FamilyAI: Settings → App update) has Check for updates. Update shows only when there is a newer version, then Android asks before it installs. |
| U2 | **The console publishes.** Operations → Phone apps: choose the APK, say what's new, publish. It needs the password and code again. The app and version are read from the file, so the wrong file is refused. |
| U3 | **Only the newest version of each app on the server.** Publishing deletes the one before, and the Circle file put there by hand (`CIRCLE_APP_FILE`). |
| U4 | **Only a newer build with the same key.** The server refuses a file that is older, unsigned, a debug build or signed with another key. The phone checks the size, SHA-256, package, version and key again before it opens the installer. |
| U5 | **People are told.** Publishing makes a notice for everyone signed in to that app. Each app also looks by itself at most every 12 hours and shows one phone notice for each new version, unless the phone already gets the server's notices. |
| U6 | **Each app gets only its own file.** A download needs that app's sign-in. The Circle QR page still gives out the published Circle app without one, as before. |
| U7 | **Two files for each app (0.57.0).** One for 64-bit phones and one for 32-bit phones. A file holding both kinds is much bigger, and one with half of a kind installs and then won't open. The server reads the kind from the file, and a new version goes out only when both are there. |
| U8 | **A link for new phones.** The console can make a link to a page with the family app and FamilyAI. It can't be guessed, ends after 30 days and gives only the app files. |

## Consequences

- People need one last version by hand: the first with this page.
- `versionCode` in `app.json` must go up for every build that is published.
- The release key must never change. With another key, everyone would have to remove the app and install it again.
- Not possible on iPhone, where updates come from the App Store.

**Code:** `backend/apps/platform/updates/`, `apps/*/modules/app-updater/`, `apps/*/lib/updates.ts`,
`apps/console/src/app/command-centre/operations/PhoneApps.tsx`.
