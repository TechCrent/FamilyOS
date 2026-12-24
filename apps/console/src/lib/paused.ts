/**
 * Emergency shutdown, as the console sees it. While the server is paused every call answers 503 with the
 * code "service_paused" (docs: shutdown contract). The page then shows one short Paused screen, keeps the
 * person signed in, and carries on by itself once the server says it is back.
 */

export const PAUSED_CODE = "service_paused";
export const PAUSED_EVENT = "fos:paused";
export const PAUSED_POLL_MS = 30_000;
export const SHUT_DOWN_WORD = "SHUT DOWN";
export const TURN_ON_WORD = "TURN ON";
/** The locked page that turns the service back on; it works with no session. */
export const PAUSED_PAGE = "/paused";

/** True for a server answer that means "switched off for now". */
export function isPausedAnswer(status: number, body: unknown): boolean {
  if (status !== 503 || !body || typeof body !== "object") return false;
  const error = (body as { error?: { code?: unknown } }).error;
  return error?.code === PAUSED_CODE;
}

/** The typed confirmation word: spaces and case don't matter, the words do. */
export function wordMatches(typed: string, word: string): boolean {
  const squash = (value: string) => value.trim().replace(/\s+/g, " ").toUpperCase();
  return squash(typed) === word;
}

/** An authenticator code with any spaces or dashes taken out. */
export function cleanCode(code: string): string {
  return code.replace(/[\s-]+/g, "");
}

let paused = false;
const listeners = new Set<() => void>();

export function isPaused(): boolean {
  return paused;
}

export function setPaused(next: boolean) {
  if (paused === next) return;
  paused = next;
  listeners.forEach((fn) => fn());
  if (typeof window !== "undefined") window.dispatchEvent(new Event(PAUSED_EVENT));
}

export function subscribePaused(fn: () => void): () => void {
  listeners.add(fn);
  return () => {
    listeners.delete(fn);
  };
}

/** Whether the pause screen belongs on this page: everywhere except the page that lifts it. */
export function showsPausedScreen(pathname: string): boolean {
  return pathname !== PAUSED_PAGE && !pathname.startsWith(`${PAUSED_PAGE}/`);
}
