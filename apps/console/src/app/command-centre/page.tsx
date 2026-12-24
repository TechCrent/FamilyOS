"use client";

import { correctionStatus, type ActivityItem } from "@/components/ActivityFeed";
import { Status } from "@/components/ui/Status";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { DEPARTMENT_LABELS, DEPARTMENT_ROUTES } from "@/components/shell/navigation";
import { Button } from "@/components/ui/Button";
import { ErrorText } from "@/components/ui/ErrorText";
import { ForYou, YourReports } from "@/components/HomeExtras";
import { CountUp } from "@/components/ui/CountUp";
import { Part, Split } from "@/components/ui/Split";
import { LoadState } from "@/components/ui/LoadState";
import { useMembers } from "@/components/ui/PersonPicker";
import { ArrowRight } from "lucide-react";
import { RecordList, type RecordItem } from "@/components/ui/RecordList";
import { api, apiPost, errorMessage, isForbidden } from "@/lib/useApi";
import { getFamilyGroupId, getUsername } from "@/lib/session";
import { formatDue, formatRelative, formatTime, labelFor, toDateParam } from "@/lib/format";

type Overview = {
  hierarchy: {
    family: { name: string };
    active_member_count?: number;
  };
};

type WidgetData = { label: string; value: number | null; source: string };

type Dashboard = {
  id: string;
  title: string;
  is_default: boolean;
  widgets: { id: string; widget: { code: string; title: string; department: string } }[];
};

type Notification = { id: string; title: string; body: string; status: string; requires_acknowledgement?: boolean };
type Approval = { id: string; title: string; status: string; requester: string; department?: string };
type Task = { id: string; title: string; status: string; due_date: string | null; overdue?: boolean };
type CalEvent = { id: string; title?: string; starts_at: string; all_day: boolean; busy_only: boolean; occurrence_start?: string | null };
type Conversation = { id: string; title: string; unread: number };

type Briefing = {
  overview: Overview | null;
  notices: Notification[];
  approvals: Approval[];
  tasks: Task[];
  events: CalEvent[];
  eventCap: boolean;
  conversations: Conversation[];
  activity: ActivityItem[];
  boards: Dashboard[];
  emergencies: Emergency[];
  /** Phones waiting for the console to approve them. */
  phones: WaitingPhone[];
  /** Sections that failed for a reason other than permission. */
  failed: string[];
};

function inDays(offset: number) {
  const date = new Date();
  date.setDate(date.getDate() + offset);
  return toDateParam(date);
}

/** Load one section. A refusal hides the section (D.2); any other failure is reported. */
async function section<T>(name: string, path: string, fallback: T, failed: string[]): Promise<T> {
  try {
    return await api<T>(path);
  } catch (failure) {
    if (!isForbidden(failure)) failed.push(name);
    return fallback;
  }
}

type WaitingPhone = { id: string; person: string; label: string; since: string };
type PhonesAnswer = { people: { name: string; devices: { id: string; device_label: string; status: string; created_at: string }[] }[] };

type Emergency = { id: string; reference: string; kind: string; priority: string; status: string; acknowledged_by: string | null };
const OPEN_EMERGENCY = ["reported", "acknowledged", "responding", "stabilised", "recovery"];

/** Every Home section, in the D.2 order. Pure: no component state. */
async function loadBriefing(): Promise<Briefing> {
  const failed: string[] = [];
  const [overview, notes, approvals, tasks, events, conversations, activity, boards, emergencies, phones] = await Promise.all([
    section<Overview | null>("family", "/dashboards/family-overview/", null, failed),
    section<Notification[]>("notifications", "/notifications/?unread=true", [], failed),
    section<Approval[]>("approvals", "/approvals/queue/", [], failed),
    // The administrator view: the whole family's overdue tasks, not "mine".
    section<Task[]>("tasks", "/tasks/?overdue=1", [], failed),
    section<CalEvent[]>("calendar", `/calendar/events/?from=${inDays(0)}&to=${inDays(7)}`, [], failed),
    section<Conversation[]>("messages", "/messages/conversations/", [], failed),
    section<ActivityItem[]>("activity", "/activity/feed/", [], failed),
    section<Dashboard[]>("boards", "/dashboards/", [], failed),
    section<{ incidents: Emergency[] } | null>("emergencies", "/welfare/incidents/", null, failed),
    section<PhonesAnswer | null>("phones", "/auth/console/devices/", null, failed),
  ]);
  const sortedTasks = [...tasks].sort((a, b) => {
    if (Boolean(a.overdue) !== Boolean(b.overdue)) return a.overdue ? -1 : 1;
    return (a.due_date || "9999").localeCompare(b.due_date || "9999");
  });
  return {
    overview,
    notices: notes.filter((item) => item.requires_acknowledgement && item.status !== "acknowledged"),
    approvals,
    tasks: sortedTasks.slice(0, 5),
    events: events.slice(0, 6),
    eventCap: events.length === 1000,
    conversations: conversations.filter((c) => c.unread > 0),
    activity: activity.slice(0, 6),
    emergencies: (emergencies?.incidents || []).filter((e) => OPEN_EMERGENCY.includes(e.status)),
    phones: (phones?.people || []).flatMap((person) => person.devices.filter((d) => d.status === "pending")
      .map((d) => ({ id: d.id, person: person.name, label: d.device_label, since: d.created_at }))),
    boards,
    failed,
  };
}

/** The owning department in words. D01 is Home itself, so it adds nothing. */
function departmentName(code?: string | null) {
  if (!code || code === "D01") return null;
  return DEPARTMENT_LABELS[code] || null;
}

export default function CommandCentrePage() {
  const router = useRouter();
  const [loading, setLoading] = useState(true);
  const [data, setData] = useState<Briefing | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [selected, setSelected] = useState<Dashboard | null>(null);
  const [widgetData, setWidgetData] = useState<Record<string, WidgetData>>({});
  const [creating, setCreating] = useState(false);
  const { members } = useMembers();
  const me = getUsername();
  const firstName = members.find((m) => m.username && m.username === me)?.display_name.split(" ")[0] || null;

  const reload = useCallback(async () => {
    const briefing = await loadBriefing();
    setData(briefing);
    setLoading(false);
  }, []);

  useEffect(() => {
    let live = true;
    loadBriefing().then((briefing) => {
      if (!live) return;
      setData(briefing);
      setLoading(false);
    });
    return () => {
      live = false;
    };
  }, []);

  async function openBoard(id: string) {
    setError(null);
    try {
      const board = await api<Dashboard>(`/dashboards/${id}/`);
      setSelected(board);
      const entries = await Promise.all(
        (board.widgets || []).map(async (placement) => {
          try {
            const payload = await api<{ data: WidgetData }>(`/dashboards/${board.id}/widgets/${placement.id}/data/`);
            return [placement.id, payload.data] as const;
          } catch {
            return [placement.id, { label: "Unavailable", value: null, source: "" }] as const;
          }
        }),
      );
      setWidgetData(Object.fromEntries(entries));
    } catch (failure) {
      setError(errorMessage(failure));
    }
  }

  async function createPersonalDashboard() {
    setCreating(true);
    setError(null);
    try {
      const created = await apiPost<Dashboard>("/dashboards/templates/", {
        template_code: "personal_overview",
        is_default: true,
        family_group_id: getFamilyGroupId(),
      });
      await reload();
      await openBoard(created.id);
    } catch (failure) {
      setError(errorMessage(failure));
    } finally {
      setCreating(false);
    }
  }

  const unreadTotal = data?.conversations.reduce((sum, c) => sum + c.unread, 0) || 0;
  const family = data?.overview?.hierarchy;
  const nothingWaiting =
    data && !data.notices.length && !data.approvals.length && !data.phones.length && !data.tasks.length && !data.events.length && !unreadTotal;
  const overdue = data?.tasks.filter((t) => t.overdue).length || 0;

  const go = (href: string) => router.push(href);

  const waiting = data ? data.notices.length + data.approvals.length + data.phones.length + data.emergencies.length : 0;
  // The green card: the first thing that needs an answer, emergencies before anything else.
  const next = !data ? null
    : data.emergencies.length ? { title: `${plural(data.emergencies.length, "emergency is", "emergencies are")} open`, detail: data.emergencies.slice(0, 3).map((e) => `${labelFor(e.kind)} ${e.reference}`).join(", "), href: "/command-centre/welfare" }
      : data.approvals.length ? { title: `${plural(data.approvals.length, "decision is", "decisions are")} waiting for you`, detail: data.approvals.slice(0, 3).map((a) => a.title).join(", "), href: "/command-centre/approvals" }
        : data.phones.length ? { title: `${plural(data.phones.length, "phone is", "phones are")} waiting for approval`, detail: data.phones.slice(0, 3).map((ph) => ph.person).join(", "), href: "/command-centre/security" }
          : data.notices.length ? { title: `${plural(data.notices.length, "notice needs", "notices need")} acknowledging`, detail: data.notices.slice(0, 3).map((n) => n.title).join(", "), href: "/command-centre/notifications" }
            : null;
  const figures = data ? [
    { label: data.approvals.length === 1 ? "Decision waiting" : "Decisions waiting", value: data.approvals.length, href: "/command-centre/approvals" },
    { label: overdue === 1 ? "Overdue task" : "Overdue tasks", value: overdue, href: "/command-centre/tasks" },
    { label: unreadTotal === 1 ? "Unread message" : "Unread messages", value: unreadTotal, href: "/command-centre/messages" },
    { label: data.events.length === 1 ? "Event this week" : "Events this week", value: data.events.length, href: "/command-centre/calendar" },
  ] : [];

  return (
    <div className="home">
      <header className="home-head">
        <p className="home-date">{todayLine()}</p>
        <h1 className="page-title home-greeting">{greeting()}{firstName ? `, ${firstName}` : ""}</h1>
        {data ? (
          <p className="home-summary">
            {summarise({
              notices: data.notices.length,
              approvals: data.approvals.length,
              phones: data.phones.length,
              overdue,
              tasks: data.tasks.length,
              unread: unreadTotal,
              events: data.events.length,
            })}
          </p>
        ) : null}
        {family ? (
          <p className="home-family">
            {family.family.name}
            {family.active_member_count !== undefined ? ` · ${family.active_member_count} active members` : ""}
          </p>
        ) : null}
      </header>

      {loading && !data ? <LoadState label="Loading your briefing" /> : null}
      {error ? <ErrorText>{error}</ErrorText> : null}
      {data?.failed.length ? (
        <p className="ui-error" role="alert">
          Some sections could not load ({data.failed.join(", ")}).{" "}
          <button type="button" className="link" onClick={() => { setLoading(true); void reload(); }}>Try again</button>
        </p>
      ) : null}

      {data ? (
        <Split label="Home" kind="pill" param="tab">
          <Part label="Needs you" count={waiting || undefined}>
            <div className="home-stack">
              {next ? (
                <section className="home-hero" aria-label="Next up">
                  <div>
                    <p className="home-hero-kicker">Next up</p>
                    <h2>{next.title}</h2>
                    {next.detail ? <p>{next.detail}</p> : null}
                  </div>
                  <button type="button" className="ui-btn" onClick={() => go(next.href)}>Review now</button>
                </section>
              ) : null}
              <div className="stat-grid">
                {figures.map((f) => (
                  <button key={f.label} type="button" className="stat-card" onClick={() => go(f.href)}>
                    <strong><CountUp value={f.value} /></strong>
                    <span>{f.label}</span>
                  </button>
                ))}
              </div>
              <ForYou />
              <div className="card-pair">
            {data.notices.length ? (
              <section className="card">
                <SectionHead title="Needs acknowledgement" count={data.notices.length} href="/command-centre/notifications" linkLabel="Notifications" />
                <RecordList
                  items={data.notices.map((n) => ({ id: n.id, title: n.title, facts: [n.body], flag: { label: "Acknowledge", tone: "warning" } }))}
                  onOpen={() => go("/command-centre/notifications")}
                  empty=""
                />
              </section>
            ) : null}

            {data.approvals.length ? (
              <section className="card">
                <SectionHead title="Waiting for your decision" count={data.approvals.length} href="/command-centre/approvals" linkLabel="All approvals" />
                <RecordList
                  items={data.approvals.slice(0, 5).map((a) => ({
                    id: a.id,
                    title: a.title,
                    facts: [`Requested by ${a.requester}`, departmentName(a.department)],
                    status: a.status,
                  }))}
                  onOpen={(id) => go(`/command-centre/approvals?id=${id}`)}
                  empty=""
                />
              </section>
            ) : null}

            {data.phones.length ? (
              <section className="card">
                <SectionHead title="Phones waiting for approval" count={data.phones.length} href="/command-centre/security" linkLabel="Devices" />
                <RecordList
                  items={data.phones.slice(0, 5).map((ph): RecordItem => ({
                    id: ph.id,
                    title: `${ph.person}'s new phone`,
                    facts: [ph.label, `Signed in ${formatRelative(ph.since)}`],
                    flag: { label: "Approve", tone: "warning" },
                  }))}
                  onOpen={() => go("/command-centre/security")}
                  empty=""
                />
              </section>
            ) : null}

            {data.emergencies.length ? (
              <section className="card">
                <SectionHead title="Open emergencies" count={data.emergencies.length} href="/command-centre/welfare" linkLabel="Welfare" />
                <RecordList
                  items={data.emergencies.map((e): RecordItem => ({
                    id: e.id,
                    title: `${labelFor(e.kind)} · ${e.reference}`,
                    facts: [labelFor(e.priority), e.acknowledged_by ? "Acknowledged" : "Nobody has acknowledged it"],
                    status: e.status,
                    flag: e.acknowledged_by ? null : { label: "Unanswered", tone: "danger" },
                  }))}
                  onOpen={() => go("/command-centre/welfare")}
                  empty=""
                />
              </section>
            ) : null}

            {data.tasks.length ? (
              <section className="card">
                <SectionHead title="Overdue family tasks" count={data.tasks.length} href="/command-centre/tasks" linkLabel="All tasks" />
                <RecordList
                  items={data.tasks.map((t): RecordItem => ({
                    id: t.id,
                    title: t.title,
                    facts: [t.due_date ? formatDue(t.due_date) : "No due date"],
                    status: t.status,
                    flag: t.overdue ? { label: "Overdue", tone: "danger" } : null,
                  }))}
                  onOpen={(id) => go(`/command-centre/tasks?id=${id}`)}
                  empty=""
                />
              </section>
            ) : null}

            {unreadTotal ? (
              <section className="card">
                <SectionHead title="Unread messages" count={unreadTotal} href="/command-centre/messages" linkLabel="Messages" />
                <RecordList
                  items={data.conversations.slice(0, 5).map((c) => ({ id: c.id, title: c.title || "Conversation", aside: `${c.unread} unread` }))}
                  onOpen={(id) => go(`/command-centre/messages?id=${id}`)}
                  empty=""
                />
              </section>
            ) : null}
              </div>
            {nothingWaiting ? <p className="empty-line">Nothing is waiting for you right now.</p> : null}
            </div>
          </Part>
          <Part label="Boards">
            <section className="card home-boards">
              <div className="section-head">
                <h2>Your boards</h2>
                <div className="board-actions">
                  <Button type="button" variant="secondary" size="small" disabled={creating} onClick={() => void createPersonalDashboard()}>
                    {creating ? "Creating" : "Create a personal board"}
                  </Button>
                  <Link href="/command-centre/boards" className="ui-btn secondary small">Arrange and share</Link>
                </div>
              </div>
              <p className="muted small section-lead">Private to you unless you share one. Each figure counts only what the person looking may see.</p>
              <RecordList
                items={data.boards.map((b) => ({ id: b.id, title: b.title, aside: b.is_default ? "Default" : undefined }))}
                selectedId={selected?.id}
                onOpen={(id) => void openBoard(id)}
                empty="No personal boards yet."
              />
              {selected ? (
                <div className="board-figures">
                  <h3>{selected.title}</h3>
                  <dl>
                    {(selected.widgets || []).map((placement) => (
                      <div key={placement.id}>
                        <dt>{placement.widget.title}</dt>
                        <dd>
                          <span className="board-value num">{widgetData[placement.id]?.value ?? "-"}</span>
                          <span className="muted small">{labelFor(widgetData[placement.id]?.label)}</span>
                        </dd>
                      </div>
                    ))}
                  </dl>
                </div>
              ) : null}
            </section>
          </Part>
          <Part label="This week">
            <div className="home-stack">
            <section className="card">
              <SectionHead title="This week" href="/command-centre/calendar" linkLabel="Calendar" />
              {data.events.length ? (
                <ol className="agenda-list">
                  {data.events.map((e) => {
                    const key = `${e.id}|${e.occurrence_start || ""}`;
                    const when = eventParts(e);
                    const query = new URLSearchParams({ id: e.id });
                    if (e.occurrence_start) query.set("occurrence", e.occurrence_start);
                    return (
                      <li key={key}>
                        <Link href={`/command-centre/calendar?${query.toString()}`} className="agenda-row">
                          <span className="agenda-day">{when.day}</span>
                          <span className="agenda-body">
                            <span className="agenda-title">{e.busy_only ? "Busy" : e.title || "Untitled event"}</span>
                            <span className="agenda-time num">{when.time}</span>
                          </span>
                        </Link>
                      </li>
                    );
                  })}
                </ol>
              ) : (
                <p className="empty-line">Nothing on the calendar this week.</p>
              )}
              {data.eventCap ? <p className="muted small">The calendar returned its 1,000-event limit, so this week may be incomplete.</p> : null}
            </section>
              <YourReports />
            </div>
          </Part>
          <Part label="Recent activity">
            {data.activity.length ? (
              <section className="card">
                <SectionHead title="Recent activity" href="/command-centre/activity" linkLabel="All activity" />
                <ol className="timeline">
                  {data.activity.map((item) => {
                    const href = DEPARTMENT_ROUTES[item.department];
                    const facts = [item.actor || item.actor_username, departmentName(item.department), formatRelative(item.occurred_at)].filter(Boolean).join(" · ");
                    const body = (
                      <>
                        <span className="timeline-title">{item.title} {tagOf(item)}</span>
                        <span className="timeline-meta">{facts}</span>
                      </>
                    );
                    return (
                      <li key={item.id} className="timeline-item">
                        {href ? <Link href={href} className="timeline-body">{body}</Link> : <span className="timeline-body">{body}</span>}
                      </li>
                    );
                  })}
                </ol>
              </section>
            ) : <p className="empty-line">Nothing recorded yet.</p>}
          </Part>
        </Split>
      ) : null}
    </div>
  );
}

function SectionHead({ title, count, href, linkLabel }: { title: string; count?: number; href?: string; linkLabel?: string }) {
  return (
    <div className="section-head">
      <h2>
        {title}
        {count ? <span className="section-count num">{count}</span> : null}
      </h2>
      {href ? (
        <Link href={href} className="section-link">
          {linkLabel}
          <ArrowRight size={14} aria-hidden="true" />
        </Link>
      ) : null}
    </div>
  );
}

function greeting(now: Date = new Date()) {
  const hour = now.getHours();
  if (hour < 12) return "Good morning";
  if (hour < 18) return "Good afternoon";
  return "Good evening";
}

function todayLine(now: Date = new Date()) {
  return now.toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "long" });
}

function plural(n: number, one: string, many: string) {
  return `${n} ${n === 1 ? one : many}`;
}

/** One plain sentence about what is waiting. Counts only what the sections above already show. */
function summarise(c: { notices: number; approvals: number; phones: number; overdue: number; tasks: number; unread: number; events: number }) {
  const parts: string[] = [];
  if (c.notices) parts.push(`${plural(c.notices, "notice needs", "notices need")} acknowledging`);
  if (c.approvals) parts.push(`${plural(c.approvals, "decision is", "decisions are")} waiting for you`);
  if (c.phones) parts.push(`${plural(c.phones, "phone is", "phones are")} waiting for approval`);
  if (c.overdue) parts.push(`${plural(c.overdue, "task is", "tasks are")} overdue`);
  else if (c.tasks) parts.push(`${plural(c.tasks, "task is", "tasks are")} open`);
  if (c.unread) parts.push(`${plural(c.unread, "message is", "messages are")} unread`);
  if (!parts.length) return c.events ? `Nothing needs you. ${plural(c.events, "event is", "events are")} coming up this week.` : "Nothing needs you right now.";
  const sentence = parts.length === 1 ? parts[0] : `${parts.slice(0, -1).join(", ")} and ${parts[parts.length - 1]}`;
  return `${sentence.charAt(0).toUpperCase()}${sentence.slice(1)}.`;
}

function eventParts(event: CalEvent) {
  const start = event.occurrence_start || event.starts_at;
  const date = new Date(start);
  const today = toDateParam(new Date());
  const day = toDateParam(date) === today ? "Today" : toDateParam(date) === inDays(1) ? "Tomorrow" : date.toLocaleDateString("en-GB", { weekday: "short", day: "numeric" });
  return { day, time: event.all_day ? "All day" : formatTime(date) };
}

/** "Correction", "Withdrawn" or "Changed later" on Home's recent activity (Batch 15, G5). */
function tagOf(item: ActivityItem) {
  const tag = correctionStatus(item);
  return tag ? <Status tone={tag.tone}>{tag.label}</Status> : null;
}
