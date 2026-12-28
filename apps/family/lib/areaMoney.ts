/** Business and property money: the answers of /finance/area-money/ and the wording around them. The server decides. */

export type AreaKind = "business" | "property";

export type AreaBook = {
  exists: true;
  /** Only when this person may see the book. */
  id?: string;
  name?: string;
  currency?: string;
  can_record?: boolean;
  can_see_records?: boolean;
  /** The accounts this person may record money in or out of. */
  accounts?: { id: string; name: string; currency: string }[];
};

export type AreaFigure = { currency: string; started_with: string; in: string; out: string; other: string; ended_with: string; opening_recorded: string };
export type AreaRecent = {
  id: string; reference: string; date: string; direction: "in" | "out" | "move"; amount: string; currency: string; account: string;
  description: string; category: string | null; kind_label: string; status: string; source: "" | "rent" | "deposit" | "deposit_return" | "repair";
};
export type FinanceState = "recorded" | "not_yet";
export type RentItem = { id: string; kind: "rent" | "deposit"; amount: string; currency: string; paid_on: string; tenant_name: string; state: FinanceState; reference: string | null };
export type RepairItem = { id: string; reference: string; description: string; amount: string; currency: string; state: FinanceState; finance_reference: string | null };
export type HeldDeposit = { tenancy_id: string; tenant_name: string; currency: string; held: string };

export type AreaMoneyData = {
  kind: AreaKind;
  area_id: string;
  /** May create, choose, change or remove its book. */
  can_link: boolean;
  /** May create a new collective book (a family finance administrator). */
  can_create: boolean;
  /** A property that a business owns, using the business's book: the figures are the property's own records only. */
  shared: boolean;
  /** null: no book. { exists: true } alone: there is one, and this person may not see it. */
  book: AreaBook | null;
  figures: { period: string; currencies: AreaFigure[]; deposits_held: { currency: string; amount: string }[]; own?: boolean } | null;
  recent: AreaRecent[] | null;
  investments: { id: string; name: string; entity_id: string; currency: string; amount: string | null }[];
  rent?: { payments: RentItem[]; repairs: RepairItem[]; deposits_held: HeldDeposit[]; deposit_keeps: { id: string; tenant_name: string; currency: string; kept: string; reason: string }[] };
};

/** What still has to be put in Finance, so "Not in Finance yet" stays visible until someone chooses. */
export function notInFinance(data: AreaMoneyData): { payments: RentItem[]; repairs: RepairItem[] } {
  const rent = data.rent;
  return {
    payments: (rent?.payments || []).filter((p) => p.state === "not_yet"),
    repairs: (rent?.repairs || []).filter((r) => r.state === "not_yet"),
  };
}

export function paymentWords(p: RentItem): string {
  return p.kind === "deposit" ? "Deposit" : "Rent";
}

/** A returned amount plus a kept amount can't be more than is held. Returns a problem, or null. */
export function depositProblem(returned: string, kept: string, held: string, reason: string): string | null {
  const back = Number(returned || 0);
  const keep = Number(kept || 0);
  if (back < 0 || keep < 0) return "An amount can't be less than zero.";
  if (!(back > 0) && !(keep > 0)) return "Write how much is paid back or kept.";
  if (keep < 0) return "The amount kept can't be less than zero.";
  if (back + keep > Number(held)) return "That is more than is held.";
  if (keep > 0 && reason.trim().length < 3) return "Say why part of it is kept.";
  return null;
}
