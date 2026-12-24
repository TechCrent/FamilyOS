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
