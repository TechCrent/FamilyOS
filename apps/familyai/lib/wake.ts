import { useCallback, useEffect, useState } from "react";
import { AppState } from "react-native";
import { useFocusEffect } from "expo-router";
import * as SecureStore from "expo-secure-store";
import { Voice, type WakeStatus } from "@/modules/voice";
import { askForNotifications } from "./statusBar";
import { askForMicrophone } from "./voice";

/** Stage 7d (ADR 0005 C30-C34): the "FamilyAI" wake word. Off until turned on; kept only on this phone. */
export type WakePrefs = { enabled: boolean; sensitivity: 0 | 1 | 2 };
const KEY = "familyai.wake.v1";
const DEFAULTS: WakePrefs = { enabled: false, sensitivity: 1 };

export async function loadWakePrefs(): Promise<WakePrefs> {
  const raw = await SecureStore.getItemAsync(KEY).catch(() => null);
  try {
    return raw ? { ...DEFAULTS, ...(JSON.parse(raw) as Partial<WakePrefs>) } : DEFAULTS;
  } catch {
    return DEFAULTS;
  }
}

export async function clearWakePrefs() {
  try {
    Voice?.wakeStop?.();
    Voice?.forgetVoice?.();
  } catch {
    // not running
  }
  await SecureStore.deleteItemAsync(KEY).catch(() => undefined);
}

export const wakeAvailable = () => Boolean(Voice?.wakeStatus);

/** Starts listening for the word if it's on; Android allows that only while FamilyAI is on screen. */
export async function keepWakeRunning() {
  if (!Voice?.wakeStatus) return;
  const prefs = await loadWakePrefs();
  const st = Voice.wakeStatus();
  if (!prefs.enabled || !st.ready || st.running) return;
  try {
    Voice.wakeStart(prefs.sensitivity);
  } catch {
    // no microphone permission: Settings shows it
  }
}

/** Mounted once: starts the wake word when FamilyAI opens or comes back, if it's on. */
export function useWakeKeeper() {
  useEffect(() => {
    void keepWakeRunning();
    const sub = AppState.addEventListener("change", (s) => s === "active" && void keepWakeRunning());
    return () => sub.remove();
  }, []);
}

export function useWake() {
  const [prefs, setState] = useState<WakePrefs | null>(null);
  const [status, setStatus] = useState<WakeStatus | null>(null);
  const [progress, setProgress] = useState<number | null>(null);
  const refresh = useCallback(() => setStatus(Voice?.wakeStatus ? Voice.wakeStatus() : null), []);
  // Again whenever the screen comes back: another screen may have changed it (the old value used to linger).
  useFocusEffect(useCallback(() => {
    const look = () => { void loadWakePrefs().then(setState); refresh(); };
    look();
    // Coming back to the app too: signing out of the family app switches the word off while this page is open.
    const sub = AppState.addEventListener("change", (s) => s === "active" && look());
    return () => sub.remove();
  }, [refresh]));

  const save = useCallback(async (next: WakePrefs) => {
    setState(next);
    await SecureStore.setItemAsync(KEY, JSON.stringify(next));
  }, []);

  /** Turns it on (downloading the small model first if needed) or off. Throws a plain message on failure. */
  const setOn = useCallback(async (on: boolean) => {
    const V = Voice;
    if (!V?.wakeStatus || !prefs) return;
    if (!on) {
      V.wakeStop();
      await save({ ...prefs, enabled: false });
      refresh();
      return;
    }
    if (!(await askForMicrophone())) throw new Error("FamilyAI needs the microphone to hear its name.");
    await askForNotifications();
    if (!V.wakeStatus().ready) {
      const sub = V.addListener("onProgress", (e) => setProgress(e.total ? e.done / e.total : 0));
      setProgress(0);
      try {
        await V.downloadWake();
      } finally {
        sub.remove();
        setProgress(null);
      }
    }
    await save({ ...prefs, enabled: true });
    V.wakeStart(prefs.sensitivity);
    setTimeout(refresh, 600);
  }, [prefs, refresh, save]);

  const setSensitivity = useCallback(async (sensitivity: 0 | 1 | 2) => {
    if (!prefs) return;
    await save({ ...prefs, sensitivity });
    if (prefs.enabled && Voice?.wakeStatus) {
      Voice.wakeStop();
      setTimeout(() => {
        try {
          Voice?.wakeStart(sensitivity);
        } catch {
          // shown on the next refresh
        }
        refresh();
      }, 800);
    }
  }, [prefs, refresh, save]);

  /** Restarts listening so a new or forgotten voice takes effect. */
  const restart = useCallback(() => {
    if (!prefs?.enabled || !Voice?.wakeStatus) return;
    Voice.wakeStop();
    setTimeout(() => {
      try {
        Voice?.wakeStart(prefs.sensitivity);
      } catch {
        // shown on the next refresh
      }
      refresh();
    }, 800);
  }, [prefs, refresh]);

  /** "Only my voice": downloads the voice check once, then records one sample; 5 samples save the voice. */
  const addSample = useCallback(async (): Promise<number> => {
    const V = Voice;
    if (!V?.addVoiceSample) return 0;
    if (!V.wakeStatus().voice_ready) {
      const sub = V.addListener("onProgress", (e) => setProgress(e.total ? e.done / e.total : 0));
      setProgress(0);
      try {
        await V.downloadVoiceCheck();
      } finally {
        sub.remove();
        setProgress(null);
      }
    }
    const count = await V.addVoiceSample();
    refresh();
    restart(); // so it listens for the new way of saying it straight away
    return count;
  }, [refresh, restart]);

  const forgetVoice = useCallback(() => {
    Voice?.forgetVoice?.();
    refresh();
    restart();
  }, [refresh, restart]);

  const setButtons = useCallback((on: boolean) => {
    Voice?.setButtons?.(on);
    refresh();
  }, [refresh]);

  return { prefs, status, progress, setOn, setSensitivity, refresh, addSample, forgetVoice, setButtons };
}
