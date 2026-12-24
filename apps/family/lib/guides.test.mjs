/** The guides against the real app: every button they name exists, and none is pressed that saves, sends, pays or deletes. */
import assert from "node:assert/strict";
import { readdirSync, readFileSync } from "node:fs";
import { GUIDE_AREAS } from "./guides.ts";
import { searchGuides, visibleTours } from "./tour.ts";

const here = new URL("..", import.meta.url);
const files = (dir) => readdirSync(new URL(dir, here), { withFileTypes: true }).flatMap((f) => (f.isDirectory() ? files(`${dir}${f.name}/`) : /\.tsx?$/.test(f.name) ? [`${dir}${f.name}`] : []));
const source = [...files("app/"), ...files("design/")].map((f) => readFileSync(new URL(f, here), "utf8")).join("\n");

const guides = GUIDE_AREAS.flatMap((a) => a.guides.map((g) => ({ ...g, at: `${a.id}.${g.id}` })));
assert.equal(new Set(guides.map((g) => g.at)).size, guides.length, "each guide has its own id");

/** Buttons that change something. A guide may show them, but the person presses them. */
const CHANGES = /^(save|send|submit|delete|remove|approve|reject|return|pay|release|transfer|create|confirm|withdraw|revoke|unlink|sign out|upload|mark|decline|accept|archive|cancel|unlock|call|record$|register it|hand)/i;
const OPENS_A_FORM = new Set(["Send a photo or file", "Record", "Change password"]);

for (const g of guides) {
  assert.ok(g.steps.length >= 2, `${g.at}: too short to teach anything`);
  assert.ok(g.steps[0].go, `${g.at}: must say which screen it starts on`);
  for (const s of g.steps) {
    assert.ok(s.text.split(/\s+/).length <= 16, `${g.at}: too long: ${s.text}`);
    for (const target of s.target.split("|")) {
      const [, kind, label] = /^(tap|field|page):(.+)$/.exec(target) || [];
      const words = label ? label.replace(/\*$/, "") : target;
      const known = ["row", "sheet"].includes(target) || /^(tab)\./.test(target) || source.includes(words);
      assert.ok(known, `${g.at}: nothing in the app is called ${target}`);
      if (s.press && kind === "tap") assert.ok(!CHANGES.test(label) || OPENS_A_FORM.has(label), `${g.at}: would press ${label}`);
    }
  }
}

// Finding one by what you want to do.
const all = visibleTours(GUIDE_AREAS.map((a) => ({ ...a, icon: 0 })), new Set(["adult", "officer", "messages"]));
assert.equal(all.length, GUIDE_AREAS.length);
for (const [words, id] of [["baby", "add-person"], ["photo", "send"], ["momo", "new-account"], ["half sibling", "add-relationship"], ["child invest", "invest-child"], ["lost", "devices"]]) assert.ok(searchGuides(all, words).some((r) => r.guide.id === id), `“${words}” should find ${id}`);
assert.equal(searchGuides(all, "zzz").length, 0);
assert.equal(searchGuides(all, "  ").length, 0);
console.log(`guides ok (${guides.length})`);
