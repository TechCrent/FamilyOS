import { labelFor } from "@/lib/format";
import { apiFetch } from "@/lib/api";
import { getFamilyGroupId, getToken } from "@/lib/session";

export type Access = {
  summary: boolean; view: boolean; manage: boolean; approve: boolean; owner: boolean; via_emergency: boolean;
  /** Keeps at least one of its accounts. */
  keeper?: boolean;
  /** Linked to the fund: may ask it for money. */
  member?: boolean;
  /** Under 18: amounts are left out by the server. */
  minor?: boolean;
};
export type Who = { id: string; name: string | null };
export type Entity = {
  /** Whose books, for a personal workspace. */
  owner?: string | null;
  id: string;
  name: string;
  entity_type: string;
  entity_type_label: string;
  primary_currency: string;
  personal: boolean;
  /** funds, businesses, properties or personal. */
  group?: string;
  /** How many other places use this book (a shared book); absent from an older server. */
  used_by_places?: number;
  purpose: string;
  restricted: boolean;
  status: string;
  access: Access;
  default_account_id?: string | null;
  approvers?: Who[];
  /** "fund": the fund's own approvers; "family": the family-wide ones. */
  approvers_from?: "fund" | "family" | null;
};
export type ConsoleOnly = { first: { username: string; name: string | null } | null };
export type Act = (fn: () => Promise<unknown>, done?: string) => Promise<void>;

export function ctx() {
  return { token: getToken(), familyGroupId: getFamilyGroupId() };
}

export async function send<T = unknown>(path: string, method: string, body?: unknown): Promise<T> {
  return apiFetch<T>(`/finance${path}`, { method, ...ctx(), body: body === undefined ? undefined : JSON.stringify(body) });
}

export function fmt(amount: string | number | null | undefined, currency = "") {
  if (amount === null || amount === undefined || amount === "") return "-";
  const n = Number(amount);
  const text = n.toLocaleString("en-GB", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  return currency ? `${currency} ${text}` : text;
}

export function label(s: string) {
  return labelFor(s);
}

export function today() {
  return new Date().toISOString().slice(0, 10);
}
