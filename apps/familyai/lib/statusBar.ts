import { useCallback, useEffect, useState } from "react";
import { AppState, PermissionsAndroid, Platform } from "react-native";
import * as SecureStore from "expo-secure-store";
import { Voice } from "@/modules/voice";

/** FamilyAI in the notification bar: always there unless this is switched off. */
const KEY = "familyai.statusBar.v1";
const ASKED = "familyai.statusBar.asked.v1";

export const statusBarAvailable = () => Boolean(Voice?.statusKeep);

const isOn = async () => (await SecureStore.getItemAsync(KEY).catch(() => null)) !== "off";

/** Android asks once whether FamilyAI may show notifications; without that nothing here can appear. */
export async function askForNotifications(): Promise<boolean> {
  if (Platform.OS !== "android" || Number(Platform.Version) < 33) return true;
  const got = await PermissionsAndroid.request("android.permission.POST_NOTIFICATIONS" as never).catch(() => "denied");
  return got === PermissionsAndroid.RESULTS.GRANTED;
}

/** Mounted once. `ready`: linked and open. `gone`: unlinked or signed out, so it leaves the bar. */
export function useStatusBarKeeper(ready: boolean, gone: boolean) {
  useEffect(() => {
    if (gone) Voice?.statusKeep?.(false);
  }, [gone]);
  useEffect(() => {
    if (!ready || !statusBarAvailable()) return;
    const keep = async () => Voice?.statusKeep?.(await isOn());
    void (async () => {
      if (!(await SecureStore.getItemAsync(ASKED).catch(() => null))) {
        await SecureStore.setItemAsync(ASKED, "yes").catch(() => undefined);
        await askForNotifications();
      }
      await keep();
    })();
    const sub = AppState.addEventListener("change", (s) => { if (s === "active") void keep(); });
    return () => sub.remove();
  }, [ready]);
}

export function useStatusBar() {
  const [on, setOn] = useState<boolean | null>(null);
  useEffect(() => { void isOn().then(setOn); }, []);
  const turn = useCallback(async (next: boolean) => {
    setOn(next);
    await SecureStore.setItemAsync(KEY, next ? "on" : "off");
    if (next) await askForNotifications();
    Voice?.statusKeep?.(next);
  }, []);
  return { on, turn };
}
