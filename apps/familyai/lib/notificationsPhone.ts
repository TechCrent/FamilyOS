import { useCallback, useState } from "react";
import { AppState } from "react-native";
import { useFocusEffect } from "expo-router";
import { PhoneActions } from "@/modules/phone-actions";
import { appIsChosen, notificationsToSend, suggestedApps, type NotificationQuery, type PhoneApp } from "./notifications";

/** Stage 7a, part 2, on the phone: the "Read my notifications" switch and the apps chosen. Android keeps them beside
 * the service that reads notifications (NotificationStore.kt), so there is one copy; they never leave this phone. */
export const notificationsAvailable = () => Boolean(PhoneActions?.notificationPrefs);

export const notificationsOn = () => notificationsAvailable() && PhoneActions!.notificationPrefs().enabled;

/** On unlink or sign-out: off, and everything kept is deleted. */
export async function clearNotificationPrefs() {
  await PhoneActions?.clearNotifications?.().catch(() => undefined);
}

export function useNotificationPrefs() {
  const [prefs, setState] = useState<{ enabled: boolean; apps: string[] } | null>(null);
  const [access, setAccess] = useState(false);
  const [installed, setInstalled] = useState<PhoneApp[] | null>(null);
  const refresh = useCallback(() => {
    if (!notificationsAvailable()) return;
    const p = PhoneActions!.notificationPrefs();
    setState({ enabled: p.enabled, apps: p.apps });
    setAccess(PhoneActions!.notificationAccess());
  }, []);
  // Again when the screen or the app comes back: Android's own switch may have changed meanwhile.
  useFocusEffect(useCallback(() => {
    refresh();
    const sub = AppState.addEventListener("change", (s) => s === "active" && refresh());
    return () => sub.remove();
  }, [refresh]));
  const loadApps = useCallback(async () => {
    const list = await PhoneActions!.appsForNotifications();
    setInstalled(list);
    return list;
  }, []);
  const save = useCallback(async (enabled: boolean, apps: string[]) => {
    setState({ enabled, apps });
    await PhoneActions!.setNotificationPrefs(enabled, apps);
  }, []);
  /** The first time, the useful apps are ticked; after that, the person's own choice stands. */
  const turn = useCallback(async (on: boolean) => {
    const now = PhoneActions!.notificationPrefs();
    await save(on, on && !now.chosen ? suggestedApps(installed || await loadApps()) : now.apps);
  }, [installed, loadApps, save]);
  return { prefs, access, installed, loadApps, save, turn };
}

/** The notifications that match what the AI asked for; throws with a plain reason if they can't be read. */
export async function notificationsForQuery(q: NotificationQuery) {
  const P = PhoneActions;
  if (!P?.readNotifications) throw new Error("This version of FamilyAI can't read notifications. Update it.");
  if (!P.notificationAccess()) throw new Error("FamilyAI may not read your notifications. Allow it in Settings, under Your notifications.");
  const picked = new Set(P.notificationPrefs().apps);
  const chosen = q.app ? (await P.appsForNotifications()).filter((a) => picked.has(a.pkg)) : [];
  return { found: notificationsToSend(await P.readNotifications(), q), query: { ...q, chosen: appIsChosen(q.app, chosen) } };
}
