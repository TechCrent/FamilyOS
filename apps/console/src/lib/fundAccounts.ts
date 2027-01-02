/**
 * Who keeps each of a fund's accounts, and multi-accounts.
 * The server decides; these only choose what to offer.
 */
export type FundAccount = {
  id: string; name: string; account_type: string; currency: string; status: string; balance: string; masked_reference: string; institution_name: string;
  account_type_label?: string;
  /** The bank or network it is kept with, and its own charges when they differ from that provider's (null: the usual ones). */
  provider_id?: string | null;
  charge_rates?: Record<string, { up_to: string | null; flat: string; percent: string; min: string | null; max: string | null }[]> | null;
  /** Who holds this money; none in a personal book, or while nobody has been chosen. */
  keeper?: { id: string; name: string | null } | null;
  /** A relative who has the money but doesn't use the app, and who records it for them. */
  held_by?: { id: string; name: string | null } | null;
  recorders?: { id: string; name: string | null }[];
  /** Whose yes waiting money needs: the keeper, or any one recorder. */
  answers?: string | null;
  /** A multi-account's: where the money really is. */
  places?: FundAccount[];
  parent_id?: string | null;
  /** Money recorded here by this person counts at once. */
  may_move?: boolean;
  /** Its new keeper hasn't confirmed it yet. */
  handover?: { id: string; to: string | null; to_id: string; immediate: boolean } | null;
};
export type PlaceDraft = { type: string; name: string; opening: string; provider_id?: string };

export const PLACE_KINDS = [
  { value: "cash", label: "Cash" }, { value: "bank", label: "Bank" }, { value: "mobile_money", label: "Mobile money" },
  { value: "savings", label: "Savings" }, { value: "other", label: "Other" },
];

/** Where money can really be put: each open account, and a multi-account's open places instead of it. */
export function placesOf<T extends FundAccount>(accounts: T[]): T[] {
  return accounts.filter((a) => a.status === "active").flatMap((a) => (a.account_type === "multi"
    ? ((a.places || []) as T[]).filter((p) => p.status === "active").map((p) => ({ ...p, name: `${a.name}, ${p.name}` })) : [a]));
}

/** The book as the money forms need it: every account a real place, and a default that is one of them. `all_accounts` keeps them as they are, for filters. */
export function inPlaces<T extends FundAccount, D extends { accounts: T[]; default_account_id?: string | null }>(d: D): D & { all_accounts: T[] } {
  const accounts = placesOf(d.accounts);
  const usual = accounts.find((a) => a.id === d.default_account_id || (a.parent_id && a.parent_id === d.default_account_id));
  return { ...d, accounts, all_accounts: d.accounts, default_account_id: usual?.id ?? null };
}

/** Whose yes money recorded there waits for, or null when it counts at once. */
export function waitsFor(a: FundAccount | undefined): string | null {
  return a && !a.may_move && a.keeper ? a.answers || (a.held_by ? "someone who records it" : a.keeper.name) || "its keeper" : null;
}

type Named = { name: string | null };
/** Who has an account's money, and who writes it down when that is someone else. */
export function keptWords(a: { keeper?: Named | null; held_by?: Named | null; recorders?: Named[] }): string {
  if (a.held_by) return `Held by ${a.held_by.name}. ${a.recorders?.length ? `Recorded by ${a.recorders.map((r) => r.name).join(", ")}` : "Nobody records it"}`;
  return a.keeper ? `Kept by ${a.keeper.name}` : "No keeper yet";
}

/** An account in a list to choose from: its name, its money and who keeps it. */
export function accountOption(a: FundAccount): { value: string; label: string } {
  return { value: a.id, label: `${a.name} (${a.currency}${a.keeper?.name ? `, ${a.held_by ? "held" : "kept"} by ${a.keeper.name}` : ""})` };
}

export function placeName(p: PlaceDraft): string {
  return p.name.trim() || PLACE_KINDS.find((k) => k.value === p.type)?.label || p.type;
}

/** What's wrong with a new multi-account's places, in plain words, or null. */
export function placesProblem(rows: PlaceDraft[]): string | null {
  if (!rows.length) return "Add at least one place where the money is kept.";
  if (rows.some((p) => p.type === "other" && !p.name.trim())) return "Name each place marked Other.";
  if (rows.some((p) => p.opening.trim() && !/^-?\d+(\.\d{1,2})?$/.test(p.opening.trim()))) return "Write each amount like 120 or 120.50.";
  const names = rows.map((p) => placeName(p).toLowerCase());
  return new Set(names).size === names.length ? null : "Give each place a different name.";
}

export function placeBody(p: PlaceDraft): Record<string, unknown> {
  return { account_type: p.type, name: placeName(p), institution_name: p.type === "other" ? p.name.trim() : "", opening_balance: p.opening.trim(), ...(p.provider_id ? { provider_id: p.provider_id } : {}) };
}
