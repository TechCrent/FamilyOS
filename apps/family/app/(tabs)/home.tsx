import { useCallback, useMemo, useState } from "react";
import { Text, useWindowDimensions, View } from "react-native";
import { router } from "expo-router";
import { Activity, CalendarDays, ListTodo, MessageSquare, Stamp } from "lucide-react-native";
import { Empty, ErrorNote, Hero, RADIUS, NotificationBell, OfflineNote, Row, Rows, Screen, SectionHead, Skeleton, Title } from "@/design/ui";
import { FONT } from "@/design/fonts";
import { Appear, Tap } from "@/design/Motion";
import { DateTile } from "@/design/DateTile";
import { departmentIcon } from "@/design/departments";
import { lastLine, type Conversation } from "@/lib/messaging";
import { useTheme } from "@/design/theme";
import { useSession } from "@/lib/session";
import { correctionStatus, type ActivityItem } from "@/lib/activity";
import { useApi } from "@/lib/useApi";
import { useRefocus } from "@/lib/useRefocus";
import { useUnread } from "@/lib/unread";
import { PinnedOnHome, RecentOnHome } from "@/design/PinnedOnHome";
import { formatDue, formatRelative, formatTime, labelFor, statusTone, toDateParam } from "@/lib/format";
import { useWide } from "@/design/Split";
import { QuickActions } from "@/design/QuickActions";
import { NoticesOnHome } from "@/design/NoticesOnHome";
import { EmergencyPanel } from "@/design/EmergencyPanel";
import { ReportsOnHome, SuggestionsOnHome, taskStatus } from "@/design/HomeExtras";

type Member = { username?: string | null; display_name: string };
type Approval = { id: string; title: string; status: string; requester: string; created_at: string };
type Task = { id: string; title: string; status: string; due_date: string | null; overdue?: boolean };
type CalEvent = { id: string; title?: string; starts_at: string; occurrence_start?: string | null; all_day: boolean; busy_only: boolean };

const OPEN_TASKS = "assigned,accepted,in_progress,on_hold,blocked,rejected";

function inDays(offset: number) {
  const date = new Date();
  date.setDate(date.getDate() + offset);
  return toDateParam(date);
}

function greeting(now = new Date()) {
  const hour = now.getHours();
  return hour < 12 ? "Good morning" : hour < 18 ? "Good afternoon" : "Good evening";
}

function plural(n: number, one: string, many = `${one}s`) {
  return `${n} ${n === 1 ? one : many}`;
}

/** One figure under the green card. Opens the place that holds it. At large text sizes the two sit
 * one above the other, so no word is broken (Batch 13.1). */
function Figure({ icon: I, value, label, note, onPress, loading, unknown, index }: { icon: typeof ListTodo; value: number; label: string; note?: string | null; onPress: () => void; loading?: boolean; unknown?: boolean; index: number }) {
  const { colors } = useTheme();
  // "Unknown" when the figure couldn't load (e.g. offline): a dash, never a misleading 0.
  const missing = Boolean(loading || unknown);
  return (
    <Appear index={index} style={{ flex: 1 }}>
      <Tap
        accessibilityRole="button"
        accessibilityLabel={missing ? `${label}, ${unknown ? "not known offline" : "loading"}` : [`${value} ${label}`, note].filter(Boolean).join(", ")}
        onPress={onPress}
        style={{ flexGrow: 1, backgroundColor: colors.surface, borderRadius: RADIUS, padding: 14, minHeight: 108, borderWidth: 1, borderColor: colors.bg === "#090909" ? colors.surface : colors.border }}
      >
        <I size={19} color={colors["text-secondary"]} strokeWidth={1.75} />
        <Text allowFontScaling={false} style={{ color: colors.text, fontFamily: FONT.serif, fontSize: 26, lineHeight: 31, marginTop: 10 }}>{missing ? "–" : value}</Text>
        <Text style={{ color: colors["text-muted"], fontFamily: FONT.body, fontSize: 13, lineHeight: 18 }}>{label}</Text>
        {note && !missing ? <Text style={{ color: colors.danger, fontFamily: FONT.strong, fontSize: 12, marginTop: 2 }}>{note}</Text> : null}
      </Tap>
    </Appear>
  );
}

/** The morning briefing: what needs this person, then what is coming, then what happened. */
export default function HomeScreen() {
  const { session } = useSession();
  const { colors } = useTheme();
  // Large text (130% and up): the figures stack rather than squeeze side by side.
  const stacked = useWindowDimensions().fontScale >= 1.3;
  const unread = useUnread();
  const members = useApi<Member[]>("/families/members/?with_generation=false");
  const approvals = useApi<Approval[]>("/approvals/queue/");
  const tasks = useApi<Task[]>(`/tasks/?mine=1&status=${OPEN_TASKS}`, { offline: true });
  const week = useMemo(() => `/calendar/events/?from=${inDays(0)}&to=${inDays(7)}`, []);
  const events = useApi<CalEvent[]>(week, { offline: true });
  const conversations = useApi<Conversation[]>("/messages/conversations/");
  const activity = useApi<ActivityItem[]>("/activity/feed/");

  const all = [members, approvals, tasks, events, conversations, activity];
  // Pull to refresh also brings pins and recently opened up to date.
  const [navKey, setNavKey] = useState(0);
  const refreshing = all.some((s) => s.refreshing);
  const refresh = useCallback(() => {
    unread.refresh();
    setNavKey((k) => k + 1);
    for (const s of [members, approvals, tasks, events, conversations, activity]) void s.refresh();
  }, [unread, members, approvals, tasks, events, conversations, activity]);

  // Back from a task, a decision or a thread: bring the briefing up to date quietly.
  useRefocus(() => {
    unread.refresh();
    for (const s of [approvals, tasks, events, conversations, activity]) void s.reload();
  });

  const nameOf = useMemo(() => {
    const names = new Map((members.data || []).filter((m) => m.username).map((m) => [m.username as string, m.display_name]));
    return (username?: string | null) => (username ? names.get(username) || username : "");
  }, [members.data]);
  // Your own name from the session, which never depends on the family list being open to you.
  // Kept in the phone's offline copy too, so the greeting keeps your name offline.
  const me = useApi<{ display_name?: string }>("/auth/session/", { offline: true });
  const firstName = (me.data?.display_name || (members.data ? nameOf(session?.username) : "")).split(" ")[0];

  const myTasks = useMemo(
    () =>
      [...(tasks.data || [])].sort((a, b) => {
        if (Boolean(a.overdue) !== Boolean(b.overdue)) return a.overdue ? -1 : 1;
        return (a.due_date || "9999").localeCompare(b.due_date || "9999");
      }),
    [tasks.data],
  );
  const waiting = approvals.data || [];
  const unreadThreads = (conversations.data || []).filter((c) => c.unread > 0);
  const unreadMessages = unreadThreads.reduce((n, c) => n + c.unread, 0);
  const coming = events.data || [];
  const overdue = myTasks.filter((t) => t.overdue).length;

  const today = new Date().toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "long" });

  const header = (
    <View style={{ flexDirection: "row", alignItems: "flex-start", justifyContent: "space-between", marginTop: 4 }}>
      <View style={{ flexShrink: 1, paddingTop: 6 }}>
        <Text style={{ color: colors["text-muted"], fontFamily: FONT.strong, fontSize: 13 }}>{today}</Text>
        <View style={{ marginTop: 2 }}>
          <Title size={26}>{firstName ? `${greeting()}, ${firstName}` : greeting()}</Title>
        </View>
      </View>
      <View style={{ marginRight: -12 }}>
        <NotificationBell />
      </View>
    </View>
  );

  const wide = useWide();
  const quickBlock = <QuickActions />;
  const emergencyBlock = <EmergencyPanel refreshKey={navKey} />;
  const pinnedBlock = (
    <PinnedOnHome refreshKey={navKey} />
  );
  const decisionsBlock = (
    approvals.forbidden || (!approvals.loading && !waiting.length && !approvals.error) ? null : (
        <>
          <SectionHead title="Decisions waiting" aside={waiting.length || undefined} action={waiting.length > 5 ? { label: "See all", onPress: () => router.push("/approvals") } : undefined} />
          {approvals.loading ? <Skeleton rows={2} /> : approvals.error ? <ErrorNote message={approvals.error} onRetry={approvals.refresh} /> : (
            <Rows>
              {waiting.slice(0, 5).map((a) => (
                <Row key={a.id} icon={Stamp} title={a.title} meta={`From ${nameOf(a.requester)} · ${formatRelative(a.created_at)}`} status={{ label: labelFor(a.status), tone: statusTone(a.status) }} onPress={() => router.push({ pathname: "/approval/[id]", params: { id: a.id } })} />
              ))}
            </Rows>
          )}
        </>
      )
  );
  const tasksBlock = (
    tasks.forbidden ? null : (
        <>
          <SectionHead title="Your tasks" aside={myTasks.length || undefined} action={myTasks.length > 4 ? { label: "See all", onPress: () => router.navigate("/tasks") } : undefined} />
          {tasks.loading ? <Skeleton rows={3} /> : tasks.error ? <ErrorNote message={tasks.error} onRetry={tasks.refresh} /> : myTasks.length ? (
            <Rows>
              {myTasks.slice(0, 4).map((t) => (
                <Row
                  key={t.id}
                  icon={ListTodo}
                  title={t.title}
                  meta={t.due_date ? formatDue(t.due_date) : "No due date"}
                  metaDanger={Boolean(t.overdue)}
                  status={taskStatus(t, colors)}
                  onPress={() => router.push({ pathname: "/task/[id]", params: { id: t.id } })}
                />
              ))}
            </Rows>
          ) : <Empty icon={ListTodo}>No open tasks for you.</Empty>}
        </>
      )
  );
  const weekBlock = (
    events.forbidden ? null : (
        <>
          <SectionHead title="This week" aside={coming.length || undefined} action={{ label: "Calendar", onPress: () => router.push("/calendar") }} />
          {events.loading ? <Skeleton rows={2} /> : events.error ? <ErrorNote message={events.error} onRetry={events.refresh} /> : coming.length ? (
            <Rows>
              {coming.slice(0, 5).map((e) => {
                const start = e.occurrence_start || e.starts_at;
                const day = new Date(start).toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short" });
                return (
                  <Row
                    key={`${e.id}-${start}`}
                    leading={<DateTile at={start} />}
                    title={e.busy_only ? "Busy" : e.title || "Untitled event"}
                    meta={`${day} · ${e.all_day ? "All day" : formatTime(start)}`}
                    onPress={e.busy_only ? undefined : () => router.push({ pathname: "/event/[id]", params: { id: e.id, at: start } })}
                  />
                );
              })}
            </Rows>
          ) : <Empty icon={CalendarDays}>Nothing on the calendar this week.</Empty>}
        </>
      )
  );
  const unreadBlock = (
    conversations.forbidden || (!conversations.loading && !conversations.error && !unreadThreads.length) ? null : (
        <>
          <SectionHead title="Unread messages" aside={unreadMessages || undefined} />
          {conversations.loading ? <Skeleton rows={1} /> : conversations.error ? <ErrorNote message={conversations.error} onRetry={conversations.refresh} /> : (
            <Rows>
              {unreadThreads.slice(0, 4).map((c) => (
                <Row
                  key={c.id}
                  icon={MessageSquare}
                  title={c.title}
                  meta={lastLine(c, nameOf, session?.username)}
                  badge={c.unread}
                  accessibilityLabel={`${c.title}, ${plural(c.unread, "unread message")}`}
                  onPress={() => router.push({ pathname: "/conversation/[id]", params: { id: c.id, title: c.title } })}
                />
              ))}
            </Rows>
          )}
        </>
      )
  );
  const recentBlock = (
    <RecentOnHome refreshKey={navKey} />
  );
  const suggestionsBlock = <SuggestionsOnHome refreshKey={navKey} />;
  const reportsBlock = <ReportsOnHome refreshKey={navKey} />;
  const activityBlock = (
    activity.forbidden ? null : (
        <>
          <SectionHead title="Recently in the family" action={{ label: "See all", onPress: () => router.push("/activity") }} />
          {activity.loading ? <Skeleton rows={3} /> : activity.error ? <ErrorNote message={activity.error} onRetry={activity.refresh} /> : (activity.data || []).length ? (
            <Rows>
              {(activity.data || []).slice(0, 5).map((item) => (
                <Row
                  key={item.id}
                  icon={departmentIcon(item.department)}
                  strong={false}
                  title={item.summary || item.title}
                  meta={[nameOf(item.actor || item.actor_username), formatRelative(item.occurred_at)].filter(Boolean).join(" · ")}
                  status={correctionStatus(item)}
                />
              ))}
            </Rows>
          ) : <Empty icon={Activity}>No recent activity.</Empty>}
        </>
      )
  );

  return (
    <Screen header={header} onRefresh={refresh} refreshing={refreshing}>
      {/* What to do next in green, then the figures (direction B). */}
      <View style={{ marginTop: 14, gap: 10 }}>
        {waiting.length ? (
          <Hero overline="Next up" title={waiting.length === 1 ? "1 decision is waiting for you" : `${waiting.length} decisions are waiting for you`} detail={waiting[0].title} button="Review now"
            onPress={() => (waiting.length === 1 ? router.push({ pathname: "/approval/[id]", params: { id: waiting[0].id } }) : router.push("/approvals"))} />
        ) : overdue ? (
          <Hero overline="Next up" title={`${plural(overdue, "task")} overdue`} detail={myTasks[0]?.title} button={overdue === 1 ? "Open it" : "See your tasks"}
            onPress={() => (overdue === 1 ? router.push({ pathname: "/task/[id]", params: { id: myTasks[0].id } }) : router.navigate("/tasks"))} />
        ) : null}
        <View style={{ flexDirection: stacked ? "column" : "row", gap: 10 }}>
          <Figure index={1} icon={ListTodo} value={myTasks.length} label={myTasks.length === 1 ? "open task" : "open tasks"} note={waiting.length && overdue ? `${overdue} overdue` : null} loading={tasks.loading} unknown={!tasks.data && !!tasks.error} onPress={() => router.navigate("/tasks")} />
          <Figure index={2} icon={MessageSquare} value={unreadMessages} label={unreadMessages === 1 ? "unread message" : "unread messages"} loading={conversations.loading} unknown={!conversations.data && !!conversations.error} onPress={() => router.navigate("/messages")} />
        </View>
        <NoticesOnHome />
      </View>

      <OfflineNote at={tasks.offlineAt || events.offlineAt} />
      {wide ? (
        // Tablets (Batch 13.3): what needs you on the left, what's going on in the family on the right.
        <View style={{ flexDirection: "row", gap: 32, alignItems: "flex-start" }}>
          <View style={{ flex: 1 }}>{emergencyBlock}{suggestionsBlock}{decisionsBlock}{tasksBlock}{weekBlock}</View>
          <View style={{ flex: 1 }}>{quickBlock}{pinnedBlock}{reportsBlock}{unreadBlock}{recentBlock}{activityBlock}</View>
        </View>
      ) : (
        <>{emergencyBlock}{suggestionsBlock}{pinnedBlock}{decisionsBlock}{quickBlock}{tasksBlock}{weekBlock}{reportsBlock}{unreadBlock}{recentBlock}{activityBlock}</>
      )}
    </Screen>
  );
}
