/**
 * Who keeps each of a fund's accounts, and multi-accounts.
 * The server decides; these only choose what to offer.
 */
import type { Account } from "./finance";

/** `institution` is the bank or network named for a place that isn't "Other"; `provider` is the chosen one from the list (charges plan). */
export type PlaceDraft = { type: string; name: string; opening: string; institution?: string; provider?: string };
export type AccountDraft = { name: string; type: string; currency: string; institution: string; opening: string; keeper: string;
  /** Set when a relative who doesn't use the app has the money: who they are, and who records it. */
  how?: "app" | "relative"; heldBy?: string; recorders?: string[];
  /** The chosen bank or mobile money network (an id from the list, or the "another one" marker). */
  provider?: string; places: PlaceDraft[] };

export const PLACE_KINDS = [
  { id: "cash", label: "Cash" },
  { id: "bank", label: "Bank" },
  { id: "mobile_money", label: "Mobile money" },
  { id: "savings", label: "Savings" },
  { id: "other", label: "Other" },
];
export const ACCOUNT_KINDS = [...PLACE_KINDS, { id: "multi", label: "Multi-account" }];

/** Where money can really be put: each account, and a multi-account's open places instead of it ("Ama's account, Cash"). */
export function places(accounts: Account[]): Account[] {
  return accounts
    .filter((a) => a.status === "active")
    .flatMap((a) => (a.account_type === "multi" ? (a.places || []).filter((p) => p.status === "active").map((p) => ({ ...p, name: `${a.name}, ${p.name}` })) : [a]));
}

/** The ones whose money is this person's to move. */
export function movable(accounts: Account[]): Account[] {
  return places(accounts).filter((a) => a.may_move);
}

/** Whose yes money recorded or moved there waits for, or null when it counts at once. */
export function waitsFor(account: Account | undefined): string | null {
  return account && !account.may_move && account.keeper ? account.answers || (account.held_by ? "someone who records it" : account.keeper.name) || "its keeper" : null;
}

/** Who has an account's money, and who writes it down when that is someone else. */
export function keptWords(a: Account): string {
  if (!a.held_by) return a.keeper ? (a.is_mine ? "You keep it" : `Kept by ${a.keeper.name}`) : "No keeper yet";
  const who = (a.recorders || []).map((r) => r.name).join(", ");
  return `Held by ${a.held_by.name} · ${who ? `Recorded by ${who}` : "Nobody records it"}`;
}

/** What's wrong with a new account, in plain words, or null. */
export function draftProblem(d: AccountDraft, personal: boolean, isAmount: (v: string) => boolean): string | null {
  if (!d.name.trim()) return "Give the account a name.";
  if (!personal && d.how === "relative") {
    if (!d.heldBy) return "Choose who holds this money.";
    if (!d.recorders?.length) return "Choose at least one person to record it.";
  } else if (!personal && !d.keeper) return "Choose who keeps this money.";
  if (d.type === "multi") {
    if (!d.places.length) return "Add at least one place where the money is kept.";
    if (d.places.some((p) => p.type === "other" && !p.name.trim())) return "Name each place marked Other.";
    if (d.places.some((p) => p.opening.trim() && Number(p.opening) !== 0 && !isAmount(p.opening))) return "Write each amount like 120 or 120.50.";
    const names = d.places.map((p) => placeName(p).toLowerCase());
    if (new Set(names).size !== names.length) return "Give each place a different name.";
    return null;
  }
  if (d.type === "other" && !d.institution.trim()) return "Name where the money is kept.";
  if (d.opening.trim() && Number(d.opening) !== 0 && !isAmount(d.opening)) return "Write the amount, e.g. 120 or 120.50.";
  return null;
}

export function placeName(p: PlaceDraft): string {
  return p.name.trim() || PLACE_KINDS.find((k) => k.id === p.type)?.label || p.type;
}

/** What the server is sent for a new account. */
export function draftBody(d: AccountDraft, currency: string): Record<string, unknown> {
  const base = { name: d.name.trim(), account_type: d.type, currency: d.currency.trim() || currency,
    ...(d.how === "relative" ? { held_by_id: d.heldBy, recorder_ids: d.recorders } : { keeper_id: d.keeper || undefined }) };
  if (d.type !== "multi") return { ...base, institution_name: d.institution.trim(), opening_balance: d.opening.trim() };
  return { ...base, places: d.places.map(placeBody) };
}

export function placeBody(p: PlaceDraft): Record<string, unknown> {
  // A bank or network named for the place is kept too, not only the name of an "Other" place.
  return { account_type: p.type, name: placeName(p), institution_name: p.type === "other" ? p.name.trim() : (p.institution || "").trim(), opening_balance: p.opening.trim() };
}

/** The amounts typed in a handover, against what's recorded: whether any differs, and what's wrong with them. */
export function countCheck(rows: { account_id: string; recorded: string }[], counted: Record<string, string>): { differs: boolean; problem: string | null } {
  let differs = false;
  for (const r of rows) {
    const said = (counted[r.account_id] ?? r.recorded).trim();
    if (!/^-?\d+(\.\d{1,2})?$/.test(said)) return { differs, problem: "Write each amount like 120 or 120.50." };
    if (Number(said) !== Number(r.recorded)) differs = true;
  }
  return { differs, problem: null };
}
