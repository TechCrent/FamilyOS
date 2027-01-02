/**
 * D17 households: shapes and rules. The server sends only what this person may
 * see (staff see their own work, meals they cook, readings that are their task),
 * and checks every action again; these helpers decide which buttons to show.
 */

export type HouseholdSummary = {
  id: string;
  name: string;
  category: string;
  location: string;
  status: string;
  my_view: "limited" | "member" | "admin";
  my_powers: string[];
};
export type Rule = { id: string; category: string; title: string; text: string; status: string };
export type Occupant = { id: string; person_id: string; username?: string | null; name: string; occupancy: string; status: string; ended_on: string | null };
export type HouseholdRole = { id: string; username: string; role: string; title: string; powers: string[]; revoked_at: string | null };
export type LinkedProperty = {
  property_id: string | null; name?: string; basis: string; is_primary: boolean;
  /** New: the link's own id, whether it is someone's private home, and the part of it (only for those who may see the home). */
  id?: string; private_home?: boolean; part?: string | null;
};

/** A household's request to a person to let it live in their private home. */
export type HomeAskRow = {
  id: string; household_id: string; household: string; status: string; status_label: string; basis: string; basis_label: string; note: string;
  asked_by: string; asked: string | null; created_at: string; answered_at: string | null; answer_note: string; can_answer: boolean; can_withdraw: boolean;
  homes?: { id: string; name: string; parts: { id: string; name: string }[] }[];
};
export type Household = HouseholdSummary & {
  rules: Rule[]; members?: Occupant[]; roles?: HouseholdRole[]; properties?: LinkedProperty[];
  /** New: only for those who may ask a person for a home. */
  can_ask?: boolean;
  my_membership?: { id: string; occupancy: string; status: string } | null;
};

export type Supply = {
  id: string; name: string; category: string; unit: string; quantity: string; counted_quantity: string | null; counted_at: string | null;
  reorder_level: string | null; low: boolean; holding: string; expired: boolean; mine: boolean;
};
export type ShoppingItem = {
  id: string; name: string; quantity: string; unit: string; status: string; automatic: boolean; requested_by: string | null;
  approved_by: string | null; shopper: string | null; note: string;
};
export type Repair = {
  id: string; description: string; location: string; urgency: string; status: string; reported_by: string | null;
  property_status: string | null; resolution: string;
  /** New fields: where a repair passed to property management stands ("open", "done", "not_fixed", "cancelled"), and whether the reporter may say it is not fixed. */
  progress?: string | null; can_say_not_fixed?: boolean; passed_on?: boolean;
};
export type Visit = { id: string; guest_name: string; arrives_on: string; leaves_on: string | null; host?: string; staff_preparation: string; status?: string };
export type ChecklistRun = { id: string; name: string; tasks: string[]; due_on: string; status: string; assignee: string | null };
export type Utility = { id: string; kind: string; provider: string; reference: string; next_reading_on: string | null; assignee: string | null; readings: { read_on: string; value: string; unit: string }[] };

export type Operations = {
  powers: string[];
  level: string;
  responsibilities: { id: string; name: string; area: string; frequency: string; next_due: string; assignee: string | null; active: boolean }[];
  occurrences: { id: string; name: string; due_on: string; status: string; reviewed_note: string }[];
  staff: { id: string; name: string; role: string; schedule: string; duties: string }[];
  inventory: Supply[];
  shopping: ShoppingItem[];
  meals: { id: string; date: string; slot: string; dish: string; alternatives: string; cook: string | null }[];
  dietary_notes: { id: string; person: string; kind: string; text: string }[];
  requests: Repair[];
  visits: Visit[];
  cleaning_occurrences: ChecklistRun[];
  utilities: Utility[];
  readings_due: { id: string; kind: string; due_on: string | null }[];
  vehicles: { id: string; name: string; kind: string; keeper: string }[];
  trips: { id: string; vehicle: string; when: string; purpose: string; driver: string | null; private_note: string | null }[];
};

export const DIETARY_KINDS = ["preference", "religious", "allergy", "medical", "temporary"] as const;
export const OPEN_REPAIRS = ["reported", "acknowledged", "in_progress"];

/** Same rule as the console: "all" covers every power. */
export function hasPower(ops: Pick<Operations, "powers">, power: string) {
  return ops.powers.includes("all") || ops.powers.includes(power);
}

/** How this person stands in the household, in words. */
export function standing(h: Pick<HouseholdSummary, "my_view" | "my_powers">) {
  if (h.my_view === "admin") return "You run this household";
  if (h.my_view === "limited") return "Your work here";
  return h.my_powers.length ? "Member with a household role" : "Member";
}

export type ShoppingAction = "approve" | "decline" | "bought";

/** What this person may do with a shopping item. Nobody approves what they asked for. */
export function shoppingActions(item: ShoppingItem, me: string | null, ops: Pick<Operations, "powers">): ShoppingAction[] {
  const out: ShoppingAction[] = [];
  const decider = item.status === "requested" && hasPower(ops, "approve_requests") && item.requested_by !== me;
  if (decider) out.push("approve", "decline");
  if (item.status === "approved" && (item.shopper === me || hasPower(ops, "manage_supplies"))) out.push("bought");
  return out;
}

export type StockAction = "use" | "add" | "count";

/** Anyone may record use; adding stock and counting need supplies power, or it is their own supply. */
export function stockActions(item: Supply, ops: Pick<Operations, "powers">): StockAction[] {
  return hasPower(ops, "manage_supplies") || item.mine ? ["use", "add", "count"] : ["use"];
}

/** Checklist runs this person can tick off: pending, and theirs or they organise the house. */
export function checklistsToDo(runs: ChecklistRun[], me: string | null, ops: Pick<Operations, "powers">) {
  return runs.filter((r) => r.status === "pending" && (r.assignee === me || hasPower(ops, "organise_activities")));
}

/** A visit's next step for its host: arrived, then departed. */
export function visitNext(v: Visit, me: string | null): "arrived" | "departed" | null {
  if (!me || v.host !== me) return null;
  if (v.status === "expected") return "arrived";
  if (v.status === "arrived") return "departed";
  return null;
}

/** A quantity the server will accept: a positive number, decimals allowed. */
export function quantityProblem(value: string) {
  const v = value.trim();
  if (!/^\d+(\.\d{1,2})?$/.test(v) || Number(v) <= 0) return "Write a number above zero, like 2 or 1.5.";
  return null;
}

export function dateProblem(value: string) {
  return /^\d{4}-\d{2}-\d{2}$/.test(value.trim()) ? null : "Write the date as day/month/year.";
}
