# Patches for the phone apps

Expo 52 and React Native 0.76 ask for old versions of some build tools that have known security problems. Each phone
app's `package.json` replaces them with fixed versions (`overrides`). A few files still call the old versions' API, so
the patches here change those lines. `npm ci` applies them (`postinstall`), and stops with an error if one doesn't fit.

| Patch | Why |
|---|---|
| `@expo/cli` | `tar` 8 takes its input as an option; `minimatch` 11 has no default export |
| `@expo/fingerprint`, `@expo/metro-config`, `node-dir` | `minimatch` 11 has no default export |
| `metro` | `image-size` 2 has a named export and reads file contents, not paths |
| `query-string` | `decode-uri-component` 0.5 is an ES module. This is the only patch that ends up inside the apps |
| `rimraf` | `glob` 15 returns a promise instead of taking a callback |

All three apps share this folder, so keep their versions of these packages the same. When you move to a newer Expo,
remove the overrides and patches it no longer needs.
