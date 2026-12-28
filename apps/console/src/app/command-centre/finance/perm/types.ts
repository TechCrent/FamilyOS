import type { FormSpec, FormValues } from "@/components/ui/FormDialog";
import type { Who } from "../lib";

export type Person = Who & { grant_id?: string; expires_at?: string | null; reason?: string; row_id?: string };
export type Fund = {
  id: string; name: string; type: string; currency: string;
  default_account: { id: string; name: string } | null; accounts: { id: string; name: string; currency: string; keeper: Who | null; held_by?: Who | null; recorders?: Who[] }[];
  approvers_from: "fund" | "family" | null; approvers: Who[]; own_approvers: Person[];
  managers: Person[]; members: Person[]; viewers: Person[]; summary_only: Person[];
  ending_soon: (Who & { level: string; expires_at: string })[];
};
export type Child = {
  guardians: { id: string; account_id: string; name: string }[];
  child: { id: string; name: string }; can_manage: boolean; has_account?: boolean;
  all_funds: { grant_id: string; ends_on: string | null } | null;
  funds: { id: string; name: string; sees_amounts: boolean; grant_id: string | null }[];
};
export type Data = { funds: Fund[]; family_approvers: Person[]; candidates: Who[]; holder_candidates: Who[]; children: Child[]; outsiders: null };

export type Field = FormSpec["fields"][number];
/** Opens a confirm-with-reason dialog that writes, then refreshes quietly. `patch` updates the screen at once. */
export type Change = (title: string, submitLabel: string, fields: Field[], run: (v: FormValues) => Promise<unknown>,
  done: string, options?: { destructive?: boolean; patch?: (d: Data) => Data }) => void;

export const LEVELS = [
  { value: "member", label: "Linked member: may ask it for money" },
  { value: "view", label: "Viewer: sees its records" },
  { value: "summary", label: "Summary only: sees its totals" },
  { value: "manage", label: "Manager: records money" },
];
export const reasonField: Field = { name: "reason", label: "Why", type: "textarea", required: true };

/** Plain words for each kind of access. */
export const ROLE_WORDS: Record<string, string> = {
  manage: "Records money", member: "Can ask for money", view: "Sees records", summary: "Sees totals only", approve: "Approves",
};
