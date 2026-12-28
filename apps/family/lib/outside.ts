/** People and organisations the family knows (D03): the shapes the API sends and how they are grouped on the phone. */

export type Rel = {
  id: string; scope: string; counterpart_name: string; counterpart_kind: string; relationship_category: string; description: string;
  status: string; importance: string; location: string; start_date: string | null; owner: string | null; is_owner: boolean; can_edit: boolean;
  representing: boolean;
};
export type Interaction = { id: string; title: string; kind: string; occurred_on: string | null; summary: string; outcome: string; follow_up: string; private_note: string | null; recorded_by: string };
export type Reminder = { id: string; title: string; kind: string; due_on: string; repeat: string; overdue: boolean; completed: boolean; with: string };
export type RelDetail = Rel & { origin: string; interactions: Interaction[]; reminders: Reminder[] };
export type Overview = { interaction_kinds: string[]; reminders: Reminder[] };

export type Tab = "family" | "people" | "business";
export const TABS: { id: Tab; label: string }[] = [{ id: "family", label: "Family and institutions" }, { id: "people", label: "People" }, { id: "business", label: "Business" }];

/** The `scope` the list asks for; family and institutional are asked together and told apart here. */
export const scopeOf = (tab: Tab) => (tab === "people" ? "personal" : tab === "business" ? "business" : "");

/** The rows a tab shows. The family tab holds family and institutional records. */
export function rowsFor(tab: Tab, rows: Rel[]): Rel[] {
  const fit = tab === "family" ? (r: Rel) => r.scope === "family" || r.scope === "institutional" : tab === "people" ? (r: Rel) => r.scope === "personal" : (r: Rel) => r.scope === "business";
  return rows.filter(fit).sort((a, b) => Number(b.importance === "high") - Number(a.importance === "high") || a.counterpart_name.localeCompare(b.counterpart_name));
}

/** An organisation, rather than a person. */
export const isOrganisation = (r: Pick<Rel, "counterpart_kind">) => ["institution", "organisation", "business"].includes(r.counterpart_kind);

/** Who the record is kept by, only when that is not the viewer. */
export function keptBy(r: Rel): string | null {
  if (r.scope !== "personal") return r.owner;
  return r.representing ? `For ${r.owner}` : r.is_owner ? null : `Shared by ${r.owner}`;
}

/** Reminders in date order: overdue first. */
export const dueFirst = (rows: Reminder[]) => [...rows].filter((r) => !r.completed).sort((a, b) => Number(b.overdue) - Number(a.overdue) || a.due_on.localeCompare(b.due_on));

/** Interactions newest first; those without a date last. */
export const newestFirst = (rows: Interaction[]) => [...rows].sort((a, b) => (b.occurred_on || "").localeCompare(a.occurred_on || ""));

/** The summary an interaction needs before it can be saved. */
export const summaryProblem = (text: string) => (text.trim() ? null : "Write what happened.");
