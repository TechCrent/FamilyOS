/** Building work on a property: a project, its stages, the costs agreed for them and what was paid. The server sends what each person may do. */
import type { PlaceFields } from "./place";

type Brief = PlaceFields["request"];
export type BuildFigures = {
  budget: string | null; agreed: string; waiting_for_a_yes: string; paid: string | null; waiting_for_keeper: string | null; asked: string | null; left: string | null;
};
export type BuildPayment = {
  id: string; amount: string; date: string; state: "asked" | "waiting" | "paid" | "not_confirmed" | "undone" | "declined" | "withdrawn"; state_label: string; note: string;
  asked_by: string | null; decided_by: string | null; reason: string; reference: string | null; waiting_for: string | null;
  can: { pay: boolean; decline: boolean; withdraw: boolean; undo: boolean };
};
export type BuildCost = {
  id: string; stage_id: string; what: string; amount: string; contractor: { id: string | null; name: string }; status: string; status_label: string; over_limit: boolean;
  document_id: string | null; proposed_by: string | null; agreed_by: string | null; reason: string; request: Brief;
  paid: string | null; waiting_for_keeper: string | null; asked: string | null; left: string | null; payments: BuildPayment[];
  can: { withdraw: boolean; close: boolean; pay: boolean; ask: boolean };
};
export type BuildStage = {
  id: string; name: string; status: "waiting" | "going" | "done"; status_label: string; budget: string | null; contractor: { id: string; name: string } | null;
  starts_on: string | null; ends_on: string | null; notes: string; figures: BuildFigures | null; costs: BuildCost[]; can: { edit: boolean; add_cost: boolean };
};
export type BuildAccount = { id: string; name: string; currency: string; waiting_for: string | null };
export type BuildProject = {
  id: string; name: string; status: "planned" | "going" | "stopped" | "done"; status_label: string; currency: string; component: { id: string; name: string } | null;
  starts_on: string | null; ends_on: string | null; notes: string; limit: string | null; linked: boolean; figures: BuildFigures | null; stages: BuildStage[]; limit_request: Brief;
  investment: { id: string; name: string } | null; loan: { id: string; reference: string } | null;
  can: { edit: boolean; add_stage: boolean; set_limit: boolean; raise_limit: boolean; link: boolean; statuses: string[] };
  pay_accounts: BuildAccount[];
};
export type BuildList = {
  projects: BuildProject[]; page: number; page_size: number; total: number; currency: string; default_limit: string | null;
  spent: { currency: string; amount: string }[] | null; can: { add: boolean; set_limit: boolean; link: boolean };
};

/** Paid money has left the family, so it is red with a minus. Money still asked for or refused hasn't moved. */
export const paymentTone = (p: Pick<BuildPayment, "state">): "out" | "move" => (p.state === "paid" ? "out" : "move");

/** The lines at the top of a project or stage, in the order they happen. Empty steps are left out. */
export function figureLines(f: BuildFigures | null): { label: string; value: string; paid?: boolean }[] {
  if (!f) return [];
  const some = (v: string | null) => v !== null && Number(v) > 0;
  return [
    ...(f.budget !== null ? [{ label: "Budget", value: f.budget }] : []),
    ...(some(f.waiting_for_a_yes) ? [{ label: "Waiting for a yes", value: f.waiting_for_a_yes }] : []),
    { label: "Agreed", value: f.agreed },
    ...(f.paid !== null ? [{ label: "Paid", value: f.paid, paid: Number(f.paid) > 0 }] : []),
    ...(some(f.waiting_for_keeper) ? [{ label: "Waiting for the account's keeper", value: f.waiting_for_keeper! }] : []),
    ...(some(f.asked) ? [{ label: "Asked for", value: f.asked! }] : []),
    ...(some(f.left) ? [{ label: "Left to pay", value: f.left! }] : []),
  ];
}

/** Agreed costs above the budget, so it is said plainly. */
export const overBudget = (f: BuildFigures | null) => Boolean(f && f.budget !== null && Number(f.agreed) > Number(f.budget));

export const STATUS_ACTIONS: Record<string, string> = { going: "Start the work", done: "Finish it", stopped: "Stop the work" };
export const statusAction = (p: Pick<BuildProject, "status">, to: string) => (to === "going" && p.status !== "planned" ? "Start again" : STATUS_ACTIONS[to] || to);

const MONEY = /^\d+(\.\d{1,2})?$/;
export function paymentProblem(amount: string, left: string | null, currency: string): string | null {
  const v = amount.trim();
  if (!MONEY.test(v) || Number(v) <= 0) return "Enter an amount above zero.";
  if (left !== null && Math.round(Number(v) * 100) > Math.round(Number(left) * 100)) return `Only ${currency} ${left} is left of this cost.`;
  return null;
}
export const optionalMoney = (v: string) => (!v.trim() || MONEY.test(v.trim()) ? null : "Enter an amount such as 1500 or 1500.50.");

/** After a cost is added: agreed at once, or waiting for someone. */
export const costSaid = (c: Pick<BuildCost, "status"> | undefined) => (c?.status === "waiting" ? "Sent. Another adult has to say yes first." : "Agreed.");
export const paymentSaid = (p: Pick<BuildPayment, "state" | "waiting_for"> | undefined) =>
  p?.state === "waiting" ? `Recorded. It counts once ${p.waiting_for || "the account's keeper"} confirms it.` : p?.state === "asked" ? "Asked for." : "Paid.";

export const costOf = (p: BuildProject, id: string | null) => p.stages.flatMap((s) => s.costs).find((c) => c.id === id);
