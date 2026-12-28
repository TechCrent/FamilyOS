/** Where the signed-in session is kept between launches. On a phone: its secure storage. In a browser: sessionStore.web.ts. */
import * as SecureStore from "expo-secure-store";
import { parseStoredSession, type Session } from "./sessionData";

const STORE_KEY = "fos.session.v1";

export async function readSession(): Promise<Session | null> {
  return parseStoredSession(await SecureStore.getItemAsync(STORE_KEY).catch(() => null));
}

export async function writeSession(session: Session): Promise<void> {
  await SecureStore.setItemAsync(STORE_KEY, JSON.stringify({ version: 1, ...session }));
}

export async function clearSession(): Promise<void> {
  await SecureStore.deleteItemAsync(STORE_KEY).catch(() => undefined);
}
