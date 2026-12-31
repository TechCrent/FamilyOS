import { useCallback, useEffect, useRef, useState } from "react";
import { Keyboard } from "react-native";
import { useProgress } from "@/design/WorkingNotes";
import { useToast } from "@/design/ui";
import { Voice } from "@/modules/voice";
import { errorText } from "./api";
import { isPaused, isPausedError } from "./paused";
import { sayPaused } from "./pausedSay";
import type { ActionCard, Conversation } from "./assistant";
import type { CallQuery } from "./calls";
import { askedOf, doNow, runPlan } from "./cards";
import { followFrom, onJobAnswer } from "./job";
import { openWeb, pageToGo } from "./web";
import { callsForQuery, useCallsOn } from "./callsPhone";
import type { NotificationQuery } from "./notifications";
import { notificationsForQuery, notificationsOn } from "./notificationsPhone";
import { openChat, setOpenChat } from "./openChat";
import { phoneLockUsable, useSession } from "./session";
import { phoneName, textsForRange, useTextPrefs, type TextRange } from "./textsPhone";
import { appsReady, loadAppPrefs } from "./useAppsPhone";
import { spokenText, useVoice } from "./voice";
import { replyIsYes } from "./voiceReply";

type StoppedReply = { stopped: true };
/** The family app is locked: money, documents, texts and calls wait for the phone's lock (ADR 0005 C79). */
type NeedsVoice = { needs_voice: { name: string } };
const needsVoice = (r: object): r is NeedsVoice => "needs_voice" in r;

type NeedsUnlock = { needs_unlock: true };
const needsUnlock = (r: object): r is NeedsUnlock => "needs_unlock" in r;
type NeedsPhone = { needs_texts?: TextRange; needs_calls?: CallQuery; needs_notifications?: NotificationQuery };
const needsPhone = (r: object): r is NeedsPhone => "needs_texts" in r || "needs_calls" in r || "needs_notifications" in r;

function shortDate(iso: string) {
  const d = new Date(`${iso}T12:00:00`);
  return d.toLocaleDateString(undefined, { day: "numeric", month: "short" });
}

/** Asking FamilyAI, shared by Home and the floating panel: the phone round trips for texts and calls (7a, 7b),
 * the "what it's doing" notes, and reading the answer aloud. */
export function useAsk() {
  const { call, unlockWithFingerprint, askPassword, fingerprintSignature, whenUnlocked } = useSession();
  const toast = useToast();
  const voice = useVoice();
  const textPrefs = useTextPrefs();
  const calls = useCallsOn();
  const progress = useProgress();
  const [conversation, setConv] = useState<Conversation | null>(openChat);
  const [asking, setAsking] = useState(false);
  const [reading, setReading] = useState<string | null>(null);
  const [speaking, setSpeaking] = useState(false);
  const busy = useRef(false);
  /** The question being answered, so it can be stopped. */
  const running = useRef<{ question: string; progress: string; abort: AbortController; stopped: boolean } | null>(null);

  const setConversation = useCallback((next: Conversation | null | ((c: Conversation | null) => Conversation | null)) => {
    setConv((c) => {
      const value = typeof next === "function" ? next(c) : next;
      setOpenChat(value);
      return value;
    });
  }, []);

  /** Resolves true when the reading was cut off: what was about to be done then waits. */
  const speakAnswer = useCallback(async (res: Conversation, force = false): Promise<boolean> => {
    const last = [...res.messages].reverse().find((m) => m.role === "answer");
    const words = last ? spokenText(last) : "";
    if (!Voice || !words || (!voice.prefs.speak && !force) || !voice.status?.ready) return false;
    setSpeaking(true);
    try {
      return Boolean(await Voice.speak(words, voice.prefs.voice, voice.prefs.speed));
    } catch {
      return false; // a reply that can't be spoken is still on screen
    } finally {
      setSpeaking(false);
    }
  }, [voice.prefs, voice.status?.ready]);

  /** Easy mode: what the server marked is done now, after it has said so; money, sharing and removing ask for the
   * phone's lock first, and a plan starts by itself. */
  const doMarked = useCallback(async (answered: Conversation, aloud: boolean) => {
    const last = answered.messages.at(-1);
    const doer = { call, sign: (c: ActionCard) => fingerprintSignature(...askedOf(c)), whenUnlocked };
    for (const task of last?.tasks || []) {
      if (task.now) void runPlan(doer, task, (next) => setConversation((c) => c && { ...c, messages: c.messages.map((m) => ({
        ...m, tasks: m.tasks?.map((t) => (t.id === next.id ? next : t)),
      })) }), toast);
    }
    for (const card of last?.cards || []) {
      if (!card.now && !(card.ask_now && phoneLockUsable())) continue;
      const problem = await doNow(doer, card, (next) => setConversation((c) => c && { ...c, messages: c.messages.map((m) => ({
        ...m, cards: m.cards?.map((k) => (k.id === next.id ? next : k)),
      })) }), async (said) => {
        // Asked aloud: the finding is said too, over the app it came from.
        if (aloud && voice.prefs.speak && voice.status?.ready) await Voice?.speak(said, voice.prefs.voice, voice.prefs.speed)?.catch(() => undefined);
      });
      if (problem) toast(problem);
    }
  }, [call, fingerprintSignature, setConversation, toast, voice.prefs, voice.status?.ready, whenUnlocked]);

  // A background answer arrives in the conversation that asked for it, if that's the one open.
  useEffect(() => onJobAnswer((c) => {
    if (openChat()?.id !== c.id) return;
    setConversation(c);
    void doMarked(c, false);
  }), [doMarked, setConversation]);

  /** C81: another voice asked something private. Asks the owner aloud; true only for a yes in the owner's voice. */
  const ownerSaysYes = useCallback(async (name: string): Promise<boolean> => {
    if (!Voice?.lastVoice || !voice.status?.ready) {
      toast("That's personal. Ask it again yourself.");
      return false;
    }
    const say = (words: string) => Voice!.speak(words, voice.prefs.voice, voice.prefs.speed).catch(() => null);
    setSpeaking(true);
    try {
      await say(`It seems someone else is asking something personal. Shall I answer${name ? `, ${name}` : ""}?`);
      const reply = await Voice.listen().catch(() => "");
      const yes = Voice.lastVoice() === "mine" && replyIsYes(reply);
      await say(yes ? "Very well." : "Okay, I'll leave that one.");
      return yes;
    } finally {
      setSpeaking(false);
    }
  }, [toast, voice.prefs, voice.status?.ready]);

  const stopSpeaking = useCallback(() => {
    Voice?.stopSpeaking();
    setSpeaking(false);
  }, []);

  /** The server is switched off for now: said in words, and aloud when the question was asked aloud. */
  const tellPaused = useCallback(async (aloud: boolean) => {
    toast("Paused.");
    if (aloud) await sayPaused(voice.prefs, Boolean(voice.status?.ready));
  }, [toast, voice.prefs, voice.status?.ready]);

  /** Resolves with the updated conversation, or null when it didn't work (a note was shown). With `spoken`, the
   * answer is read aloud before it resolves. */
  const ask = useCallback(async (text: string, spoken: boolean | (() => boolean) = false): Promise<Conversation | null> => {
    const q = text.trim();
    if (q.length < (openChat() ? 1 : 3) || busy.current) return null;
    if (isPaused()) {
      void tellPaused(typeof spoken === "function" ? spoken() : spoken);
      return null;
    }
    busy.current = true;
    Voice?.stopSpeaking(); // a new question stops the last answer being read
    setSpeaking(false);
    Keyboard.dismiss();
    setAsking(true);
    const progressId = progress.start();
    const run = { question: q, progress: progressId, abort: new AbortController(), stopped: false };
    running.current = run;
    try {
      const prefs = textPrefs.prefs;
      const saidAloud = typeof spoken === "function" ? spoken() : spoken;
      const base = { voice: saidAloud ? Voice?.lastVoice?.() || "" : "", question: q, conversation: openChat()?.id, progress: progressId, phone_name: phoneName(), texts_allowed: Boolean(prefs?.enabled),
        calls_allowed: Boolean(calls.on), notifications_allowed: notificationsOn(), apps_allowed: (await loadAppPrefs()).enabled && appsReady() };
      const post = (body: object) => call<Conversation | NeedsPhone | NeedsUnlock | NeedsVoice | StoppedReply>("/assistant/ask/", { method: "POST", body: JSON.stringify(body), signal: run.abort.signal });
      let res = await post(base);
      if (needsUnlock(res)) {
        // The phone's own lock (fingerprint, face or PIN), then the same question again.
        if (!phoneLockUsable()) {
          askPassword();
          return null;
        }
        try {
          await unlockWithFingerprint();
        } catch (err) {
          if (!run.stopped) toast(errorText(err, "Unlock FamilyAI to answer that."));
          return null;
        }
        if (run.stopped) return null;
        res = await post(base);
      }
      if (needsVoice(res)) {
        // C81: the same question again, now that the owner's own voice said yes.
        if (!(await ownerSaysYes(res.needs_voice.name)) || run.stopped) return null;
        base.voice = "mine";
        res = await post(base);
      }
      if (needsPhone(res)) {
        // The AI asked for what's on the phone: read it here and ask the same question again with it.
        const need = res;
        const extra: Record<string, unknown> = {};
        if (need.needs_texts && prefs) {
          const range = need.needs_texts;
          setReading(`${range.money ? "Finding money in your texts" : "Reading your texts"} from ${shortDate(range.from)} to ${shortDate(range.to)}`);
          let got: object = { texts: [], texts_range: range };
          try {
            got = await textsForRange(prefs, range);
          } catch (err) {
            toast(errorText(err, "FamilyAI couldn't read your texts."));
          }
          Object.assign(extra, got);
        }
        if (need.needs_calls) {
          const cq = need.needs_calls;
          setReading(`Checking your calls from ${shortDate(cq.from)} to ${shortDate(cq.to)}`);
          let found: unknown[] = [];
          try {
            found = await callsForQuery(cq);
          } catch (err) {
            toast(errorText(err, "FamilyAI couldn't read your calls."));
          }
          Object.assign(extra, { calls: found, calls_query: cq });
        }
        if (need.needs_notifications) {
          const nq = need.needs_notifications;
          setReading(nq.app ? `Reading your ${nq.app} notifications` : "Reading your notifications");
          let got: { found: unknown[]; query: NotificationQuery } = { found: [], query: nq };
          try {
            got = await notificationsForQuery(nq);
          } catch (err) {
            toast(errorText(err, "FamilyAI couldn't read your notifications."));
          }
          Object.assign(extra, { notifications: got.found, notifications_query: got.query });
        }
        if (run.stopped) return null;
        res = await post({ ...base, ...extra });
      }
      if (needsPhone(res) || needsUnlock(res) || needsVoice(res)) throw new Error("FamilyAI couldn't answer. Try again.");
      if (run.stopped || "stopped" in res) return null;
      const answered = res;
      setConversation(answered);
      followFrom(answered); // "yes" to working on it in the background
      const go = pageToGo(answered); // "take me to ...": the page opens by itself
      if (go) void openWeb(go.url).then((opened) => { if (!opened) toast("That page didn't open."); });
      if (answered.usage_note) toast(answered.usage_note);
      setAsking(false);
      setReading(null);
      progress.stop();
      busy.current = false; // a new question may be asked while this one is read aloud
      const cutOff = (typeof spoken === "function" ? spoken() : spoken) ? await speakAnswer(answered) : false;
      // Cut off while saying it (stop, the speaker button, talking over it), what Easy mode was about to do waits as
      // an ordinary card or plan, to be changed or confirmed.
      if (cutOff) {
        setConversation((c) => c && { ...c, messages: c.messages.map((m) => ({ ...m,
          cards: m.cards?.map((k) => (k.now || k.ask_now ? { ...k, now: false, ask_now: false } : k)),
          tasks: m.tasks?.map((t) => (t.now ? { ...t, now: false } : t)) })) });
      } else await doMarked(answered, typeof spoken === "function" || spoken);
      return answered;
    } catch (err) {
      if (isPausedError(err)) void tellPaused(typeof spoken === "function" ? spoken() : spoken);
      else if (!run.stopped) toast(errorText(err, "FamilyAI couldn't answer. Try again."));
      return null;
    } finally {
      // Reading the answer aloud may outlast the next question's start: only tidy up after this one.
      if (running.current === run) {
        running.current = null;
        busy.current = false;
        setAsking(false);
        setReading(null);
        progress.stop();
      }
    }
  }, [askPassword, call, calls.on, doMarked, ownerSaysYes, progress, setConversation, speakAnswer, tellPaused, textPrefs.prefs, toast, unlockWithFingerprint, voice.prefs, voice.status?.ready]);

  /** Stop the question being answered, here and on the server: nothing of it is kept. Gives the question back. */
  const stop = useCallback((): string | null => {
    const run = running.current;
    if (!run || run.stopped || !busy.current) return null;
    run.stopped = true;
    run.abort.abort();
    void call(`/assistant/progress/${run.progress}/`, { method: "DELETE" }).catch(() => undefined);
    return run.question;
  }, [call]);

  const notes = reading ? [...progress.notes, reading] : progress.notes;
  /** Read the latest answer aloud again (the panel's speaker button). */
  const readAloud = useCallback(async () => {
    if (conversation) await speakAnswer(conversation, true);
  }, [conversation, speakAnswer]);

  /** The floating panel and Home share one conversation: take up what was asked in the other one. */
  const catchUp = useCallback(() => {
    if (!busy.current) setConv(openChat());
    return openChat();
  }, []);

  return { catchUp, conversation, setConversation, asking, notes, speaking, ask, stop, stopSpeaking, readAloud };
}
