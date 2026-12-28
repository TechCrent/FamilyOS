/**
 * Who keeps each of a fund's accounts.
 * The server decides; these only choose what to offer.
 */
export type FundAccount = {
  id: string; name: string; account_type: string; currency: string; status: string; balance: string; masked_reference: string; institution_name: string;
  account_type_label?: string;
  /** Who holds this money; none in a personal book, or while nobody has been chosen. */
  keeper?: { id: string; name: string | null } | null;
  /** Money recorded here by this person counts at once. */
  may_move?: boolean;
  /** Its new keeper hasn't confirmed it yet. */
  handover?: { id: string; to: string | null; to_id: string; immediate: boolean } | null;
};

export const ACCOUNT_KINDS = [
  { value: "cash", label: "Cash" }, { value: "bank", label: "Bank" }, { value: "mobile_money", label: "Mobile money" },
  { value: "savings", label: "Savings" }, { value: "other", label: "Other" },
];

/** The book as the money forms need it: only the accounts in use, and a default that is one of them. */
export function inUse<T extends FundAccount, D extends { accounts: T[]; default_account_id?: string | null }>(d: D): D {
  const accounts = d.accounts.filter((a) => a.status === "active");
  return { ...d, accounts, default_account_id: accounts.find((a) => a.id === d.default_account_id)?.id ?? null };
}

/** Whose yes money recorded there waits for, or null when it counts at once. */
export function waitsFor(a: FundAccount | undefined): string | null {
  return a && !a.may_move && a.keeper ? a.keeper.name || "its keeper" : null;
}

/** An account in a list to choose from: its name, its money and who keeps it. */
export function accountOption(a: FundAccount): { value: string; label: string } {
  return { value: a.id, label: `${a.name} (${a.currency}${a.keeper?.name ? `, kept by ${a.keeper.name}` : ""})` };
}
