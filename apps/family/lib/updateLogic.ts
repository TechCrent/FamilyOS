/** Updating the app from its own server: the small decisions, kept apart from the phone so they can be tested.
 *  The family app, Family Circle and FamilyAI have the same file. */

export type Build = { app: string; version_code: number; version: string; notes: string; size: number; sha256: string };

/** Asked at every start, and when they come back to an app left open this long. */
export const ASK_AGAIN_MS = 60 * 60 * 1000;

export const megabytes = (bytes: number) => `${Math.max(1, Math.round(bytes / (1024 * 1024)))} MB`;

export const percentOf = (done: number, total: number) => (total > 0 ? Math.min(100, Math.max(0, Math.floor((done / total) * 100))) : 0);

/** Whether to ask again. `last` is when it was last asked since the app started; a clock set back counts as time. */
export const dueToAsk = (last: number | null, now: number) => last === null || last > now || now - last >= ASK_AGAIN_MS;

const FAILED: Record<string, string> = {
  network: "The download stopped. Check your connection, then carry on.",
  refused: "This phone's sign-in has changed. Sign in again, then check for updates.",
  gone: "That version isn't there any more. Check for updates again.",
  paused: "This is switched off for now. Try again later.",
  space: "There isn't enough space on this phone.",
  wrong: "The file couldn't be verified, so it was removed. Check for updates again.",
};
export const failedText = (why: string) => FAILED[why] || FAILED.network;

/** After these, the version found is no longer the one to download: check again first. */
export const mustCheckAgain = (why: string) => why === "gone" || why === "wrong" || why === "refused";
