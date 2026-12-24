/**
 * The mobile app's vault cryptography: the shared core (./core.ts, identical
 * to the web app's copy) running on native libsodium via react-native-libsodium.
 * That is a native module, so it needs the app's development build; it can't
 * run in Expo Go (see docs/setup.md, "Mobile").
 */
import type { VaultSodium } from "./core";

export * from "./core";

let ready: Promise<VaultSodium> | null = null;

export class VaultUnavailableError extends Error {}

export function loadSodium(): Promise<VaultSodium> {
  ready ??= (async () => {
    try {
      // Loaded lazily so the rest of the app still works in Expo Go.
      const lib = await import("react-native-libsodium");
      await lib.ready;
      // Typed assignment, not a cast: the compiler checks this build provides everything.
      const s: VaultSodium = lib;
      s.crypto_box_keypair(); // fails here if the native module isn't linked
      return s;
    } catch {
      ready = null;
      throw new VaultUnavailableError(
        "The vault needs the FamilyOS development build of the app. It can't run in Expo Go.",
      );
    }
  })();
  return ready;
}
