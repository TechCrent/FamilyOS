import { errorText } from "./api";
import { setRings } from "./rings";
import { PhoneActions } from "@/modules/phone-actions";
import type { ActionCard, AssistantTask, Conversation } from "./assistant";
import { tellAnswer } from "./job";
import { openChat, setOpenChat } from "./openChat";
import { doPhoneStep } from "./phone";
import { useAppsNow } from "./useAppsPhone";
import type { Next } from "./useAppsRun";

export type Call = <T>(path: string, init?: RequestInit) => Promise<T>;

/** Stage 3F: this phone does a confirmed step with its own apps, then says how it went, once. `note` is a plain
 * reason when it didn't work. */
export async function doOnPhone(call: Call, card: ActionCard): Promise<{ ok: boolean; note: string; card: ActionCard; answered: boolean }> {
  let ok = true;
  let note = "";
  let inApp: { opened: boolean; byPerson: boolean } | null = null;
  try {
    const step = card.result.phone!;
    if (step.do === "use_apps") {
      // Stage 7c: FamilyAI does the steps in the app, asking again before anything final.
      const run = await useAppsNow(step.app, (body) => call<Next>(`/assistant/actions/${card.id}/agent-step/`, {
        method: "POST", body: JSON.stringify(body),
      }), step);
      ({ ok, note } = run);
      inApp = run;
    } else {
      note = await doPhoneStep(step);
    }
  } catch (err) {
    ok = false;
    // The phone module's reason, without Expo's "Call to function ... has been rejected. → Caused by:" wrapper.
    const raw = err instanceof Error && err.message ? err.message : "";
    note = raw.split("Caused by:").pop()!.trim() || "It couldn't be done on this phone.";
  }
  let answered = false;
  try {
    const done = await call<ActionCard & { conversation?: string }>(`/assistant/actions/${card.id}/phone-result/`, {
      method: "POST", body: JSON.stringify({ ok, note, by_person: Boolean(inApp?.byPerson) }),
    });
    card = done;
    // Work inside an app ends with an answer in the chat, shown in the panel over that app (C74). Stopped by the
    // person: nothing comes up.
    if (done.conversation && card.action === "use_apps") answered = await showAnswer(call, done.conversation, Boolean(inApp?.opened && !inApp.byPerson));
  } catch {
    // The step happened (or not) on the phone either way; the card just keeps its old line.
  }
  return { ok, note, card, answered };
}

async function showAnswer(call: Call, id: string, panel: boolean): Promise<boolean> {
  const c = await call<Conversation>(`/assistant/conversations/${id}/`);
  if (panel || openChat()?.id === c.id) setOpenChat(c);
  tellAnswer(c);
  if (panel) await PhoneActions?.agentShow?.();
  return c.messages.at(-1)?.role === "answer" && !c.messages.at(-1)?.cards?.length;
}

/** What Easy mode needs from the screen: how to call the server, and how to ask for the phone's lock, for a card or before a plan. */
export type Doer = { call: Call; sign: (card: ActionCard) => Promise<string>; whenUnlocked: <T>(run: () => Promise<T>) => Promise<T> };
/** The phone's own prompt shows what is agreed to, so nobody approves money without seeing how much. */
export const askedOf = (card: ActionCard): [string, string, string] =>
  [card.title, `confirm:${card.id}:${card.fingerprint}`, card.rows.map(([label, value]) => `${label}: ${value}`).join("\n")];
/** More than the prompt can show in full stays a card. */
const PROMPT_ROWS = 6;
const PROMPT_LETTERS = 260;
const fitsPrompt = (card: ActionCard) => card.rows.length <= PROMPT_ROWS && askedOf(card)[2].length <= PROMPT_LETTERS;

/** Cards and plans already taken up, so two screens showing the same chat never do one twice. */
const tried = new Set<string>();
const takeUp = (id: string) => !tried.has(id) && Boolean(tried.add(id));

/** Easy mode (ADR 0005 C64, C84): the server marked this card to be done at once, or to ask for the phone's lock at
 * once. If that fails or is refused before it starts, it stays as an ordinary card to confirm. */
export async function doNow({ call, sign }: Doer, card: ActionCard, onChange: (next: ActionCard) => void, onAnswer?: (note: string) => Promise<void>): Promise<string> {
  if (!takeUp(card.id)) return "";
  if (card.ask_now && !fitsPrompt(card)) {
    onChange({ ...card, ask_now: false });
    return "";
  }
  let next: ActionCard;
  try {
    const proof = card.ask_now ? { signature: await sign(card) } : {};
    next = await call<ActionCard>(`/assistant/actions/${card.id}/confirm/`, { method: "POST", body: JSON.stringify({ fingerprint: card.fingerprint, ...proof }) });
  } catch (err) {
    onChange({ ...card, now: false, ask_now: false });
    return (err as { code?: string }).code === "ERR_CANCELLED" ? "" : errorText(err, "That didn't work. Try again.");
  }
  onChange(next);
  if (next.status === "done" && next.result.type === "AssistantReminder") void setRings(call);
  if (next.status !== "done" || !next.result.phone) return next.status === "failed" ? next.result.reason || "" : "";
  const out = await doOnPhone(call, next);
  onChange(out.card);
  if (out.answered) await onAnswer?.(out.note);
  return out.ok || out.answered ? "" : out.note;
}

const LOOK_MS = 3000;
const goingOn = (t: AssistantTask) => t.status === "running" || t.status === "waiting";

/** Easy mode: a plan starts by itself, and each step's card is done as it comes up, until the plan ends or a card
 * needs the person. */
export async function runPlan(doer: Doer, first: AssistantTask, onChange: (next: AssistantTask) => void, onProblem: (text: string) => void): Promise<void> {
  if (!takeUp(first.id)) return;
  let task = first;
  const show = (next: AssistantTask) => { task = next; onChange(next); };
  try {
    if (task.now) show(await doer.whenUnlocked(() => doer.call<AssistantTask>(`/assistant/tasks/${task.id}/start/`, { method: "POST", body: "{}" })));
    for (let missed = 0; goingOn(task) && missed < 5;) {
      const cards = task.steps.flatMap((s) => s.cards).filter((c) => c.status === "waiting");
      const mine = cards.filter((c) => (c.now || c.ask_now) && !tried.has(c.id));
      for (const card of mine) {
        const problem = await doNow(doer, card, () => undefined);
        if (problem) onProblem(problem);
      }
      if (task.status === "waiting" && cards.length && !mine.length) break; // it's theirs to confirm now
      await new Promise((done) => setTimeout(done, mine.length ? 300 : LOOK_MS));
      try {
        show(await doer.call<AssistantTask>(`/assistant/tasks/${task.id}/`));
        missed = 0;
      } catch {
        missed += 1; // no connection for a moment
      }
    }
  } catch (err) {
    onProblem(errorText(err, "The plan didn't start. Tap Start to try again."));
    onChange({ ...task, now: false });
  } finally {
    tried.delete(first.id); // a card confirmed by hand lets the rest carry on by themselves
  }
}
