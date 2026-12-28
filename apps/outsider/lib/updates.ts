import { useCallback, useEffect, useState } from "react";
import { AppState, PermissionsAndroid, Platform } from "react-native";
import Constants from "expo-constants";
import { AppUpdater, type UpdateState } from "@/modules/app-updater";
import { downloadRequest, errorText } from "./api";
import { mustCheckAgain, type Build } from "./updateLogic";
import { UPDATE_LINK, useUpdateAccess } from "./updatePlace";

/**
 * Updating the app from the family's own server. The person checks first; Update shows only when
 * there is a newer version. Android then asks before it installs. The three apps have the same file; what differs
 * between them is in updatePlace.ts.
 */
const NAME = Constants.expoConfig?.name || "The app";

/** From Android 13 an app must ask before it shows a notice. The download goes on whatever the answer. */
async function askForNotices() {
  if (Platform.OS !== "android" || Number(Platform.Version) < 33) return;
  await PermissionsAndroid.request(PermissionsAndroid.PERMISSIONS.POST_NOTIFICATIONS).catch(() => undefined);
}

export const updatesAvailable = () => Boolean(AppUpdater);
export const installedVersion = () => AppUpdater?.installed() || null;

/** "?abi=..." for this kind of phone (64-bit or 32-bit), so the server gives the file made for it. Nothing when the build
 *  can't say: the server then gives the 64-bit one, as it always has. */
const kind = () => {
  const abi = AppUpdater?.abi?.();
  return abi ? `abi=${encodeURIComponent(abi)}` : "";
};

type Call = <T>(path: string, init?: RequestInit) => Promise<T>;
export async function lookForUpdate(call: Call): Promise<Build | null> {
  const { update } = await call<{ update: Build | null }>(`/apps/update/?code=${AppUpdater?.installed().code || 0}&${kind()}`);
  return update;
}

export function useUpdates() {
  const { call, access } = useUpdateAccess();
  const [state, setState] = useState<UpdateState | null>(() => AppUpdater?.state() || null);
  /** undefined: not checked yet on this visit. */
  const [found, setFound] = useState<Build | null | undefined>(undefined);
  const [checking, setChecking] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [allowed, setAllowed] = useState(() => AppUpdater?.canInstall() ?? false);

  useEffect(() => {
    const sub = AppUpdater?.addListener("change", (next) => {
      setState(next);
      if (next.phase === "failed" && mustCheckAgain(next.why)) setFound(undefined);
    });
    // Back from Android's own page, or from its installer.
    const front = AppState.addEventListener("change", (s) => { if (s === "active") setAllowed(AppUpdater?.canInstall() ?? false); });
    return () => { sub?.remove(); front.remove(); };
  }, []);

  const check = useCallback(async () => {
    setChecking(true);
    setError(null);
    try {
      setFound(await lookForUpdate(call));
    } catch (err) {
      setError(errorText(err));
    } finally {
      setChecking(false);
    }
  }, [call]);

  const update = useCallback(async () => {
    if (!found || !AppUpdater) return;
    setError(null);
    await askForNotices();
    try {
      const { token, familyGroupId } = access();
      const { url, headers } = await downloadRequest(`/apps/update/file/?${kind()}`, token, familyGroupId);
      AppUpdater.start(url, headers, found.size, found.sha256, `${NAME} ${found.version}`, UPDATE_LINK);
    } catch (err) {
      setError(errorText(err));
    }
  }, [access, found]);

  const install = useCallback(() => {
    if (AppUpdater && !AppUpdater.install()) setError("The file isn't there any more. Check for updates again.");
  }, []);

  return { state, found, checking, error, allowed, check, update, install,
    cancel: () => AppUpdater?.cancel(), allow: () => AppUpdater?.allowInstalls() };
}
