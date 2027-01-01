/**
 * "Which place is it for?": the choice on a money form, the marks it becomes, and how a record's places read.
 * The server decides which places may be offered (GET entities/<id>/places-to-mark/). One place means all of it; "Split it"
 * asks for amounts. Names only are shown in lists, so a hidden amount is never given away.
 */
export type MarkPlace = { id: string; kind: string; name: string };
export type Mark = { target_type: string; target_id: string | null; name: string; amount: string | null };
export type MarkRow = { target_type: string; target_id: string; amount: string | null };
export type MarkChoice = { choice: string; amounts: Record<string, string> };

export const SPLIT = "split";
export const NO_PLACE = "";
export const placeKey = (p: Pick<MarkPlace, "kind" | "id">): string => `${p.kind}:${p.id}`;

export const encodeChoice = (c: MarkChoice): string => JSON.stringify(c);
export function parseChoice(value: string | undefined | null): MarkChoice {
  try {
    const v = JSON.parse(value || "") as Partial<MarkChoice> | null;
    if (v && typeof v.choice === "string") return { choice: v.choice, amounts: v.amounts && typeof v.amounts === "object" ? v.amounts : {} };
  } catch { /* nothing chosen */ }
  return { choice: NO_PLACE, amounts: {} };
}

const cents = (v: string): number => Math.round(Number(v) * 100);
const filled = (c: MarkChoice, places: MarkPlace[]) => places.filter((p) => (c.amounts[placeKey(p)] || "").trim() !== "");

/** What to send as `marks`, or undefined when nothing is chosen (older phones' behaviour: send nothing). */
export function marksFromChoice(c: MarkChoice, places: MarkPlace[]): MarkRow[] | undefined {
  if (c.choice === SPLIT) {
    const rows = filled(c, places).map((p) => ({ target_type: p.kind, target_id: p.id, amount: c.amounts[placeKey(p)].trim() }));
    return rows.length ? rows : undefined;
  }
  const one = places.find((p) => placeKey(p) === c.choice);
  return one ? [{ target_type: one.kind, target_id: one.id, amount: null }] : undefined;
}

/** A plain sentence when the split can't be sent, else null. `total` is the amount of the record. */
export function markProblem(c: MarkChoice, places: MarkPlace[], total: string): string | null {
  if (c.choice !== SPLIT) return null;
  const rows = filled(c, places);
  if (!rows.length || rows.some((p) => !(cents(c.amounts[placeKey(p)]) > 0))) return "Write an amount above zero for each place you split it between.";
  const sum = rows.reduce((n, p) => n + cents(c.amounts[placeKey(p)]), 0);
  return total && sum > cents(total) ? "The places add up to more than the amount." : null;
}

/** The choice a record's marks stand for. One place holding only part of it stays a split, so saving never makes it "all of it". */
export function choiceFromMarks(marks: Mark[], places: MarkPlace[], total: string): MarkChoice {
  const seen = marks.filter((m) => m.target_id);
  const key = (m: Mark) => placeKey({ kind: m.target_type, id: m.target_id as string });
  if (!seen.length) return { choice: NO_PLACE, amounts: {} };
  const whole = marks.length === 1 && (seen[0].amount === null || cents(seen[0].amount) === cents(total));
  if (whole) return { choice: places.some((p) => placeKey(p) === key(seen[0])) ? key(seen[0]) : NO_PLACE, amounts: {} };
  return { choice: SPLIT, amounts: Object.fromEntries(seen.map((m) => [key(m), m.amount ?? ""])) };
}

/** "For: Shop, House": names only. */
export function marksLine(marks: Mark[] | undefined | null): string {
  return marks?.length ? `For: ${marks.map((m) => m.name).join(", ")}` : "";
}
