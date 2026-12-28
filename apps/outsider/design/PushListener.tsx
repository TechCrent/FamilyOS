/**
 * Phone notices while the app is running. It shows them even with the app open, keeps this phone registered (a
 * reinstall gives it a new address), refreshes the bell, and opens the right screen when one is tapped. Nothing here
 * asks for permission: that is the switch in Me. The family app and Family Circle have the same file.
 */
import { useEffect, useRef } from "react";
import { AppState } from "react-native";
import { router, usePathname, type Href } from "expo-router";
import type { ApiFailure } from "@/lib/api";
import { makeKinds, registerPhone } from "@/lib/noticeKinds";
import { placeOfNotice, type Notice } from "@/lib/noticePlace";
import { useSession } from "@/lib/session";
import { useUnread } from "@/lib/unread";
import { useToast } from "./ui";

/** How long before a tapped notice is looked up again when the first try fails. */
const AGAIN_MS = 1500;
/** A notice waits at most this long to know whether its chat is on the screen; Android gives it 3 seconds. */
const LOOK_MS = 1500;
const wait = (ms: number) => new Promise((done) => setTimeout(done, ms));

const idIn = (data: unknown) => {
  const id = (data as { notification_id?: unknown } | null | undefined)?.notification_id;
  return typeof id === "string" ? id : null;
};

export function PushListener() {
  const { status, call } = useSession();
  const unread = useUnread();
  const toast = useToast();
  const waiting = useRef<string | null>(null);
  const now = useRef({ status, call, unread });
  now.current = { status, call, unread };
  const page = useRef("");
  page.current = usePathname();

  /** Whether the notice is about the chat on the screen: its message is already there, so nothing pops up. */
  async function readingIt(data: unknown) {
    const id = idIn(data);
    const chat = page.current.match(/^\/(?:conversation|chat)\/([^/]+)/)?.[1];
    if (!id || !chat || AppState.currentState !== "active") return false;
    try {
      const notice = await Promise.race([now.current.call<Notice>(`/notifications/${id}/`), wait(LOOK_MS).then(() => null)]);
      return notice?.source_object_type === "Conversation" && notice.source_object_id === chat;
    } catch {
      return false; // couldn't tell: better shown than missed
    }
  }

  async function openWaiting() {
    const id = waiting.current;
    if (!id || now.current.status !== "signed-in") return;
    waiting.current = null;
    // The server checks again that they may see it; the phone notice itself carried nothing but this id.
    const look = () => now.current.call<Notice>(`/notifications/${id}/`);
    try {
      let notice: Notice;
      try {
        notice = await look();
      } catch (err) {
        const { status: answer = 0 } = err as ApiFailure;
        if (answer >= 400 && answer < 500) throw err;
        await wait(AGAIN_MS); // the phone was still waking up, or the connection was slow
        notice = await look();
      }
      const place = placeOfNotice(notice);
      if (!place && notice.restricted) toast("That can't be opened any more.");
      router.navigate((place || "/notifications") as Href);
      now.current.unread.refresh();
    } catch {
      // Locked meanwhile: it opens once they're back in.
      if (now.current.status !== "signed-in") { waiting.current = id; return; }
      toast("Couldn't open that. It's in your notifications.");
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
          handleNotification: async (n) => {
            const show = !(await readingIt(n.request.content.data));
            return { shouldShowAlert: show, shouldPlaySound: show, shouldSetBadge: false };
          },
        });
        await makeKinds(Notifications);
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
        await registerPhone(call);
      } catch {
        // Tried again next time the app is opened.
      }
    })();
    return () => clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [status]);

  return null;
}
