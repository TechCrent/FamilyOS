# Security

FamilyOS holds a family's most private records. FamilyAI can also, with permission, read notifications and texts and act on
the phone. Please report problems privately.

## Report a vulnerability

Use **Report a vulnerability** on this repository's Security tab in GitHub. Tell us what an attacker needs, what they reach
and how to repeat it on a local install. Never test against someone else's server.

We aim to reply within 7 days, and to fix a confirmed problem before it is made public. We'll credit you if you like.

## Supported versions

Only the latest release gets security fixes. The project is before 1.0, so please stay up to date.

## How far it has been checked

- **No independent audit has been done.** The vault was reviewed by an AI assistant that also helped build it
  ([the review](docs/security/d12-vault-review-2026-11-29.md)). It found and fixed real problems, but that isn't the same as
  an outside expert's opinion. An independent review would be very welcome.
- For that reason the vault shows "Test data only" until the person running the server sets `VAULT_REVIEW_SIGNED_OFF=true`.
- The automated tests cover permissions, sign-in, sessions and the vault's server rules.

## What we most want to hear about

- **Server:** sign-in, sessions, two-step sign-in, the phone's own lock, the idle lock, permissions, uploaded files, the first set-up page.
- **The family app in a browser:** passkeys, the browser approval, and what the web may open (docs/adr/0007-family-app-on-the-web.md).
- **Vault:** anything that lets the server, or another person, read a secret.
- **Apps:** how sign-ins are stored, the link between the family app and FamilyAI, web links that open the apps, updates.
- **FamilyAI:** reading or doing anything beyond what the person allowed, including through hidden instructions in a message,
  document or web page.

## How it is protected

- Vault contents are encrypted and decrypted only on people's devices (libsodium).
- Permissions are checked on the server, not only hidden in the apps. Sensitive steps ask for the password and code again.
- Only the server talks to AI providers. No AI key is in an app.
- One-time codes, PINs and passwords found in texts or notifications are dropped on the phone.
- In staging and production the server refuses to start with unsafe settings
  ([docs/logging-monitoring.md](docs/logging-monitoring.md)).

## If you run a server

Keep the platform keys file safe and separate from your backups, use HTTPS, install updates, and test restoring a backup.
Known limit: someone who controls the server could change the console's web pages, so seed phrases and private keys are
shown only in the phone app.
