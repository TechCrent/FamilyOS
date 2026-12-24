/**
 * D19 charts: turns a dataset's rows into the shape its chart form needs. The same file is
 * in the console (apps/console/src/lib/chartModel.ts), so both apps draw every report the same way. The server picks
 * the form per source (Source.chart); this file only reads it.
 */

export type ChartRow = { label: string; value: number | null; suppressed?: boolean };
export type ChartKind = "kpi" | "tiles" | "donut" | "ranked" | "bars" | "columns" | "area" | "grouped" | "meter";

const LEGACY: Record<string, ChartKind> = { bar: "bars", line: "area", pie: "donut" };
const KINDS: ChartKind[] = ["kpi", "tiles", "donut", "ranked", "bars", "columns", "area", "grouped", "meter"];

export function chartKind(chart: string | undefined): ChartKind {
  const c = (chart || "").toLowerCase();
  if ((KINDS as string[]).includes(c)) return c as ChartKind;
  return LEGACY[c] ?? "bars";
}

/** Rows that can be drawn: hidden groups never are, and a missing value isn't a zero. */
export function visibleRows(rows: ChartRow[]): { label: string; value: number }[] {
  return rows
    .filter((r) => !r.suppressed && r.value !== null && r.value !== undefined && Number.isFinite(Number(r.value)))
    .map((r) => ({ label: r.label, value: Number(r.value) }));
}

export function isMoney(unit: string | undefined) {
  return unit === "amount";
}

/** A value as people read it: whole numbers for counts, up to 2 decimals for money. */
export function formatValue(value: number, unit?: string) {
  return value.toLocaleString("en-GB", { maximumFractionDigits: isMoney(unit) ? 2 : 0 });
}

/** Axis ticks: in full under 10,000, compact above (10K, 1.2M). */
export function formatTick(value: number) {
  const a = Math.abs(value);
  if (a >= 1_000_000) return `${trim(value / 1_000_000)}M`;
  if (a >= 10_000) return `${trim(value / 1_000)}K`;
  return value.toLocaleString("en-GB", { maximumFractionDigits: 1 });
}

function trim(n: number) {
  return n.toLocaleString("en-GB", { maximumFractionDigits: 1 });
}

/** The unit word after a count ("12 tasks", "1 task"); money carries no word, the book's currency is named
 * elsewhere. */
export function unitWord(unit?: string, value?: number) {
  if (!unit || isMoney(unit)) return "";
  return value === 1 && unit.endsWith("s") ? unit.slice(0, -1) : unit;
}

/** True when there is something to draw but every figure is 0: a chart of zeros says nothing. */
export function allZero(rows: ChartRow[]) {
  const shown = visibleRows(rows);
  return shown.length > 0 && shown.every((r) => r.value === 0);
}

/** Money in is green and money out is red. A series named in, income or paid is money in;
 * out, costs, spent or spending is money out; anything else keeps the palette. */
export function moneyTone(name: string | undefined): "in" | "out" | null {
  const n = (name || "").trim().toLowerCase();
  if (/^(in|income|paid|money in)\b/.test(n)) return "in";
  if (/^(out|costs?|spent|spending|money out)\b/.test(n)) return "out";
  return null;
}

/** Clean axis steps: 0 to a round top, in 4 steps or fewer. Handles values below zero. Counts (`whole`) never
 * get a half-step tick. */
export function niceScale(values: number[], steps = 4, whole = false): { min: number; max: number; ticks: number[] } {
  const hi = Math.max(0, ...values);
  const lo = Math.min(0, ...values);
  const span = hi - lo || 1;
  const raw = whole ? Math.max(1, span / steps) : span / steps;
  const mag = Math.pow(10, Math.floor(Math.log10(raw)));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => s >= raw) ?? 10 * mag;
  const min = Math.floor(lo / step) * step;
  const max = Math.ceil(hi / step) * step || step;
  const ticks: number[] = [];
  for (let t = min; t <= max + step / 2; t += step) ticks.push(Math.round(t * 1e6) / 1e6);
  return { min, max, ticks };
}

/** A short label for a time axis: "Week of 01 Dec" reads as "01 Dec". */
export function shortLabel(label: string) {
  return label.replace(/^Week of /, "");
}

/** Axis labels for a run of months ("Jul 2026", "Aug 2026"): the month alone, with the year on the first and on
 * each January. Anything else is shortened as above. */
export function axisLabels(labels: string[]) {
  const months = labels.every((l) => /^[A-Z][a-z]{2} \d{4}$/.test(l));
  if (!months) return labels.map(shortLabel);
  return labels.map((l, i) => (i === 0 || l.startsWith("Jan ") ? l : l.slice(0, 3)));
}

/** Show every n-th axis label so none overlap: about 7px a character plus a gap, against the room each one has. */
export function labelEvery(labels: string[], room: number) {
  const widest = Math.max(1, ...labels.map((l) => l.length)) * 7 + 10;
  return Math.max(1, Math.ceil(widest / Math.max(1, room)));
}

export type Part = { label: string; value: number; share: number; other?: boolean };

/** One whole in parts, largest first, with the tail folded into "Other" past `max` parts. */
export function parts(rows: ChartRow[], max = 6): { parts: Part[]; total: number } {
  const shown = visibleRows(rows).filter((r) => r.value > 0).sort((a, b) => b.value - a.value);
  const total = shown.reduce((s, r) => s + r.value, 0);
  let list: { label: string; value: number; other?: boolean }[] = shown;
  if (shown.length > max) {
    const head = shown.slice(0, max - 1);
    const rest = shown.slice(max - 1).reduce((s, r) => s + r.value, 0);
    list = [...head, { label: "Other", value: rest, other: true }];
  }
  return { parts: list.map((p) => ({ ...p, share: total ? p.value / total : 0 })), total };
}

export type Grouped = { groups: string[]; series: string[]; values: (number | null)[][] }; // values[group][series]

/**
 * Rows named "<group> · <series>" ("Mar · in", "Main house · planned (GHS)") become groups with up to a few series.
 * A bracket naming a currency joins the group's name ("Main house (GHS)"); "(estimate)" is dropped (the chart says
 * Estimate already). Returns null when the rows aren't named that way.
 */
export function grouped(rows: ChartRow[]): Grouped | null {
  const shown = rows.filter((r) => !r.suppressed);
  if (!shown.length) return null;
  const groups: string[] = [];
  const series: string[] = [];
  const cells = new Map<string, number | null>();
  for (const r of shown) {
    const at = r.label.lastIndexOf(" · ");
    if (at < 0) return null;
    let group = r.label.slice(0, at);
    let name = r.label.slice(at + 3);
    const bracket = name.match(/^(.*?)\s*\(([^)]*)\)$/);
    if (bracket) {
      name = bracket[1];
      if (bracket[2].toLowerCase() !== "estimate") group = `${group} (${bracket[2]})`;
    }
    name = name.charAt(0).toUpperCase() + name.slice(1);
    if (!groups.includes(group)) groups.push(group);
    if (!series.includes(name)) series.push(name);
    cells.set(`${group}\u0000${name}`, r.value === null ? null : Number(r.value));
  }
  return {
    groups,
    series,
    values: groups.map((g) => series.map((s) => (cells.has(`${g}\u0000${s}`) ? cells.get(`${g}\u0000${s}`)! : null))),
  };
}

/**
 * Part of a whole. Summable rows ("Filled", "Vacant"): the first row out of them all. Otherwise the first row is the
 * whole and the second the part ("Due", "Paid", "Outstanding").
 */
export function meter(rows: ChartRow[], summable: boolean | undefined) {
  const shown = visibleRows(rows);
  if (shown.length < 2) return null;
  if (summable !== false) {
    const whole = shown.reduce((s, r) => s + r.value, 0);
    return { part: shown[0], whole: { label: "Total", value: whole }, rest: shown.slice(1), share: whole ? shown[0].value / whole : 0 };
  }
  const whole = shown[0];
  const part = shown[1];
  return { part, whole, rest: shown.slice(2), share: whole.value ? Math.min(1, Math.max(0, part.value / whole.value)) : 0 };
}

/** Group labels short enough to sit under columns (months, weeks); longer names get horizontal bars. */
export function shortGroups(groups: string[]) {
  return groups.length <= 12 && groups.every((g) => g.length <= 8);
}

/** SVG path for a ring segment from angle a0 to a1 (radians, 0 = 12 o'clock, clockwise). */
export function arc(cx: number, cy: number, r: number, inner: number, a0: number, a1: number) {
  const large = a1 - a0 > Math.PI ? 1 : 0;
  const p = (rad: number, a: number) => [cx + rad * Math.sin(a), cy - rad * Math.cos(a)].map((n) => n.toFixed(2)).join(" ");
  return [
    `M ${p(r, a0)}`,
    `A ${r} ${r} 0 ${large} 1 ${p(r, a1)}`,
    `L ${p(inner, a1)}`,
    `A ${inner} ${inner} 0 ${large} 0 ${p(inner, a0)}`,
    "Z",
  ].join(" ");
}

/** Segment angles with a fixed gap between parts (none for a single part). */
export function segments(shares: number[], gapPx: number, radius: number) {
  const n = shares.filter((s) => s > 0).length;
  const gap = n > 1 ? gapPx / radius : 0;
  const usable = Math.PI * 2 - gap * n;
  let a = 0;
  return shares.map((s) => {
    const a0 = a + gap / 2;
    const a1 = a0 + Math.max(0, s * usable);
    a = a1 + gap / 2;
    return { a0, a1 };
  });
}
