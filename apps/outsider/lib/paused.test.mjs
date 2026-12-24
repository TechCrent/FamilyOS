import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { checkPaused, isPaused, isPausedError, isPausedResponse, parsePausedAnswer, resetPaused, setPaused, subscribePaused, whenResumed } from "./paused.ts";

// What counts as the paused refusal: a 503 with the code, nothing else.
assert.equal(isPausedResponse(503, "service_paused"), true);
assert.equal(isPausedResponse(503, "server_error"), false, "an ordinary 503 is not a pause");
assert.equal(isPausedResponse(200, "service_paused"), false);
assert.equal(isPausedResponse(undefined, undefined), false);
assert.equal(isPausedError({ code: "service_paused" }), true);
assert.equal(isPausedError(new Error("x")), false);
assert.equal(isPausedError(null), false);

// The public answer.
assert.equal(parsePausedAnswer({ paused: true }), true);
assert.equal(parsePausedAnswer({ paused: false }), false);
for (const bad of [null, undefined, "yes", 1, {}, { paused: "true" }, { paused: 1 }]) assert.equal(parsePausedAnswer(bad), null, String(bad));

// The state tells listeners once per change, and waiting calls carry on when it lifts.
resetPaused();
const seen = [];
const off = subscribePaused((p) => seen.push(p));
setPaused(true);
setPaused(true);
assert.deepEqual(seen, [true]);
let resumed = false;
const waiting = whenResumed().then(() => { resumed = true; });
await Promise.resolve();
assert.equal(resumed, false, "waits while paused");
setPaused(false);
await waiting;
assert.equal(resumed, true);
assert.deepEqual(seen, [true, false]);
assert.equal(await whenResumed().then(() => "now"), "now", "not paused: no wait");
off();

// Asking the server: the answer sets the state; no connection or a muddled answer changes nothing.
resetPaused();
const answer = (body) => async () => ({ json: async () => body });
assert.equal(await checkPaused("http://x/api/v1", answer({ paused: true })), true);
assert.equal(isPaused(), true);
assert.equal(await checkPaused("http://x/api/v1", async () => { throw new Error("offline"); }), null);
assert.equal(isPaused(), true, "no connection: still paused");
assert.equal(await checkPaused("http://x/api/v1", answer({ nonsense: 1 })), null);
assert.equal(isPaused(), true);
let asked = "";
assert.equal(await checkPaused("http://x/api/v1", async (url) => { asked = url; return { json: async () => ({ paused: false }) }; }), false);
assert.equal(asked, "http://x/api/v1/ops/paused/");
assert.equal(isPaused(), false, "carries on by itself");

// A refusal never signs anyone out: api.ts must meet it before any session handling, and the Paused screen exists.
const api = readFileSync(new URL("./api.ts", import.meta.url), "utf8");
for (const fn of ["apiFetch", "apiUpload"]) {
  const body = api.slice(api.indexOf(`export async function ${fn}`));
  assert.ok(body.indexOf("isPausedResponse") > -1 && body.indexOf("isPausedResponse") < body.indexOf("onSessionProblem?.(\"locked\")"), `${fn} meets the pause first`);
}
resetPaused();
// Identical in both apps.
for (const f of ["paused.ts", "tour.ts", "../design/Tour.tsx", "../design/TourOffer.tsx", "../design/PausedScreen.tsx"]) {
  assert.equal(readFileSync(new URL(`../../outsider/lib/${f}`.replace("lib/../", ""), import.meta.url), "utf8"), readFileSync(new URL(f, import.meta.url), "utf8"), f);
}
console.log("paused ok");
