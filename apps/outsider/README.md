# Family Circle

The Android app for people outside the family, such as tenants, contractors, mentors or close friends. They sign in with
their own kind of account and see only what is shared with them, for as long as it is shared.

| | |
|---|---|
| Android package | `com.familyos.outsider` (change it in `app.json` for your own builds) |
| Built with | Expo 52, React Native |

In code it is called the "outsider" app. It can't be used on a phone that has the family app.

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
