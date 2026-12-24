import { useCallback, useEffect, useRef, useState, useSyncExternalStore } from "react";
import { router } from "expo-router";
import { Voice } from "@/modules/voice";
import { isPaused } from "@/lib/paused";
import { sayPaused } from "@/lib/pausedSay";
import { askForMicrophone, useVoice } from "@/lib/voice";
import { useToast } from "./ui";

const BARS = 36;

/** The sound level, twenty times a second. Kept out of React state, so only what draws it is redrawn: as state it
 * redrew all of Home each time, and after a while in Live taps came seconds late. */
type Meter = { get: () => number[]; set: (next: number[]) => void; watch: (f: () => void) => () => void };
function makeMeter(): Meter {
  let now: number[] = Array(BARS).fill(0);
  const watchers = new Set<() => void>();
  return {
    get: () => now,
    set: (next) => {
      now = next;
      watchers.forEach((f) => f());
    },
    watch: (f) => {
      watchers.add(f);
      return () => void watchers.delete(f);
    },
  };
}
/** The last couple of seconds of sound, newest last. Use it in the smallest part that draws it. */
export const useLevels = (l: { meter: Meter }) => useSyncExternalStore(l.meter.watch, l.meter.get);

export type Listening = ReturnType<typeof useListening>;

/**
 * Speaking a question (stage 3E: while listening, a recording bar takes the place of the
 * question box, as in WhatsApp. When listening stops, the words go into the box to be checked and edited; nothing
 * is sent until the person taps Ask, as in Gemini.
 */
export function useListening(onText: (text: string) => void) {
  const toast = useToast();
  const voice = useVoice();
  const [listening, setListening] = useState(false);
  const [ready, setReady] = useState(false); // the microphone is really hearing
  const [meter] = useState(makeMeter);
  const [partial, setPartial] = useState("");
  const [seconds, setSeconds] = useState(0);
  const cancelled = useRef(false);
  // Read at call time: a caller holding an older copy of start() (Live's loop) must see the real state, or it
  // thinks it's still listening, gets "" at once and asks again without end (froze the panel).
  const busy = useRef(false);
  const onTextRef = useRef(onText);
  onTextRef.current = onText;

  useEffect(() => () => Voice?.cancelListening(), []);

  useEffect(() => {
    if (!listening) return;
    const started = Date.now();
    setSeconds(0);
    const t = setInterval(() => setSeconds(Math.floor((Date.now() - started) / 1000)), 250);
    return () => clearInterval(t);
  }, [listening]);

  /** Resolves with what was heard ("" if nothing). `quiet`: no note when nothing was heard (live talk). */
  const start = useCallback(async (opts?: { quiet?: boolean }): Promise<string> => {
    if (!Voice || busy.current) return "";
    if (isPaused()) { // switched off for now: it doesn't listen, and says why
      toast("Paused.");
      void sayPaused(voice.prefs, Boolean(voice.status?.ready));
      return "";
    }
    busy.current = true; // claimed at once, before anything is awaited
    cancelled.current = false;
    if (!voice.status?.ready) {
      busy.current = false;
      router.push("/settings/voice");
      toast("Download the voice files first.");
      return "";
    }
    if (!(await askForMicrophone())) {
      busy.current = false;
      toast("FamilyAI needs the microphone to hear you. You can allow it in the phone's settings.");
      return "";
    }
    if (cancelled.current) { // cancelled while asking for the microphone
      busy.current = false;
      return "";
    }
    Voice.stopSpeaking();
    setPartial("");
    meter.set(Array(BARS).fill(0));
    const words = Voice.addListener("onPartial", (e) => setPartial(e.text));
    const loud = Voice.addListener("onLevel", (e) => meter.set([...meter.get().slice(1), e.level]));
    const go = Voice.addListener("onReady", () => setReady(true));
    setReady(false);
    setListening(true);
    try {
      const text = (await Voice.listen()).trim();
      if (!cancelled.current && text) {
        onTextRef.current(text);
        return text;
      }
      if (!cancelled.current && !opts?.quiet) toast("Nothing was heard. Try again, a little closer to the phone.");
      return "";
    } catch (err) {
      toast((err as { message?: string }).message || "Listening didn't work. Try again.");
      return "";
    } finally {
      busy.current = false;
      words.remove();
      loud.remove();
      go.remove();
      setReady(false);
      setListening(false);
    }
  }, [meter, toast, voice.status?.ready]);

  const stop = useCallback(() => Voice?.stopListening(), []);
  const cancel = useCallback(() => {
    cancelled.current = true;
    Voice?.cancelListening();
  }, []);

  return { available: voice.available, ready: Boolean(voice.status?.ready), hearing: ready, listening, meter, partial, seconds, start, stop, cancel };
}
