/**
 * The kinds of notice this app sets up on Android, each with its own sound and its own switch in the phone's settings
 *, and registering this phone for them. The server only uses a kind once the app says it made it:
 * CHANNEL_SET goes up whenever this list changes (backend notifications/channels.py); 2 also says lock-screen words are
 * safe to send. Android never lets a kind's sound be changed, so a new sound needs a new id. The family app and Family Circle have the same file.
 */
import { Linking, Platform } from "react-native";

export const CHANNEL_SET = 2;
const BRAND = "#52B788";
const KINDS = [
  { id: "familyos-messages", name: "Messages", sound: "familyos_message.wav" },
  { id: "familyos-tasks", name: "Tasks", sound: "familyos_task.wav" },
  { id: "familyos-calendar", name: "Calendar and reminders", sound: "familyos_calendar.wav" },
  { id: "familyos-security", name: "Security", sound: "familyos_security.wav" },
  { id: "familyos-updates", name: "App updates", sound: "familyos_notice.wav" },
  { id: "familyos-notices", name: "Everything else", sound: "familyos_notice.wav" },
];

type Call = <T>(path: string, init?: RequestInit) => Promise<T>;
type Notifications = typeof import("expo-notifications");

export async function makeKinds(Notifications: Notifications) {
  if (Platform.OS !== "android") return;
  for (const { id, name, sound } of KINDS) {
    await Notifications.setNotificationChannelAsync(id, {
      name, sound, importance: Notifications.AndroidImportance.HIGH, lightColor: BRAND, vibrationPattern: [0, 120, 80, 120],
    });
  }
}

const listeners = new Set<() => void>();
/** Told when notices are switched on, so an offer to do it can leave the screen. */
export function onNoticesOn(tell: () => void): () => void {
  listeners.add(tell);
  return () => { listeners.delete(tell); };
}

/** This phone's address for notices, kept right on the server. Asks for nothing: the phone must already allow notices. */
export async function registerPhone(call: Call) {
  const Notifications = await import("expo-notifications");
  await makeKinds(Notifications);
  const { data: token } = await Notifications.getExpoPushTokenAsync();
  await call("/notifications/contacts/", { method: "POST", body: JSON.stringify({ kind: "push", token, channel_set: CHANNEL_SET }) });
  // The one kind there was before 0.18.0: nothing is sent to it any more.
  if (Platform.OS === "android") await Notifications.deleteNotificationChannelAsync("default").catch(() => undefined);
}

export async function noticesAllowed(): Promise<boolean> {
  const Notifications = await import("expo-notifications");
  return (await Notifications.getPermissionsAsync()).granted;
}

/** Notices are on by default: only the phone's own question is left, asked without the person looking for a switch.
 *  Refused before for good: nothing happens, and Home still offers it. */
export async function askPhoneForNotices(call: Call): Promise<void> {
  const Notifications = await import("expo-notifications");
  const now = await Notifications.getPermissionsAsync();
  if (!now.granted) {
    if (!now.canAskAgain) return;
    await makeKinds(Notifications); // Android 13 only asks once the app has a kind to ask about
    if (!(await Notifications.requestPermissionsAsync()).granted) return;
  }
  await registerPhone(call);
  listeners.forEach((tell) => tell());
}

/** Android's question, then this phone registered and the person's switch on. Refused before, Android asks no more: its
 *  own page for the app opens instead. */
export async function turnNoticesOn(call: Call): Promise<"on" | "refused" | "settings"> {
  const Notifications = await import("expo-notifications");
  await makeKinds(Notifications); // Android 13 only asks once the app has a kind to ask about
  const asked = await Notifications.requestPermissionsAsync();
  if (!asked.granted) {
    if (asked.canAskAgain) return "refused";
    await Linking.openSettings();
    return "settings";
  }
  await registerPhone(call);
  await call("/notifications/preferences/", { method: "PATCH", body: JSON.stringify({ channels_enabled: { push: true } }) });
  listeners.forEach((tell) => tell());
  return "on";
}
