import { useCallback, useState } from "react";
import { PermissionsAndroid } from "react-native";
import { useFocusEffect } from "expo-router";
import * as SecureStore from "expo-secure-store";
import { PhoneActions } from "@/modules/phone-actions";
import { callsToSend, type CallQuery, type PhoneCall } from "./calls";

/** Stage 7b, on the phone: the "Read my calls" switch (kept only on this phone, off by default). */
const KEY = "familyai.calls.v1";

export async function loadCallsOn(): Promise<boolean> {
  return (await SecureStore.getItemAsync(KEY).catch(() => null)) === "on";
}

/** On unlink or sign-out the switch goes back to off. */
export async function clearCallPrefs() {
  await SecureStore.deleteItemAsync(KEY).catch(() => undefined);
}

export function useCallsOn() {
  const [on, setState] = useState<boolean | null>(null);
  // Again whenever the screen comes back: another screen may have changed it (the old value used to linger).
  useFocusEffect(useCallback(() => {
    void loadCallsOn().then(setState);
  }, []));
  const setOn = useCallback(async (next: boolean) => {
    setState(next);
    if (next) await SecureStore.setItemAsync(KEY, "on");
    else await clearCallPrefs();
  }, []);
  return { on, setOn };
}

export const callsAvailable = () => Boolean(PhoneActions?.readCalls);

/** Asks Android for the call-log permission if it isn't granted yet. */
export async function allowCalls(): Promise<boolean> {
  const P = PermissionsAndroid.PERMISSIONS.READ_CALL_LOG;
  if (await PermissionsAndroid.check(P)) return true;
  const answer = await PermissionsAndroid.request(P, {
    title: "Let FamilyAI read your call history?",
    message: "Only when a question needs it, and only the calls that match are sent.",
    buttonPositive: "Allow",
    buttonNegative: "Not now",
  });
  return answer === PermissionsAndroid.RESULTS.GRANTED;
}

/** The calls that match what the AI asked for; throws with a plain reason if they can't be read. */
export async function callsForQuery(q: CallQuery): Promise<PhoneCall[]> {
  if (!PhoneActions?.readCalls) throw new Error("This version of FamilyAI can't read calls. Update it.");
  if (!(await allowCalls())) throw new Error("FamilyAI may not read your calls. Allow it in Settings, under Your calls.");
  const since = new Date(`${q.from}T00:00:00`).getTime();
  const until = new Date(`${q.to}T23:59:59.999`).getTime();
  return callsToSend(await PhoneActions.readCalls(since, until, 2000), q);
}
