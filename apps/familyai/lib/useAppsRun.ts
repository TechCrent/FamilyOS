/**
 * Stage 7c (ADR 0005 C23-C29): runs a confirmed "use an app" task. The phone sends the server the screen as text,
 * does the step it gets back, and repeats. Before a final step the server returns "confirm": the banner asks the
 * person, and only their "Do it" lets that step run. Stop on the banner, Home or the screen going off ends it.
 * The phone and the server are passed in, so this runs in tests without either.
 */

import { describe, findTarget, MAX_ROUTE_STEPS, recordStep, routeKey, worthKeeping, type Route, type RouteStep } from "./routes.ts";

export type ScreenItem = { n: number; role: string; label: string; editable: boolean; password: boolean; checked: boolean | null };
/** `left`: FamilyAI itself or the home screen is in front, so the task's app isn't. */
export type Screen = { package: string; elements: ScreenItem[]; left?: boolean };
export type Next =
  | { do: "tap"; n: number; label: string; final?: boolean; then?: { n: number; label: string }[] }
  | { do: "type"; n: number; label: string; text: string }
  | { do: "scroll"; n?: number; direction: "up" | "down" }
  | { do: "back" | "wait" }
  | { do: "confirm"; question: string; seconds?: number }
  | { do: "end"; ok: boolean; say: string };

export type AgentPhone = {
  start(blocked: string[]): Promise<unknown>;
  openApp(app: string): Promise<unknown>;
  read(): Promise<Screen>;
  act(kind: string, n: number, text: string, direction: string, final: boolean): Promise<string>;
  /** With `seconds`, the banner counts down and then says "waited" (Easy mode, C75). */
  ask(question: string, seconds: number): Promise<unknown>;
  end(): Promise<unknown>;
  /** "stop" (with why), "yes" or "waited" from the banner. */
  onEvent(fn: (kind: string, why: string) => void): () => void;
};

export type Step = (body: object) => Promise<Next>;

const MAX_LOOPS = 60;
const ANSWER_WAIT_MS = 120_000;
const MAX_REOPENS = 2;
const MAX_OPENING_LOOKS = 4;

/** `opened`: the app came up, so the person is in it. `byPerson`: they ended it (Stop, Home, the screen off). */
export type Outcome = { ok: boolean; note: string; opened: boolean; byPerson: boolean };

/** Keeps a step that worked in what may be remembered, until the first step that can't be kept. */
function keep(learning: Learning, memory: Memory | undefined, screen: Screen, did: { kind: string; n: number; text: string; direction: string }) {
  if (!memory || !learning.recording) return;
  if (did.kind === "wait") return;
  const s = recordStep(screen.elements, did, memory);
  if (s) learning.trace.push(s);
  else learning.recording = false;
}

function plain(err: unknown, fallback: string): string {
  const raw = err instanceof Error && err.message ? err.message : "";
  return raw.split("Caused by:").pop()!.trim() || fallback;
}

/** What the phone remembers of this kind of task (routes.ts), or nothing. */
export type Memory = {
  goal: string;
  kind: string;
  /** The words to type for this task, in order; a route keeps their place, never the words. */
  fill: string[];
  version(pkg: string): Promise<string>;
  find(key: string): Promise<Route | null>;
  save(route: Route): Promise<void>;
  forget(key: string): Promise<void>;
};

type Learning = { id: string; trace: RouteStep[]; recording: boolean; replayed: Route | null };

/** Does a remembered route's steps one by one, checking each control is on the screen first. Anything different ends
 * it (never a guess), and the AI carries on from there. `failed`: the route no longer fits this app. */
async function replayRoute(phone: AgentPhone, route: Route, memory: Memory, first: Screen, stopped: () => boolean) {
  const done: RouteStep[] = [];
  let screen = first;
  let failed = false;
  for (const s of route.steps.slice(0, MAX_ROUTE_STEPS)) {
    if (stopped()) break;
    if (done.length) screen = await phone.read();
    if (screen.left) { failed = true; break; }
    const at = findTarget(screen.elements, s);
    if (at === "none" || at === "many") { failed = at === "none"; break; }
    const fill = s.do === "type" ? memory.fill[s.slot] : "";
    if (s.do === "type" && !fill) break; // this task has no words for the blank: nothing wrong with the route
    try {
      // Never as a final step: the phone refuses a tap that looks final unless the person said yes.
      await phone.act(s.do, at, fill, s.do === "scroll" ? s.direction : "down", false);
    } catch {
      failed = true;
      break;
    }
    done.push(s);
  }
  return { done, failed };
}

export async function runUseApps(phone: AgentPhone, step: Step, app: string, blocked: string[], memory?: Memory): Promise<Outcome> {
  const learning: Learning = { id: "", trace: [], recording: Boolean(memory?.kind), replayed: null };
  const out = await runSteps(phone, step, app, blocked, memory, learning);
  if (!memory || !learning.id) return out;
  try {
    if (out.ok && worthKeeping(learning.trace)) {
      await memory.save({ key: learning.id, steps: learning.trace, savedAt: Date.now() });
    } else if (learning.replayed && !out.ok && !out.byPerson) {
      await memory.forget(learning.id); // a route that ended badly is forgotten
    }
  } catch {
    // Remembering is a bonus: it never changes how the task went.
  }
  return out;
}

async function runSteps(phone: AgentPhone, step: Step, app: string, blocked: string[], memory: Memory | undefined, learning: Learning): Promise<Outcome> {
  let stopped: string | null = null;
  let answered: (() => void) | null = null;
  let said: "yes" | "waited" | null = null;
  let opened = false;
  const off = phone.onEvent((kind, why) => {
    if (kind === "stop") stopped = why || "Stopped by you.";
    if (kind === "yes" || kind === "waited") said = kind;
    answered?.();
  });
  const stopHere = async (why: string): Promise<Outcome> => {
    const end = { ok: false, opened, byPerson: Boolean(stopped) };
    try {
      const out = await step({ stop: true, reason: why });
      return { ...end, note: out.do === "end" && out.say ? out.say : why };
    } catch {
      return { ...end, note: why };
    }
  };
  try {
    await phone.start(blocked);
    await phone.openApp(app);
    let outcome = "";
    let answer = "";
    let last = "";
    let reopens = 0;
    let looks = 0;
    let tried = !memory?.kind;
    let replayed: string[] = [];
    for (let i = 0; i < MAX_LOOPS; i++) {
      if (stopped) return await stopHere(stopped);
      const screen = await phone.read();
      if (stopped) return await stopHere(stopped);
      if (screen.left) {
        // Still opening, or Back closed the app and what was behind it shows. Never sent on: it isn't the task's app.
        if (!opened && ++looks < MAX_OPENING_LOOKS) continue;
        if (!opened) return await stopHere("The app didn't open.");
        if (last !== "back" || ++reopens > MAX_REOPENS) return await stopHere("I had to stop: the app closed before I finished.");
        await phone.openApp(app);
        outcome = "Back closed the app, so it was opened again. Don't press back on that screen.";
        last = "";
        looks = 0;
        opened = false;
        continue;
      }
      opened = true;
      if (!tried && memory) {
        tried = true;
        const version = await memory.version(screen.package).catch(() => "");
        learning.id = version ? routeKey(screen.package, version, memory.kind) : "";
        const route = learning.id ? await memory.find(learning.id).catch(() => null) : null;
        if (route) {
          const r = await replayRoute(phone, route, memory, screen, () => Boolean(stopped));
          learning.trace.push(...r.done);
          replayed = r.done.map(describe);
          if (r.failed) await memory.forget(learning.id).catch(() => undefined);
          else if (r.done.length) learning.replayed = route;
          if (r.done.length || r.failed) continue; // look at the screen again before anything else
        }
      }
      const next = await step({ screen, outcome, many: true, timed: true, ...(replayed.length ? { replayed } : {}), ...(answer ? { answer } : {}) });
      replayed = [];
      outcome = "";
      answer = "";
      if (next.do === "end") return { ok: next.ok, note: next.say, opened, byPerson: false };
      if (next.do === "confirm") {
        learning.recording = false; // a step that needs the person's yes is never kept
        said = null;
        await phone.ask(next.question, next.seconds ?? 0);
        if (!said && !stopped) await new Promise<void>((resolve) => {
          const timer = setTimeout(resolve, ANSWER_WAIT_MS);
          answered = () => {
            clearTimeout(timer);
            resolve();
          };
        });
        answered = null;
        if (stopped) return await stopHere(stopped);
        if (!said) return await stopHere("Stopped: no answer.");
        answer = said;
        continue;
      }
      last = next.do;
      const did = { kind: next.do, n: "n" in next ? next.n ?? 0 : 0, text: next.do === "type" ? next.text : "", direction: next.do === "scroll" ? next.direction : "down" };
      try {
        outcome = await phone.act(next.do, did.n, did.text, did.direction, next.do === "tap" && next.final === true);
        keep(learning, memory, screen, did);
        // More taps on the same screen, such as a keypad's keys: each is checked again by the phone.
        const more = next.do === "tap" ? next.then ?? [] : [];
        for (let k = 0; k < more.length && !stopped; k++) {
          try {
            await phone.act("tap", more[k].n, "", "down", false);
            keep(learning, memory, screen, { kind: "tap", n: more[k].n, text: "", direction: "down" });
            outcome = `Tapped all ${more.length + 1}`;
          } catch (err) {
            outcome = `Tapped ${k + 1} of ${more.length + 1}, then: ${plain(err, "the next tap didn't work.")}`;
            break;
          }
        }
      } catch (err) {
        learning.recording = false;
        outcome = plain(err, "That step didn't work.");
      }
    }
    return await stopHere("Stopped: the task needed too many steps.");
  } catch (err) {
    return await stopHere(plain(err, "FamilyAI couldn't use the app."));
  } finally {
    off();
    await phone.end().catch(() => undefined);
  }
}
