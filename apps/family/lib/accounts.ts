/**
 * Who keeps each of a fund's accounts.
 * The server decides; these only choose what to offer.
 */
import type { Account } from "./finance";

export type AccountDraft = { name: string; type: string; currency: string; institution: string; opening: string; keeper: string };

export const ACCOUNT_KINDS = [
  { id: "cash", label: "Cash" },
  { id: "bank", label: "Bank" },
  { id: "mobile_money", label: "Mobile money" },
  { id: "savings", label: "Savings" },
  { id: "other", label: "Other" },
];

/** The accounts money can go in or out of. */
export function openOnes(accounts: Account[]): Account[] {
  return accounts.filter((a) => a.status === "active");
}

/** The ones whose money is this person's to move. */
export function movable(accounts: Account[]): Account[] {
  return openOnes(accounts).filter((a) => a.may_move);
}

/** Whose yes money recorded or moved there waits for, or null when it counts at once. */
export function waitsFor(account: Account | undefined): string | null {
  return account && !account.may_move && account.keeper ? account.keeper.name || "its keeper" : null;
}

/** What's wrong with a new account, in plain words, or null. */
export function draftProblem(d: AccountDraft, personal: boolean, isAmount: (v: string) => boolean): string | null {
  if (!d.name.trim()) return "Give the account a name.";
  if (!personal && !d.keeper) return "Choose who keeps this money.";
  if (d.type === "other" && !d.institution.trim()) return "Name where the money is kept.";
  if (d.opening.trim() && Number(d.opening) !== 0 && !isAmount(d.opening)) return "Write the amount, e.g. 120 or 120.50.";
  return null;
}

/** What the server is sent for a new account. */
export function draftBody(d: AccountDraft, currency: string): Record<string, unknown> {
  return { name: d.name.trim(), account_type: d.type, currency: d.currency.trim() || currency, keeper_id: d.keeper || undefined,
    institution_name: d.institution.trim(), opening_balance: d.opening.trim() };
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
