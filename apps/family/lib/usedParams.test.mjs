import assert from "node:assert/strict";
import { readdirSync, readFileSync } from "node:fs";

// A page opened straight from its address shows nothing at all if it changes its own address too early.
const app = new URL("../app/", import.meta.url);
for (const name of readdirSync(app, { recursive: true }).filter((n) => n.endsWith(".tsx"))) {
  const code = readFileSync(new URL(name.split(/[\\/]/).map(encodeURIComponent).join("/"), app), "utf8");
  assert.ok(!code.includes("router.setParams("), `${name}: use clearParams from lib/usedParams.ts`);
}
