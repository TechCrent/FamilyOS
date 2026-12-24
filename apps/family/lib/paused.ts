/**
 * The emergency shutdown, seen from the app (an identical copy lives in both apps).
 * While the server is paused every call answers 503 with the code "service_paused". The app then covers
 * itself with the Paused screen, keeps the person signed in and their data in place, asks the server every
 * 30 seconds (and when the app comes back to the front) whether it is on again, and carries on by itself.
 */

export const PAUSED_CODE = "service_paused";
export const PAUSED_CHECK_MS = 30000;

/** Is this answer the server's "paused" refusal? */
export function isPausedResponse(status: number | undefined, code: string | undefined | null): boolean {
  return status === 503 && code === PAUSED_CODE;
}

/** Is this error one of those refusals? (Screens use it to stay quiet: the Paused screen already says it.) */
export function isPausedError(error: unknown): boolean {
  const e = error as { code?: string } | null;
  return Boolean(e && e.code === PAUSED_CODE);
}

/** What the public "paused?" answer says: true, false, or null when it isn't a clear answer. */
export function parsePausedAnswer(body: unknown): boolean | null {
  if (!body || typeof body !== "object") return null;
  const paused = (body as { paused?: unknown }).paused;
  return typeof paused === "boolean" ? paused : null;
}

type Listener = (paused: boolean) => void;
let paused = false;
const listeners = new Set<Listener>();
let waiting: (() => void)[] = [];

export function isPaused(): boolean {
  return paused;
}

export function setPaused(next: boolean): void {
  if (next === paused) return;
  paused = next;
  for (const listener of [...listeners]) listener(next);
  if (!next) {
    const run = waiting;
    waiting = [];
    for (const fn of run) fn();
  }
}

export function subscribePaused(listener: Listener): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

/** Resolves once the server is on again (at once when it already is). */
export function whenResumed(): Promise<void> {
  if (!paused) return Promise.resolve();
  return new Promise((resolve) => waiting.push(resolve));
}

/**
 * Asks the server whether it is paused, without a sign-in, and records the answer.
 * An unclear answer or no connection changes nothing. Returns the answer, or null.
 */
export async function checkPaused(
  base: string,
  fetcher: (url: string) => Promise<{ json: () => Promise<unknown> }> = (url) => fetch(url),
): Promise<boolean | null> {
  try {
    const response = await fetcher(`${base}/ops/paused/`);
    const answer = parsePausedAnswer(await response.json());
    if (answer !== null) setPaused(answer);
    return answer;
  } catch {
    return null;
  }
}

/** Clears the state (tests only). */
export function resetPaused(): void {
  paused = false;
  listeners.clear();
  waiting = [];
}
