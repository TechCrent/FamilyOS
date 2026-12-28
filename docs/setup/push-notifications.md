# Push notifications

Push lets a phone show an alert while the app is closed. It is optional: without it, people see notices when they open
the app. On Android, Google delivers the alerts (Firebase Cloud Messaging) and Expo's push service passes them on from
your server. Both are free for a family, and both need **your own** projects, so nobody else can send to your phones.
It takes about 20 minutes, once.

Do this for the family app (`apps/family`, `com.familyos.app`) and, if you use them, Family Circle (`apps/outsider`,
`com.familyos.outsider`) and FamilyAI (`apps/familyai`, `com.familyos.ai`). If you changed a package name in `app.json`, use yours.

## 1. Expo

1. Sign up at **expo.dev** and create a project for each app.
2. Link each app to its project. In each app's folder: `npx eas-cli init --id <Project ID>`. This writes
   the project ID and owner into that app's `app.json`.

## 2. Firebase

1. At **console.firebase.google.com**, create a project. Google Analytics isn't needed.
2. **Add app → Android**, once for each package name above.
3. Download `google-services.json` (one file covers all of them) and save it in each app's folder.
4. In each `app.json`, under `android`, add `"googleServicesFile": "./google-services.json"`.

## 3. Let Expo send through Firebase

1. Firebase: gear icon → **Project settings** → **Service accounts** → **Generate new private key**.
2. Expo: each project → **Credentials** → **Android** → the package name → **FCM V1 service account key** → upload it.
3. Delete the key file from your computer. It is a secret: never commit it.

## 4. Turn it on

1. Set `PUSH_PROVIDER=expo` on every backend part. If you switched on Expo's extra push security, also set
   `EXPO_ACCESS_TOKEN`.
2. Rebuild and install the apps.
3. On each phone: **Me → Notifications → Phone notifications**. In FamilyAI: **Settings → Notifications**.
4. Close the app and have someone send you a message.

If nothing arrives, open Operations in the console: the Push card counts what was sent and what failed.

## What a notice says

- It says what kind of news it is ("You've been given a task"), never the title, a name or an amount. For a message it names who
  sent it, unless the person switches that off.
- One that arrives while the phone is locked says only "Task update" or "New message".
- Each person chooses more or less under **Me → Notifications**. Family news always says what happened.
- Google and Expo pass the notice on, so they could read those few words. What it is about stays on your server.

## Sounds and icons

Messages, tasks, the calendar, security, app updates and everything else each have their own sound, and their own switch in the
phone's settings. `tools/notice-kit.py` makes the sounds and the small icon. To use your family's own logo or tune, change them
there, run it, give a changed sound a new id in `apps/family/lib/noticeKinds.ts`, `apps/outsider/lib/noticeKinds.ts` and
`backend/apps/platform/notifications/channels.py`, and rebuild the apps.
