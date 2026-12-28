/** A password sign-in just happened and the phone's lock hasn't been offered yet: the offer waits for the app to be open. */
let pending: string | null = null;

export function askLockOffer(username: string) {
  pending = username;
}

export function peekLockOffer(): string | null {
  return pending;
}

export function clearLockOffer() {
  pending = null;
}
