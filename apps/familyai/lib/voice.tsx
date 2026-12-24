import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { PermissionsAndroid } from "react-native";
import * as SecureStore from "expo-secure-store";
import { blocksOf, plainOf } from "./answerFormat";
import { Voice, type VoiceStatus } from "@/modules/voice";
import { speechText } from "./speech";
import { sayTable } from "./tableSpeech";
import type { AnswerPart, AssistantMessage } from "./assistant";

/** Voice settings and the voice files' state, shared by Home and Settings (stage 3E). Kept on this phone only. */
export type VoicePrefs = { speak: boolean; voice: number; speed: number };

const KEY = "familyai.voice";
const DEFAULTS: VoicePrefs = { speak: true, voice: 0, speed: 1 };

export const VOICE_CHOICES = [
  { id: "0", label: "Voice 1 (male)" }, { id: "1", label: "Voice 1 (female)" },
  { id: "2", label: "Voice 2 (male)" }, { id: "3", label: "Voice 2 (female)" },
  { id: "4", label: "Voice 3 (male)" }, { id: "5", label: "Voice 3 (female)" },
  { id: "6", label: "Voice 4 (male)" }, { id: "7", label: "Voice 4 (female)" },
];

export const SPEEDS = [
  { id: "0.85", label: "Slower" }, { id: "1", label: "Normal" }, { id: "1.15", label: "Faster" },
] as const;

type Ctx = {
  available: boolean; // this build has the voice module
  status: VoiceStatus | null;
  prefs: VoicePrefs;
  setPrefs: (next: Partial<VoicePrefs>) => void;
  progress: number | null; // 0..1 while downloading
  download: () => Promise<void>;
  cancelDownload: () => void;
  deleteFiles: () => Promise<void>;
  refresh: () => void;
};

const VoiceContext = createContext<Ctx | null>(null);

export function VoiceProvider({ children }: { children: ReactNode }) {
  const [status, setStatus] = useState<VoiceStatus | null>(() => Voice?.status() ?? null);
  const [prefs, setPrefsState] = useState<VoicePrefs>(DEFAULTS);
  const [progress, setProgress] = useState<number | null>(null);

  useEffect(() => {
    void SecureStore.getItemAsync(KEY).then((raw) => {
      if (!raw) return;
      try {
        setPrefsState({ ...DEFAULTS, ...(JSON.parse(raw) as Partial<VoicePrefs>) });
      } catch {
        // Unreadable settings: keep the defaults.
      }
    });
  }, []);

  const refresh = useCallback(() => setStatus(Voice?.status() ?? null), []);

  const setPrefs = useCallback((next: Partial<VoicePrefs>) => {
    setPrefsState((p) => {
      const merged = { ...p, ...next };
      void SecureStore.setItemAsync(KEY, JSON.stringify(merged));
      return merged;
    });
  }, []);

  const download = useCallback(async () => {
    if (!Voice) return;
    setProgress(0);
    const sub = Voice.addListener("onProgress", (e) => setProgress(e.total ? e.done / e.total : 0));
    try {
      await Voice.download();
    } finally {
      sub.remove();
      setProgress(null);
      refresh();
    }
  }, [refresh]);

  const deleteFiles = useCallback(async () => {
    if (!Voice) return;
    await Voice.deleteFiles();
    refresh();
  }, [refresh]);

  const value = useMemo<Ctx>(() => ({
    available: Boolean(Voice), status, prefs, setPrefs, progress, download,
    cancelDownload: () => Voice?.cancelDownload(), deleteFiles, refresh,
  }), [status, prefs, setPrefs, progress, download, deleteFiles, refresh]);

  return <VoiceContext.Provider value={value}>{children}</VoiceContext.Provider>;
}

export function useVoice(): Ctx {
  const ctx = useContext(VoiceContext);
  if (!ctx) throw new Error("useVoice outside VoiceProvider");
  return ctx;
}

/** Asked the first time push-to-talk is used. */
export async function askForMicrophone(): Promise<boolean> {
  const has = await PermissionsAndroid.check(PermissionsAndroid.PERMISSIONS.RECORD_AUDIO);
  if (has) return true;
  const got = await PermissionsAndroid.request(PermissionsAndroid.PERMISSIONS.RECORD_AUDIO);
  return got === PermissionsAndroid.RESULTS.GRANTED;
}

/** A part as it's said: its words, and a table the way a person would read it out. */
export function saidOf(p: AnswerPart): string {
  let read = p.read;
  return p.text.trim() ? blocksOf(p.text).flatMap((b) => {
    if (b.kind !== "table") return [plainOf(b.text)];
    const said = sayTable(b, read);
    read = null; // it goes with the first table
    return said;
  }).join("\n") : "";
}

/** What is read aloud: the answer's own words, without source lists or labels. */
export function spokenText(m: AssistantMessage): string {
  const parts = m.parts.map(saidOf).filter(Boolean);
  if (m.offer) parts.push(m.offer);
  const cards = (m.cards || []).filter((c) => !c.easy).length;
  if (cards) parts.push(cards === 1 ? "There's a card for you to check." : `There are ${cards} cards for you to check.`);
  return speechText(parts.join("\n"));
}

export function megabytes(bytes: number): string {
  return `${Math.round(bytes / 1_000_000)} MB`;
}
