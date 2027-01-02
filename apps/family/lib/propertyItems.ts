/** Furniture and equipment, room by room: shapes, words and small checks. The server decides what is allowed. */
import type { Page } from "./paging";

export type OwnerKind = "property" | "business" | "household" | "person" | "other";
export type Item = {
  id: string; name: string; category: string; quantity: number; condition: string; code: string;
  component: { id: string; name: string } | null;
  owner: { kind: OwnerKind; label: string; business_id: string | null; household_id: string | null; person_id: string | null };
  appliance_id: string | null; bought_on: string | null; warranty_until: string | null; notes: string; gone_on: string | null; gone_reason: string;
  /** Only sent to people who may see what it is worth. */
  value?: string | null; value_shown: boolean;
  can: { change: boolean; move: boolean; gone: boolean; value: boolean; owner: boolean };
};
export type ItemList = {
  items: Item[]; total: number; page: number; page_size: number; categories: string[]; conditions: string[];
  can: { add: boolean; templates: boolean; check: boolean };
};
export type TemplateRow = { name: string; category: string; quantity: number };
export type Template = { id: string; name: string; rows: TemplateRow[] };
export type HomeAppliance = { id: string; name: string; household: { id: string; name: string }; brought: boolean; item_id: string | null; room: string | null; elsewhere: boolean };
export type RoomCheck = {
  id: string; component: { id: string; name: string }; checked_on: string; problems: number; note: string; checked_by: string;
  rows: { item_id: string; name: string; expected: number; found: boolean; condition: string }[];
};
export type CheckStart = { component: { id: string; name: string }; items: { item_id: string; name: string; quantity: number; condition: string }[] };

export type ItemQuery = { part: string | null; q: string; condition: string; gone: boolean };

/** In a room or floor: everything inside it. At the top: the whole property. */
export function itemsQuery(f: ItemQuery, page: number): string {
  const out = [`page=${page}`];
  if (f.part) out.push(`component=${f.part}`, "inside=1");
  if (f.q.trim()) out.push(`q=${encodeURIComponent(f.q.trim())}`);
  if (f.condition) out.push(`condition=${f.condition}`);
  if (f.gone) out.push("gone=1");
  return `?${out.join("&")}`;
}

export function itemsPage(list: Pick<ItemList, "items" | "total" | "page" | "page_size">): Page<Item> {
  return { results: list.items, count: list.total, page: list.page, page_size: list.page_size, pages: Math.max(1, Math.ceil(list.total / list.page_size)) };
}

export const itemTitle = (i: Pick<Item, "name" | "quantity">) => (i.quantity > 1 ? `${i.quantity} × ${i.name}` : i.name);

/** Where it is, then only what is out of the ordinary: its condition when not good, and its owner when not the property's. */
export function itemMeta(i: Item, here: string | null): string {
  const place = i.component ? (i.component.id === here ? null : i.component.name) : "Not in a room";
  const state = i.gone_on ? `Gone: ${i.gone_reason}` : i.condition === "good" ? null : i.condition[0].toUpperCase() + i.condition.slice(1);
  return [place, state, i.owner.kind === "property" ? null : i.owner.label].filter(Boolean).join(" · ");
}

const whole = (v: string) => (/^\d+$/.test(v.trim()) ? Number(v.trim()) : null);

export function quantityProblem(v: string, most?: number): string | null {
  const n = whole(v);
  if (n === null || n < 1) return "Give a whole number, 1 or more.";
  return most !== undefined && n > most ? `There are only ${most} here.` : null;
}

export type ItemForm = {
  name: string; category: string; quantity: string; condition: string; owner: OwnerKind; ownerName: string;
  code: string; bought: string; warranty: string; value: string; notes: string;
};
export const EMPTY_ITEM: ItemForm = { name: "", category: "furniture", quantity: "1", condition: "good", owner: "property", ownerName: "", code: "", bought: "", warranty: "", value: "", notes: "" };

export function itemForm(i: Item): ItemForm {
  return {
    name: i.name, category: i.category, quantity: String(i.quantity), condition: i.condition, owner: i.owner.kind, ownerName: i.owner.kind === "other" ? i.owner.label : "",
    code: i.code, bought: i.bought_on || "", warranty: i.warranty_until || "", value: i.value || "", notes: i.notes,
  };
}

export function itemProblem(f: ItemForm): string | null {
  if (!f.name.trim()) return "Name it.";
  if (f.owner === "other" && !f.ownerName.trim()) return "Say whose it is.";
  return quantityProblem(f.quantity);
}

/** Only what changed is sent for an edit, so someone who may not change its owner or value never appears to try. */
export function itemPayload(f: ItemForm, before?: Item) {
  const now = {
    name: f.name.trim(), category: f.category, quantity: Number(f.quantity), condition: f.condition, code: f.code.trim(),
    bought_on: f.bought || null, warranty_until: f.warranty || null, value: f.value || null, notes: f.notes.trim(),
  };
  const owner = { owner_kind: f.owner, ...(f.owner === "other" ? { owner_name: f.ownerName.trim() } : {}) };
  if (!before) return { ...now, ...owner };
  const was = itemForm(before);
  const old = itemPayload(was) as Record<string, unknown>;
  const changed = Object.fromEntries(Object.entries(now).filter(([k, v]) => v !== old[k]));
  return f.owner === was.owner && f.ownerName.trim() === was.ownerName ? changed : { ...changed, ...owner };
}

/** "2 beds, a lamp" typed one to a line: "2 Bed" or "Lamp". */
export function templateRows(text: string): { rows: TemplateRow[]; problem: string | null } {
  const rows = text.split("\n").map((l) => l.trim()).filter(Boolean).map((line) => {
    const m = /^(\d+)\s*[x×]?\s+(.+)$/i.exec(line);
    return { name: (m ? m[2] : line).trim(), category: "furniture", quantity: m ? Number(m[1]) : 1 };
  });
  if (!rows.length) return { rows, problem: "Add at least one thing." };
  return { rows, problem: rows.some((r) => r.quantity < 1) ? "Give each thing a number, 1 or more." : null };
}

/** Things the template already had keep their kind (bedding, kitchen…). */
export const keepKinds = (rows: TemplateRow[], before: TemplateRow[]): TemplateRow[] =>
  rows.map((r) => ({ ...r, category: before.find((b) => b.name.toLowerCase() === r.name.toLowerCase())?.category || r.category }));

export const templateText = (rows: TemplateRow[]) => rows.map((r) => `${r.quantity} ${r.name}`).join("\n");
export const templateWords = (rows: TemplateRow[]) => rows.map((r) => (r.quantity > 1 ? `${r.quantity} ${r.name}` : r.name)).join(", ");

/** What the walker found, one answer per thing: a condition, or "missing". */
export function checkRows(answers: Record<string, string>) {
  return Object.entries(answers).map(([item_id, a]) => (a === "missing" ? { item_id, found: false } : { item_id, found: true, condition: a }));
}
export const checkWords = (c: Pick<RoomCheck, "problems">) => (c.problems ? `${c.problems} broken or missing` : "Everything fine");
