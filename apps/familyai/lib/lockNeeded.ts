/** Work that goes on by itself (a plan, a background question) may read private things, so while the family app is
 * locked the server refuses to start it (ADR 0005 C91). */
export const LOCK_NEEDED = "familyai_locked";

/** Runs it; if the server wants the phone's lock first, asks for that and runs it once more. `unlock` resolves false
 * when it couldn't ask here (the password screen came up instead): the refusal is then passed on, in its own words. */
export async function afterLock<T>(run: () => Promise<T>, unlock: () => Promise<boolean>): Promise<T> {
  try {
    return await run();
  } catch (err) {
    if ((err as { code?: string } | null)?.code !== LOCK_NEEDED || !(await unlock())) throw err;
    return run();
  }
}
