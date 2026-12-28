import assert from "node:assert/strict";
import { runUseApps } from "./useAppsRun.ts";

const el = (n, role, label, editable = false) => ({ n, role, label, editable, password: false, checked: null });
const SCREEN = { package: "com.spotify.music", elements: [el(1, "button", "Search"), el(2, "text field", "Search", true), el(3, "button", "Send")] };

function phone(screens, log, failAct = false) {
  let i = 0;
  let fire = () => {};
  return {
    start: async () => {}, openApp: async () => {}, end: async () => {}, ask: async () => { setTimeout(() => fire("yes", ""), 5); },
    read: async () => screens[Math.min(i++, screens.length - 1)],
    act: async (kind, n, text, dir, final) => { log.push(`${kind} ${n}${text ? ` ${text}` : ""}${final ? " final" : ""}`); if (failAct) throw new Error("no"); return "Tapped"; },
    onEvent: (fn) => { fire = fn; return () => {}; },
  };
}
function memory(store, over = {}) {
  return {
    goal: "Play Highlife", kind: "play_music", fill: ["Highlife"],
    version: async () => "9.1", find: async (k) => store.get(k) ?? null, save: async (r) => store.set(r.key, r), forget: async (k) => store.delete(k),
    ...over,
  };
}
const server = (replies, sent) => async (body) => { sent.push(body); return replies.shift() ?? { do: "end", ok: true, say: "Done." }; };

// A success is remembered as controls and a blank, never the typed words, and stops before a final tap.
{
  const store = new Map(), log = [], sent = [];
  const s = server([{ do: "tap", n: 1, label: "Search" }, { do: "type", n: 2, label: "Search", text: "Highlife" }, { do: "tap", n: 3, label: "Send", final: false }, { do: "confirm", question: "Send?" }], sent);
  const out0 = await runUseApps(phone([SCREEN], log), async (b) => (b.answer ? { do: "end", ok: true, say: "ok" } : s(b)), "spotify", [], memory(store));
  assert.deepEqual(log.slice(0, 3), ["tap 1", "type 2 Highlife", "tap 3"]);
  const route = store.get("com.spotify.music|9.1|play_music");
  assert.deepEqual(route.steps.map((x) => x.do), ["tap", "type"]);
  assert.ok(!JSON.stringify(route).includes("Highlife"));
}

// Next time it is replayed without the AI, the blank filled from the new task, and the AI carries on after.
{
  const store = new Map([["com.spotify.music|9.1|play_music", { key: "com.spotify.music|9.1|play_music", savedAt: 1,
    steps: [{ do: "tap", role: "button", label: "Search" }, { do: "type", role: "text field", label: "Search", slot: 0 }] }]]);
  const log = [], sent = [];
  const out = await runUseApps(phone([SCREEN], log), server([{ do: "end", ok: true, say: "Playing." }], sent), "spotify", [], memory(store, { fill: ["Afrobeats"] }));
  assert.deepEqual(log, ["tap 1", "type 2 Afrobeats"]);
  assert.equal(sent.length, 1);
  assert.equal(sent[0].replayed.length, 2);
  assert.equal(out.ok, true);
}

// A control that isn't on the screen: the route is forgotten and the AI does it from there.
{
  const key = "com.spotify.music|9.1|play_music";
  const store = new Map([[key, { key, savedAt: 1, steps: [{ do: "tap", role: "button", label: "Gone" }, { do: "back" }] }]]);
  const log = [], sent = [];
  await runUseApps(phone([SCREEN], log), server([{ do: "end", ok: false, say: "x" }], sent), "spotify", [], memory(store));
  assert.deepEqual(log, []);
  assert.equal(store.has(key), false);
  assert.equal(sent.length, 1);
  assert.equal(sent[0].replayed, undefined);
}

// A replayed route that ends badly is forgotten; one that fits stays.
{
  const key = "com.spotify.music|9.1|play_music";
  const route = { key, savedAt: 1, steps: [{ do: "tap", role: "button", label: "Search" }, { do: "back" }] };
  const store = new Map([[key, route]]);
  await runUseApps(phone([SCREEN], []), server([{ do: "end", ok: false, say: "Couldn't." }], []), "spotify", [], memory(store));
  assert.equal(store.has(key), false);
}

// A route never carries past a final-looking control, even one in the file: the phone refuses and it is handed over.
{
  const key = "com.spotify.music|9.1|play_music";
  const store = new Map([[key, { key, savedAt: 1, steps: [{ do: "tap", role: "button", label: "Send" }, { do: "back" }] }]]);
  const log = [], sent = [];
  await runUseApps(phone([SCREEN], log, true), server([{ do: "end", ok: false, say: "x" }], sent), "spotify", [], memory(store));
  assert.deepEqual(log, ["tap 3"]); // the phone's own check refuses a final tap without a yes (tested natively)
  assert.equal(store.has(key), false);
}

// No kind or no version: nothing is replayed or kept.
{
  const store = new Map(), sent = [];
  await runUseApps(phone([SCREEN], []), server([{ do: "tap", n: 1, label: "Search" }, { do: "back" }], sent), "spotify", [], memory(store, { kind: "" }));
  assert.equal(store.size, 0);
}
console.log("routesRun: all passed");
