import { useMemo, useState } from "react";
import { View } from "react-native";
import { router } from "expo-router";
import { Bell } from "lucide-react-native";
import { ActionSheet, Empty, ErrorNote, LinkButton, Row, Rows, Screen, SectionHead, Segmented, Skeleton, useToast } from "@/design/ui";
import { errorText } from "@/lib/api";
import { formatDate, formatTime } from "@/lib/format";
import { useSession } from "@/lib/session";
import type { MyProfile } from "@/lib/circle";
import { placeOfNotice } from "@/lib/noticePlace";
import { useApi } from "@/lib/useApi";
import { useUnread } from "@/lib/unread";
import { useRefocus } from "@/lib/useRefocus";

type Notification = { id: string; title: string; body: string; status: string; requires_acknowledgement?: boolean; created_at: string; source_object_type?: string; source_object_id?: string; can_mute?: boolean; restricted?: boolean };

type Seen = "all" | "unread" | "read";
const SEEN: { id: Seen; label: string }[] = [
  { id: "all", label: "All" },
  { id: "unread", label: "Unread" },
  { id: "read", label: "Read" },
];
const UNREAD = new Set(["pending", "delivered"]);

function dayLabel(iso: string) {
  const date = new Date(iso);
  const today = new Date();
  const yesterday = new Date();
  yesterday.setDate(today.getDate() - 1);
  if (date.toDateString() === today.toDateString()) return "Today";
  if (date.toDateString() === yesterday.toDateString()) return "Yesterday";
  return formatDate(date, { weekday: true });
}

/** Family Circle's inbox: grouped by day, read or unread, and marked read one by one or all at once. */
export default function NotificationsScreen() {
  const { call } = useSession();
  const unread = useUnread();
  const toast = useToast();
  const [seen, setSeen] = useState<Seen>("all");
  const list = useApi<Notification[]>(`/notifications/${seen === "all" ? "" : `?read=${seen === "read"}`}`);
  // The list and the badge agree again when the app comes back to the front.
  useRefocus(() => { void list.reload(); unread.refresh(); });
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const days = useMemo(() => {
    const groups: { label: string; items: Notification[] }[] = [];
    for (const n of list.data || []) {
      const label = dayLabel(n.created_at);
      const last = groups[groups.length - 1];
      if (last && last.label === label) last.items.push(n);
      else groups.push({ label, items: [n] });
    }
    return groups;
  }, [list.data]);

  async function open(n: Notification) {
    setError(null);
    setBusy(n.id);
    try {
      if (n.requires_acknowledgement && n.status !== "acknowledged") {
        await call(`/notifications/${n.id}/acknowledge/`, { method: "POST" });
        toast("Acknowledged");
      }
      // Opening it marks it read and says what it's about; then go there.
      const detail = await call<{ source_object_type?: string; source_object_id?: string; restricted?: boolean }>(`/notifications/${n.id}/`);
      await list.refresh();
      unread.refresh();
      const profile = detail.source_object_type === "CircleProfile" ? await call<MyProfile>("/circle/me/").catch(() => null) : null;
      const place = placeOfNotice(detail, Boolean(profile?.messages));
      if (place) router.push(place as never);
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(null);
    }
  }

  // Hold a notice to snooze or mute it, as in the family app.
  const [menu, setMenu] = useState<Notification | null>(null);
  const [snoozing, setSnoozing] = useState<Notification | null>(null);
  async function act(path: string, body: unknown, done: string) {
    setError(null);
    try {
      await call(path, { method: "POST", body: JSON.stringify(body) });
      toast(done);
      await list.refresh();
      unread.refresh();
    } catch (err) {
      setError(errorText(err));
    }
  }

  async function readAll() {
    setError(null);
    try {
      const done = await call<{ marked: number; need_acknowledging: number }>("/notifications/read-all/", { method: "POST", body: "{}" });
      toast(done.marked ? `Marked ${done.marked} as read` : "Nothing unread");
      await list.refresh();
      unread.refresh();
    } catch (err) {
      setError(errorText(err));
    }
  }

  return (
    <Screen title="Notifications" bell={false} onRefresh={() => { void list.refresh(); unread.refresh(); }} refreshing={list.refreshing}>
      <View style={{ flexDirection: "row", alignItems: "center", gap: 12, marginTop: 8 }}>
        <View style={{ flex: 1 }}><Segmented label="Read or unread" value={seen} options={SEEN} onChange={setSeen} /></View>
        <LinkButton label="Mark all read" onPress={() => void readAll()} />
      </View>
      {error ? <View style={{ marginTop: 12 }}><ErrorNote message={error} /></View> : null}
      {list.loading ? <View style={{ marginTop: 16 }}><Skeleton rows={4} /></View> : list.error ? <ErrorNote message={list.error} onRetry={list.refresh} /> : days.length ? (
        days.map((day) => (
          <View key={day.label}>
            <SectionHead title={day.label} />
            <Rows>
              {day.items.map((n) => {
                const isUnread = UNREAD.has(n.status);
                const needsAck = Boolean(n.requires_acknowledgement) && n.status !== "acknowledged";
                return (
                  <Row
                    key={n.id}
                    icon={Bell}
                    strong={isUnread}
                    title={n.title}
                    meta={[n.body, formatTime(n.created_at)].filter(Boolean).join(" · ")}
                    status={needsAck ? { label: busy === n.id ? "Acknowledging…" : "Tap to acknowledge", tone: "warning" } : isUnread ? { label: "New", tone: "info" } : null}
                    onPress={() => void open(n)}
                    arrow={!n.restricted}
                    onLongPress={() => setMenu(n)}
                  />
                );
              })}
            </Rows>
          </View>
        ))
      ) : (
        <View style={{ marginTop: 16 }}>
          <Empty icon={Bell}>{seen === "unread" ? "Nothing unread." : seen === "read" ? "Nothing read yet." : "No notifications yet."}</Empty>
        </View>
      )}
      <ActionSheet
        open={Boolean(menu)}
        title={menu?.title || ""}
        onClose={() => setMenu(null)}
        actions={menu && menu.can_mute !== false && !(menu.requires_acknowledgement && menu.status !== "acknowledged") ? [
          { label: "Snooze", hint: "It comes back as new", onPress: () => setSnoozing(menu) },
          ...(menu.source_object_id ? [{ label: "Mute this", hint: "No more alerts about it", onPress: () => void act("/notifications/mutes/", { notification_id: menu.id, scope: "record" }, "Muted. Switch it back on in Me › Notifications.") }] : []),
        ] : []}
      />
      <ActionSheet
        open={Boolean(snoozing)}
        title="Snooze until"
        onClose={() => setSnoozing(null)}
        actions={snoozing ? [
          { label: "In 1 hour", onPress: () => void act(`/notifications/${snoozing.id}/snooze/`, { until: "1h" }, "Snoozed for an hour") },
          { label: "Tonight", hint: "20:00", onPress: () => void act(`/notifications/${snoozing.id}/snooze/`, { until: "tonight" }, "Snoozed until tonight") },
          { label: "Tomorrow morning", hint: "08:00", onPress: () => void act(`/notifications/${snoozing.id}/snooze/`, { until: "morning" }, "Snoozed until tomorrow morning") },
        ] : []}
      />
    </Screen>
  );
}
