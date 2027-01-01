// The page a person was on, written down as they leave the app, so it opens there again if Android closes it meanwhile
//. Only the page's address, encrypted, for 15 minutes; gone on sign-out and once they are back.
// The family app and Family Circle have the same file. In a browser the address bar already does this.
import { useEffect } from "react";
import { AppState, Platform } from "react-native";
import * as SecureStore from "expo-secure-store";
import { keepPlace, leaving, readWritten } from "./comeBack";

const KEY = "fos.comeBack.v1";
const MAX_LENGTH = 1500; // SecureStore holds about 2,000 characters
const ON_WEB = Platform.OS === "web";

/** One at a time, in order: leaving and coming straight back must not end with the older one. */
let last: Promise<unknown> = Promise.resolve();
const inTurn = (work: () => Promise<void>) => (last = last.then(work).catch(() => undefined)); // worst case they land on Home

export const dropPlace = () => (ON_WEB ? Promise.resolve() : inTurn(() => SecureStore.deleteItemAsync(KEY)));

/** At launch, before the first screen. Used once, so a page that can't open never opens again and again. */
export async function recallPlace(user: string): Promise<void> {
  if (ON_WEB) return;
  await inTurn(async () => {
    const raw = await SecureStore.getItemAsync(KEY);
    if (raw === null) return;
    await SecureStore.deleteItemAsync(KEY);
    keepPlace(readWritten(raw, user));
  });
}

/** `status` is the session's: nothing is written for someone signed out. */
export function useComeBackKeeper(status: string, user: string | undefined): void {
  useEffect(() => {
    if (ON_WEB || !user || status === "signed-out") return;
    const sub = AppState.addEventListener("change", (state) => {
      if (state === "background") {
        const place = leaving();
        const text = place && JSON.stringify({ user, place, at: Date.now() });
        if (text && text.length < MAX_LENGTH) void inTurn(() => SecureStore.setItemAsync(KEY, text));
        else if (status !== "loading") void dropPlace();
      } else if (state === "active" && status !== "loading") void dropPlace();
    });
    return () => sub.remove();
  }, [status, user]);
}
