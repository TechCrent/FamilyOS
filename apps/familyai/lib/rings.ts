import { useEffect } from "react";
import { AppState } from "react-native";
import { ReminderAlarm, type Ring } from "@/modules/reminder-alarm";
import type { Reminder } from "./assistant";
import { useSession } from "./session";

type Call = <T>(path: string, init?: RequestInit) => Promise<T>;

/** The reminders made in FamilyAI. */
async function wanted(call: Call): Promise<Ring[]> {
  return (await call<Reminder[]>("/assistant/reminders/"))
    .filter((r) => r.ring === "familyai" && r.status === "scheduled" && Date.parse(r.remind_at) > Date.now())
    .map((r) => ({ key: `reminder:${r.id}`, at: Date.parse(r.remind_at), text: r.text, place: r.place, link: `familyai:///proactive` }));
}

/** Set this phone to ring for exactly what should ring now. Without the internet, what was set before stays. */
export async function setRings(call: Call): Promise<void> {
  if (!ReminderAlarm) return;
  try {
    const rings = await wanted(call);
    ReminderAlarm.set(JSON.stringify(rings));
    if (rings.length) await askToShow();
  } catch {
    // Not reached: the ones already on the phone still ring, and it's asked again next time the app opens.
  }
}

/** Ringing is a notice with a sound, so the phone must let this app show notices. */
async function askToShow() {
  const Notifications = await import("expo-notifications");
  const now = await Notifications.getPermissionsAsync();
  if (!now.granted && now.canAskAgain) await Notifications.requestPermissionsAsync();
}

/** Kept right while linked: each time the app comes to the front. Unlinking silences the phone. */
export function useRingKeeper() {
  const { status, call } = useSession();
  useEffect(() => {
    if (status === "unlinked" || status === "family-signed-out" || status === "no-family-app") ReminderAlarm?.clear();
    if (status !== "ready") return;
    void setRings(call);
    const sub = AppState.addEventListener("change", (s) => { if (s === "active") void setRings(call); });
    return () => sub.remove();
  }, [status, call]);
}
