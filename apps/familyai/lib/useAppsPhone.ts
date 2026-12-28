import { useCallback, useState } from "react";
import { AppState } from "react-native";
import { useFocusEffect } from "expo-router";
import * as SecureStore from "expo-secure-store";
import { PhoneActions } from "@/modules/phone-actions";
import { runUseApps, type AgentPhone, type Memory, type Outcome, type Step } from "./useAppsRun";
import { findRoute, forgetRoute, saveRoute } from "./routesPhone";

/** Stage 7c, on the phone: the "Use other apps" switch and the apps the person turned off (kept only here).
 * `blocked` holds packages, and words typed in before each app had a switch. */
export type AppPrefs = { enabled: boolean; blocked: string[] };
const KEY = "familyai.apps.v1";
const DEFAULTS: AppPrefs = { enabled: false, blocked: [] };

export async function loadAppPrefs(): Promise<AppPrefs> {
  const raw = await SecureStore.getItemAsync(KEY).catch(() => null);
  try {
    return raw ? { ...DEFAULTS, ...(JSON.parse(raw) as Partial<AppPrefs>) } : DEFAULTS;
  } catch {
    return DEFAULTS;
  }
}

export async function clearAppPrefs() {
  await SecureStore.deleteItemAsync(KEY).catch(() => undefined);
}

export function useAppPrefs() {
  const [prefs, setState] = useState<AppPrefs | null>(null);
  const [ready, setReady] = useState(false);
  const refresh = useCallback(() => setReady(Boolean(PhoneActions?.agentReady?.())), []);
  // Again whenever the screen comes back: another screen may have changed it (the old value used to linger).
  useFocusEffect(useCallback(() => {
    void loadAppPrefs().then(setState);
    refresh();
    const sub = AppState.addEventListener("change", (s) => s === "active" && refresh());
    return () => sub.remove();
  }, [refresh]));
  const setPrefs = useCallback(async (next: AppPrefs) => {
    setState(next);
    await SecureStore.setItemAsync(KEY, JSON.stringify(next));
  }, []);
  return { prefs, setPrefs, ready };
}

/** Android's accessibility switch for FamilyAI is on (it goes off when the app is reinstalled). */
export const appsReady = () => Boolean(PhoneActions?.agentReady?.());

/** Turned off by the person: its package, or an older typed word in it. */
export const appIsOff = (pkg: string, blocked: string[]) => {
  const p = pkg.toLowerCase();
  return blocked.some((b) => b && (p === b.toLowerCase() || (!b.includes(".") && p.includes(b.toLowerCase()))));
};

export const appsAvailable = () => Boolean(PhoneActions?.agentStart);

/** Runs a confirmed task; `step` sends one step to the server. */
export async function useAppsNow(app: string, step: Step, task?: { goal?: string; kind?: string; fill?: string[] }): Promise<Outcome> {
  const P = PhoneActions;
  if (!P?.agentStart) throw new Error("This version of FamilyAI can't use other apps. Update it.");
  const prefs = await loadAppPrefs();
  if (!prefs.enabled) throw new Error("Turn on \u201cUse other apps\u201d in FamilyAI's Settings first.");
  if (!P.agentReady()) throw new Error("Turn on FamilyAI in Android's accessibility settings first (FamilyAI Settings, Use other apps).");
  const phone: AgentPhone = {
    start: (blocked) => P.agentStart(blocked),
    openApp: (a) => P.openApp(a, prefs.blocked),
    read: () => P.agentRead(),
    act: (kind, n, text, direction, final) => P.agentAct(kind, n, text, direction, final),
    ask: (q, seconds) => P.agentAsk(q, seconds),
    end: () => P.agentEnd(),
    onEvent: (fn) => {
      const sub = P.addListener("onAgent", (e) => fn(e.kind, e.why));
      return () => sub.remove();
    },
  };
  // Remembered routes need this phone to say an app's version, and the task to name its kind.
  const memory: Memory | undefined = P.appVersion && task?.kind
    ? { goal: task.goal ?? "", kind: task.kind, fill: task.fill ?? [], version: async (pkg) => P.appVersion?.(pkg) ?? "",
        find: findRoute, save: saveRoute, forget: forgetRoute }
    : undefined;
  return runUseApps(phone, step, app, prefs.blocked, memory);
}
