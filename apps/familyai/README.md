# FamilyAI

An optional Android assistant. It answers from the records the person may already see, and does things only within the
limits in [ADR 0004](../../docs/adr/0004-familyai-acting-after-confirmation.md). It needs the family app on the same phone,
signed in and signed with the same key.

| | |
|---|---|
| Android package | `com.familyos.ai` (change it in `app.json` for your own builds) |
| Built with | Expo 52, React Native |

Voice runs on the phone (`modules/voice`); the build downloads its library, and the phone downloads its models when they are
first needed. Their licences: [docs/third-party.md](../../docs/third-party.md). The blocked apps are listed in
`modules/phone-actions` and on the server: change both together.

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
