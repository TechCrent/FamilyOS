import { useEffect } from "react";
import { AppState } from "react-native";
import { ReminderAlarm, type Ring } from "@/modules/reminder-alarm";
import type { Reminder } from "./assistant";
import { useSession } from "./session";

type Call = <T>(path: string, init?: RequestInit) => Promise<T>;

/** When a reminder rings: once, or for a repeating one its coming times (up to 14), so it keeps ringing when the app isn't opened. */
export function reminderTimes(r: Reminder): number[] {
  return (r.repeat && r.next_times?.length ? r.next_times : [r.remind_at]).map((t) => Date.parse(t));
}

/** Reminders made in this app or the console, and the events and tasks switched on here. FamilyAI rings for its own. */
async function wanted(call: Call): Promise<Ring[]> {
  const [reminders, own] = await Promise.all([
    call<Reminder[]>("/assistant/reminders/"),
    call<{ type: "Event" | "Task"; id: string; at: string; text: string; place: string }[]>("/notifications/rings/"),
  ]);
  return [
    ...reminders.filter((r) => r.ring === "family" && (r.status === "scheduled" || r.repeat)).flatMap((r) => reminderTimes(r).map((at) => ({
      key: r.repeat ? `reminder:${r.id}:${at}` : `reminder:${r.id}`, at, text: r.text, place: r.place, link: `familyos:///assistant-proactive?reminder=${r.id}` }))),
    ...own.map((o) => ({
      key: `${o.type}:${o.id}:${o.at}`, at: Date.parse(o.at), text: o.text, place: o.place,
      link: o.type === "Event" ? `familyos:///event/${o.id}?at=${encodeURIComponent(o.at)}` : `familyos:///task/${o.id}` })),
  ].filter((r) => r.at > Date.now());
}

/** Set this phone to ring for exactly what should ring now. Without the internet, what was set before stays. */
export async function setRings(call: Call): Promise<void> {
  if (!ReminderAlarm) return;
  try {
    const rings = await wanted(call);
    ReminderAlarm.set(JSON.stringify(rings));
  } catch {
    // Not reached: the ones already on the phone still ring, and it's asked again next time the app opens.
  }
}

/** Kept right while signed in: each time the app comes to the front. Signing out silences the phone. */
export function useRingKeeper() {
  const { status, call } = useSession();
  useEffect(() => {
    if (status === "signed-out") ReminderAlarm?.clear();
    if (status !== "signed-in") return;
    void setRings(call);
    const sub = AppState.addEventListener("change", (s) => { if (s === "active") void setRings(call); });
    return () => sub.remove();
  }, [status, call]);
}
