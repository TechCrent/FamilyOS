/**
 * Some actions need the passkey again (backend family_web/actions.py). The server says so when one is tried; this asks
 * the person, and the request is sent once more with the answer.
 */
import { b64url } from "./deviceKey.web";
import { askPasskey, type Challenge } from "./passkey";
import { isQuiet } from "./touchActivity";

export type Question = { words: string; amount: string; use: () => Promise<void> };
type Send = <T>(path: string, init: RequestInit) => Promise<T>;
type Failure = { code?: string; details?: Challenge & { words?: string; amount?: string } };

/** Shows the question. Settles once the passkey was used, or fails when the person says no. */
let show: ((question: Question) => Promise<void>) | null = null;
export function setPasskeyAsker(next: typeof show): void {
  show = next;
}

/** Several requests can need it at once (a page with two private files): they share one question. */
let checking: Promise<void> | null = null;

async function checkAgain(send: Send): Promise<void> {
  const challenge = await send<Challenge>("/family-web/confirm/options/", { method: "POST" });
  await show?.({ words: "Use your passkey to carry on", amount: "", use: async () => {
    const credential = await askPasskey(challenge);
    await send("/family-web/confirm/", { method: "POST", body: JSON.stringify({ challenge_id: challenge.challenge_id, credential }) });
  } });
}

/** The headers to send the request again with, or null when this failure has nothing to do with a passkey. */
export async function answerPasskey(error: unknown, send: Send): Promise<Record<string, string> | null> {
  const { code, details } = (error || {}) as Failure;
  if (!show || isQuiet()) return null; // a page refreshing by itself never asks
  if (code === "step_up_required") {
    checking ||= checkAgain(send).finally(() => { checking = null; });
    await checking;
    return {};
  }
  if (code !== "passkey_needed" || !details) return null;
  let answer = "";
  await show({ words: details.words || "Confirm this", amount: details.amount || "", use: async () => {
    const credential = await askPasskey(details);
    answer = b64url(new TextEncoder().encode(JSON.stringify({ challenge_id: details.challenge_id, credential })));
  } });
  return { "X-Passkey-Answer": answer };
}
