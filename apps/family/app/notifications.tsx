import { useMemo, useState } from "react";
import { Linking, View } from "react-native";
import { type Href, router } from "expo-router";
import { Bell } from "lucide-react-native";
import { ActionSheet, Chips, Empty, ErrorNote, LinkButton, Meta, Row, Rows, Screen, SectionHead, Segmented, Skeleton, useToast } from "@/design/ui";
import { errorText } from "@/lib/api";
import { directionsTo } from "@/lib/directions";
import { formatDate, formatTime } from "@/lib/format";
import { useSession } from "@/lib/session";
import { usePaged } from "@/lib/usePaged";
import { Pager } from "@/design/Pager";
import { useUnread } from "@/lib/unread";
import { placeOfNotice, type Notice } from "@/lib/noticePlace";
import { DEPARTMENTS, noticeIcon } from "@/design/departments";

/** An area's name, for "Mute Finance". */
function areaName(code?: string | null) {
  return (code && DEPARTMENTS[code]?.label) || "this area";
}
import { useEvery } from "@/lib/useEvery";

type Notification = {
  /** Where it is about, for the way there. */
  metadata?: { place?: string } | null;
  id: string;
  department?: string | null;
  title: string;
  body: string;
  status: string;
  requires_acknowledgement?: boolean;
  created_at: string;
  tag?: string;
  source_object_type?: string;
  source_object_id?: string;
  /** In the grouped inbox, how many notices there are about this record (Batch 15, G2). */
  group_count?: number;
  /** How many in the group are unread: the row stays new until they all are read. */
  group_unread?: number;
  /** Emergencies and security alerts can't be muted. */
  can_mute?: boolean;
  /** Its own picture, when it isn't its department's: "briefing", "office" and so on. */
  look?: string;
  /** What it's about is hidden from them, so it opens nothing. */
  restricted?: boolean;
};

/** One record's notices, opened from a grouped row. */
type Group = { type: string; id: string; title: string };

/** What a notification is about, to filter by. */
type Tag = "all" | "family" | "private" | "approvals" | "emergencies" | "votes" | "security" | "mentions";
const TAGS: { id: Tag; label: string }[] = [
  { id: "all", label: "All" },
  { id: "family", label: "Family" },
  { id: "private", label: "Private" },
  { id: "approvals", label: "Approvals" },
  { id: "emergencies", label: "Emergencies" },
  { id: "votes", label: "Votes" },
  { id: "security", label: "Security" },
  { id: "mentions", label: "Mentions" },
];
const TAG_LABEL: Record<string, string> = Object.fromEntries(TAGS.map((t) => [t.id, t.label]));

const UNREAD = new Set(["pending", "delivered"]);

/** Read or unread, to filter by. */
type Seen = "all" | "unread" | "read";
const SEEN: { id: Seen; label: string }[] = [
  { id: "all", label: "All" },
  { id: "unread", label: "Unread" },
  { id: "read", label: "Read" },
];

function dayLabel(iso: string) {
  const date = new Date(iso);
  const today = new Date();
  const yesterday = new Date();
  yesterday.setDate(today.getDate() - 1);
  if (date.toDateString() === today.toDateString()) return "Today";
  if (date.toDateString() === yesterday.toDateString()) return "Yesterday";
  return formatDate(date, { weekday: true });
}

/** The inbox, grouped by day. Tapping one that needs it acknowledges it. Phase 1 step 4 adds tap-through. */
export default function NotificationsScreen() {
  const { call } = useSession();
  const unread = useUnread();
  const toast = useToast();
  const [tag, setTag] = useState<Tag>("all");
  const [seen, setSeen] = useState<Seen>("all");
  const [group, setGroup] = useState<Group | null>(null);
  // 10 at a time with page numbers. Notices about the same record are
  // grouped into one row (Batch 15, G2); opening the row lists that record's notices.
  const query = group
    ? `source_object_type=${encodeURIComponent(group.type)}&source_object_id=${encodeURIComponent(group.id)}`
    : ["grouped=true", tag === "all" ? "" : `tag=${tag}`, seen === "all" ? "" : `read=${seen === "read"}`].filter(Boolean).join("&");
  const list = usePaged<Notification>(`/notifications/?${query}`);
  useEvery(() => void list.reload());
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [menu, setMenu] = useState<Notification | null>(null);
  const [snoozing, setSnoozing] = useState<Notification | null>(null);

  async function act<T>(path: string, body: object | undefined, done: string, undo?: (result: T) => () => void) {
    setError(null);
    try {
      const result = await call<T>(path, { method: "POST", body: body ? JSON.stringify(body) : undefined });
      toast(done, undo ? { label: "Undo", onPress: undo(result) } : undefined);
      await list.refresh();
      unread.refresh();
    } catch (err) {
      setError(errorText(err));
    }
  }
  /** A grouped row dismisses its whole group; Undo brings back exactly those. */
  const dismiss = (n: Notification) => {
    const whole = !group && (n.group_count || 1) > 1 && Boolean(n.source_object_id);
    return act<{ ids: string[] }>(`/notifications/${n.id}/dismiss/`, whole ? { group: true } : undefined, whole ? `Dismissed ${n.group_count} updates` : "Dismissed",
      (r) => () => void act(`/notifications/${n.id}/restore/`, { ids: r.ids }, "Back in your notifications"));
  };
  const snooze = (n: Notification, until: "1h" | "tonight" | "morning", label: string) =>
    act(`/notifications/${n.id}/snooze/`, { until }, `Snoozed ${label}`);
  const mute = (n: Notification, scope: "record" | "area") =>
    act("/notifications/mutes/", { notification_id: n.id, scope },
      scope === "record" ? "Muted. Switch it back on in Me." : `${areaName(n.department)} muted. Switch it back on in Me.`);

  /** Opening a grouped row lists that record's notices, and they're all read now. */
  async function openGroup(n: Notification) {
    if (!n.source_object_type || !n.source_object_id) return;
    setError(null);
    try {
      await call("/notifications/read-all/", { method: "POST", body: JSON.stringify({ source_object_type: n.source_object_type, source_object_id: n.source_object_id }) });
      unread.refresh();
    } catch {
      // Still open the list; they can be read one by one.
    }
    setGroup({ type: n.source_object_type, id: n.source_object_id, title: n.title });
  }

  const days = useMemo(() => {
    const groups: { label: string; items: Notification[] }[] = [];
    for (const n of list.data?.results || []) {
      const label = dayLabel(n.created_at);
      const last = groups[groups.length - 1];
      if (last && last.label === label) last.items.push(n);
      else groups.push({ label, items: [n] });
    }
    return groups;
  }, [list.data]);

  /** Opening a notification marks it read (as in the console), then goes to what it's about, if they can see it. */
  async function open(n: Notification) {
    setError(null);
    try {
      // Asked each time: what it's about may have been closed to them since the list loaded.
      const now = await call<Notice>(`/notifications/${n.id}/`);
      if (UNREAD.has(n.status)) {
        list.refresh();
        unread.refresh();
      }
      const place = placeOfNotice(now);
      if (place) router.navigate(place as Href);
    } catch (err) {
      setError(errorText(err));
    }
  }

  /** Everything unread (within the tag chosen) becomes read. Ones needing acknowledgement stay. */
  async function readAll() {
    setError(null);
    try {
      const done = await call<{ marked: number; need_acknowledging: number }>("/notifications/read-all/", {
        method: "POST", body: JSON.stringify(tag === "all" ? {} : { tag }),
      });
      toast(done.marked ? `Marked ${done.marked} as read` : "Nothing unread");
      await list.refresh();
      unread.refresh();
    } catch (err) {
      setError(errorText(err));
    }
  }

  async function acknowledge(n: Notification) {
    setBusy(n.id);
    setError(null);
    try {
      await call(`/notifications/${n.id}/acknowledge/`, { method: "POST" });
      toast("Acknowledged");
      await list.refresh();
      unread.refresh();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(null);
    }
  }

  return (
    <Screen back bell={false} title="Notifications" onRefresh={() => { void list.refresh(); unread.refresh(); }} refreshing={list.refreshing}>
      {group ? (
        <View style={{ flexDirection: "row", alignItems: "center", gap: 12 }}>
          <View style={{ flex: 1 }}><Meta>Updates about {group.title}</Meta></View>
          <LinkButton label="All notifications" onPress={() => setGroup(null)} />
        </View>
      ) : (
        <>
          <Chips sections label="Show" value={tag} options={TAGS} onChange={setTag} />
          <View style={{ flexDirection: "row", alignItems: "center", gap: 12, marginTop: 8, marginBottom: 8 }}>
            <View style={{ flex: 1 }}><Segmented label="Read or unread" value={seen} options={SEEN} onChange={setSeen} /></View>
            <LinkButton label="Mark all as read" onPress={() => void readAll()} />
          </View>
          <Meta>Hold a notification to dismiss, snooze or mute it.</Meta>
        </>
      )}
      {error ? <ErrorNote message={error} /> : null}
      {!list.data ? (list.error ? <ErrorNote message={list.error} onRetry={list.refresh} /> : <Skeleton rows={4} />) : days.length ? (
        <>
        {days.map((day) => (
          <View key={day.label}>
            <SectionHead title={day.label} />
            <Rows>
              {day.items.map((n) => {
                const isUnread = UNREAD.has(n.status) || (!group && (n.group_unread || 0) > 0);
                const needsAck = Boolean(n.requires_acknowledgement) && n.status !== "acknowledged";
                const many = !group && (n.group_count || 1) > 1 && Boolean(n.source_object_id);
                return (
                  <Row
                    key={n.id}
                    icon={noticeIcon(n.look, n.department)}
                    strong={isUnread}
                    title={many ? `${n.group_count} updates · ${n.title}` : n.title}
                    meta={[n.tag ? TAG_LABEL[n.tag] : null, many ? null : n.body, formatTime(n.created_at)].filter(Boolean).join(" · ")}
                    status={needsAck ? { label: busy === n.id ? "Acknowledging…" : "Tap to acknowledge", tone: "warning" } : isUnread ? { label: "New", tone: "info" } : null}
                    onPress={busy === n.id ? undefined : () => void (needsAck ? acknowledge(n) : many ? openGroup(n) : open(n))}
                    arrow={!n.restricted}
                    onLongPress={() => setMenu(n)}
                  />
                );
              })}
            </Rows>
          </View>
        ))}
        <Pager page={list.data} onChange={list.setPage} />
        </>
      ) : (
        <Empty icon={Bell}>{group ? "No notifications about this." : seen === "unread" ? "Nothing unread." : seen === "read" ? "Nothing read yet." : tag === "all" ? "No notifications." : `No ${TAG_LABEL[tag].toLowerCase()} notifications.`}</Empty>
      )}
      <ActionSheet
        open={Boolean(menu)}
        title={menu?.title || ""}
        onClose={() => setMenu(null)}
        actions={menu ? [
          ...(menu.metadata?.place ? [{ label: "Directions", hint: menu.metadata.place, onPress: () => void Linking.openURL(directionsTo(menu.metadata?.place || "")) }] : []),
          ...(menu.requires_acknowledgement && menu.status !== "acknowledged" ? [] : [{ label: "Dismiss", onPress: () => void dismiss(menu) }]),
          ...(menu.can_mute === false || (menu.requires_acknowledgement && menu.status !== "acknowledged") ? []
            : [{ label: "Snooze", hint: "It comes back as new", onPress: () => setSnoozing(menu) }]),
          ...(menu.can_mute === false ? [] : [
            ...(menu.source_object_id ? [{ label: "Mute this", hint: "No more alerts about this record", onPress: () => void mute(menu, "record") }] : []),
            { label: `Mute ${areaName(menu.department)}`, hint: "No more alerts from this area", onPress: () => void mute(menu, "area") },
          ]),
        ] : []}
      />
      <ActionSheet
        open={Boolean(snoozing)}
        title="Snooze until"
        onClose={() => setSnoozing(null)}
        actions={snoozing ? [
          { label: "In 1 hour", onPress: () => void snooze(snoozing, "1h", "for an hour") },
          { label: "Tonight", hint: "20:00", onPress: () => void snooze(snoozing, "tonight", "until tonight") },
          { label: "Tomorrow morning", hint: "08:00", onPress: () => void snooze(snoozing, "morning", "until tomorrow morning") },
        ] : []}
      />
    </Screen>
  );
}
