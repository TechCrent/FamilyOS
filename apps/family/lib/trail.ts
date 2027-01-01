/**
 * "Business › Corner Hardware › People › Esi Owusu": the line at the very top that says where you are.
 * Each part goes back to exactly that page, and Back goes one step at a time.
 */

/** Something open inside a page. Without `close` it only names the page you are on (a page of the bar). */
export type Step = { key: string; level: number; label: string; close?: () => void; home?: () => void };
export type Crumb = { key: string; label: string; /** How many open steps stay when it is pressed; null for where you are. */ to: number | null; /** Leaves the page, for this one. */ path?: string };
export type Parent = { label: string; path: string };

const FINANCE: Parent = { label: "Finance", path: "/finance" };
const ME: Parent = { label: "Me", path: "/me" };
const AI: Parent = { label: "FamilyAI", path: "/ai" };
const DEBTS: Parent = { label: "Debts", path: "/debts" };
const WELFARE: Parent = { label: "Welfare", path: "/welfare" };
const MEETINGS: Parent = { label: "Meetings and votes", path: "/governance" };

/** The list each record page belongs to, by the first word of its address. */
const RECORDS: Record<string, Parent[]> = {
  approval: [{ label: "Approvals", path: "/approvals" }],
  "archive-item": [{ label: "Family history", path: "/history" }],
  book: [FINANCE],
  business: [{ label: "Business", path: "/businesses" }],
  case: [WELFARE],
  "circle-person": [{ label: "Circle", path: "/circle" }],
  contact: [{ label: "Contacts", path: "/contacts" }],
  deal: [{ label: "Deals", path: "/deals" }],
  debt: [FINANCE, DEBTS],
  document: [{ label: "Documents", path: "/documents" }],
  education: [{ label: "Education", path: "/education" }],
  election: [MEETINGS],
  event: [{ label: "Calendar", path: "/calendar" }],
  household: [{ label: "Households", path: "/households" }],
  incident: [WELFARE],
  investment: [FINANCE, { label: "Investments", path: "/finance?page=investments" }],
  listing: [{ label: "Services", path: "/services" }],
  meeting: [MEETINGS],
  person: [{ label: "Family", path: "/family" }],
  property: [{ label: "Property", path: "/properties" }],
  relationship: [{ label: "Relationships", path: "/relationships" }],
  report: [{ label: "Reports", path: "/reports" }],
  rule: [MEETINGS],
  task: [{ label: "Tasks", path: "/tasks" }],
  workflow: [{ label: "Workflows", path: "/workflows" }],
};

/** Pages of their own that are opened from another one. */
const PAGES: Record<string, Parent[]> = {
  "approvals-away": [{ label: "Approvals", path: "/approvals" }],
  "assistant-activity": [AI],
  "assistant-briefing": [AI],
  "assistant-memory": [AI],
  "assistant-proactive": [AI],
  "calendar-links": [{ label: "Calendar", path: "/calendar" }],
  "circle-invite": [{ label: "Circle", path: "/circle" }],
  debts: [FINANCE],
  "family-debt": [FINANCE],
  "saved-messages": [{ label: "Messages", path: "/messages" }],
  tutorial: [ME],
  "two-step": [ME],
  update: [ME],
};

/** Where a page belongs: "/business/12" is in Business. A list itself, and a page that adds something new, is in nothing. */
export function parentsOf(pathname: string): Parent[] {
  const [area, id] = pathname.split("/").filter(Boolean);
  if (!area || id === "new") return [];
  return (id ? RECORDS[area] : PAGES[area]) || [];
}

/** One per level, outermost first. At the same level, something that can be closed wins over the name of a bar page. */
export function inOrder(steps: Step[]): Step[] {
  const levels = new Map<number, Step>();
  for (const s of steps) {
    const had = levels.get(s.level);
    if (!had || s.close || !had.close) levels.set(s.level, s);
  }
  return [...levels.values()].sort((a, b) => a.level - b.level);
}

/** The steps Back closes, outermost first. */
export const closable = (steps: Step[]) => inOrder(steps).filter((s) => s.close);

/** The line itself, or nothing when there is only one thing to say. The last part is where you are. */
export function crumbs(parents: Parent[], name: string | null | undefined, steps: Step[]): Crumb[] {
  const open = inOrder(steps);
  while (open.length && !open[open.length - 1].close) open.pop(); // the bar already shows which page this is
  const out: Crumb[] = parents.map((p) => ({ key: p.path, label: p.label, to: 0, path: p.path }));
  if (name?.trim()) out.push({ key: "name", label: name.trim(), to: 0 });
  let kept = 0;
  for (const s of open) {
    if (s.close) kept += 1;
    out.push({ key: s.key, label: s.label, to: kept });
  }
  if (out.length < 2) return [];
  out[out.length - 1] = { ...out[out.length - 1], to: null, path: undefined };
  return out;
}

/** Closes open steps, the innermost first, until `keep` are left. */
export function closeTo(steps: Step[], keep: number) {
  for (const s of closable(steps).slice(keep).reverse()) s.close!();
}
