# Email

FamilyOS sends sign-in codes, password resets and notices by email. Use whichever service you like. There are two ways
to connect one; set the same settings on every backend part (web and jobs).

## A. SMTP

Works with almost any mailbox or email service, including your own mail server.

| Setting | Value |
|---|---|
| `EMAIL_HOST` | the service's SMTP server |
| `EMAIL_PORT` | usually `587` |
| `EMAIL_USE_TLS` | `true` |
| `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD` | the SMTP username and password it gives you |
| `DEFAULT_FROM_EMAIL` | the sender, for example `Our Family <notices@example.com>` |

## B. A provider's web API

Some hosting companies block outgoing SMTP, so emails time out. A web API isn't affected.

| Setting | Value |
|---|---|
| `EMAIL_PROVIDER` | `brevo`, `mailersend`, `mailgun`, `mailjet`, `postmark`, `resend`, `sendgrid` or `sparkpost` |
| `EMAIL_API_KEY` | the API key from that provider (not its SMTP password) |
| `EMAIL_API_SECRET` | Mailjet only: the secret key |
| `EMAIL_PROVIDER_DOMAIN` | Mailgun only: your sending domain |
| `EMAIL_API_URL` | Mailgun and SparkPost accounts in the EU: the provider's EU API address |
| `DEFAULT_FROM_EMAIL` | a sender you have verified with the provider, exactly |

With `EMAIL_PROVIDER` set, the `EMAIL_HOST` settings are ignored. The list lives in `backend/config/mail.py`;
[Anymail](https://anymail.dev) supports more providers, and adding one is one line there.

With neither, emails are printed to the backend's log, which is only useful in development.

## Choosing

Compare the free allowance, whether you need your own domain, and where the provider keeps its data. One family sends
few emails.

If the provider only accepts known server addresses, add your server's address there or turn that check off. The backend
log says "this server's IP address isn't authorised with the email service" when this is the cause.

## Your own domain

You can start without one if the provider lets you verify a single address, but messages are likelier to land in spam.
With a domain, add the SPF, DKIM and DMARC records the provider shows you, then send from an address on that domain.

## Test it

Do anything that emails you, such as confirming your recovery email in the app. If nothing arrives, look for
"Email not sent" in the backend log: it gives the reason without the address or the message.

## How emails look

- Every email has a plain version and a designed one, with the same words. It reads well with pictures blocked and in dark mode.
- The logo comes from your own server, at `WEB_APP_URL`. That address has to be reachable from the internet, or the logo won't
  show. Nothing in an email tracks who opened it.
- Emails about a notification never say what happened, only the kind ("Finance update"). The rest is in the app.
- The logos and the pictures for link previews are in `backend/apps/platform/notifications/brand_files`. If you change the
  console's logos, make them again with `tools/make-previews.mjs`.
