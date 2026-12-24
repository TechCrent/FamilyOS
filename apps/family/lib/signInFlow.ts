/** Fresh-install sign-in rules. Sync is absent once this install has signed in. */

export function entryMode(installHasSignedIn: boolean): "sync" | "password" {
  return installHasSignedIn ? "password" : "sync";
}

export function authenticatorVisible(opened: boolean): boolean {
  return opened;
}

export function includeAuthenticator(opened: boolean, code: string): string | undefined {
  if (!opened) return undefined;
  const trimmed = code.trim();
  return trimmed ? trimmed : undefined;
}
