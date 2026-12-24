import { useCallback, useEffect, useRef, useState } from "react";
import { AppState, BackHandler, Keyboard } from "react-native";
import { useFocusEffect } from "expo-router";
import type { Listening } from "@/design/TalkButton";
import { LIVE_IDLE_MS } from "@/design/live";
import { Voice } from "@/modules/voice";
import { isPaused } from "./paused";
import { greetAloud, LIVE_GREET_AFTER_MS, liveGreetingWords } from "./greet";
import { askForMicrophone, useVoice } from "./voice";

/** Captions stay on or off until FamilyAI is closed. */
let captionsPref = true;

export type Live = ReturnType<typeof useLive>;

/**
 * Live talk in the full app: listen, answer aloud, listen again, until End, Back, leaving the
 * screen, or a minute with nothing said or tapped. The floating panel runs its own, since it can also shrink to an
 * orb over other apps. `ask` gets a check for whether to read its answer aloud, asked once the answer is there.
 */
export function useLive(listen: Listening, ask: (text: string, aloud: () => boolean) => Promise<unknown>, stopSpeaking: () => void, name = "") {
  const { prefs } = useVoice();
  const [greeting, setGreeting] = useState(false);
  const [on, setOn] = useState(false);
  const [muted, setMuted] = useState(false);
  const [quiet, setQuiet] = useState(false); // FamilyAI's own voice off: its answers only show
  const [captions, setCaptions] = useState(captionsPref);
  const [askStill, setAskStill] = useState(0); // "Are you still using Live?", keyed per showing
  const session = useRef(0); // 0 when Live is off; an older loop stops when it sees another number
  const count = useRef(0);
  const mutedRef = useRef(false);
  const quietRef = useRef(false);
  const lastActive = useRef(0);
  // The loop outlives many renders: always use the newest of these.
  const now = useRef({ listen, ask, stopSpeaking, name, prefs, heard: false });
  now.current = { listen, ask, stopSpeaking, name, prefs, heard: Boolean(listen.partial.trim()) };

  const end = useCallback(() => {
    if (!session.current) return;
    session.current = 0;
    mutedRef.current = false;
    quietRef.current = false;
    setOn(false);
    setMuted(false);
    setQuiet(false);
    now.current.listen.cancel();
    now.current.stopSpeaking();
  }, []);

  const start = useCallback(async () => {
    if (session.current) return;
    if (isPaused()) return void now.current.listen.start(); // says it is paused
    if (!now.current.listen.ready) return void now.current.listen.start(); // says what's missing
    const mine = ++count.current;
    session.current = mine;
    if (!(await askForMicrophone())) {
      session.current = 0;
      return void now.current.listen.start();
    }
    if (session.current !== mine) return;
    Keyboard.dismiss();
    now.current.listen.cancel();
    setAskStill(0);
    setOn(true);
    lastActive.current = Date.now();
    let greeted = false;
    while (session.current === mine) {
      if (isPaused()) { // switched off while Live was on: it ends instead of asking again and again
        end();
        return;
      }
      if (Date.now() - lastActive.current >= LIVE_IDLE_MS) {
        end();
        setAskStill(Date.now());
        return;
      }
      if (mutedRef.current) {
        await new Promise((r) => setTimeout(r, 200)); // stays open, hears nothing
        continue;
      }
      const began = Date.now();
      // Nothing said as Live starts: it greets by name, once, then listens.
      const hush = greeted ? undefined : setTimeout(() => {
        if (!now.current.heard) now.current.listen.cancel();
      }, LIVE_GREET_AFTER_MS);
      const text = await now.current.listen.start({ quiet: true });
      clearTimeout(hush);
      if (session.current !== mine) return;
      if (mutedRef.current) continue;
      if (!greeted) {
        greeted = true;
        if (!text && !quietRef.current) {
          setGreeting(true);
          await greetAloud(liveGreetingWords(now.current.name), now.current.prefs, () => session.current !== mine || quietRef.current);
          setGreeting(false);
          lastActive.current = Date.now();
          continue;
        }
      }
      if (!text) {
        // The microphone wasn't free yet (it answers at once): wait a moment before asking again.
        if (Date.now() - began < 500) await new Promise((r) => setTimeout(r, 400));
        continue;
      }
      lastActive.current = Date.now();
      await now.current.ask(text, () => session.current === mine && !quietRef.current);
      lastActive.current = Date.now();
    }
  }, [end]);

  const toggleMute = useCallback(() => {
    lastActive.current = Date.now();
    mutedRef.current = !mutedRef.current;
    setMuted(mutedRef.current);
    if (mutedRef.current) now.current.listen.cancel();
  }, []);
  const toggleQuiet = useCallback(() => {
    lastActive.current = Date.now();
    quietRef.current = !quietRef.current;
    setQuiet(quietRef.current);
    if (quietRef.current) now.current.stopSpeaking();
  }, []);
  const toggleCaptions = useCallback(() => {
    lastActive.current = Date.now();
    captionsPref = !captionsPref;
    setCaptions(captionsPref);
  }, []);
  const dismiss = useCallback(() => setAskStill(0), []);

  useFocusEffect(useCallback(() => end, [end])); // another screen opened
  useEffect(() => {
    if (!on) return;
    Voice?.bargeIn?.(true); // talking over FamilyAI stops it, and it listens
    const back = BackHandler.addEventListener("hardwareBackPress", () => {
      end();
      return true;
    });
    const away = AppState.addEventListener("change", (state) => {
      if (state === "background") end();
    });
    return () => {
      Voice?.bargeIn?.(false);
      back.remove();
      away.remove();
    };
  }, [end, on]);

  return { on, greeting, active: () => session.current !== 0, start, end, muted, toggleMute, quiet, toggleQuiet, captions, toggleCaptions, askStill, dismiss };
}
