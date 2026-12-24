import * as SecureStore from "expo-secure-store";

export const TOKEN = "familyai.push.v1";

/** Chats this phone's own "Your answer is ready" notice already told the person about, and when. */
export const told = new Map<string, number>();
export const rememberTold = (conversation: string) => void told.set(conversation, Date.now());

type Call = <T>(path: string, init?: RequestInit) => Promise<T>;

/** Stops the server sending notices here (unlinking, signing out). */
export async function unregisterPush(call: Call) {
  const token = await SecureStore.getItemAsync(TOKEN).catch(() => null);
  if (!token) return;
  await call("/assistant/push/", { method: "DELETE", body: JSON.stringify({ token }) }).catch(() => undefined);
  await SecureStore.deleteItemAsync(TOKEN).catch(() => undefined);
}
