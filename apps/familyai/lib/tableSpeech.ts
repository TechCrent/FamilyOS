import type { Block } from "./answerFormat";

/**
 * Reading a table aloud the way a person would: say what it's about, then each row as a
 * sentence, never cell by cell. The AI sends the sentences to use with the table (`read`): "{Week}" is that column's
 * cell, "{nth}" is first, second and so on. Without them, or where one doesn't fit, the headings decide the words.
 */
export type TableRead = { about: string; rows: string[]; total: string };
type Table = Extract<Block, { kind: "table" }>;

const NTH = ["first", "second", "third", "fourth", "fifth", "sixth", "seventh", "eighth", "ninth", "tenth", "eleventh", "twelfth"];
const COUNT = ["no", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve"];
/** A longer table isn't read to the end: nobody can follow it, and it's on the screen. */
const MOST = 12;
const READ = 10;

const bare = (s: string) => s.replace(/\*\*/g, "").replace(/`/g, "").trim();
const blank = (s: string) => !s || /^[-\u2013\u2014]$/.test(s);
const key = (s: string) => bare(s).toLowerCase().replace(/\s+/g, " ");
const capital = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);
const sentence = (s: string) => {
  const t = capital(s.trim().replace(/[,;]$/, ""));
  return /[.!?]$/.test(t) ? t : `${t}.`;
};
const list = (xs: string[]) => (xs.length < 2 ? xs.join("") : `${xs.slice(0, -1).join(", ")} and ${xs[xs.length - 1]}`);
const count = (n: number) => COUNT[n] ?? String(n);

/** The pattern with this row's cells in it. What is said about an empty cell is left out; null when it doesn't fit. */
function fill(pattern: string, head: string[], cells: string[], nth: string): string | null {
  const at = new Map(head.map((h, i) => [key(h), cells[i]]));
  const named = [...pattern.matchAll(/\{([^{}]+)\}/g)].map((m) => key(m[1]));
  if (!named.some((n) => n !== "nth") || named.some((n) => n !== "nth" && !at.has(n))) return null;
  const said = pattern.split(/(?<=[,;.])\s+/)
    .filter((clause) => [...clause.matchAll(/\{([^{}]+)\}/g)].every((m) => key(m[1]) === "nth" || !blank(at.get(key(m[1]))!)))
    .join(" ").replace(/\{([^{}]+)\}/g, (_, n) => (key(n) === "nth" ? nth : at.get(key(n))!));
  // "1 bundles" is how a pattern meets a row with one of something.
  const one = said.replace(/(^|\s)1 ([a-z]+)\b/g, (all, gap, w) => (/ies$/.test(w) ? `${gap}1 ${w.slice(0, -3)}y` : /[^s]s$/.test(w) ? `${gap}1 ${w.slice(0, -1)}` : all));
  return one.trim() ? sentence(one.replace(/^(?:and|but)\s+/i, "")) : null;
}

/** One cell, from its heading alone. */
function said(head: string, cell: string): string {
  const h = key(head);
  if (/^(?:start|starts|started|begin|begins|from)(?: time)?$/.test(h)) return `it started at ${cell}`;
  if (/^(?:end|ends|ended|finish|finished|until)(?: time)?$/.test(h)) return `it ended at ${cell}`;
  if (/^age$/.test(h)) return `the person was ${cell}`;
  if (/^(?:year)$/.test(h)) return `the year was ${cell}`;
  if (/\b(?:date|day|time)$/.test(h)) return `the ${h} was ${cell}`;
  if (!h) return cell;
  const own = /^[A-Z]{2,}$/.test(bare(head)) ? bare(head) : h;
  return /[^s]s$/.test(h) ? `the ${own} are ${cell}` : `the ${own} is ${cell}`;
}

const isName = (cell: string) => /[A-Za-z]{2}/.test(cell) && !/^(?:[A-Z]{3}|[A-Za-z]{0,3}\p{Sc})\s?[-\u2212]?\d/u.test(cell);

function plainRow(t: Table, cells: string[], nth: string, last: boolean): string {
  const full = cells.map((c, i) => ({ head: t.head[i], cell: c })).filter((x) => !blank(x.cell));
  if (!full.length) return "";
  // The first column usually names the row ("For Ama, ..."); a date, time or number there is one of its facts.
  const named = isName(cells[0]) && !/^(?:date|day|time|age|year|start|end)\b/.test(key(t.head[0])) && full.length > 1;
  const lead = named ? cells[0] : last ? "the last one" : `the ${nth} one`;
  return sentence(`For ${lead}, ${list((named ? full.slice(1) : full).map((x) => said(x.head, x.cell)))}`);
}

/** The sentences for one table. */
export function sayTable(t: Table, read?: TableRead | null): string[] {
  const rows = t.rows.map((r) => r.map(bare));
  const total = t.total ? rows[rows.length - 1] : null;
  const body = total ? rows.slice(0, -1) : rows;
  const out = [read?.about?.trim() ? sentence(read.about)
    : `Here's a table with ${count(body.length)} ${body.length === 1 ? "entry" : "entries"}, showing the ${list(t.head.map((h) => key(h)).filter(Boolean))}.`];
  const most = body.length > MOST ? READ : body.length;
  const patterns = (read?.rows ?? []).filter((p) => p.trim());
  body.slice(0, most).forEach((cells, i) => {
    const nth = NTH[i] ?? "next";
    const pattern = patterns.length ? patterns[i % patterns.length] : "";
    out.push((pattern && fill(pattern, t.head, cells, nth)) || plainRow(t, cells, nth, i > 0 && i === body.length - 1));
  });
  if (most < body.length) out.push(`There are ${body.length - most} more, which are on your screen.`);
  if (total) {
    const facts = total.slice(1).map((c, i) => ({ head: t.head[i + 1], cell: c })).filter((x) => !blank(x.cell));
    out.push((read?.total && fill(read.total, t.head, total, "last"))
      || (facts.length === 1 ? `That makes ${facts[0].cell} in all.` : facts.length ? sentence(`In total, ${list(facts.map((x) => said(x.head, x.cell)))}`) : ""));
  }
  return out.filter(Boolean);
}
