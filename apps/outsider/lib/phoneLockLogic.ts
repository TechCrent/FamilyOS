/**
 * The decisions behind signing in with the phone's own lock, kept apart from the screens so they can be tested.
 * Nothing here opens an account: only the server, after checking a signature, does.
 */

export type LockEntry = { username: string; name: string; lockId: string; alias: string; protection?: string };

/** After this many failed or backed-out prompts in a row, the password takes the main place. */
export const MAX_PROMPT_FAILURES = 3;

/** The name of one person's key on this phone: two people on one phone never share a key. */
export function aliasFor(username: string): string {
  return `fos_phone_lock_${username.trim().toLowerCase().replace(/[^a-z0-9._-]/g, "_")}`;
}

export function parseEntries(raw: string | null): LockEntry[] {
  if (!raw) return [];
  try {
    const list = JSON.parse(raw);
    if (!Array.isArray(list)) return [];
    return list.filter((e) => e && typeof e.username === "string" && typeof e.lockId === "string" && typeof e.alias === "string"
      && e.alias === aliasFor(e.username)).map((e) => ({ username: e.username, name: String(e.name || e.username), lockId: e.lockId, alias: e.alias, protection: e.protection }));
  } catch {
    return [];
  }
}

export function withEntry(list: LockEntry[], entry: LockEntry): LockEntry[] {
  return [...list.filter((e) => e.username.toLowerCase() !== entry.username.toLowerCase()), entry];
}

export function withoutEntry(list: LockEntry[], username: string): LockEntry[] {
  return list.filter((e) => e.username.toLowerCase() !== username.toLowerCase());
}

export function entryFor(list: LockEntry[], username: string | null | undefined): LockEntry | null {
  if (!username) return null;
  return list.find((e) => e.username.toLowerCase() === username.trim().toLowerCase()) || null;
}

/** Offered once, after a normal password sign-in, on a phone with a lock, to someone who hasn't got it on. */
export function shouldOffer(s: {
  pending: boolean; supported: boolean; hasLocalLock: boolean; alreadyOffered: boolean;
  signedIn: boolean; firstTime: boolean; twoStepBlocked: boolean;
}): boolean {
  return s.pending && s.supported && !s.hasLocalLock && !s.alreadyOffered && s.signedIn && !s.firstTime && !s.twoStepBlocked;
}

/** What the sign-in screen shows first. The password is always one tap away, and shown at once without a saved lock. */
export function signInView(entries: LockEntry[], opts: { chosen: string | null; failures: number; passwordChosen: boolean }):
  { view: "lock" | "password"; entry: LockEntry | null } {
  if (opts.passwordChosen || opts.failures >= MAX_PROMPT_FAILURES || entries.length === 0) return { view: "password", entry: null };
  const entry = entryFor(entries, opts.chosen) || entries[0];
  return { view: "lock", entry };
}

export type Outcome = {
  /** again: try the prompt again. quiet: backed out, say nothing. password: the password is the way now.
   *  forget: this phone's copy is no good (drop it, ask for the password). code: the authenticator code is needed first. */
  action: "again" | "quiet" | "password" | "forget" | "code";
  failures: number;
  message: string | null;
};

const NOT_NOW = "That didn't work. Try again, or use your password.";
const PASSWORD = "Use your password to sign in this time.";

/** What to do after the phone's own prompt (the native module's error code) or the server said no. */
export function outcome(error: { code?: string; details?: unknown } | null | undefined, failures: number): Outcome {
  const code = error?.code;
  const next = failures + 1;
  const worn = (message: string): Outcome => next >= MAX_PROMPT_FAILURES ? { action: "password", failures: next, message: PASSWORD } : { action: "again", failures: next, message };
  if (code === "ERR_CANCELLED") return next >= MAX_PROMPT_FAILURES ? { action: "password", failures: next, message: null } : { action: "quiet", failures: next, message: null };
  if (code === "ERR_LOCKED_OUT") return { action: "password", failures: MAX_PROMPT_FAILURES, message: "The phone's lock is paused after too many tries. Use your password." };
  if (code === "ERR_KEY_INVALID" || code === "ERR_NO_KEY") return { action: "forget", failures: next, message: "Your phone's lock changed. Use your password, then turn the lock on again." };
  if (code === "too_many_attempts") return { action: "password", failures: MAX_PROMPT_FAILURES, message: "Too many tries. Use your password." };
  if (code === "mfa_required") return { action: "code", failures, message: "Enter the code from your authenticator app, or a recovery code." };
  if (code === "network_error") return { action: "again", failures, message: "Can't reach the server. Check your connection and try again." };
  const forget = Boolean((error?.details as { error?: { details?: { forget?: boolean } }; forget?: boolean } | undefined)?.forget);
  if (forget) return { action: "forget", failures: next, message: PASSWORD };
  return worn(NOT_NOW);
}

/** The prompt's wording: whose account is being opened, and why. */
export function promptWords(purpose: "signin" | "unlock" | "enrol", name: string): { title: string; details: string } {
  if (purpose === "unlock") return { title: "Unlock", details: `Opens the account of ${name}.` };
  if (purpose === "enrol") return { title: "Turn on phone lock", details: `For the account of ${name}.` };
  return { title: `Sign in as ${name}`, details: "Use your phone's lock." };
}
