import assert from "node:assert/strict";
import { runUseApps } from "./useAppsRun.ts";

function fakePhone(script = {}) {
  const log = [];
  let fire = () => {};
  return {
    log,
    fire: (k, w = "") => fire(k, w),
    phone: {
      start: async () => log.push("start"),
      openApp: async (a) => log.push(`open ${a}`),
      read: async () => ({ package: "com.whatsapp", elements: [] }),
      act: async (kind, n, text, dir, final) => {
        log.push(`${kind} ${n}${text ? ` ${text}` : ""}${final ? " final" : ""}`);
        if (script.failAct) throw new Error("Call to function has been rejected. Caused by: The tap didn't work.");
        return "Done";
      },
      ask: async (q) => {
        log.push(`ask ${q}`);
        if (script.onAsk) setTimeout(() => script.onAsk(fire), 5);
      },
      end: async () => log.push("end"),
      onEvent: (fn) => { fire = fn; return () => log.push("off"); },
    },
  };
}

function server(replies) {
  const sent = [];
  return { sent, step: async (body) => { sent.push(body); return replies.shift() ?? { do: "end", ok: false, say: "x" }; } };
}

// Steps run in order; a final tap needs the person's yes, which goes back to the server.
{
  const f = fakePhone({ onAsk: (fire) => fire("yes", "") });
  const s = server([{ do: "type", n: 1, label: "Message", text: "Hi" }, { do: "confirm", question: "Send it?" },
    { do: "tap", n: 2, label: "Send", final: true }, { do: "end", ok: true, say: "Sent." }]);
  const out = await runUseApps(f.phone, s.step, "whatsapp", []);
  assert.deepEqual(out, { ok: true, note: "Sent.", opened: true, byPerson: false });
  assert.deepEqual(f.log, ["start", "open whatsapp", "type 1 Hi", "ask Send it?", "tap 2 final", "off", "end"]);
  assert.equal(s.sent[1].outcome, "Done");
  assert.equal(s.sent[2].answer, "yes");
  assert.equal(s.sent[3].answer, undefined);
}

// Stop on the banner while waiting: the server is told, nothing more happens.
{
  const f = fakePhone({ onAsk: (fire) => fire("stop", "Stopped by you.") });
  const s = server([{ do: "confirm", question: "Send it?" }]);
  const out = await runUseApps(f.phone, s.step, "whatsapp", []);
  assert.equal(out.ok, false);
  assert.equal(out.byPerson, true);
  assert.deepEqual(s.sent.at(-1), { stop: true, reason: "Stopped by you." });
  assert.ok(!f.log.some((l) => l.startsWith("tap")));
}

// A step that fails on the phone is reported as the next step's outcome, in plain words.
{
  const f = fakePhone({ failAct: true });
  const s = server([{ do: "tap", n: 3, label: "Attach" }, { do: "end", ok: false, say: "Stuck." }]);
  await runUseApps(f.phone, s.step, "whatsapp", []);
  assert.equal(s.sent[1].outcome, "The tap didn't work.");
}

// Several taps on one screen: done in order, and the next step hears how far they got.
{
  const f = fakePhone();
  const keys = { do: "tap", n: 4, label: "4", then: [{ n: 8, label: "8" }, { n: 9, label: "=" }] };
  const s = server([keys, { do: "end", ok: true, say: "Done." }]);
  await runUseApps(f.phone, s.step, "calculator", []);
  assert.deepEqual(f.log, ["start", "open calculator", "tap 4", "tap 8", "tap 9", "off", "end"]);
  assert.equal(s.sent[0].many, true);
  assert.equal(s.sent[1].outcome, "Tapped all 3");
}
{
  const f = fakePhone();
  const act = f.phone.act;
  f.phone.act = async (...a) => { if (a[1] === 8) throw new Error("That item isn't on the screen any more."); return act(...a); };
  const s = server([{ do: "tap", n: 4, label: "4", then: [{ n: 8, label: "8" }, { n: 9, label: "=" }] }, { do: "end", ok: false, say: "x" }]);
  await runUseApps(f.phone, s.step, "calculator", []);
  assert.ok(!f.log.includes("tap 9"));
  assert.match(s.sent[1].outcome, /^Tapped 1 of 3, then: That item/);
}

// Easy mode: the banner counts down and the message goes without an answer (C75).
{
  const f = fakePhone({ onAsk: (fire) => fire("waited", "") });
  const ask = f.phone.ask;
  let given;
  f.phone.ask = (q, seconds) => { given = seconds; return ask(q); };
  const s = server([{ do: "confirm", question: "Send it?", seconds: 8 }, { do: "tap", n: 2, label: "Send", final: true }, { do: "end", ok: true, say: "Sent." }]);
  await runUseApps(f.phone, s.step, "snapchat", []);
  assert.equal(given, 8);
  assert.equal(s.sent[0].timed, true);
  assert.equal(s.sent[1].answer, "waited");
}

// Back on an app's first screen closes it: it's opened again, and FamilyAI's own screen never goes to the server.
{
  const f = fakePhone();
  const screens = [{ package: "com.novel", elements: [] }, { package: "com.familyos.ai", elements: [], left: true }];
  f.phone.read = async () => screens.shift() ?? { package: "com.novel", elements: [] };
  const s = server([{ do: "back" }, { do: "end", ok: true, say: "Chapter 12 is new." }]);
  const out = await runUseApps(f.phone, s.step, "novel", []);
  assert.equal(out.note, "Chapter 12 is new.");
  assert.equal(f.log.filter((l) => l === "open novel").length, 2);
  assert.ok(s.sent.every((b) => !b.screen?.left));
  assert.match(s.sent[1].outcome, /opened again/);
}

// Slow to open: it waits for the app. Never opened: it says so, and nobody is in another app.
{
  const f = fakePhone();
  const screens = [{ package: "x", elements: [], left: true }, { package: "com.novel", elements: [] }];
  f.phone.read = async () => screens.shift();
  const s = server([{ do: "end", ok: true, say: "Done." }]);
  assert.equal((await runUseApps(f.phone, s.step, "novel", [])).ok, true);
  const g = fakePhone();
  g.phone.read = async () => ({ package: "x", elements: [], left: true });
  const none = await runUseApps(g.phone, async () => { throw new Error("offline"); }, "novel", []);
  assert.deepEqual(none, { ok: false, note: "The app didn't open.", opened: false, byPerson: false });
}

console.log("useApps: all passed");
