/**
 * Which place a record of money is for. One place takes all of it; "Split it" gives each place its own amount.
 * The picker is offered only when the server lists places for the book (GET entities/<id>/places-to-mark/), and what is sent
 * is left out when nothing is chosen, so an older server is never sent something new.
 */

export type MarkKind = "business" | "property" | "deal" | "part";
export type MarkPlace = { id: string; kind: MarkKind; name: string };
/** A mark as the server reads it back. A private place this person can't see has no id and is called "a private business". */
export type MarkRow = { target_type: MarkKind; target_id: string | null; name: string; amount: string | null };
export type MarkPick = { keys: string[]; split: boolean; amounts: Record<string, string> };
export type MarkSend = { target_type: MarkKind; target_id: string; amount: string | null };

export const NO_MARKS: MarkPick = { keys: [], split: false, amounts: {} };

export const markKey = (p: { kind: MarkKind; id: string }): string => `${p.kind}:${p.id}`;
const parts = (key: string): { kind: MarkKind; id: string } => {
  const at = key.indexOf(":");
  return { kind: key.slice(0, at) as MarkKind, id: key.slice(at + 1) };
};

/** Only when the server named some places is the question asked at all. */
export function offerMarks(places: MarkPlace[] | null | undefined): boolean {
  return Boolean(places && places.length);
}

/** The picker as it first opens: the place the person came from, when it is one of the choices. */
export function startPick(preselect: string | null | undefined, places: MarkPlace[]): MarkPick {
  const key = preselect && places.some((p) => markKey(p) === preselect) ? preselect : null;
  return key ? { keys: [key], split: false, amounts: {} } : NO_MARKS;
}

/** One place takes all of it; "" clears the choice. */
export function chooseOne(key: string): MarkPick {
  return key ? { keys: [key], split: false, amounts: {} } : NO_MARKS;
}

/** "Split it": the chosen place stays, and each one picked gets its own amount. */
export function startSplit(pick: MarkPick): MarkPick {
  return { keys: pick.keys, split: true, amounts: {} };
}

/** In a split, a place is added or taken out. Its amount goes with it. */
export function togglePlace(pick: MarkPick, key: string): MarkPick {
  if (pick.keys.includes(key)) {
    const { [key]: _gone, ...rest } = pick.amounts;
    return { ...pick, keys: pick.keys.filter((k) => k !== key), amounts: rest };
  }
  return { ...pick, keys: [...pick.keys, key] };
}

export function setAmount(pick: MarkPick, key: string, plain: string): MarkPick {
  return { ...pick, amounts: { ...pick.amounts, [key]: plain } };
}

const cents = (v: string): number => Math.round(Number(v) * 100);

/** A plain-words problem with the choice, or null. `total` is the record's amount when it is known. */
export function marksProblem(pick: MarkPick, total?: string | null): string | null {
  if (!pick.keys.length || !pick.split) return null;
  const given = pick.keys.map((k) => (pick.amounts[k] || "").trim());
  // One place with no amount still means all of it.
  if (pick.keys.length === 1 && !given[0]) return null;
  if (given.some((v) => !/^\d+(\.\d{1,2})?$/.test(v) || cents(v) <= 0)) return "Write an amount for each place.";
  const sum = given.reduce((s, v) => s + cents(v), 0);
  if (total && Number.isFinite(Number(total)) && Number(total) > 0 && sum > cents(total)) return "The places add up to more than the amount.";
  return null;
}

/** What goes with the record: null when no place is chosen, so the key is left out. */
export function marksPayload(pick: MarkPick): MarkSend[] | null {
  if (!pick.keys.length) return null;
  return pick.keys.map((k) => {
    const { kind, id } = parts(k);
    const amount = pick.split ? (pick.amounts[k] || "").trim() : "";
    return { target_type: kind, target_id: id, amount: amount || null };
  });
}

/** For a body being built: `{ marks }` or nothing at all. */
export function withMarks<T extends object>(body: T, pick: MarkPick): T & { marks?: MarkSend[] } {
  const rows = marksPayload(pick);
  return rows ? { ...body, marks: rows } : body;
}

/** The marks a record has, as the picker's choice. One mark that is all of it is "one place"; anything else is a split. */
export function pickFromRows(rows: MarkRow[], total?: string | null): MarkPick {
  const seen = rows.filter((r) => r.target_id);
  if (!seen.length) return NO_MARKS;
  const key = (r: MarkRow) => markKey({ kind: r.target_type, id: r.target_id as string });
  const all = seen.length === 1 && (seen[0].amount === null || (total !== undefined && total !== null && cents(seen[0].amount) === cents(total)));
  if (all) return { keys: [key(seen[0])], split: false, amounts: {} };
  return { keys: seen.map(key), split: true, amounts: Object.fromEntries(seen.map((r) => [key(r), r.amount ?? ""])) };
}

/** A record's places can be changed only when the server says so and none of them is hidden from this person. */
export function mayChangeMarks(canChange: boolean | undefined, rows: MarkRow[]): boolean {
  return Boolean(canChange) && rows.every((r) => r.target_id);
}

/** "Pelican House" or "Pelican House, Farm": the places of a record without their amounts. */
export function placesLine(rows: MarkRow[]): string {
  return rows.map((r) => r.name).join(", ");
}

/** The places to choose from, with the kind added where two have the same name. */
export function placeOptions(places: MarkPlace[]): { id: string; label: string }[] {
  const names = places.map((p) => p.name);
  return places.map((p) => ({ id: markKey(p), label: names.filter((n) => n === p.name).length > 1 ? `${p.name} (${p.kind})` : p.name }));
}
