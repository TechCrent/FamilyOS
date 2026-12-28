/**
 * @mentions in Messages: finding the @word being
 * typed, putting a username in its place, and splitting a message so mentions can be shown bold.
 * The server decides who was really mentioned; these only help typing and showing.
 * Same as apps/family/lib/mentions.ts (keep the two in step).
 */

/** The @word the cursor is in, e.g. typing "hi @kw|" gives { start: 3, query: "kw" }. */
export function mentionAt(text: string, cursor: number): { start: number; query: string } | null {
  const before = text.slice(0, cursor);
  const m = /(^|\s)@([A-Za-z0-9_.-]*)$/.exec(before);
  if (!m) return null;
  return { start: before.length - m[2].length - 1, query: m[2] };
}

/** Puts "@username " in place of the @word being typed; returns the new text and cursor. */
export function insertMention(text: string, at: { start: number; query: string }, username: string) {
  const end = at.start + 1 + at.query.length;
  const inserted = `@${username} `;
  const rest = text.slice(end).replace(/^ /, "");
  return { text: text.slice(0, at.start) + inserted + rest, cursor: at.start + inserted.length };
}

export type Part = { text: string; kind: "plain" | "mention" | "me" };

/**
 * A message split into plain text and mentions. Only names the server recorded as mentioned
 * (and @all, or its older name @everyone, when it counted) are highlighted; `me` marks the reader's own mentions.
 */
export function mentionParts(body: string, mentions: string[], everyone: boolean, me: string | null | undefined): Part[] {
  const names = new Set(mentions.map((m) => m.toLowerCase()));
  const parts: Part[] = [];
  const re = /(^|[^\w@.])@([A-Za-z0-9][A-Za-z0-9_.-]*)/g;
  let last = 0;
  for (let m = re.exec(body); m; m = re.exec(body)) {
    const name = m[2].replace(/[.-]+$/, "");
    const lower = name.toLowerCase();
    const all = everyone && (lower === "all" || lower === "everyone");
    const hit = names.has(lower) || all;
    if (!hit) continue;
    const at = m.index + m[1].length;
    if (at > last) parts.push({ text: body.slice(last, at), kind: "plain" });
    const mine = all || (me ? lower === me.toLowerCase() : false);
    parts.push({ text: `@${name}`, kind: mine ? "me" : "mention" });
    last = at + 1 + name.length;
  }
  if (last < body.length) parts.push({ text: body.slice(last), kind: "plain" });
  return parts.length ? parts : [{ text: body, kind: "plain" }];
}

/** People to suggest for an @word: names or usernames containing what's typed, best first. */
export function suggest<T extends { username: string; name: string }>(people: T[], query: string, limit = 6): T[] {
  const q = query.toLowerCase();
  const scored = people
    .map((p) => {
      const u = p.username.toLowerCase();
      const n = p.name.toLowerCase();
      const score = !q ? 1 : u.startsWith(q) ? 0 : n.split(/\s+/).some((w) => w.startsWith(q)) ? 1 : u.includes(q) || n.includes(q) ? 2 : -1;
      return { p, score };
    })
    .filter((x) => x.score >= 0)
    .sort((a, b) => a.score - b.score || a.p.name.localeCompare(b.p.name));
  return scored.slice(0, limit).map((x) => x.p);
}

const LINK_SHOWN = 36;

/** Web addresses in a message, to show as a short link: "youtube.com/watch…" instead of the whole address. */
export function linkParts(body: string): { text: string; url?: string }[] {
  const parts: { text: string; url?: string }[] = [];
  let last = 0;
  for (const m of body.matchAll(/https?:\/\/[^\s<>"]+/gi)) {
    let url = m[0].replace(/[.,;:!?'*\]]+$/, "");
    if (url.endsWith(")") && !url.includes("(")) url = url.replace(/\)+[.,;:!?]*$/, "");
    let host: string;
    let rest: string;
    try {
      const u = new URL(url);
      if (u.username || u.password) continue; // "https://bank.com@elsewhere": shown whole, never as a link
      host = u.hostname.replace(/^www\./, "");
      rest = url.replace(/^https?:\/\/[^/?#]+/i, "").replace(/\/$/, "");
    } catch {
      continue;
    }
    const at = m.index ?? 0;
    if (at > last) parts.push({ text: body.slice(last, at) });
    const whole = host + rest;
    // The site's name is always shown in full, so nobody is led somewhere they didn't expect.
    parts.push({ text: whole.length <= LINK_SHOWN ? whole : `${whole.slice(0, Math.max(host.length, LINK_SHOWN))}…`, url });
    last = at + url.length;
  }
  if (last < body.length || !parts.length) parts.push({ text: body.slice(last) });
  return parts;
}
