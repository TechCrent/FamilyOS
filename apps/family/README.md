# Family app

The Android app for family members: every everyday part of FamilyOS, and the vault.

| | |
|---|---|
| Android package | `com.familyos.app` (change it in `app.json` for your own builds) |
| Built with | Expo 52, React Native |

Screens are in `app/`, shared parts in `design/`, logic and its tests in `lib/`, native code in `modules/`.

```bash
npm ci
npx expo run:android   # first time, and after native changes: builds and installs it
npm start              # later: opens the installed app
npm run typecheck
npm test
```

It has native code, so it doesn't run fully in Expo Go. Set `EXPO_PUBLIC_API_BASE_URL` to your server's address when the phone
can't reach `localhost` (an emulator uses `http://10.0.2.2:8000/api/v1`). Full steps: [docs/setup.md](../../docs/setup.md).
Builds for your family: [docs/hosting.md](../../docs/hosting.md).
