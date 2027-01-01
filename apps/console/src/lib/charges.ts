/**
 * Charges on money going out: the answer the server gives for
 * "what will this cost to send?", the line on a form, what it sends, and how a bank's or network's charges read.
 * The server works the figure out and decides whether it applies; this only shows, lets it be changed or removed, and sends it.
 */
export type Movement = { key: string; label: string };
export type Suggestion = {
  applies: boolean; charge: string | null; movement: string | null; movements: Movement[]; provider: string | null;
  known: boolean; checked: boolean; currency: string | null;
};
/** Where a charge was worked out for, or typed on. */
export type Asked = { account: string; to: string; amount: string };
/** What the field keeps between renders (it is stored as text in the form). */
export type ChargeState = {
  amount: string; movement: string;
  /** A charge was typed: a new suggestion never replaces it. */
  edited: boolean;
  /** Taken off for this account: stays off until the account changes. */
  removedFor: string | null;
  /** This field's own name in the store that lets a submit wait for an answer. */
  uid: string;
  /** The account (and, for a suggestion, the amount and destination) this charge belongs to. Only a charge for the form as it is now is sent. */
  forAccount: string; forAmount: string; forTo: string;
  /** The form as it is now. */
  cur: Asked;
};

export const NO_ASK: Asked = { account: "", to: "", amount: "" };
export const NO_CHARGE: ChargeState = { amount: "", movement: "", edited: false, removedFor: null, uid: "", forAccount: "", forAmount: "", forTo: "", cur: NO_ASK };
export const encodeCharge = (c: ChargeState): string => JSON.stringify(c);
const str = (v: unknown): string => (typeof v === "string" ? v : "");
export function parseCharge(value: string | undefined | null): ChargeState {
  try {
    const v = JSON.parse(value || "") as Partial<ChargeState> | null;
    if (v && typeof v === "object") {
      const cur = (v.cur || {}) as Partial<Asked>;
      return { amount: str(v.amount), movement: str(v.movement), edited: v.edited === true, removedFor: typeof v.removedFor === "string" ? v.removedFor : null,
        uid: str(v.uid), forAccount: str(v.forAccount), forAmount: str(v.forAmount), forTo: str(v.forTo), cur: { account: str(cur.account), to: str(cur.to), amount: str(cur.amount) } };
    }
  } catch { /* nothing chosen */ }
  return NO_CHARGE;
}

const cents = (v: string): number => Math.round(Number(v) * 100);
const isMoney = (v: string): boolean => /^\d+(\.\d{1,2})?$/.test(v.trim());
/** The amount as the server is asked about it: "0" until it is one. */
export const normAmount = (v: string): string => (isMoney(v) && cents(v) > 0 ? v.trim() : "0");

/** The charge as a number above zero, or null. */
export function chargeAmount(c: ChargeState): string | null {
  const v = c.amount.trim();
  return isMoney(v) && cents(v) > 0 ? v : null;
}

/**
 * What a money-out request carries: `charge` and `charge_movement`, or nothing. A charge goes only when it belongs to the account chosen
 * now, and (when it was worked out rather than typed) to the amount and destination now, so an old one is never sent for a new payment.
 */
export function chargeBody(value: unknown, account: string | null | undefined): { charge?: string; charge_movement?: string } {
  if (!account) return {}; // a request with no account chosen must never carry one
  const c = parseCharge(typeof value === "string" ? value : "");
  const amount = chargeAmount(c);
  if (!amount || c.forAccount !== account) return {};
  if (!c.edited && (c.forAmount !== normAmount(c.cur.amount) || c.forTo !== c.cur.to)) return {};
  return { charge: amount, ...(c.movement ? { charge_movement: c.movement } : {}) };
}

/** A plain sentence when the typed charge can't be sent, else null. */
export function chargeProblem(value: unknown): string | null {
  const c = parseCharge(typeof value === "string" ? value : "");
  const v = c.amount.trim();
  return v && !isMoney(v) ? "Write the charge like 0.75." : null;
}

/** "GHS 100.75": what leaves the account, the amount and the charge together. */
export function totalLeaving(amount: string, charge: string | null): string | null {
  if (!charge || !isMoney(amount) || !isMoney(charge)) return null;
  return ((cents(amount) + cents(charge)) / 100).toFixed(2);
}

/** The field when the form's account, destination or amount is now `cur`: a charge for another account is dropped, typed or not. */
export function syncCurrent(now: ChargeState, cur: Asked, uid: string): ChargeState {
  const base = now.forAccount && now.forAccount !== cur.account ? { ...NO_CHARGE } : now;
  const same = base.cur.account === cur.account && base.cur.to === cur.to && base.cur.amount === cur.amount && base.uid === uid;
  return same ? base : { ...base, uid, cur };
}

/** The field after a typed change. Emptying it takes the charge off for this account (it is not "typed" any more). */
export function typeCharge(now: ChargeState, v: string): ChargeState {
  return v.trim()
    ? { ...now, amount: v, edited: true, removedFor: null, forAccount: now.cur.account }
    : { ...now, amount: "", edited: false, removedFor: now.cur.account, forAccount: now.cur.account };
}

/** After the server's answer to `asked`. Returns the next state, or null to leave it as it is (also for a late answer). */
export function applySuggestion(now: ChargeState, answer: Suggestion, asked: Asked): ChargeState | null {
  if (now.cur.account !== asked.account) return null; // the account changed since
  const keep = { uid: now.uid, cur: now.cur };
  if (!answer.applies) return now.amount || now.movement ? { ...NO_CHARGE, ...keep } : null;
  if (now.edited) return now.movement || !answer.movement ? null : { ...now, movement: answer.movement };
  if (now.removedFor !== null && now.removedFor === asked.account) return null;
  const amount = answer.charge ?? "";
  const movement = answer.movement ?? "";
  const next = { ...now, amount, movement, edited: false, removedFor: null, forAccount: asked.account, forAmount: normAmount(asked.amount), forTo: asked.to };
  return JSON.stringify(next) === JSON.stringify(now) ? null : next;
}

/** When no answer came: whatever was worked out for another payment is dropped, so nothing old is sent. */
export function dropWorkedOut(now: ChargeState): ChargeState | null {
  return now.edited || !now.amount ? null : { ...now, amount: "", movement: "", forAmount: "", forAccount: "" };
}

/** The request for a suggestion, or null while an account isn't chosen. */
export function suggestQuery(p: { account: string; to?: string | null; amount: string; movement?: string | null }): string | null {
  if (!p.account) return null;
  const q = new URLSearchParams({ account_id: p.account, amount: normAmount(p.amount) });
  if (p.to) q.set("to_account_id", p.to);
  if (p.movement) q.set("movement", p.movement);
  return q.toString();
}

/* ---------- Banks and mobile money ---------- */

export type Step = { up_to: string | null; flat: string; percent: string; min: string | null; max: string | null };
export type Rates = Record<string, Step[]>;
export type Provider = {
  id: string; name: string; kind: "bank" | "mobile"; kind_label: string; rates: Rates; source: string; checked: boolean; own: boolean; can_edit: boolean;
};
export type ProviderList = { providers: Provider[]; movements: { mobile: Movement[]; bank: Movement[] }; can_edit: boolean };

const num = (v: string | null | undefined): number => Number(v ?? 0) || 0;
const plain = (v: string | number | null | undefined): string => String(Number(v ?? 0));

/** One step in words: "Free", "0.75%", "7.50", "1% (at least 0.50, at most 20)". */
export function stepWords(s: Step): string {
  const flat = num(s.flat), pct = num(s.percent);
  if (!flat && !pct) return "Free";
  const parts = [pct ? `${plain(s.percent)}%` : null, flat ? (pct ? `+ ${plain(s.flat)}` : plain(s.flat)) : null].filter(Boolean).join(" ");
  const limits = [s.min ? `at least ${plain(s.min)}` : null, s.max ? `at most ${plain(s.max)}` : null].filter(Boolean).join(", ");
  return limits ? `${parts} (${limits})` : parts;
}

/** A movement's steps on one line: "Free to 100, then 0.75% to 1,000, then 7.50". */
export function stepsLine(steps: Step[] | undefined | null): string {
  if (!steps?.length) return "Not set";
  return steps.map((s, i) => {
    const w = stepWords(s);
    const to = s.up_to === null || s.up_to === undefined ? null : `to ${Number(s.up_to).toLocaleString("en-GB")}`;
    const head = i === 0 ? w : `then ${w.charAt(0) === "F" ? w.toLowerCase() : w}`;
    return to ? `${head} ${to}` : head;
  }).join(", ");
}

/** The charges a provider has, one line per movement, in the order the server names them. */
export function ratesLines(rates: Rates | undefined | null, movements: Movement[]): { key: string; label: string; line: string }[] {
  return movements.filter((m) => rates?.[m.key]?.length).map((m) => ({ key: m.key, label: m.label, line: stepsLine(rates?.[m.key]) }));
}

/** Steps as they are typed in the form (everything text). */
export type StepDraft = { up_to: string; flat: string; percent: string; min: string; max: string };
export const EMPTY_STEP: StepDraft = { up_to: "", flat: "", percent: "", min: "", max: "" };
export const toDrafts = (steps: Step[] | undefined | null): StepDraft[] => (steps?.length
  ? steps.map((s) => ({ up_to: s.up_to ?? "", flat: s.flat ?? "", percent: s.percent ?? "", min: s.min ?? "", max: s.max ?? "" }))
  : [{ ...EMPTY_STEP }]);

/** What's wrong with a movement's typed steps, in plain words, or null. Empty means no charge set for it. */
export function stepsProblem(rows: StepDraft[]): string | null {
  const used = rows.filter((r) => Object.values(r).some((v) => v.trim()));
  if (!used.length) return null;
  const bad = (v: string) => v.trim() !== "" && !/^\d+(\.\d{1,4})?$/.test(v.trim());
  if (used.some((r) => bad(r.up_to) || bad(r.flat) || bad(r.percent) || bad(r.min) || bad(r.max))) return "Write each figure as a number like 0.75.";
  const last = used[used.length - 1];
  if (used.slice(0, -1).some((r) => !r.up_to.trim())) return "Only the last step can have no upper limit.";
  if (last.up_to.trim()) return "Leave the last step's \"up to\" empty: it covers everything above.";
  const tops = used.slice(0, -1).map((r) => Number(r.up_to));
  if (tops.some((t, i) => i > 0 && t <= tops[i - 1])) return "Each step must go higher than the one before.";
  return null;
}

/** The steps the server takes: only filled rows, the last with no upper limit. */
export function draftsToSteps(rows: StepDraft[]): Step[] {
  const used = rows.filter((r) => Object.values(r).some((v) => v.trim()));
  return used.map((r, i) => ({
    up_to: i === used.length - 1 || !r.up_to.trim() ? null : r.up_to.trim(),
    flat: r.flat.trim() || "0", percent: r.percent.trim() || "0", min: r.min.trim() || null, max: r.max.trim() || null,
  }));
}

/** Providers grouped for the page: mobile money, then banks, each by name. */
export function groupProviders(list: Provider[]): { kind: "mobile" | "bank"; title: string; rows: Provider[] }[] {
  const by = (k: "mobile" | "bank") => list.filter((p) => p.kind === k).sort((a, b) => a.name.localeCompare(b.name));
  return [{ kind: "mobile" as const, title: "Mobile money", rows: by("mobile") }, { kind: "bank" as const, title: "Banks", rows: by("bank") }].filter((g) => g.rows.length);
}

/* ---------- editing a provider's (or an account's) charges ---------- */

export type RateDrafts = Record<string, StepDraft[]>;

/** Every movement, filled from what is set. A movement with nothing set has one empty step to type into. */
export function draftsFromRates(rates: Rates | undefined | null, movements: Movement[]): RateDrafts {
  return Object.fromEntries(movements.map((m) => [m.key, toDrafts(rates?.[m.key])]));
}

/** What is sent as `rates`: only movements that have steps. */
export function ratesFromDrafts(d: RateDrafts): Rates {
  const out: Rates = {};
  for (const [key, rows] of Object.entries(d)) {
    const steps = draftsToSteps(rows);
    if (steps.length) out[key] = steps;
  }
  return out;
}

/** The first thing wrong with the typed charges, in plain words, or null. */
export function ratesProblem(d: RateDrafts, movements: Movement[]): string | null {
  for (const m of movements) {
    const problem = stepsProblem(d[m.key] || []);
    if (problem) return `${m.label}: ${problem}`;
  }
  return null;
}

export const encodeDrafts = (d: RateDrafts): string => JSON.stringify(d);
export function parseDrafts(value: string | undefined | null): RateDrafts {
  try {
    const v = JSON.parse(value || "") as RateDrafts | null;
    if (v && typeof v === "object" && !Array.isArray(v)) return v;
  } catch { /* nothing typed */ }
  return {};
}
