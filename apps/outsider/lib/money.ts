/** Family Circle's view of the funds shared with them. */
export type Fund = { id: string; name: string; primary_currency: string; access: { summary: boolean; view: boolean; member: boolean } | null };

export type Due = { id: string; fund: string; entity_id?: string; plan: string; due_on: string; amount_due: string; outstanding: string; status: string; overdue: boolean; currency: string; notice: { status: string } | null };
export type MoneyRequest = { id: string; entity_id: string; entity: string; status: string; status_label: string; amount: string | null; currency: string; description: string; needed_by: string | null };
export type Mine = { dues: Due[]; requests: MoneyRequest[]; requestable: { id: string; name: string; currency: string }[] };

export function accessLabel(a: Fund["access"]) {
  if (!a) return "";
  if (a.view) return "You can see the records";
  if (a.member) return "You're a member";
  return "You can see the total";
}

export function money(amount: string | number | null | undefined, currency: string) {
  if (amount === null || amount === undefined || amount === "") return "";
  const n = Number(amount);
  return `${currency} ${Number.isFinite(n) ? n.toLocaleString("en-GB", { minimumFractionDigits: 2, maximumFractionDigits: 2 }) : amount}`;
}
