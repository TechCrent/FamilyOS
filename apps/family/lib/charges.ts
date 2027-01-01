/**
 * Bank and mobile money charges. The server works the charge out; these
 * only choose when to ask, keep what the person typed, and build what is sent. A charge is its own money out.
 */

export type Movement = { key: string; label: string };
/** GET finance/charges/suggest/ */
export type Suggestion = {
  applies: boolean;
  charge: string | null;
  movement?: string | null;
  movements?: Movement[];
  provider?: string | null;
  known?: boolean;
  checked?: boolean;
  currency?: string;
};
/** What the person has done to the line since the account last changed. */
export type ChargeEdit = { mode: "auto" | "typed" | "removed"; typed: string; movement: string };
export const FRESH_EDIT: ChargeEdit = { mode: "auto", typed: "", movement: "" };

export const SUGGEST_DELAY_MS = 400;
const cents = (v: string): number => Math.round(Number(v) * 100);

/** A charge written like 0.75, 5 or 12.50: more than nothing. */
export function isChargeAmount(value: string): boolean {
  return /^\d+(\.\d{1,2})?$/.test(value.trim()) && cents(value) > 0;
}

/** The charge is asked for only once the money, and where it leaves from, are known. */
export function mayAsk(accountId: string, amount: string): boolean {
  return Boolean(accountId) && /^\d+(\.\d{1,2})?$/.test(amount.trim()) && Number(amount) > 0;
}

export function suggestPath(p: { accountId: string; amount: string; toAccountId?: string; movement?: string }): string {
  const q = [`account_id=${encodeURIComponent(p.accountId)}`, `amount=${encodeURIComponent(p.amount.trim())}`];
  if (p.toAccountId) q.push(`to_account_id=${encodeURIComponent(p.toAccountId)}`);
  if (p.movement) q.push(`movement=${encodeURIComponent(p.movement)}`);
  return `/finance/charges/suggest/?${q.join("&")}`;
}

/** What the line shows: nothing typed or removed means the server's number. "" when there is no charge. */
export function chargeAmount(edit: ChargeEdit, s: Suggestion | null): string {
  if (!s || !s.applies) return "";
  if (edit.mode === "removed") return "";
  if (edit.mode === "typed") return isChargeAmount(edit.typed) ? edit.typed.trim() : "";
  return s.charge && isChargeAmount(s.charge) ? s.charge : "";
}

/** The kind of movement to send: the person's choice, else the server's guess. */
export function chargeMovement(edit: ChargeEdit, s: Suggestion | null): string {
  return edit.movement || s?.movement || "";
}

/** Chips for the kind of movement only when it isn't settled by a chosen to-account. */
export function movementChoices(s: Suggestion | null, toAccountId?: string): Movement[] {
  if (!s || !s.applies || toAccountId) return [];
  return (s.movements || []).length > 1 ? (s.movements as Movement[]) : [];
}

/** For a body being built: the two keys, or nothing at all (left out when removed, empty or zero). */
export function chargeBody(amount: string, movement: string): { charge?: string; charge_movement?: string } {
  if (!isChargeAmount(amount)) return {};
  return { charge: amount.trim(), ...(movement ? { charge_movement: movement } : {}) };
}

/** The charge a ChoiceSheet "charge" field handed back (`<name>` and `<name>_movement`), as keys for a body. */
export function chargeFrom(values: Record<string, string>, name = "charge"): { charge?: string; charge_movement?: string } {
  return chargeBody(values[name] || "", values[`${name}_movement`] || "");
}

/** "+ GHS 0.75 charge", for the line under a record. */
export function chargeNote(amount: string | null | undefined, currency = ""): string {
  const n = Number(amount);
  if (!amount || !Number.isFinite(n) || n <= 0) return "";
  return `+ ${currency ? `${currency} ` : ""}${n.toLocaleString("en-GB", { minimumFractionDigits: 2, maximumFractionDigits: 2 })} charge`;
}

/** Sums two amounts without floating-point crumbs: "100.00" + "0.75" = "100.75". */
export function plusCharge(amount: string, charge: string): string {
  if (!isChargeAmount(charge) || !Number.isFinite(Number(amount))) return amount;
  return ((cents(amount) + cents(charge)) / 100).toFixed(2);
}

/**
 * What saving the edit sheet on a record sends: `amount` "" removes the charge, null sends nothing. A blank or half-typed box
 * is never a removal (that is the Remove button), and nothing is added while there is no charge to add.
 */
export function editedChargeAmount(p: { shown: boolean; edit: ChargeEdit; worked: string; hasCharge: boolean }): { amount: string | null; problem: string | null } {
  const typed = p.edit.typed.trim();
  if (p.edit.mode === "typed" || !p.shown) {
    if (!typed) return { amount: null, problem: "Write the charge, e.g. 0.75. To take it off, use Remove the charge." };
    if (!isChargeAmount(typed)) return { amount: null, problem: "Write the charge like 0.75." };
    return { amount: typed, problem: null };
  }
  if (p.edit.mode === "removed") return p.hasCharge ? { amount: "", problem: null } : { amount: null, problem: null };
  return p.worked ? { amount: p.worked, problem: null } : { amount: null, problem: "There is no charge to add. Tap Add a charge to write one." };
}

/** Explains a typed charge that can't be sent, or null. */
export function chargeProblem(typed: string): string | null {
  const v = typed.trim();
  if (!v) return null;
  return isChargeAmount(v) ? null : "Write the charge like 0.75.";
}

// --- banks, wallets and their charges ---------------------------------------------------------------------------------------

export type RateStep = { up_to: string | null; flat: string | number; percent: string | number; min: string | number | null; max: string | number | null };
export type Rates = Record<string, RateStep[]>;
export type Provider = { id: string; name: string; kind: "bank" | "mobile"; kind_label?: string; rates: Rates; source?: string; checked?: boolean; own?: boolean; can_edit?: boolean };
export type ProviderList = { providers: Provider[]; movements: Record<string, Movement[]>; can_edit?: boolean };
/** A step as it is typed: every box is text. */
export type StepDraft = { up_to: string; flat: string; percent: string; min: string; max: string };
export type RatesDraft = Record<string, StepDraft[]>;
export const MAX_STEPS = 8;
export const NEW_PROVIDER = "__new__";

const text = (v: string | number | null | undefined): string => (v === null || v === undefined ? "" : String(v));
export const emptyStep = (): StepDraft => ({ up_to: "", flat: "", percent: "", min: "", max: "" });

export function ratesToDraft(rates: Rates | null | undefined): RatesDraft {
  return Object.fromEntries(Object.entries(rates || {}).map(([k, steps]) => [k, (steps || []).map((s) => ({
    up_to: text(s.up_to), flat: text(s.flat), percent: text(s.percent), min: text(s.min), max: text(s.max) }))]));
}

const num = (v: string) => /^\d+(\.\d{1,4})?$/.test(v.trim());

/** Plain-words problem with typed steps (the server checks again), or null. */
export function ratesProblem(draft: RatesDraft): string | null {
  for (const steps of Object.values(draft)) {
    let last = 0;
    for (let i = 0; i < steps.length; i++) {
      const s = steps[i];
      for (const v of [s.flat, s.percent, s.min, s.max, i < steps.length - 1 ? s.up_to : ""]) if (v.trim() && !num(v)) return "Write each figure as a number, like 0.75.";
      if (Number(s.percent || 0) > 100) return "A percentage can't be more than 100.";
      if (i < steps.length - 1) {
        if (!s.up_to.trim()) return "Say up to how much each step goes.";
        if (Number(s.up_to) <= last) return "Each step must go higher than the one before.";
        last = Number(s.up_to);
      }
      if (s.min.trim() && s.max.trim() && Number(s.min) > Number(s.max)) return "The lowest charge is more than the highest.";
    }
  }
  return null;
}

/** What is sent: steps with no figures at all are dropped, and the last step has no end. */
export function draftToRates(draft: RatesDraft): Rates {
  const out: Rates = {};
  for (const [k, all] of Object.entries(draft)) {
    const steps = all.filter((s) => [s.up_to, s.flat, s.percent, s.min, s.max].some((v) => v.trim()));
    if (!steps.length) continue;
    out[k] = steps.map((s, i) => ({ up_to: i === steps.length - 1 ? null : s.up_to.trim(), flat: s.flat.trim() || "0", percent: s.percent.trim() || "0", min: s.min.trim() || null, max: s.max.trim() || null }));
  }
  return out;
}

/** One step in a few words: "Up to 100: free", "Up to 1,000: 0.75%", "Above: 7.50". */
export function stepWords(s: RateStep, before: string | null): string {
  const flat = Number(s.flat || 0);
  const pct = Number(s.percent || 0);
  const price = [pct ? `${pct}%` : null, flat ? flat.toFixed(2) : null].filter(Boolean).join(" + ") || "free";
  const bounds = [s.min ? `at least ${text(s.min)}` : null, s.max ? `at most ${text(s.max)}` : null].filter(Boolean).join(", ");
  const upTo = s.up_to ? `Up to ${Number(s.up_to).toLocaleString("en-GB")}` : before ? "Above" : "Any amount";
  return `${upTo}: ${price}${bounds ? ` (${bounds})` : ""}`;
}

/** The providers of one kind, with "Another one" last. */
export function providerOptions(providers: Provider[], kind: "bank" | "mobile"): { id: string; label: string }[] {
  return [...providers.filter((p) => p.kind === kind).map((p) => ({ id: p.id, label: p.name })), { id: NEW_PROVIDER, label: "Another one" }];
}

/** The kind of provider an account type uses: null for cash, savings and the like. */
export function providerKind(accountType: string): "bank" | "mobile" | null {
  return accountType === "bank" ? "bank" : accountType === "mobile_money" ? "mobile" : null;
}

/** Fields an account or place sends for its provider: the one chosen from the list, or a new one's name, which the server adds with it. */
export function providerFields(id: string, name = ""): { provider_id?: string | { new: string } } {
  if (id !== NEW_PROVIDER) return id ? { provider_id: id } : {};
  return name.trim() ? { provider_id: { new: name.trim() } } : {};
}
