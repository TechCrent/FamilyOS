# Updating the phone apps

The Android apps update from your own server, with no app store. iPhone apps can only update through the App Store.

## Each new version

1. Run `node scripts/release-number.mjs`. It raises the build number of all three apps. Android refuses an update whose
   number isn't higher.
2. Build **two release files for each app**, one for 64-bit phones and one for 32-bit phones, signed with **your own release
   key**. Use the same key every time and keep a safe copy: with another key, everyone has to remove the app and install it
   again. In the app's `android` folder:

   ```sh
   ./gradlew assembleRelease -PreactNativeArchitectures=arm64-v8a      # 64-bit: most phones
   ./gradlew assembleRelease -PreactNativeArchitectures=armeabi-v7a    # 32-bit: older phones
   ```

   Both write `app/build/outputs/apk/release/app-release.apk`, so copy the first one away before the second build. Never add
   `-Pandroid.injected.build.abi`: phones refuse to install that kind of file.
3. Console → **Operations → Phone apps**: upload both files of the app, and say what's new (up to 3,000 characters).
   **Phones are told only when both files of the same version are there.** Until then everyone keeps the version before. The
   server reads the app, version and kind of phone from each file. It refuses one that is older, unsigned, a debug build,
   signed with another key, in the wrong place, or missing a part the app needs to open.
4. People get a notice, and an old version asks to update each time it is opened (**Update** or **Later**).
   They can also go there themselves: **Me → App update** (FamilyAI: **Settings → App update**).

The first version with this page has to be installed by hand. **Get the link**, on the same page, makes a short
address (`https://<your server>/get/...`) where a phone can download the family app and FamilyAI. It works for 30
days, for anyone who has it, so send it only to your family. The files alone open nothing: people still sign in. Family Circle has its own page, with an invite.

## Good to know

- The page shows how much room the server has. Old files are deleted only after the new pair is in, so for a moment there
  must be room for both pairs. A file that won't fit is refused before it is sent.
- The download page gives the 64-bit file, with **Older phone?** under it for the 32-bit one.
- Someone who only wants FamilyAI gets it from the family app: **FamilyAI → The app → Get FamilyAI**. That page gives nothing
  else, and doesn't mention the family app. If FamilyAI is already on the phone, the same button opens it.
- The server keeps the newest version of each app, in the uploaded-files folder. That folder must be on a volume that survives a
  restart (docs/hosting.md).
- Publishing Family Circle replaces the file set in `CIRCLE_APP_FILE`, and the QR page gives out the published one.
- If you changed the apps' package names, change them in `APPS` in `backend/apps/platform/updates/services.py` too.

Why it works this way: docs/adr/0006-app-updates-from-our-own-server.md.
