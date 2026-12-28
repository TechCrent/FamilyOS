import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";

const at = (path) => new URL(`../${path}`, import.meta.url);
const json = (path) => JSON.parse(readFileSync(at(path), "utf8"));
const rules = json("web/headers.json");
const caddy = readFileSync(at("../../deploy/Caddyfile.web"), "utf8");

test("our own server sends the same protections the web version is tested with", () => {
  for (const [name, value] of Object.entries(rules)) assert.ok(caddy.includes(`${name} "${value}"`), name);
});

test("no script from anywhere else, and none written into the page", () => {
  const policy = rules["Content-Security-Policy"];
  assert.match(policy, /script-src 'self';/);
  assert.match(policy, /connect-src 'self' blob: data:;/);
  assert.doesNotMatch(policy, /unsafe-eval|https?:/);
  assert.doesNotMatch(readFileSync(at("public/index.html"), "utf8"), /<script/);
});

test("the screens that differ on the web are the ones decided (ADR 0007)", () => {
  const web = readdirSync(at("app"), { recursive: true }).map((f) => f.replaceAll("\\", "/")).filter((f) => f.endsWith(".web.tsx")).sort();
  assert.deepEqual(web, ["console-office.web.tsx", "index.web.tsx", "two-step.web.tsx", "unlock.web.tsx", "update.web.tsx", "vault.web.tsx"]);
});

test("each browser version offers everything the phone version does", () => {
  const names = (text) => [...text.matchAll(/^export (?:async )?(?:function|const) (\w+)/gm)].map((m) => m[1]);
  for (const folder of ["lib", "design"]) {
    for (const file of readdirSync(at(folder)).filter((f) => /\.web\.tsx?$/.test(f))) {
      let phone;
      try {
        phone = readFileSync(at(`${folder}/${file.replace(".web.", ".")}`), "utf8");
      } catch {
        continue; // web only
      }
      const has = names(readFileSync(at(`${folder}/${file}`), "utf8"));
      assert.deepEqual(names(phone).filter((n) => !has.includes(n)), [], file);
    }
  }
});
