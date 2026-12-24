/**
 * Stage 7c (ADR 0005 C23-C29): runs a confirmed "use an app" task. The phone sends the server the screen as text,
 * does the step it gets back, and repeats. Before a final step the server returns "confirm": the banner asks the
 * person, and only their "Do it" lets that step run. Stop on the banner, Home or the screen going off ends it.
 * The phone and the server are passed in, so this runs in tests without either.
 */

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

function plain(err: unknown, fallback: string): string {
  const raw = err instanceof Error && err.message ? err.message : "";
  return raw.split("Caused by:").pop()!.trim() || fallback;
}

export async function runUseApps(phone: AgentPhone, step: Step, app: string, blocked: string[]): Promise<Outcome> {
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
      const next = await step({ screen, outcome, many: true, timed: true, ...(answer ? { answer } : {}) });
      outcome = "";
      answer = "";
      if (next.do === "end") return { ok: next.ok, note: next.say, opened, byPerson: false };
      if (next.do === "confirm") {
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
      try {
        outcome = await phone.act(next.do, "n" in next ? next.n ?? 0 : 0, next.do === "type" ? next.text : "",
          next.do === "scroll" ? next.direction : "down", next.do === "tap" && next.final === true);
        // More taps on the same screen, such as a keypad's keys: each is checked again by the phone.
        const more = next.do === "tap" ? next.then ?? [] : [];
        for (let k = 0; k < more.length && !stopped; k++) {
          try {
            await phone.act("tap", more[k].n, "", "down", false);
            outcome = `Tapped all ${more.length + 1}`;
          } catch (err) {
            outcome = `Tapped ${k + 1} of ${more.length + 1}, then: ${plain(err, "the next tap didn't work.")}`;
            break;
          }
        }
      } catch (err) {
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
