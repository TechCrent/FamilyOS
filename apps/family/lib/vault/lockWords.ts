/** What to say, and do, when the phone's lock doesn't open the vault. */

export type LockProblem = {
  /** Nothing to say: they backed out. */
  message: string | null;
  /** This phone's saved key is no good any more: forget it and use the passphrase. */
  forget: boolean;
};

const AGAIN = "Then turn on your phone's lock for the vault again.";

/** `error.code` comes from the phone's own part; the text is only read for the older fingerprint storage, which has no codes. */
export function lockProblem(error: unknown): LockProblem {
  const code = (error as { code?: string } | null)?.code || "";
  const text = error instanceof Error ? error.message : "";
  if (code === "ERR_CANCELLED" || /user cancel|cancell?ed|negative button/i.test(text)) return { message: null, forget: false };
  if (code === "ERR_LOCKED_OUT" || /too many attempts|locked ?out/i.test(text)) {
    return { message: "Too many tries. Wait a little, or use your vault passphrase.", forget: false };
  }
  if (code === "ERR_KEY_INVALID" || code === "ERR_NO_KEY" || /invalidated|could not decrypt|decrypt/i.test(text)) {
    return { message: `Your phone's lock changed. Use your vault passphrase this time. ${AGAIN}`, forget: true };
  }
  if (code === "ERR_NO_LOCK" || /no biometrics|not enrolled|no hardware|unsupported/i.test(text)) {
    return { message: "Set up a screen lock in your phone's settings first, or use your vault passphrase.", forget: false };
  }
  if (code === "ERR_SOFTWARE_KEY") return { message: "This phone can't keep the key safely. Use your vault passphrase.", forget: false };
  return { message: "Your phone's lock didn't work this time. Try again, or use your vault passphrase.", forget: false };
}
