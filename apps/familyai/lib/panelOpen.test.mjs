import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";
import { panelOpen } from "./panelOpen.ts";

assert.equal(panelOpen({ t: "5" }, true), "listen");
assert.equal(panelOpen({ t: "5", show: "5" }, true), "answer");
assert.equal(panelOpen({ t: "6", show: "5" }, true), "listen"); // `show` left from an earlier link
assert.equal(panelOpen({ t: "5" }, false), "wait");
assert.equal(panelOpen({ t: "5", show: "5" }, false), "wait");
assert.equal(panelOpen({}, false), "wait");

// No other link starts the microphone.
const app = new URL("../app/", import.meta.url);
assert.equal(existsSync(new URL("listen.tsx", app)), false);
const params = [...readFileSync(new URL("index.tsx", app), "utf8").matchAll(/const \{([^}]*)\} = useLocalSearchParams/g)].map((m) => m[1].trim());
assert.deepEqual(params, ["chat"]);
console.log("panelOpen ok");
