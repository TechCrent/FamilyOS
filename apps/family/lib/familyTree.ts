/**
 * The family tree on the phone: who is whose parent, child,
 * partner and sibling, the eldest recorded ancestor, and the line from them down to you.
 * Parent links point from the parent to the child, as in the console's tree layout.
 */

export const PARENT_TYPES = new Set(["biological_parent", "adoptive_parent", "step_parent"]);
export const SIBLING_TYPES = new Set(["sibling", "half_sibling", "maternal_half_sibling", "paternal_half_sibling", "adoptive_sibling", "step_sibling"]);
export const PARTNER_TYPES = new Set(["spouse", "former_spouse", "partner", "former_partner"]);

export type TreePerson = { id: string; name: string; generation: number | null; deceased: boolean; branch: string | null; born: number | null; died: number | null; status?: string; unconfirmed?: boolean; gender?: string };
export type TreeLink = { id: string; from: string; to: string; type: string; verification_status?: string };
/** Two siblings and what kind they are. The server works these out, so half-siblings carry which parent they share. */
export type SiblingPair = { a: string; b: string; type: string };
export type TreeData = { people: TreePerson[]; relationships: TreeLink[]; siblings?: SiblingPair[] };

export type Family = {
  person: (id: string) => TreePerson | undefined;
  parents: (id: string) => TreePerson[];
  children: (id: string) => TreePerson[];
  partners: (id: string) => TreePerson[];
  siblings: (id: string) => TreePerson[];
  /** What kind of siblings two people are, the same whichever way round they're given. */
  siblingKind: (a: string, b: string) => string | undefined;
  /** How a couple stands: married, partners, or either once. */
  coupleKind: (a: string, b: string) => string | undefined;
};

const byAge = (a: TreePerson, b: TreePerson) => (a.born ?? 9999) - (b.born ?? 9999) || a.name.localeCompare(b.name);

export function indexFamily(data: TreeData): Family {
  const people = new Map(data.people.map((p) => [p.id, p]));
  const up = new Map<string, Set<string>>();
  const down = new Map<string, Set<string>>();
  const side = new Map<string, Set<string>>();
  const beside = new Map<string, Set<string>>();
  const kinds = new Map<string, string>();
  const couples = new Map<string, string>();
  const pair = (a: string, b: string) => [a, b].sort().join(" ");
  const add = (m: Map<string, Set<string>>, k: string, v: string) => (m.get(k) || m.set(k, new Set()).get(k)!).add(v);
  for (const r of data.relationships) {
    if (r.from === r.to || !people.has(r.from) || !people.has(r.to)) continue;
    if (PARENT_TYPES.has(r.type)) {
      add(down, r.from, r.to);
      add(up, r.to, r.from);
    } else if (PARTNER_TYPES.has(r.type)) {
      add(side, r.from, r.to);
      add(side, r.to, r.from);
      if (!couples.get(pair(r.from, r.to))?.startsWith("former_")) couples.set(pair(r.from, r.to), r.type);
    } else if (SIBLING_TYPES.has(r.type)) {
      add(beside, r.from, r.to);
      add(beside, r.to, r.from);
      kinds.set(pair(r.from, r.to), r.type);
    }
  }
  for (const s of data.siblings || []) {
    add(beside, s.a, s.b);
    add(beside, s.b, s.a);
    kinds.set(pair(s.a, s.b), s.type);
  }
  const list = (ids: Set<string> | undefined) => [...(ids || [])].map((id) => people.get(id)!).filter(Boolean).sort(byAge);
  return {
    person: (id) => people.get(id),
    parents: (id) => list(up.get(id)),
    children: (id) => list(down.get(id)),
    partners: (id) => list(side.get(id)),
    siblings: (id) => {
      // Recorded as siblings, or children of the same parent.
      const out = new Set<string>(beside.get(id));
      for (const p of up.get(id) || []) for (const c of down.get(p) || []) if (c !== id) out.add(c);
      return list(out);
    },
    siblingKind: (a, b) => kinds.get(pair(a, b)),
    coupleKind: (a, b) => couples.get(pair(a, b)),
  };
}

/**
 * The eldest recorded ancestor. With `me`, the ancestor of mine the most generations up (if I
 * married in, my partner's); otherwise the person with no parents who heads the most descendants.
 * People who married in or aren't linked to anyone never win just by having no parents recorded.
 */
export function eldestAncestor(data: TreeData, me?: string | null): TreePerson | null {
  const fam = indexFamily(data);
  const count = (id: string) => {
    const seen = new Set<string>([id]);
    const stack = [id];
    while (stack.length) for (const c of fam.children(stack.pop()!)) if (!seen.has(c.id)) { seen.add(c.id); stack.push(c.id); }
    return seen.size - 1;
  };
  // Every ancestor with no parents of their own, with how many generations up they are.
  const topOf = (start: string) => {
    const depth = new Map<string, number>([[start, 0]]);
    const queue = [start];
    while (queue.length) {
      const at = queue.shift()!;
      for (const p of fam.parents(at)) if (!depth.has(p.id)) { depth.set(p.id, depth.get(at)! + 1); queue.push(p.id); }
    }
    return [...depth.entries()].filter(([id, d]) => d > 0 && fam.parents(id).length === 0);
  };
  if (me && fam.person(me)) {
    let tops = topOf(me);
    if (!tops.length) for (const partner of fam.partners(me)) tops = [...tops, ...topOf(partner.id).map(([id, d]) => [id, d + 1] as [string, number])];
    if (tops.length) {
      tops.sort(([a, da], [b, db]) => db - da || count(b) - count(a) || byAge(fam.person(a)!, fam.person(b)!));
      return fam.person(tops[0][0]) || null;
    }
  }
  const roots = data.people.filter((p) => fam.parents(p.id).length === 0 && fam.children(p.id).length > 0);
  if (!roots.length) return (me && fam.person(me)) || data.people[0] || null;
  return [...roots].sort((a, b) => count(b.id) - count(a.id) || byAge(a, b))[0];
}

/** The line of people from `from` down to `to` through parent links (both included), or null if there is none. */
export function lineDown(data: TreeData, from: string, to: string): string[] | null {
  const fam = indexFamily(data);
  const came = new Map<string, string | null>([[from, null]]);
  const queue = [from];
  while (queue.length) {
    const at = queue.shift()!;
    if (at === to) {
      const path = [to];
      for (let p = came.get(to); p; p = came.get(p)) path.unshift(p);
      return path;
    }
    for (const c of fam.children(at)) {
      if (!came.has(c.id)) {
        came.set(c.id, at);
        queue.push(c.id);
      }
    }
  }
  return null;
}

/** "Wife", "Husband" (or "Husband or wife" when their gender isn't recorded), "Partner", "Former wife"... */
export function coupleWord(p: Pick<TreePerson, "gender">, type: string | undefined): string {
  const g = (p.gender || "").toLowerCase();
  const married = type === "spouse" || type === "former_spouse";
  const word = !married ? "partner" : g === "female" ? "wife" : g === "male" ? "husband" : "husband or wife";
  return type?.startsWith("former_") ? `Former ${word}` : word.charAt(0).toUpperCase() + word.slice(1);
}

/** "1950 – 2019", "b. 1990", or "" when no years are known. */
export function lifeYears(p: Pick<TreePerson, "born" | "died" | "deceased">): string {
  if (p.born && p.died) return `${p.born} – ${p.died}`;
  if (p.born) return p.deceased ? `${p.born} – ?` : `b. ${p.born}`;
  if (p.died) return `d. ${p.died}`;
  return "";
}

const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];

/** When a life event happened, as precisely as it was recorded: "4 March 1980", "March 1980", "c. 1980". */
export function eventWhen(on: string | null, precision: string | null | undefined, estimated = false): string {
  const m = on ? /^(\d{4})-(\d{2})-(\d{2})/.exec(on) : null;
  if (!m || precision === "unknown") return "Date unknown";
  const [, y, mo, d] = m;
  const about = estimated || precision === "estimated" ? "c. " : "";
  if (precision === "year" || precision === "estimated") return `${about}${y}`;
  if (precision === "month") return `${about}${MONTHS[Number(mo) - 1]} ${y}`;
  return `${about}${Number(d)} ${MONTHS[Number(mo) - 1]} ${y}`;
}
