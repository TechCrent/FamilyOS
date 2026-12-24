// Copied from apps/console/src/app/command-centre/members/treeLayout.ts. Keep the two identical.
/**
 * Family tree layout.
 *
 * Places people in rows by generation and draws the links between them the
 * way a genealogy chart does: partners side by side joined by a short line,
 * and each set of children hanging from a bar that drops from between their
 * parents. The steps are:
 *
 * 1. Rows. A child sits at least one row below each recorded parent, partners
 *    share a row, and someone with no recorded parents (a person who married
 *    in, or the oldest ancestor) sits directly above their children instead
 *    of floating at the very top.
 * 2. Order within a row. Partners are grouped into one block, blocks are first
 *    ordered by walking down each line of descent, then refined with
 *    barycentre sweeps, keeping whichever order has the fewest crossings.
 * 3. Horizontal position. Children are pulled under their parents and parents
 *    over their children, and blocks are packed so nothing overlaps.
 * 4. Lines. Each family's bar gets its own track in the gap above the
 *    children, so bars from different families never sit on top of each other.
 *
 * Everything is recomputed from the data, so new people and links always get
 * a fresh, tidy layout. It has no imports so it can be tested with plain Node.
 */

export const PARENT_TYPES = new Set(["biological_parent", "adoptive_parent", "step_parent"]);
export const PARTNER_TYPES = new Set(["spouse", "former_spouse", "partner", "former_partner"]);

/** Drawn beside each other when their parents aren't both recorded; otherwise the parents already join them. */
export const SIBLING_TYPES = new Set(["sibling", "half_sibling", "maternal_half_sibling", "paternal_half_sibling", "adoptive_sibling", "step_sibling"]);

export type TreeInputPerson = { id: string; name: string };
export type TreeInputEdge = { id: string; from: string; to: string; type: string };
export type LineStyle = "solid" | "dashed" | "dotted";
export type PlacedPerson = { id: string; x: number; y: number; width: number; height: number; row: number };
/** `parents` are the people a descent line comes down from; empty for a partner line. */
export type Connector = { key: string; d: string; kind: "partner" | "descent"; line: LineStyle; people: string[]; parents: string[] };
export type TreeLayout = {
  nodes: PlacedPerson[];
  connectors: Connector[];
  width: number;
  height: number;
  /** People with no parent, child, partner or sibling link to anyone shown. They stand on their own below the rest. */
  unlinked: string[];
  rows: number;
};

export const NODE_HEIGHT = 52;
const MIN_WIDTH = 104;
const MAX_WIDTH = 220;
const PARTNER_GAP = 28;
const SIBLING_GAP = 28;
const FAMILY_GAP = 64;
const PAD = 32;
const ARC_ROOM = 28;
const LONE_ROW_WIDTH = 960;
const TRACK_SPACING = 12;
const MIN_ROW_GAP = 72;
const SWEEPS = 24;
const POSITION_PASSES = 16;

const PARENT_RANK: Record<string, number> = { biological_parent: 0, adoptive_parent: 1, step_parent: 2 };
const LINE_FOR: Record<string, LineStyle> = { biological_parent: "solid", adoptive_parent: "dashed", step_parent: "dotted" };

export function nodeWidth(name: string): number {
  // Names are drawn in 14px semi-bold, which averages a little over 8px a character.
  return Math.round(Math.min(MAX_WIDTH, Math.max(MIN_WIDTH, name.length * 8.4 + 36)));
}

type Unit = { id: number; row: number; members: string[]; width: number; left: number; offsets: number[] };

export function layoutFamilyTree(people: TreeInputPerson[], edges: TreeInputEdge[]): TreeLayout {
  const known = new Map(people.map((p) => [p.id, p]));
  const ids = people.map((p) => p.id);
  const parentsOf = new Map<string, Map<string, string>>();
  const childrenOf = new Map<string, Set<string>>();
  const partnersOf = new Map<string, Map<string, string>>();

  const addChild = (parent: string, child: string, type: string) => {
    const ps = parentsOf.get(child) ?? new Map<string, string>();
    const current = ps.get(parent);
    if (current === undefined || PARENT_RANK[type] < PARENT_RANK[current]) ps.set(parent, type);
    parentsOf.set(child, ps);
    const cs = childrenOf.get(parent) ?? new Set<string>();
    cs.add(child);
    childrenOf.set(parent, cs);
  };
  const removeChild = (parent: string, child: string) => {
    parentsOf.get(child)?.delete(parent);
    if (parentsOf.get(child)?.size === 0) parentsOf.delete(child);
    childrenOf.get(parent)?.delete(child);
    if (childrenOf.get(parent)?.size === 0) childrenOf.delete(parent);
  };
  const addPartner = (a: string, b: string, type: string) => {
    for (const [x, y] of [[a, b], [b, a]]) {
      const m = partnersOf.get(x) ?? new Map<string, string>();
      if (m.get(y) !== "spouse") m.set(y, type);
      partnersOf.set(x, m);
    }
  };

  for (const e of edges) {
    if (!known.has(e.from) || !known.has(e.to) || e.from === e.to) continue;
    if (PARENT_TYPES.has(e.type)) addChild(e.from, e.to, e.type);
  }
  // Break any parent loops in the records (A parent of B parent of A) so rows stay finite.
  const seen = new Map<string, 1 | 2>();
  const visit = (id: string) => {
    seen.set(id, 1);
    for (const c of [...(childrenOf.get(id) ?? [])]) {
      const s = seen.get(c);
      if (s === 1) removeChild(id, c);
      else if (!s) visit(c);
    }
    seen.set(id, 2);
  };
  for (const id of ids) if (!seen.has(id)) visit(id);
  for (const e of edges) {
    if (!known.has(e.from) || !known.has(e.to) || e.from === e.to || !PARTNER_TYPES.has(e.type)) continue;
    if (parentsOf.get(e.to)?.has(e.from) || parentsOf.get(e.from)?.has(e.to)) continue;
    addPartner(e.from, e.to, e.type);
  }

  for (const e of edges) {
    if (!known.has(e.from) || !known.has(e.to) || e.from === e.to || !SIBLING_TYPES.has(e.type)) continue;
    if (parentsOf.has(e.from) && parentsOf.has(e.to)) continue;
    if (parentsOf.get(e.to)?.has(e.from) || parentsOf.get(e.from)?.has(e.to) || partnersOf.get(e.from)?.has(e.to)) continue;
    addPartner(e.from, e.to, e.type);
  }

  const linked = ids.filter((id) => parentsOf.has(id) || childrenOf.has(id) || partnersOf.has(id));
  const unlinked = ids.filter((id) => !(parentsOf.has(id) || childrenOf.has(id) || partnersOf.has(id)));

  // 1. Rows ------------------------------------------------------------------------------------
  const computeRows = (withPartners: boolean): Map<string, number> | null => {
    const g = new Map(linked.map((id) => [id, 0]));
    for (let pass = 0; pass < linked.length * 4 + 10; pass++) {
      let changed = false;
      const raise = (id: string, v: number) => {
        if (v > (g.get(id) ?? 0)) { g.set(id, v); changed = true; }
      };
      for (const [child, ps] of parentsOf) for (const p of ps.keys()) raise(child, (g.get(p) ?? 0) + 1);
      if (withPartners) for (const [a, qs] of partnersOf) for (const b of qs.keys()) raise(a, g.get(b) ?? 0);
      for (const id of linked) {
        const kids = childrenOf.get(id);
        if (parentsOf.has(id) || !kids?.size) continue;
        let min = Infinity;
        for (const k of kids) min = Math.min(min, g.get(k) ?? 0);
        raise(id, min - 1);
      }
      if (!changed) return g;
      for (const v of g.values()) if (v > linked.length) return null;
    }
    return null;
  };
  const raw = computeRows(true) ?? computeRows(false) ?? new Map(linked.map((id) => [id, 0]));
  const distinct = [...new Set(raw.values())].sort((a, b) => a - b);
  const rowIndex = new Map(distinct.map((v, i) => [v, i]));
  const rowOf = new Map(linked.map((id) => [id, rowIndex.get(raw.get(id) ?? 0) ?? 0]));
  const rowCount = distinct.length;

  // 2. Blocks of partners, then order within each row -----------------------------------------
  const widthOf = new Map(ids.map((id) => [id, nodeWidth(known.get(id)!.name)]));
  const units: Unit[] = [];
  const unitOf = new Map<string, Unit>();
  const samePartners = (id: string) =>
    [...(partnersOf.get(id)?.keys() ?? [])].filter((q) => rowOf.get(q) === rowOf.get(id));
  for (const id of linked) {
    if (unitOf.has(id)) continue;
    const component: string[] = [];
    const stack = [id];
    const inComp = new Set([id]);
    while (stack.length) {
      const cur = stack.pop()!;
      component.push(cur);
      for (const q of samePartners(cur)) if (!inComp.has(q)) { inComp.add(q); stack.push(q); }
    }
    const unit: Unit = { id: units.length, row: rowOf.get(id)!, members: orderPartners(component, samePartners), width: 0, left: 0, offsets: [] };
    units.push(unit);
    for (const m of component) unitOf.set(m, unit);
  }

  // Start from a walk down each line of descent so siblings and cousins begin grouped.
  const order: Unit[][] = Array.from({ length: rowCount }, () => []);
  const placed = new Set<number>();
  const childUnits = (u: Unit) => {
    const out: Unit[] = [];
    for (const m of u.members) for (const c of childrenOf.get(m) ?? []) {
      const cu = unitOf.get(c)!;
      if (!out.includes(cu)) out.push(cu);
    }
    return out;
  };
  const walk = (u: Unit) => {
    placed.add(u.id);
    order[u.row].push(u);
    for (const cu of childUnits(u)) if (!placed.has(cu.id)) walk(cu);
  };
  const byRow = [...units].sort((a, b) => a.row - b.row);
  for (const u of byRow) if (!u.members.some((m) => parentsOf.has(m)) && !placed.has(u.id)) walk(u);
  for (const u of byRow) if (!placed.has(u.id)) walk(u);

  const slot = new Map<string, number>();
  const indexRow = (r: number) => {
    let i = 0;
    for (const u of order[r]) for (const m of u.members) slot.set(m, i++);
  };
  const indexAll = () => { for (let r = 0; r < rowCount; r++) indexRow(r); };
  const anchorSlot = (child: string) => {
    const ps = [...(parentsOf.get(child)?.keys() ?? [])];
    return ps.reduce((s, p) => s + slot.get(p)!, 0) / ps.length;
  };
  const crossings = () => {
    let total = 0;
    for (let r = 1; r < rowCount; r++) {
      const segs: [number, number][] = [];
      for (const u of order[r]) for (const m of u.members) {
        const ps = [...(parentsOf.get(m)?.keys() ?? [])];
        if (ps.length && ps.every((p) => rowOf.get(p) === r - 1)) segs.push([anchorSlot(m), slot.get(m)!]);
      }
      for (let i = 0; i < segs.length; i++) for (let j = i + 1; j < segs.length; j++) {
        const [a1, b1] = segs[i];
        const [a2, b2] = segs[j];
        if ((a1 - a2) * (b1 - b2) < 0) total++;
      }
    }
    return total;
  };
  const sortRow = (r: number, related: (m: string) => Iterable<string>) => {
    const keyed = order[r].map((u, i) => {
      let sum = 0;
      let n = 0;
      for (const m of u.members) for (const o of related(m)) { sum += slot.get(o)!; n++; }
      return { u, i, key: n ? sum / n : null };
    });
    // Blocks with nothing to follow keep their place; the rest are sorted around them.
    const movable = keyed.filter((k) => k.key !== null).sort((a, b) => a.key! - b.key! || a.i - b.i);
    let next = 0;
    order[r] = keyed.map((k) => (k.key === null ? k.u : movable[next++].u));
    indexRow(r);
  };
  indexAll();
  let best = order.map((r) => [...r]);
  let bestCount = crossings();
  for (let sweep = 0; sweep < SWEEPS && bestCount > 0; sweep++) {
    if (sweep % 2 === 0) for (let r = 1; r < rowCount; r++) sortRow(r, (m) => parentsOf.get(m)?.keys() ?? []);
    else for (let r = rowCount - 2; r >= 0; r--) sortRow(r, (m) => childrenOf.get(m) ?? []);
    const count = crossings();
    if (count < bestCount) { bestCount = count; best = order.map((row) => [...row]); }
  }
  for (let r = 0; r < rowCount; r++) order[r] = best[r];
  indexAll();

  // Turn a couple around when that puts each partner nearer their own parents.
  for (const u of units) {
    const bary = u.members.map((m) => {
      const ps = [...(parentsOf.get(m)?.keys() ?? [])];
      return ps.length ? ps.reduce((s, p) => s + slot.get(p)!, 0) / ps.length : null;
    });
    const known = bary.filter((b): b is number => b !== null);
    if (known.length >= 2 && known[0] > known[known.length - 1]) u.members.reverse();
    else if (known.length === 1 && u.members.length > 1) {
      const i = bary.findIndex((b) => b !== null);
      const mine = slot.get(u.members[i])!;
      const leftOfParents = known[0] > mine;
      // Someone who married in goes on the side away from their partner's family.
      if (leftOfParents && i !== u.members.length - 1 && u.members.length === 2) u.members.reverse();
      if (!leftOfParents && i !== 0 && u.members.length === 2) u.members.reverse();
    }
  }
  indexAll();
  for (const u of units) {
    let x = 0;
    u.offsets = u.members.map((m) => {
      const at = x;
      x += widthOf.get(m)! + PARTNER_GAP;
      return at;
    });
    u.width = x - PARTNER_GAP;
  }

  // 3. Horizontal positions ----------------------------------------------------------------------
  const centerOf = (id: string) => {
    const u = unitOf.get(id)!;
    const i = u.members.indexOf(id);
    return u.left + u.offsets[i] + widthOf.get(id)! / 2;
  };
  const offsetCenter = (u: Unit, id: string) => u.offsets[u.members.indexOf(id)] + widthOf.get(id)! / 2;
  const shareParent = (a: Unit, b: Unit) => {
    const pa = new Set(a.members.flatMap((m) => [...(parentsOf.get(m)?.keys() ?? [])]));
    return b.members.some((m) => [...(parentsOf.get(m)?.keys() ?? [])].some((p) => pa.has(p)));
  };
  const gaps = order.map((row) => row.map((u, i) => (i === 0 ? 0 : shareParent(row[i - 1], u) ? SIBLING_GAP : FAMILY_GAP)));
  const pack = (r: number, targets: number[]) => {
    const row = order[r];
    const off: number[] = [];
    let acc = 0;
    row.forEach((u, i) => {
      acc += gaps[r][i];
      off.push(acc);
      acc += u.width;
    });
    const blocks: { sum: number; n: number; start: number }[] = [];
    row.forEach((_, i) => {
      blocks.push({ sum: targets[i] - off[i], n: 1, start: i });
      while (blocks.length > 1) {
        const b = blocks[blocks.length - 1];
        const a = blocks[blocks.length - 2];
        if (a.sum / a.n <= b.sum / b.n) break;
        a.sum += b.sum;
        a.n += b.n;
        blocks.pop();
      }
    });
    blocks.forEach((b, bi) => {
      const end = bi + 1 < blocks.length ? blocks[bi + 1].start : row.length;
      for (let i = b.start; i < end; i++) row[i].left = b.sum / b.n + off[i];
    });
  };
  for (let r = 0; r < rowCount; r++) pack(r, order[r].map(() => 0));
  const pullDown = (r: number) => {
    pack(r, order[r].map((u) => {
      let sum = 0;
      let n = 0;
      for (const m of u.members) {
        const ps = [...(parentsOf.get(m)?.keys() ?? [])];
        if (!ps.length) continue;
        const anchor = ps.reduce((s, p) => s + centerOf(p), 0) / ps.length;
        sum += anchor - offsetCenter(u, m);
        n++;
      }
      return n ? sum / n : u.left;
    }));
  };
  const pullUp = (r: number) => {
    pack(r, order[r].map((u) => {
      let sum = 0;
      let n = 0;
      const kids = new Set(u.members.flatMap((m) => [...(childrenOf.get(m) ?? [])]));
      for (const c of kids) {
        const inUnit = [...(parentsOf.get(c)?.keys() ?? [])].filter((p) => unitOf.get(p) === u);
        const anchor = inUnit.reduce((s, p) => s + offsetCenter(u, p), 0) / inUnit.length;
        sum += centerOf(c) - anchor;
        n++;
      }
      return n ? sum / n : u.left;
    }));
  };
  for (let pass = 0; pass < POSITION_PASSES; pass++) {
    for (let r = 1; r < rowCount; r++) pullDown(r);
    for (let r = rowCount - 2; r >= 0; r--) pullUp(r);
  }
  let minLeft = Infinity;
  for (const u of units) minLeft = Math.min(minLeft, u.left);
  for (const u of units) u.left = Math.round(u.left + PAD - (Number.isFinite(minLeft) ? minLeft : 0));

  // 4. Families, tracks, and rows' vertical positions ---------------------------------------------
  type Family = { key: string; parents: string[]; children: string[]; row: number; anchors: number[]; joined: boolean; lo: number; hi: number; track: number };
  const families = new Map<string, Family>();
  for (const [child, ps] of parentsOf) {
    const parents = [...ps.keys()].sort();
    const row = rowOf.get(child)!;
    const key = `${parents.join("|")}@${row}`;
    const f = families.get(key) ?? { key, parents, children: [], row, anchors: [], joined: false, lo: 0, hi: 0, track: 0 };
    f.children.push(child);
    families.set(key, f);
  }
  const adjacentPartners = (a: string, b: string) => {
    const u = unitOf.get(a)!;
    return u === unitOf.get(b) && Math.abs(u.members.indexOf(a) - u.members.indexOf(b)) === 1;
  };
  for (const f of families.values()) {
    f.children.sort((a, b) => centerOf(a) - centerOf(b));
    f.joined = f.parents.length === 2 && adjacentPartners(f.parents[0], f.parents[1]);
    if (f.joined) {
      const [l, r] = f.parents.map((p) => centerOf(p)).sort((a, b) => a - b);
      const leftOne = f.parents.find((p) => centerOf(p) === l)!;
      const rightEdge = l + widthOf.get(leftOne)! / 2;
      f.anchors = [rightEdge + (r - l - widthOf.get(leftOne)! / 2 - widthOf.get(f.parents.find((p) => p !== leftOne)!)! / 2) / 2];
    } else {
      f.anchors = f.parents.map((p) => centerOf(p));
    }
    const xs = [...f.anchors, ...f.children.map((c) => centerOf(c))];
    f.lo = Math.min(...xs);
    f.hi = Math.max(...xs);
  }
  const tracksPerRow = new Array(rowCount).fill(0);
  for (let r = 1; r < rowCount; r++) {
    const fs = [...families.values()].filter((f) => f.row === r).sort((a, b) => a.lo - b.lo || a.hi - b.hi);
    const overlaps = (a: Family, b: Family) => a.lo <= b.hi + 14 && b.lo <= a.hi + 14;
    const inside = (x: number, f: Family) => x > f.lo + 0.5 && x < f.hi - 0.5;
    // Lines crossed when `upper`'s bar sits above `lower`'s: upper's child drops pass
    // through lower's bar, and lower's trunks pass through upper's bar.
    const cost = (upper: Family, lower: Family) =>
      upper.children.filter((c) => inside(centerOf(c), lower)).length + lower.anchors.filter((x) => inside(x, upper)).length;
    // Order overlapping families so the cheaper one of each pair goes higher.
    const ranked: Family[] = [];
    for (const f of fs) {
      let at = ranked.length;
      for (let i = ranked.length - 1; i >= 0; i--) {
        if (overlaps(ranked[i], f) && cost(f, ranked[i]) < cost(ranked[i], f)) at = i;
      }
      ranked.splice(at, 0, f);
    }
    const done: Family[] = [];
    let tracks = 0;
    for (const f of ranked) {
      f.track = 0;
      for (const g of done) if (overlaps(g, f)) f.track = Math.max(f.track, g.track + 1);
      done.push(f);
      tracks = Math.max(tracks, f.track + 1);
    }
    tracksPerRow[r] = tracks;
  }

  const partnerPairs: { a: string; b: string; type: string }[] = [];
  for (const [a, qs] of partnersOf) for (const [b, type] of qs) if (a < b) partnerPairs.push({ a, b, type });
  const needsArc = new Array(rowCount).fill(false);
  for (const p of partnerPairs) if (rowOf.get(p.a) === rowOf.get(p.b) && !adjacentPartners(p.a, p.b)) needsArc[rowOf.get(p.a)!] = true;

  const top: number[] = [];
  const gapAbove: number[] = [];
  for (let r = 0; r < rowCount; r++) {
    const gap = r === 0 ? PAD + (needsArc[0] ? ARC_ROOM : 0) : Math.max(MIN_ROW_GAP, 40 + tracksPerRow[r] * TRACK_SPACING) + (needsArc[r] ? ARC_ROOM : 0);
    gapAbove.push(gap);
    top.push(r === 0 ? gap : top[r - 1] + NODE_HEIGHT + gap);
  }
  const busY = (f: Family) => {
    const start = top[f.row] - gapAbove[f.row];
    const usable = gapAbove[f.row] - (needsArc[f.row] ? ARC_ROOM : 0);
    return Math.round(start + (usable * (f.track + 1)) / (tracksPerRow[f.row] + 1));
  };

  // 5. Output --------------------------------------------------------------------------------------
  const nodes: PlacedPerson[] = linked.map((id) => {
    const u = unitOf.get(id)!;
    return { id, x: Math.round(u.left + u.offsets[u.members.indexOf(id)]), y: top[u.row], width: widthOf.get(id)!, height: NODE_HEIGHT, row: u.row };
  });
  const node = new Map(nodes.map((n) => [n.id, n]));
  const cx = (id: string) => node.get(id)!.x + node.get(id)!.width / 2;
  const cy = (id: string) => node.get(id)!.y + NODE_HEIGHT / 2;
  const connectors: Connector[] = [];

  for (const p of partnerPairs) {
    const line: LineStyle = p.type === "spouse" ? "solid" : SIBLING_TYPES.has(p.type) ? "dotted" : "dashed";
    const [a, b] = cx(p.a) <= cx(p.b) ? [p.a, p.b] : [p.b, p.a];
    const na = node.get(a)!;
    const nb = node.get(b)!;
    let d: string;
    if (na.row === nb.row && adjacentPartners(a, b)) d = `M${na.x + na.width} ${cy(a)}H${nb.x}`;
    else if (na.row === nb.row) d = `M${cx(a)} ${na.y}C${cx(a)} ${na.y - ARC_ROOM} ${cx(b)} ${nb.y - ARC_ROOM} ${cx(b)} ${nb.y}`;
    else d = `M${cx(a)} ${cy(a)}L${cx(b)} ${cy(b)}`;
    connectors.push({ key: `partner:${p.a}:${p.b}`, d, kind: "partner", line, people: [p.a, p.b], parents: [] });
  }

  for (const f of families.values()) {
    const y = busY(f);
    const parts: string[] = [];
    if (f.joined) parts.push(`M${f.anchors[0]} ${cy(f.parents[0])}V${y}`);
    else for (const p of f.parents) parts.push(`M${cx(p)} ${node.get(p)!.y + NODE_HEIGHT}V${y}`);
    if (f.hi > f.lo) parts.push(`M${f.lo} ${y}H${f.hi}`);
    const lines = f.children.map((c) => bestLine(f.parents.map((p) => parentsOf.get(c)!.get(p)!)));
    const trunk: LineStyle = lines.includes("solid") ? "solid" : lines.includes("dashed") ? "dashed" : "dotted";
    connectors.push({ key: `family:${f.key}`, d: parts.join(""), kind: "descent", line: trunk, people: [...f.parents, ...f.children], parents: f.parents });
    f.children.forEach((c, i) => {
      connectors.push({ key: `child:${f.key}:${c}`, d: `M${cx(c)} ${y}V${node.get(c)!.y}`, kind: "descent", line: lines[i], people: [...f.parents, c], parents: f.parents });
    });
  }

  let width = PAD * 2;
  for (const n of nodes) width = Math.max(width, n.x + n.width + PAD);
  let height = rowCount ? top[rowCount - 1] + NODE_HEIGHT + PAD : 0;

  // People not linked to anyone yet: in rows below the family, so everyone is on the tree from the start.
  if (unlinked.length) {
    const wrapAt = Math.max(width, LONE_ROW_WIDTH);
    let x = PAD;
    let y = rowCount ? height - PAD + MIN_ROW_GAP : PAD;
    let row = rowCount;
    for (const id of unlinked) {
      const w = widthOf.get(id)!;
      if (x > PAD && x + w + PAD > wrapAt) {
        x = PAD;
        y += NODE_HEIGHT + SIBLING_GAP;
        row += 1;
      }
      nodes.push({ id, x, y, width: w, height: NODE_HEIGHT, row });
      width = Math.max(width, x + w + PAD);
      x += w + SIBLING_GAP;
    }
    height = y + NODE_HEIGHT + PAD;
  }
  return { nodes, connectors, width: Math.round(width), height, unlinked, rows: rowCount };
}

function bestLine(types: string[]): LineStyle {
  const rank = Math.min(...types.map((t) => PARENT_RANK[t] ?? 2));
  return LINE_FOR[Object.keys(PARENT_RANK).find((k) => PARENT_RANK[k] === rank)!] ?? "solid";
}

/** Orders a group of partners so as many partners as possible stand next to each other. */
function orderPartners(group: string[], partnersIn: (id: string) => string[]): string[] {
  if (group.length <= 2) return [...group].sort();
  const members = new Set(group);
  const degree = (id: string) => partnersIn(id).filter((q) => members.has(q)).length;
  const sorted = [...group].sort();
  const hub = sorted.reduce((a, b) => (degree(b) > degree(a) ? b : a));
  if (degree(hub) === group.length - 1) {
    // Someone with several partners stands in the middle, partners either side.
    const others = sorted.filter((id) => id !== hub);
    const half = Math.ceil(others.length / 2);
    return [...others.slice(0, half), hub, ...others.slice(half)];
  }
  const out: string[] = [];
  const used = new Set<string>();
  let cur: string | undefined = sorted.reduce((a, b) => (degree(b) < degree(a) ? b : a));
  while (cur) {
    out.push(cur);
    used.add(cur);
    const next: string[] = partnersIn(cur).filter((q) => members.has(q) && !used.has(q)).sort((a, b) => degree(a) - degree(b) || a.localeCompare(b));
    cur = next[0] ?? sorted.find((id) => !used.has(id));
  }
  return out;
}

/**
 * A person and everyone descended from them through parent links (birth,
 * adoptive or step), down to the youngest generation. Safe on records that
 * loop back on themselves.
 */
export function lineageFrom(rootId: string, edges: TreeInputEdge[]): Set<string> {
  const children = new Map<string, string[]>();
  for (const e of edges) {
    if (!PARENT_TYPES.has(e.type) || e.from === e.to) continue;
    const list = children.get(e.from);
    if (list) list.push(e.to);
    else children.set(e.from, [e.to]);
  }
  const found = new Set<string>([rootId]);
  const stack = [rootId];
  while (stack.length) {
    for (const c of children.get(stack.pop()!) ?? []) {
      if (!found.has(c)) {
        found.add(c);
        stack.push(c);
      }
    }
  }
  return found;
}
