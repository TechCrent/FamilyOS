# The family app in a browser

People with an iPhone, or only a computer, can use the family app at a web address of its own. It is the same app, without
the vault, app updates and working offline. **It is off until you switch it on**, and then only for the people you choose.
Why it works this way: [ADR 0007](../adr/0007-family-app-on-the-web.md).

## Before you start

**Choose an address you will keep**, for example `https://home.example.com`. Passkeys belong to the address. If you change it
later, everyone needs a new code and a new passkey.

It can't be the console's address.

## On your own server

1. Point the new name at your server, with an `A` record like the first one.
2. In the server's settings file, set `FAMILY_WEB_ORIGIN=https://home.example.com` and add `home.example.com` to the end of
   `DJANGO_ALLOWED_HOSTS`. `FAMILY_WEB_NAME` is the name people see in their passkey list.
3. Deploy again. `deploy/deploy.sh` sees the address, builds the pages and starts them. The certificate is made by itself.

## On a hosting platform

Any host for plain files works.

1. Build the pages: `cd apps/family && npm ci && npm run web:build`. They land in `apps/family/dist`.
2. **Send `/api/v1/` on the same address to your server.** The sign-in cookie only works when both are on one address.
3. Send every other address that isn't a file to `/index.html`.
4. Send the headers in `apps/family/web/headers.json` with every page. They stop scripts from anywhere else.
5. Set `FAMILY_WEB_ORIGIN` on the server and add the name to `DJANGO_ALLOWED_HOSTS`.

Put only your main branch online. A test copy would reach your real server.

## Letting someone in

1. Console → **Security → Web version**: switch it on, then switch it on for the person. Under-18s can't be let in.
2. **Make a one-time code** and give it to them. It works once, for 24 hours.
3. They open the address, press **First time here**, and enter their username and the code.
4. They call you and read out the six-digit number on their screen. Type it in under **Approve**.
5. They make a passkey with their face, fingerprint or device PIN, and save ten recovery codes.

After that the passkey alone signs them in. Another browser needs a number read out again.

| If | Then |
|---|---|
| They lose their passkey | **I lost my passkey**, a recovery code, and your approval. The old passkeys stop working |
| They lose the recovery codes too | Make them a new one-time code |
| A browser isn't theirs any more | Console → **Security**, under their devices: **Revoke**. They can have three |

## What needs the passkey again

- **Money, votes, approvals and private access:** each one, every time. The passkey signs that exact request, so nothing can
  be changed on the way.
- **Exports, private files, deleting, sharing and contact details:** if the last check was over 5 minutes ago.

## Notices in the browser

Optional. Make a key on the server and set it as `WEB_PUSH_KEY`:

```sh
python manage.py generate_web_push_key
```

People then switch notices on under **Me**, in each browser. On an iPhone the app must be on the home screen first.

A notice carries nothing: it only says "You have a new notice". The browser's own company (Apple, Google, Mozilla or
Microsoft) learns that something was sent, and never what. Changing the key switches everyone's notices off.

## Limits you can set

- **A daily limit** for people who also have the Android app, for everyone or for one person. There is none to begin with.
- It locks after 10 minutes without use and signs out after 12 hours. If they say it is a shared computer: 5 minutes and one
  hour.

## Trying it on your own computer

```sh
cd apps/family
npm run web:build
npm run web:serve   # http://localhost:8082, with the API from http://localhost:8000
```

This sends the same protections as a real server does.
