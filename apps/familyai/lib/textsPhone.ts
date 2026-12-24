import { useCallback, useState } from "react";
import { PermissionsAndroid } from "react-native";
import { useFocusEffect } from "expo-router";
import * as SecureStore from "expo-secure-store";
import { PhoneActions } from "@/modules/phone-actions";
import { LOOK_THROUGH, MAX_DAYS, MAX_TEXTS, textsToSend, type PhoneText, type TextPrefs } from "./texts";

/** Stage 7a, on the phone: the "Read my texts" switch and blocked senders (kept only on this phone). */
const KEY = "familyai.texts.v1";
const DEFAULTS: TextPrefs = { enabled: false, blocked: [] };

export async function loadTextPrefs(): Promise<TextPrefs> {
  const raw = await SecureStore.getItemAsync(KEY).catch(() => null);
  try {
    return raw ? { ...DEFAULTS, ...(JSON.parse(raw) as Partial<TextPrefs>) } : DEFAULTS;
  } catch {
    return DEFAULTS;
  }
}

/** On unlink or sign-out: the switch goes back to off and the blocked senders are forgotten. */
export async function clearTextPrefs() {
  await SecureStore.deleteItemAsync(KEY).catch(() => undefined);
}

export function useTextPrefs() {
  const [prefs, setState] = useState<TextPrefs | null>(null);
  // Again whenever the screen comes back: another screen may have changed it (the old value used to linger).
  useFocusEffect(useCallback(() => {
    void loadTextPrefs().then(setState);
  }, []));
  const setPrefs = useCallback(async (next: TextPrefs) => {
    setState(next);
    await SecureStore.setItemAsync(KEY, JSON.stringify(next));
  }, []);
  return { prefs, setPrefs };
}

export const textsAvailable = () => Boolean(PhoneActions?.readTexts);

/** Asks Android for the SMS permission if it isn't granted yet. */
export async function allowTexts(): Promise<boolean> {
  const P = PermissionsAndroid.PERMISSIONS.READ_SMS;
  if (await PermissionsAndroid.check(P)) return true;
  const answer = await PermissionsAndroid.request(P, {
    title: "Let FamilyAI read your texts?",
    message: "Only when you ask about your texts. Codes and PINs are never sent.",
    buttonPositive: "Allow",
    buttonNegative: "Not now",
  });
  return answer === PermissionsAndroid.RESULTS.GRANTED;
}

/** The dates the AI asked for; `money`: only texts about money. */
export type TextRange = { from: string; to: string; money?: boolean };

/** This phone's own name ("Ama's test phone"), so an answer can say which phone's texts it used. */
export const phoneName = (): string => PhoneActions?.phoneName?.() ?? "";

/** The texts received between two dates (YYYY-MM-DD, whole days, this phone's time), as they may be sent;
 * throws with a plain reason if they can't be read. */
export async function textsForRange(prefs: TextPrefs, range: TextRange): Promise<{ texts: PhoneText[]; texts_range: object }> {
  const { from, to, money } = range;
  if (!PhoneActions?.readTexts) throw new Error("This version of FamilyAI can't read texts. Update it.");
  if (!(await allowTexts())) throw new Error("FamilyAI may not read your texts. Allow it in Settings, under Your texts.");
  const earliest = Date.now() - MAX_DAYS * 24 * 3600 * 1000;
  const since = Math.max(new Date(`${from}T00:00:00`).getTime(), earliest);
  const until = new Date(`${to}T23:59:59.999`).getTime();
  // Read a few more than can be sent, since codes and blocked senders are dropped first.
  const got = textsToSend(await PhoneActions.readTexts(since, until, money ? LOOK_THROUGH : MAX_TEXTS + 100), prefs.blocked, money);
  const oldest = got.texts.at(-1);
  const day = oldest && new Date(oldest.at);
  return { texts: got.texts, texts_range: { from, to, money: Boolean(money), left_out: got.leftOut, codes: got.codes,
    oldest: day ? `${day.getFullYear()}-${String(day.getMonth() + 1).padStart(2, "0")}-${String(day.getDate()).padStart(2, "0")}` : "" } };
}
