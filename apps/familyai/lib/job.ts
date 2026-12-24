import { useEffect, useRef, useSyncExternalStore } from "react";
import { AppState } from "react-native";
import { Voice } from "@/modules/voice";
import type { Conversation, Job } from "./assistant";
import type { Call } from "./cards";
import { useSession } from "./session";
import { rememberTold } from "./pushStore";
import { loadTextPrefs, phoneName, textsForRange } from "./textsPhone";

/**
 * Background mode (stage 9; ADR 0005 C69). The server works on the question; this keeps the one job this phone is
 * following, shows it in the floating pill, and fetches the answer when it's ready. "Wait here" is the same job
 * without the pill.
 */
type Following = { job: Job; floating: boolean } | null;
let now: Following = null;
const watchers = new Set<() => void>();
/** Finished ones already shown, so a slow "seen" can't bring one back. */
const told = new Set<string>();
const readers = new Set<(c: Conversation) => void>();

function set(next: Following) {
  now = next;
  watchers.forEach((w) => w());
}

export const useJob = () => useSyncExternalStore((w) => { watchers.add(w); return () => watchers.delete(w); }, () => now);

/** Told of a conversation once its background answer has arrived. */
export function onJobAnswer(fn: (c: Conversation) => void) {
  readers.add(fn);
  return () => void readers.delete(fn);
}

/** An answer that came after the chat's last one: every screen showing that chat takes it up. */
export const tellAnswer = (c: Conversation) => readers.forEach((r) => r(c));

const words = (job: Job) => job.note || "Working on it";

/** Its last answer left a card to confirm. */
const needsOk = (c: Conversation) => Boolean(c.messages[c.messages.length - 1]?.cards?.some((k) => k.status === "waiting"));

/** Follow a running job. Floating: the pill, and a service that keeps it up to date behind other apps. */
export function follow(job: Job, floating: boolean) {
  if (now?.job.id === job.id && now.floating && !floating) return; // already out; it stays out
  if (floating) Voice?.pillShow?.(job.conversation, words(job), true);
  set({ job, floating });
}

/** Started by a "yes" in the chat or in Live: the answer says so. */
export function followFrom(c: Conversation) {
  const job = c.messages.map((m) => m.job).find((j) => j?.status === "running");
  if (job && now?.job.id !== job.id) follow(job, true);
}

export async function startJob(call: Call, job: Job, floating: boolean) {
  if (!floating) return begin(call, job, false);
  // The pill comes out at the tap, not at the server's reply: the person may already be on their way to another app.
  Voice?.pillShow?.(job.conversation, "Starting", true);
  try {
    const started = await begin(call, job, true);
    if (started.status !== "running") Voice?.pillHide?.();
    return started;
  } catch (err) {
    Voice?.pillHide?.();
    throw err;
  }
}

async function begin(call: Call, job: Job, floating: boolean) {
  let sent: object = {};
  if (job.needs_texts) {
    // The server doesn't keep texts: this phone reads them again and sends them with the start (C71).
    const prefs = await loadTextPrefs();
    if (!prefs.enabled) throw new Error("Turn on \u201cRead my texts\u201d in Settings first.");
    sent = { ...(await textsForRange(prefs, job.needs_texts)), phone_name: phoneName() };
  }
  const started = await call<Job>(`/assistant/jobs/${job.id}/start/`, { method: "POST", body: JSON.stringify(sent) });
  if (started.status === "running") follow(started, floating);
  return started;
}

export async function cancelJob(call: Call, job: Job) {
  const ended = await call<Job>(`/assistant/jobs/${job.id}/cancel/`, { method: "POST", body: "{}" });
  if (now?.job.id === job.id) {
    Voice?.pillHide?.();
    set(null);
  }
  return ended;
}

/** In Root, once signed in: looks every few seconds while something is being followed. */
export function useJobKeeper(ready: boolean) {
  const { call } = useSession();
  const following = useJob();
  const looking = useRef(false);
  const id = following?.job.id;

  useEffect(() => {
    if (!ready) return;

    async function look() {
      const f = now;
      if (!f || looking.current) return;
      looking.current = true;
      try {
        await arrived(await call<Job>(`/assistant/jobs/${f.job.id}/`), f.floating);
      } catch {
        // No connection for a moment: the server carries on, and the next look catches up.
      } finally {
        looking.current = false;
      }
    }

    async function arrived(job: Job, floating: boolean) {
      if (now && now.job.id !== job.id) return;
      if (job.status === "running") {
        if (floating && job.note !== now?.job.note) Voice?.pillSay?.(words(job));
        set({ job, floating });
        return;
      }
      if (job.status === "cancelled" || job.status === "offered") {
        Voice?.pillHide?.();
        set(null);
        return;
      }
      const c = await call<Conversation>(`/assistant/conversations/${job.conversation}/`);
      tellAnswer(c);
      const front = AppState.currentState === "active";
      told.add(job.id);
      const shown = floating ? Voice?.pillFinished?.(job.conversation, job.status !== "done" ? "Stopped" : needsOk(c) ? "Needs your OK" : "Ready", !front) : false;
      if (shown) rememberTold(job.conversation);
      set(null);
      // Otherwise the server sends its own notification.
      if (front || shown) await call(`/assistant/jobs/${job.id}/seen/`, { method: "POST", body: "{}" }).catch(() => undefined);
    }

    /** FamilyAI was closed, or opened on a new day: pick up what's running, or finished meanwhile. */
    async function pickUp() {
      if (now) return look();
      try {
        const { job } = await call<{ job: Job | null }>("/assistant/jobs/current/");
        if (!job || now || told.has(job.id)) return;
        if (job.status === "running") follow(job, true);
        else {
          Voice?.pillShow?.(job.conversation, "Ready", false);
          await arrived(job, true);
        }
      } catch {
        // Asked again the next time it comes to the front.
      }
    }

    void pickUp();
    const timer = id ? setInterval(() => void look(), 3000) : null; // while FamilyAI is in front
    const ticks = Voice?.addListener?.("onPillTick", () => { if (AppState.currentState !== "active") void look(); });
    const pill = Voice?.addListener?.("onPill", () => {
      const f = now;
      if (f) cancelJob(call, f.job).catch(() => Voice?.pillSay?.("Couldn't cancel. Try again."));
      else Voice?.pillHide?.();
    });
    const front = AppState.addEventListener("change", (s) => { if (s === "active") void pickUp(); });
    return () => {
      if (timer) clearInterval(timer);
      ticks?.remove();
      pill?.remove();
      front.remove();
    };
  }, [call, id, ready]);
}
