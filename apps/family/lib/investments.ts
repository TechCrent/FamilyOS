/**
 * Investments on the phone: shapes and the
 * words used for them. Pure, so they can be tested.
 */

export type Due = { date: string; what: "maturity" | "payout" | "lock_in"; amount: string | null };

export type InvestmentRow = {
  id: string; reference: string; name: string; kind: string; kind_label: string; platform: string; book: string; book_id: string;
  shared_book: boolean; currency: string; amount_invested: string | null; capital: string | null; worth: string | null;
  return_kind: string; return_value: string | null; return_label: string; invested_on: string; status: string; status_label: string;
  next: Due | null; late: number | null; confirmation: "confirmed" | "unconfirmed" | "disputed"; risk: string;
};

export type InvestmentActivity = {
  id: string; kind: string; label: string; date: string; amount: string | null; account: string | null; gain: string | null; asset: string;
  quantity: string | null; note: string; reversed: boolean; by: string | null;
};

export type InvestmentDetail = InvestmentRow & {
  kind_other: string; external_reference: string; paid_from: string | null; paid_from_outside: boolean; access: string; access_label: string;
  maturity_on: string | null; first_payout_on: string | null; payout_frequency: string; payout_amount: string | null; lock_in_until: string | null;
  expected_total: string | null; notes: string | null; network: string; address: string; keys_kept: string | null;
  value: string | null; value_on: string | null; value_source: string; status_reason: string; recorded_by: string | null;
  recorded_by_console: boolean; dispute_reason: string; document_ids: string[];
  investors: { person_id: string; name: string; amount: string | null; share: string | null }[];
  standing: { received: string; money_back: string; realised: string; expected_so_far: string | null; unrealised: string | null; late: Due[] } | null;
  holdings: { asset: string; quantity: string; cost: string }[];
  activity: InvestmentActivity[];
  can: { manage: boolean; approve: boolean; confirm: boolean; record: boolean };
};

export const KINDS = [
  { id: "tbill", label: "T-bill or bond" },
  { id: "fixed_deposit", label: "Fixed deposit" },
  { id: "digital_asset", label: "Crypto" },
  { id: "business_stake", label: "Business" },
  { id: "shares", label: "Shares or funds" },
  { id: "real_estate", label: "Real estate" },
  { id: "other", label: "Other" },
] as const;

export const RETURNS = [
  { id: "not_agreed", label: "Not agreed" },
  { id: "percent_year", label: "% a year" },
  { id: "percent_total", label: "% in total" },
  { id: "amount", label: "Amount" },
  { id: "profit_share", label: "Share of profits" },
] as const;

export const ACCESS = [
  { id: "not_agreed", label: "Not agreed" },
  { id: "maturity", label: "Maturity date" },
  { id: "payouts", label: "Payout dates" },
  { id: "lock_in", label: "After a lock-in" },
  { id: "on_request", label: "On request" },
] as const;

export const FREQUENCIES = [
  { id: "once", label: "Once" },
  { id: "monthly", label: "Monthly" },
  { id: "quarterly", label: "Quarterly" },
  { id: "yearly", label: "Yearly" },
] as const;

const WHAT: Record<Due["what"], string> = { maturity: "Matures", payout: "Payout", lock_in: "Lock-in ends" };

function dayStart(iso: string) {
  const [y, m, d] = iso.slice(0, 10).split("-").map(Number);
  return new Date(y, m - 1, d);
}

/** "Payout in 9 days", "Matures today", "Payout was due 3 days ago". */
export function dueWords(due: Due | null, today: Date = new Date()): string {
  if (!due) return "No date set";
  const t = new Date(today.getFullYear(), today.getMonth(), today.getDate());
  const days = Math.round((dayStart(due.date).getTime() - t.getTime()) / 864e5);
  const what = WHAT[due.what];
  if (days === 0) return `${what} today`;
  if (days === 1) return `${what} tomorrow`;
  if (days > 1 && days <= 60) return `${what} in ${days} days`;
  if (days > 60) return `${what} ${dayStart(due.date).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" })}`;
  return `${what} was due ${-days === 1 ? "yesterday" : `${-days} days ago`}`;
}

/** What the form needs before it can be sent; null when it's fine. */
export function checkNew(f: { name: string; platform: string; amount: string; investedOn: string; access: string; maturityOn: string; firstPayoutOn: string;
  lockInUntil: string; returnKind: string; returnValue: string; kind: string; kindOther: string; investors: string[] }): string | null {
  if (!f.name.trim()) return "Give it a name, e.g. 182-day T-bill.";
  if (f.kind === "other" && !f.kindOther.trim()) return "Say what kind of investment it is.";
  if (!f.platform.trim()) return "Say where the money went: a bank, platform or person.";
  if (!/^\d+(\.\d{1,2})?$/.test(f.amount.trim()) || Number(f.amount) <= 0) return "Write the amount invested, e.g. 1000 or 1000.50.";
  if (!/^\d{4}-\d{2}-\d{2}$/.test(f.investedOn)) return "Write the date invested as day/month/year.";
  if (f.returnKind !== "not_agreed" && !/^\d+(\.\d+)?$/.test(f.returnValue.trim())) return "Write the expected return as a number.";
  if (f.access === "maturity" && !f.maturityOn) return "Give the maturity date.";
  if (f.access === "payouts" && !f.firstPayoutOn) return "Give the first payout date.";
  if (f.access === "lock_in" && !f.lockInUntil) return "Give the date the lock-in ends.";
  if (!f.investors.length) return "Tag who invested.";
  return null;
}
