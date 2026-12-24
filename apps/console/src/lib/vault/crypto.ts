/**
 * The web app's vault cryptography: the shared core (./core.ts) running on
 * libsodium-wrappers-sumo, the build of libsodium that includes Argon2id.
 */
import sodium from "libsodium-wrappers-sumo";

import type { VaultSodium } from "./core";

export * from "./core";

let ready: Promise<VaultSodium> | null = null;

export function loadSodium(): Promise<VaultSodium> {
  // Typed assignment, not a cast: the compiler checks this build provides everything.
  ready ??= sodium.ready.then(() => {
    const s: VaultSodium = sodium;
    return s;
  });
  return ready;
}
