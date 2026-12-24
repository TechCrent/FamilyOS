import assert from "node:assert/strict";
import { test } from "node:test";

import { layoutFamilyTree, lineageFrom } from "../src/app/command-centre/members/treeLayout.ts";

let seq = 0;
function family() {
  const people = [];
  const edges = [];
  const person = (name) => {
    const id = `p${String(++seq).padStart(4, "0")}`;
    people.push({ id, name });
    return id;
  };
  const parent = (from, to, type = "biological_parent") => edges.push({ id: `e${++seq}`, from, to, type });
  const marry = (a, b, type = "spouse") => edges.push({ id: `e${++seq}`, from: a, to: b, type });
  return { people, edges, person, parent, marry };
}

// Deterministic pseudo-random numbers so failures are reproducible.
function rng(seed) {
  let s = seed;
  return () => ((s = (s * 1103515245 + 12345) % 2147483648) / 2147483648);
}

/** A family that keeps growing: couples, in-laws who married in, remarriages, and adopted children. */
function growingFamily(seed, generations = 5) {
  const rand = rng(seed);
  const f = family();
  let current = [];
  const a = f.person("Nana Kwame Appiah");
  const b = f.person("Maame Esi");
  f.marry(a, b);
  current.push([a, b]);
  for (let g = 0; g < generations; g++) {
    const next = [];
    for (const couple of current) {
      const kids = 1 + Math.floor(rand() * 3);
      for (let k = 0; k < kids; k++) {
        const kid = f.person(`Child ${g}-${k} ${"x".repeat(Math.floor(rand() * 10))}`);
        for (const p of couple) f.parent(p, kid, rand() < 0.1 ? "adoptive_parent" : "biological_parent");
        if (rand() < 0.7 && g < generations - 1) {
          const inLaw = f.person(`In-law ${g}-${k}`);
          f.marry(kid, inLaw);
          next.push([kid, inLaw]);
          if (rand() < 0.15) {
            const second = f.person(`Second partner ${g}-${k}`);
            f.marry(kid, second, rand() < 0.5 ? "spouse" : "former_spouse");
            next.push([kid, second]);
          }
        } else if (rand() < 0.3 && g < generations - 1) {
          next.push([kid]);
        }
      }
    }
    current = next;
  }
  return f;
}

function assertTidy(layout, f) {
  const node = new Map(layout.nodes.map((n) => [n.id, n]));
  // No two people overlap.
  const byRow = new Map();
  for (const n of layout.nodes) byRow.set(n.row, [...(byRow.get(n.row) ?? []), n]);
  for (const row of byRow.values()) {
    row.sort((p, q) => p.x - q.x);
    for (let i = 1; i < row.length; i++) {
      assert.ok(row[i].x >= row[i - 1].x + row[i - 1].width + 20, `overlap between ${row[i - 1].id} and ${row[i].id}`);
    }
  }
  for (const e of f.edges) {
    const a = node.get(e.from);
    const b = node.get(e.to);
    if (e.type.endsWith("parent")) assert.ok(b.row > a.row, "children sit below their parents");
    else assert.equal(a.row, b.row, "partners share a row");
  }
  // Everything fits inside the drawing.
  for (const n of layout.nodes) {
    assert.ok(n.x >= 0 && n.y >= 0 && n.x + n.width <= layout.width && n.y + n.height <= layout.height);
  }
}

/** Counts crossings between child lines hanging from each family's bar. */
function descentCrossings(layout) {
  const drops = layout.connectors.filter((c) => c.key.startsWith("child:")).map((c) => {
    const [, x, y1, y2] = c.d.match(/^M([\d.]+) ([\d.]+)V([\d.]+)$/).map(Number);
    return { x, y1, y2 };
  });
  const bars = layout.connectors.filter((c) => c.key.startsWith("family:")).flatMap((c) =>
    [...c.d.matchAll(/M([\d.]+) ([\d.]+)H([\d.]+)/g)].map((m) => ({ x1: +m[1], y: +m[2], x2: +m[3], key: c.key })));
  let n = 0;
  for (const d of drops) for (const b of bars) if (d.x > b.x1 + 0.5 && d.x < b.x2 - 0.5 && b.y > d.y1 + 0.5 && b.y < d.y2 - 0.5) n++;
  return n;
}

test("someone who married in sits beside their partner, not in a separate top row", () => {
  const f = family();
  const elder = f.person("Kofi");
  const elderWife = f.person("Ama");
  f.marry(elder, elderWife);
  const son = f.person("Kwabena");
  f.parent(elder, son);
  f.parent(elderWife, son);
  const sonWife = f.person("Adjoa");
  f.marry(son, sonWife);
  const grandchild = f.person("Efua");
  f.parent(son, grandchild);
  f.parent(sonWife, grandchild);
  const layout = layoutFamilyTree(f.people, f.edges);
  const node = new Map(layout.nodes.map((n) => [n.id, n]));
  assert.equal(layout.rows, 3);
  assert.equal(node.get(sonWife).row, node.get(son).row);
  assert.equal(node.get(grandchild).row, 2);
  assertTidy(layout, f);
  assert.equal(descentCrossings(layout), 0);
});

test("a parent recorded without a partner sits directly above the child", () => {
  const f = family();
  const g = f.person("Grandfather");
  const dad = f.person("Father");
  f.parent(g, dad);
  const kid = f.person("Kid");
  f.parent(dad, kid);
  const mum = f.person("Mother with no partner record");
  f.parent(mum, kid);
  const layout = layoutFamilyTree(f.people, f.edges);
  const node = new Map(layout.nodes.map((n) => [n.id, n]));
  assert.equal(node.get(mum).row, node.get(dad).row);
  assertTidy(layout, f);
});

test("the first person is on the tree before anyone else is added", () => {
  const f = family();
  const first = f.person("First");
  const layout = layoutFamilyTree(f.people, f.edges);
  assert.deepEqual(layout.nodes.map((n) => n.id), [first]);
  assert.ok(layout.width > 0 && layout.height > 0);
});

test("a brother or sister recorded without parents is joined side by side", () => {
  const f = family();
  const a = f.person("A");
  const b = f.person("B");
  f.edges.push({ id: "sib", from: a, to: b, type: "sibling" });
  const layout = layoutFamilyTree(f.people, f.edges);
  assert.deepEqual(layout.unlinked, []);
  assert.equal(layout.connectors.length, 1);
  assert.equal(layout.nodes[0].row, layout.nodes[1].row);
  assertTidy(layout, f);
});

test("many people with no links wrap into rows without overlapping", () => {
  const f = family();
  for (let i = 0; i < 40; i++) f.person(`Person ${i}`);
  const { nodes } = layoutFamilyTree(f.people, f.edges);
  assert.equal(nodes.length, 40);
  for (const [i, a] of nodes.entries()) for (const b of nodes.slice(i + 1)) {
    assert.ok(a.y !== b.y || a.x + a.width <= b.x || b.x + b.width <= a.x);
  }
});

test("people with no links stand below the linked ones", () => {
  const f = family();
  const a = f.person("A");
  const b = f.person("B");
  f.marry(a, b);
  const lone = f.person("Lone");
  const layout = layoutFamilyTree(f.people, f.edges);
  assert.deepEqual(layout.unlinked, [lone]);
  assert.equal(layout.nodes.length, 3);
  const y = (id) => layout.nodes.find((n) => n.id === id).y;
  assert.ok(y(lone) > y(a));
});

test("contradictory records still produce a finite layout", () => {
  const f = family();
  const a = f.person("A");
  const b = f.person("B");
  const c = f.person("C");
  f.parent(a, b);
  f.parent(b, c);
  f.parent(c, a);
  f.marry(a, c);
  f.parent(a, a);
  const layout = layoutFamilyTree(f.people, f.edges);
  assert.equal(layout.nodes.length, 3);
  assert.ok(layout.rows <= 3);
});

test("a person with several partners stands between them", () => {
  const f = family();
  const hub = f.person("Hub");
  const w1 = f.person("One");
  const w2 = f.person("Two");
  const w3 = f.person("Three");
  f.marry(hub, w1);
  f.marry(hub, w2);
  f.marry(hub, w3, "former_spouse");
  for (const w of [w1, w2, w3]) {
    const kid = f.person(`Kid of ${w}`);
    f.parent(hub, kid);
    f.parent(w, kid);
  }
  const layout = layoutFamilyTree(f.people, f.edges);
  const row = layout.nodes.filter((n) => n.row === 0).sort((p, q) => p.x - q.x).map((n) => n.id);
  assert.equal(row.length, 4);
  assert.ok(row.indexOf(hub) === 1 || row.indexOf(hub) === 2);
  assertTidy(layout, f);
  assert.equal(descentCrossings(layout), 0);
});

test("growing families stay tidy as people are added", () => {
  for (let seed = 1; seed <= 40; seed++) {
    const f = growingFamily(seed);
    // Lay out after every tenth addition, the way the tree changes as records come in.
    for (let size = 10; size <= f.people.length + 9; size += 10) {
      const people = f.people.slice(0, size);
      const ids = new Set(people.map((p) => p.id));
      const edges = f.edges.filter((e) => ids.has(e.from) && ids.has(e.to));
      const layout = layoutFamilyTree(people, edges);
      assertTidy(layout, { edges });
      assert.equal(descentCrossings(layout), 0, `seed ${seed}, ${size} people`);
    }
  }
});

test("two families joined by marriage are laid out without overlaps", () => {
  const f = family();
  const roots = [];
  for (const side of ["Mensah", "Family"]) {
    const a = f.person(`${side} elder`);
    const b = f.person(`${side} elder's wife`);
    f.marry(a, b);
    const kids = [1, 2, 3].map((i) => {
      const k = f.person(`${side} child ${i}`);
      f.parent(a, k);
      f.parent(b, k);
      return k;
    });
    roots.push(kids);
  }
  f.marry(roots[0][2], roots[1][0]);
  const gk = f.person("Joined grandchild");
  f.parent(roots[0][2], gk);
  f.parent(roots[1][0], gk);
  const layout = layoutFamilyTree(f.people, f.edges);
  assertTidy(layout, f);
});

test("layout of a few hundred people is quick", () => {
  const f = growingFamily(7, 7);
  const started = Date.now();
  const layout = layoutFamilyTree(f.people, f.edges);
  assert.ok(layout.nodes.length > 100);
  assert.ok(Date.now() - started < 2000, `took ${Date.now() - started}ms`);
});

test("a selected person's line runs through every descendant and stops at in-laws and elders", () => {
  const edges = [
    { id: "1", from: "gp", to: "dad", type: "biological_parent" },
    { id: "2", from: "dad", to: "mum", type: "spouse" },
    { id: "3", from: "dad", to: "kid", type: "biological_parent" },
    { id: "4", from: "mum", to: "kid", type: "biological_parent" },
    { id: "5", from: "kid", to: "grandkid", type: "adoptive_parent" },
    { id: "6", from: "dad", to: "uncle", type: "sibling" },
  ];
  assert.deepEqual([...lineageFrom("dad", edges)].sort(), ["dad", "grandkid", "kid"]);
  assert.deepEqual([...lineageFrom("mum", edges)].sort(), ["grandkid", "kid", "mum"]);
  assert.deepEqual([...lineageFrom("gp", edges)].sort(), ["dad", "gp", "grandkid", "kid"]);
  // A record that loops back on itself still ends.
  const loop = [...edges, { id: "7", from: "grandkid", to: "dad", type: "biological_parent" }];
  assert.deepEqual([...lineageFrom("kid", loop)].sort(), ["dad", "grandkid", "kid"]);
});
