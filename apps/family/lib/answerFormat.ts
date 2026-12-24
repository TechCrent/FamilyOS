/**
 * The light formatting an answer may use: paragraphs, "## " headings, "- " and "1. " lists,
 * **bold** and tables. Anything else is shown as ordinary words, never as symbols.
 * The same file is in apps/familyai/lib, apps/family/lib and apps/console/src/lib; a test keeps them the same.
 */
export type Block =
  | { kind: "para" | "heading"; text: string }
  | { kind: "item"; mark: string; text: string; deep: boolean }
  | { kind: "table"; head: string[]; rows: string[][]; numeric: boolean[]; total: boolean };

const FIGURE = /^[-+\u2212]?(?:[A-Z]{3}|[A-Za-z]{0,3}\p{Sc})?\s?\d[\d,.]*\s?(?:%|\p{Sc}|[A-Z]{3}|[kKMG]B)?$/u;
const RULE = /^\|?\s*:?-{2,}:?\s*(?:\|\s*:?-{2,}:?\s*)*\|?$/;

const cellsOf = (line: string) =>
  line.trim().replace(/^\|/, "").replace(/\|$/, "").split("|").map((c) => c.trim());

function table(lines: string[]): Block | null {
  const kept = lines.filter((l) => !RULE.test(l.trim())).map(cellsOf);
  const [head, ...body] = kept;
  if (!head || head.length < 2 || !body.length) return null;
  const rows = body.map((r) => head.map((_, i) => r[i] ?? ""));
  const numeric = head.map((_, i) => {
    const said = rows.map((r) => bare(r[i])).filter((c) => c && !/^[-\u2013\u2014]$/.test(c));
    return i > 0 && said.length > 0 && said.every((c) => FIGURE.test(c));
  });
  return { kind: "table", head, rows, numeric, total: rows.length > 1 && /^total\b/i.test(bare(rows[rows.length - 1][0])) };
}

export function blocksOf(text: string): Block[] {
  const out: Block[] = [];
  const lines = text.split(/\r?\n/);
  for (let i = 0; i < lines.length; i += 1) {
    const line = lines[i].trim();
    if (!line || /^(?:-{3,}|\*{3,}|_{3,})$/.test(line)) continue;
    if (line.startsWith("|")) {
      let end = i;
      while (end < lines.length && lines[end].trim().startsWith("|")) end += 1;
      const made = table(lines.slice(i, end));
      if (made) out.push(made);
      else for (const l of lines.slice(i, end)) if (!RULE.test(l.trim())) out.push({ kind: "para", text: cellsOf(l).join(" ") });
      i = end - 1;
      continue;
    }
    const heading = /^#{1,6}\s+(.*?)\s*#*$/.exec(line);
    if (heading) {
      out.push({ kind: "heading", text: bare(heading[1]) });
      continue;
    }
    const item = /^(\d+[.)]|[-*\u2022])\s+(.*)$/.exec(line);
    if (item) {
      out.push({ kind: "item", mark: /^\d/.test(item[1]) ? item[1].replace(")", ".") : "\u2022", text: item[2], deep: /^(?:\t| {2,})/.test(lines[i]) });
      continue;
    }
    out.push({ kind: "para", text: line.replace(/^>\s*/, "") });
  }
  return out;
}

/** A line as runs of ordinary and bold words. */
export function runsOf(line: string): { text: string; bold: boolean }[] {
  return line.replace(/`([^`]*)`/g, "$1").replace(/\[([^\]]+)\]\([^)]*\)/g, "$1").split(/(\*\*[^*]+\*\*)/).filter(Boolean)
    .map((bit) => (/^\*\*[^*]+\*\*$/.test(bit) ? { text: bit.slice(2, -2), bold: true } : { text: bit, bold: false }));
}

const bare = (line: string) => runsOf(line).map((r) => r.text).join("").trim();

/** The answer as plain lines, for reading aloud, captions and screen readers. A table row is said with its headings. */
export function plainOf(text: string): string {
  return blocksOf(text).flatMap((b) => {
    if (b.kind !== "table") return [bare(b.text)];
    return b.rows.map((r) => {
      const rest = r.slice(1).map((c, i) => ({ head: bare(b.head[i + 1]), cell: bare(c) })).filter((x) => x.cell);
      const said = rest.map((x) => (b.head.length > 2 && x.head ? `${x.head} ${x.cell}` : x.cell)).join(", ");
      return said ? `${bare(r[0])}: ${said}` : bare(r[0]);
    });
  }).filter(Boolean).join("\n");
}

/** How wide each column should be beside the others, from its longest words. */
export function columnsOf(b: Extract<Block, { kind: "table" }>): number[] {
  return b.head.map((h, i) => Math.min(24, Math.max(5, bare(h).length, ...b.rows.map((r) => bare(r[i]).length))));
}
