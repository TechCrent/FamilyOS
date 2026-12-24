/**
 * Stage 7b: calls from this phone's call history, sent with a question only when the AI asks for them, with "Read
 * my calls" on and Android's permission given. Only the calls that match what the AI asked for leave the phone,
 * never the whole call log (ADR 0005 C19-C22; backend phone_calls.py).
 */

export type PhoneCall = { name: string; number: string; kind: string; at: number; seconds: number };
export type CallQuery = { from: string; to: string; who: string; kind: string };

export const MAX_CALLS = 50;

const digits = (s: string) => s.replace(/\D/g, "");

/** Same number whether written +233 24 400 0000 or 024 400 0000: compare the last nine digits. */
function sameNumber(a: string, b: string): boolean {
  const x = digits(a), y = digits(b);
  if (x.length < 6 || y.length < 6) return false;
  return x.slice(-9).endsWith(y.slice(-9)) || y.slice(-9).endsWith(x.slice(-9));
}

function matchesWho(call: PhoneCall, who: string): boolean {
  const w = who.trim().toLowerCase();
  if (!w) return true;
  if (digits(w).length >= 6) return sameNumber(call.number, w);
  const name = call.name.toLowerCase();
  return w.split(/\s+/).every((part) => name.includes(part));
}

/** The calls that match, newest first, at most 50. */
export function callsToSend(raw: PhoneCall[], q: CallQuery): PhoneCall[] {
  return [...raw]
    .sort((a, b) => b.at - a.at)
    .filter((c) => (q.kind === "any" || c.kind === q.kind) && matchesWho(c, q.who))
    .slice(0, MAX_CALLS)
    .map((c) => ({ name: (c.name || "").slice(0, 60), number: (c.number || "").slice(0, 30), kind: c.kind, at: c.at, seconds: c.seconds }));
}
