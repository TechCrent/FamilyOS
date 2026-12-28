import { useEffect, useRef } from "react";
import { Platform } from "react-native";
import { router, type Href } from "expo-router";
import * as SecureStore from "expo-secure-store";
import Constants from "expo-constants";
import { chatHref, conversationOf, isUpdate, pageOf, showPush } from "./pushLogic";
import { told, TOKEN } from "./pushStore";
import { useSession } from "./session";

/**
 * FamilyAI's own phone notices (answers that are ready, briefings, reminders), sent by the server to this app
 * rather than to the family app. It stays quietly off on a build with no Firebase file or EAS project: Android then
 * has nowhere to get an address from, and every step here just ends. The notices FamilyAI makes on the phone
 * itself carry on regardless.
 */
/** Goes up whenever the kinds made below change: the server uses them only once told (notifications/channels.py). */
const CHANNEL_SET = 1;

/** Mounted once. `ready`: linked and open. */
export function usePushKeeper(ready: boolean) {
  const { call } = useSession();
  const live = useRef({ call });
  live.current = { call };
  const waiting = useRef<unknown>(null);

  async function openWaiting() {
    const data = waiting.current;
    if (data === null || !ready) return;
    waiting.current = null;
    if (isUpdate(data)) return router.navigate("/settings/update?check=1" as Href);
    const page = pageOf(data);
    if (page) return router.navigate(page as Href);
    let chat = conversationOf(data);
    if (!chat) {
      // The notice carries only its own id: the chat is whatever answer is waiting.
      try {
        const now = await live.current.call<{ job: { conversation?: string } | null }>("/assistant/jobs/current/");
        chat = conversationOf({ conversation: now.job?.conversation });
      } catch {
        chat = null;
      }
    }
    router.navigate(chatHref(chat) as Href);
  }

  useEffect(() => {
    let alive = true;
    const stop: (() => void)[] = [];
    void (async () => {
      try {
        const Notifications = await import("expo-notifications");
        if (!alive) return;
        Notifications.setNotificationHandler({
          handleNotification: async (n) => {
            const show = showPush(n.request.content.data, told, Date.now());
            return { shouldShowAlert: show, shouldPlaySound: show, shouldSetBadge: false };
          },
        });
        if (Platform.OS === "android") {
          const importance = Notifications.AndroidImportance.HIGH;
          await Notifications.setNotificationChannelAsync("familyos-answers", { name: "Answers and reminders", sound: "familyos_answer.wav", importance });
          await Notifications.setNotificationChannelAsync("familyos-updates", { name: "App updates", sound: "familyos_notice.wav", importance });
        }
        const opened = (data: unknown) => {
          waiting.current = data ?? {};
          void Notifications.clearLastNotificationResponseAsync().catch(() => undefined);
          void openWaiting();
        };
        const tap = Notifications.addNotificationResponseReceivedListener((r) => opened(r.notification.request.content.data));
        // A notice that came while this phone's own had already told them: take it away again.
        const came = Notifications.addNotificationReceivedListener((n) => {
          if (!showPush(n.request.content.data, told, Date.now())) void Notifications.dismissNotificationAsync(n.request.identifier).catch(() => undefined);
        });
        stop.push(() => tap.remove(), () => came.remove());
        if (!alive) return stop.forEach((f) => f());
        const first = await Notifications.getLastNotificationResponseAsync();
        if (alive && first) opened(first.notification.request.content.data);
      } catch {
        // No push set-up in this build.
      }
    })();
    return () => { alive = false; stop.forEach((f) => f()); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ready]);

  useEffect(() => {
    if (!ready) return;
    const timer = setTimeout(() => void openWaiting(), 300);
    void (async () => {
      try {
        const projectId = (Constants.expoConfig?.extra as { eas?: { projectId?: string } } | undefined)?.eas?.projectId;
        if (!projectId) return; // no EAS project: push is off in this build
        const Notifications = await import("expo-notifications");
        // Asking for permission is the notification bar's job (lib/statusBar.ts); this only follows what was answered.
        if (!(await Notifications.getPermissionsAsync()).granted) return;
        const { data: token } = await Notifications.getExpoPushTokenAsync({ projectId });
        await live.current.call("/assistant/push/", { method: "POST", body: JSON.stringify({ token, label: "FamilyAI", channel_set: CHANNEL_SET }) });
        // The one kind there was before 0.18.0: nothing is sent to it any more.
        if (Platform.OS === "android") await Notifications.deleteNotificationChannelAsync("familyai-push").catch(() => undefined);
        await SecureStore.setItemAsync(TOKEN, token).catch(() => undefined);
      } catch {
        // Tried again next time FamilyAI opens.
      }
    })();
    return () => clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ready]);
}
