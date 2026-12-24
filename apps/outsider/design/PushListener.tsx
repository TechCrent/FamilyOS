/**
 * Phone notices while the app is running. It shows them even with the app open, keeps this phone registered (a
 * reinstall gives it a new address), refreshes the bell, and opens the right screen when one is tapped. Nothing here
 * asks for permission: that is the switch in Me. The family app and Family Circle have the same file.
 */
import { useEffect, useRef } from "react";
import { Platform } from "react-native";
import { router, type Href } from "expo-router";
import { placeOfNotice, type Notice } from "@/lib/noticePlace";
import { useSession } from "@/lib/session";
import { useUnread } from "@/lib/unread";

const idIn = (data: unknown) => {
  const id = (data as { notification_id?: unknown } | null | undefined)?.notification_id;
  return typeof id === "string" ? id : null;
};

export function PushListener() {
  const { status, call } = useSession();
  const unread = useUnread();
  const waiting = useRef<string | null>(null);
  const now = useRef({ status, call, unread });
  now.current = { status, call, unread };

  async function openWaiting() {
    const id = waiting.current;
    if (!id || now.current.status !== "signed-in") return;
    waiting.current = null;
    try {
      // The server checks again that they may see it; the phone notice itself carried nothing but this id.
      const place = placeOfNotice(await now.current.call<Notice>(`/notifications/${id}/`));
      router.navigate((place || "/notifications") as Href);
      now.current.unread.refresh();
    } catch {
      router.navigate("/notifications" as Href);
    }
  }

  useEffect(() => {
    let live = true;
    const stop: (() => void)[] = [];
    void (async () => {
      try {
        const Notifications = await import("expo-notifications");
        if (!live) return;
        Notifications.setNotificationHandler({
          handleNotification: async () => ({ shouldShowAlert: true, shouldPlaySound: true, shouldSetBadge: false }),
        });
        if (Platform.OS === "android") {
          await Notifications.setNotificationChannelAsync("default", { name: "Notices", importance: Notifications.AndroidImportance.HIGH });
        }
        const opened = (data: unknown) => {
          const id = idIn(data);
          if (!id) return;
          waiting.current = id;
          void Notifications.clearLastNotificationResponseAsync().catch(() => undefined);
          void openWaiting();
        };
        const tap = Notifications.addNotificationResponseReceivedListener((r) => opened(r.notification.request.content.data));
        const came = Notifications.addNotificationReceivedListener(() => now.current.unread.refresh());
        stop.push(() => tap.remove(), () => came.remove());
        if (!live) return stop.forEach((f) => f());
        // The tap that started the app.
        const first = await Notifications.getLastNotificationResponseAsync();
        if (live && first) opened(first.notification.request.content.data);
      } catch {
        // This phone has no push set-up: notices wait in the app.
      }
    })();
    return () => { live = false; stop.forEach((f) => f()); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    if (status !== "signed-in") {
      if (status === "signed-out") waiting.current = null;
      return;
    }
    // After the gate has put them on Home.
    const timer = setTimeout(() => void openWaiting(), 300);
    void (async () => {
      try {
        const mine = await call<{ channels_enabled: { push: boolean } }>("/notifications/contacts/");
        if (!mine.channels_enabled.push) return;
        const Notifications = await import("expo-notifications");
        if (!(await Notifications.getPermissionsAsync()).granted) return;
        const { data: token } = await Notifications.getExpoPushTokenAsync();
        await call("/notifications/contacts/", { method: "POST", body: JSON.stringify({ kind: "push", token }) });
      } catch {
        // Tried again next time the app is opened.
      }
    })();
    return () => clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [status]);

  return null;
}
