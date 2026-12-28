# Updating the phone apps

The Android apps update from your own server, with no app store. iPhone apps can only update through the App Store.

## Each new version

1. Run `node scripts/release-number.mjs`. It raises the build number of all three apps. Android refuses an update whose
   number isn't higher.
2. Build the release APKs, signed with **your own release key**. Use the same key every time and keep a safe copy: with
   another key, everyone has to remove the app and install it again.
3. Console → **Operations → Phone apps**: choose the APK, say what's new (up to 3,000 characters) and publish. The
   server reads the app and version from the file, and refuses one that is older, unsigned, a debug build or signed with
   another key.
4. People get a notice, and an old version asks to update each time it is opened (**Update** or **Later**).
   They can also go there themselves: **Me → App update** (FamilyAI: **Settings → App update**).

The first version with this page has to be installed by hand. **Get the link**, on the same page, makes a short
address (`https://<your server>/get/...`) where a phone can download the family app and FamilyAI. It works for 30
days, for anyone who has it, so send it only to your family. The files alone open nothing: people still sign in. Family Circle has its own page, with an invite.

## Good to know

- The server keeps one build of each app, in the uploaded-files folder. That folder must be on a volume that survives a
  restart (docs/hosting.md).
- Publishing Family Circle replaces the file set in `CIRCLE_APP_FILE`, and the QR page gives out the published one.
- If you changed the apps' package names, change them in `APPS` in `backend/apps/platform/updates/services.py` too.

Why it works this way: docs/adr/0006-app-updates-from-our-own-server.md.
