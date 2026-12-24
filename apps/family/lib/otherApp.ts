// The family app and Family Circle never run on the same phone: while the other one is
// installed, this app shows only a notice. Android lets us see the other app because the manifest names it
// (plugins/withOtherApp.js).
import { useEffect, useState } from "react";
import { AppState, Linking, Platform } from "react-native";

export const OTHER_APP = { name: "Family Circle", pkg: "com.familyos.outsider", scheme: "familyos-outsider" };

export async function otherAppInstalled(): Promise<boolean> {
  if (Platform.OS !== "android") return false;
  try {
    return await Linking.canOpenURL(`${OTHER_APP.scheme}://`);
  } catch {
    return false;
  }
}

/** null until the first check; checked again each time the app comes back to the front. */
export function useOtherAppInstalled(): boolean | null {
  const [installed, setInstalled] = useState<boolean | null>(null);
  useEffect(() => {
    let live = true;
    const check = () => void otherAppInstalled().then((v) => { if (live) setInstalled(v); });
    check();
    const sub = AppState.addEventListener("change", (s) => { if (s === "active") check(); });
    return () => {
      live = false;
      sub.remove();
    };
  }, []);
  return installed;
}

/** The other app's App info page, where Android's Uninstall button is. */
export async function openOtherAppInfo(): Promise<void> {
  const IntentLauncher = await import("expo-intent-launcher");
  await IntentLauncher.startActivityAsync(IntentLauncher.ActivityAction.APPLICATION_DETAILS_SETTINGS, { data: `package:${OTHER_APP.pkg}` });
}
