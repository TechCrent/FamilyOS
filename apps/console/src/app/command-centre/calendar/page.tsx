"use client";

import { PeopleField, usePeopleFilter } from "@/components/ui/PeopleFilter";
import { useCallback, useEffect, useMemo, useState } from "react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { Bell, Cake, ChevronLeft, ChevronRight, ListTodo, Repeat, Users } from "lucide-react";
import { ConflictNote, EventDetail, PlannerSection } from "./detail";
import { CalendarLinks } from "./links";
import { apiFetch } from "@/lib/api";
import { getFamilyGroupId, getToken } from "@/lib/session";
import { askConfirm, askForm } from "@/components/ui/ask";
import { ActionMenu } from "@/components/ui/ActionMenu";
import { Button } from "@/components/ui/Button";
import { Drawer } from "@/components/ui/Drawer";
import { text, type FormValues } from "@/components/ui/FormDialog";
import { NewButton } from "@/components/ui/NewButton";
import { Notice } from "@/components/ui/Notice";
import { PageHeader } from "@/components/ui/PageHeader";
import { PersonPicker } from "@/components/ui/PersonPicker";
import { Status } from "@/components/ui/Status";
import { formatDate, labelFor, statusTone } from "@/lib/format";
import { SearchSelect } from "@/components/ui/SearchSelect";
import { useRecordOpened } from "@/lib/navigation";
import { addEach, usePersonNames } from "@/lib/addMany";

type Calendar = {
  id: string;
  name: string;
  category: string;
  colour: string;
  timezone: string;
  visibility: string;
  description?: string;
  is_archived?: boolean;
  /** The Birthdays calendar: worked out by the server, nobody adds to it. */
  read_only?: boolean;
  my_access: "busy" | "view" | "edit" | "manage";
  /** Who can really see it: "Family", "Only me" or "Some people". */
  who_sees?: string;
};
type Grant = { id: string; username: string; level: string; expires_at: string | null };
const LEVELS = [
  { value: "busy", label: "See when time is busy" }, { value: "view", label: "See events" },
  { value: "edit", label: "Add and change events" }, { value: "manage", label: "Manage calendar and sharing" },
];

type EventPerson = { person_id: string; name: string; role: string; reply: string | null };

/**
 * Whose an event is, for views of several people. With
 * people chosen, only they are named; with everyone, everyone the event involves.
 */
function whoseEvent(e: { people?: EventPerson[] }, chosen: string[], short = false): string {
  const people = (e.people || []).filter((p) => !chosen.length || chosen.includes(p.person_id));
  const names = people.map((p) => (short ? p.name.split(" ")[0] : p.name));
  if (!names.length) return "";
  return names.length <= 2 ? names.join(" and ") : `${names.slice(0, -1).join(", ")} and ${names[names.length - 1]}`;
}

type CalEvent = {
  /** "birthday" on the Birthdays calendar. */
  kind?: string;
  people?: EventPerson[];
  id: string;
  calendar_id: string;
  starts_at: string;
  ends_at: string;
  all_day: boolean;
  busy_only: boolean;
  /** A private event whose people have all left: whoever runs the calendar may free the time. */
  can_free?: boolean;
  title?: string;
  location?: string;
  status?: string;
  details_private?: boolean;
  my_edit?: "manage" | "contribute" | null;
  repeats?: boolean;
  occurrence_start?: string | null;
};
type TaskDue = { id: string; title: string; due_date: string; status: string; mine: boolean };
type ReminderDue = { id: string; title: string; remind_at: string; place: string };
type MeetingDue = { id: string; title: string; starts_at: string; body: string; location: string };
type AlsoOn = { tasks: TaskDue[]; reminders: ReminderDue[]; meetings: MeetingDue[] };

/** What else shows in every view, each with its own icon and colour, and a switch to hide it. */
const EXTRA_KINDS = {
  task: { label: "Tasks due", Icon: ListTodo, colour: "var(--info)" },
  reminder: { label: "My reminders", Icon: Bell, colour: "var(--warning)" },
  meeting: { label: "Meetings", Icon: Users, colour: "var(--success)" },
} as const;
type ExtraKind = keyof typeof EXTRA_KINDS;
type Extra = { key: string; kind: ExtraKind; title: string; day: string; time: string | null; meta: string; href: string | null };

function extrasOf(data: AlsoOn): Extra[] {
  const hhmm = (iso: string) => new Date(iso).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" });
  return [
    ...data.tasks.map((t): Extra => ({ key: `task-${t.id}`, kind: "task", title: t.title, day: String(t.due_date).slice(0, 10), time: null,
      meta: `Task due${t.mine ? " · Yours" : ""}`, href: `/command-centre/tasks?id=${t.id}` })),
    ...data.reminders.map((x): Extra => ({ key: `reminder-${x.id}`, kind: "reminder", title: x.title, day: localDay(x.remind_at), time: hhmm(x.remind_at),
      meta: ["Your reminder", x.place].filter(Boolean).join(" · "), href: "/command-centre/ask?view=briefing" })),
    ...data.meetings.map((m): Extra => ({ key: `meeting-${m.id}`, kind: "meeting", title: m.title, day: localDay(m.starts_at), time: hhmm(m.starts_at),
      meta: [m.body, m.location].filter(Boolean).join(" · "), href: `/command-centre/governance?section=meetings&id=${m.id}` })),
  ];
}
type Conflict = { title: string; starts_at: string; ends_at: string };

const ACCESS: Record<Calendar["my_access"], string> = {
  busy: "Sees busy times only",
  view: "Can view",
  edit: "Can edit",
  manage: "Manages",
};

const WEEKDAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];

function timeRange(e: CalEvent) {
  if (e.all_day) return "All day";
  const opts: Intl.DateTimeFormatOptions = { hour: "2-digit", minute: "2-digit" };
  return `${new Date(e.starts_at).toLocaleTimeString("en-GB", opts)} to ${new Date(e.ends_at).toLocaleTimeString("en-GB", opts)}`;
}

function startTime(e: CalEvent) {
  if (e.all_day) return "All day";
  return new Date(e.starts_at).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" });
}

function isoDate(d: Date) {
  const month = String(d.getMonth() + 1).padStart(2, "0");
  const day = String(d.getDate()).padStart(2, "0");
  return `${d.getFullYear()}-${month}-${day}`;
}

function localDay(iso: string) {
  return isoDate(new Date(iso));
}

function dayHeading(key: string) {
  return new Date(`${key}T12:00:00`).toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "long" });
}

const EVENT_TYPES: [string, string][] = [
  ["appointment", "Appointment"], ["meeting", "Meeting"], ["ceremony", "Ceremony"], ["celebration", "Celebration"],
  ["conference", "Conference"], ["gathering", "Family gathering"], ["business", "Business event"],
  ["official_function", "Official function"], ["educational", "Educational event"], ["virtual", "Virtual meeting"],
  ["programme", "Multi-day programme"], ["other", "Other"],
];

export default function CalendarPage() {
  const personName = usePersonNames("username");
  const [calendars, setCalendars] = useState<Calendar[]>([]);
  const [hidden, setHidden] = useState<Set<string>>(new Set());
  const [events, setEvents] = useState<CalEvent[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState<string | null>(null);
  const [showArchived, setShowArchived] = useState(false);
  const [sharing, setSharing] = useState<{ cal: Calendar; grants: Grant[] } | null>(null);
  const params = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();
  const openId = params.get("id");
  useRecordOpened("Event", openId);
  const open = openId ? { id: openId, occurrence: params.get("occurrence") } : null;
  const [also, setAlso] = useState<AlsoOn>({ tasks: [], reminders: [], meetings: [] });
  const [hiddenKinds, setHiddenKinds] = useState<Set<ExtraKind>>(new Set());
  const [conflicts, setConflicts] = useState<Conflict[]>([]);
  const [view, setView] = useState<"month" | "agenda">("month");
  const [cursor, setCursor] = useState(() => new Date());
  const [selectedDay, setSelectedDay] = useState(isoDate(new Date()));
  const [capped, setCapped] = useState(false);
  const [planner, setPlanner] = useState(false);
  const [links, setLinks] = useState(false);
  // The administrator view.
  const [people, setPeople] = usePeopleFilter();
  const [reply, setReply] = useState("");
  const [eventType, setEventType] = useState("");
  const [eventStatus, setEventStatus] = useState("");
  const filterQuery = useMemo(() => {
    const q = new URLSearchParams();
    if (people.length) q.set("person", people.join(","));
    if (people.length && reply) q.set("reply", reply);
    if (eventType) q.set("type", eventType);
    if (eventStatus) q.set("status", eventStatus);
    return q.toString() ? `&${q}` : "";
  }, [people, reply, eventType, eventStatus]);
  const filtered = Boolean(people.length || eventType || eventStatus);

  function setOpen(next: { id: string; occurrence: string | null } | null) {
    const query = new URLSearchParams(params.toString());
    if (next) {
      query.set("id", next.id);
      if (next.occurrence) query.set("occurrence", next.occurrence);
      else query.delete("occurrence");
    } else {
      query.delete("id");
      query.delete("occurrence");
    }
    const q = query.toString();
    const url = q ? `${pathname}?${q}` : pathname;
    if (next) router.push(url, { scroll: false });
    else router.replace(url, { scroll: false });
  }

  const load = useCallback(() => {
    const token = getToken();
    const familyGroupId = getFamilyGroupId();
    if (!token) return;
    let from: Date;
    let to: Date;
    if (view === "month") {
      // The whole six-week grid, so the days either side of the month show what is on them too.
      from = new Date(cursor.getFullYear(), cursor.getMonth(), 1);
      from.setDate(1 - from.getDay());
      to = new Date(from.getFullYear(), from.getMonth(), from.getDate() + 41);
    } else {
      from = new Date();
      from.setDate(from.getDate() - 1);
      to = new Date();
      to.setDate(to.getDate() + 60);
    }
    Promise.all([
      apiFetch<Calendar[]>(`/calendar/calendars/${showArchived ? "?archived=true" : ""}`, { token, familyGroupId }),
      apiFetch<CalEvent[]>(`/calendar/events/?from=${isoDate(from)}&to=${isoDate(to)}${filterQuery}`, { token, familyGroupId }),
      apiFetch<AlsoOn>(`/calendar/also-on/?start=${isoDate(from)}&end=${isoDate(new Date(to.getFullYear(), to.getMonth(), to.getDate() + 1))}`, { token, familyGroupId })
        .catch(() => null), // the events still show without them
    ])
      .then(([c, e, t]) => {
        setCalendars(c);
        setEvents(e);
        setCapped(e.length === 1000);
        setAlso(t || { tasks: [], reminders: [], meetings: [] });
        if (!t) setError("Tasks, reminders and meetings couldn't be loaded. Try again.");
      })
      .catch((err: Error) => setError(err.message));
  }, [cursor, view, filterQuery, showArchived]);

  useEffect(() => {
    void Promise.resolve().then(load);
  }, [load]);

  const byId = useMemo(() => new Map(calendars.map((c) => [c.id, c])), [calendars]);
  const visible = useMemo(() => events.filter((e) => !hidden.has(e.calendar_id)), [events, hidden]);
  // The grid also shows a few days of the months either side; the count is the month's own.
  const counted = view === "month" ? visible.filter((e) => new Date(e.starts_at).getMonth() === cursor.getMonth()).length : visible.length;
  const agenda = useMemo(() => {
    const groups = new Map<string, CalEvent[]>();
    for (const e of visible) {
      const key = localDay(e.starts_at);
      groups.set(key, [...(groups.get(key) || []), e]);
    }
    return Array.from(groups.entries()).sort(([a], [b]) => a.localeCompare(b));
  }, [visible]);
  const dayEvents = visible.filter((e) => localDay(e.starts_at) === selectedDay);
  const extras = useMemo(() => extrasOf(also).filter((x) => !hiddenKinds.has(x.kind)), [also, hiddenKinds]);
  const extrasByDay = useMemo(() => {
    const groups = new Map<string, Extra[]>();
    for (const x of extras) groups.set(x.day, [...(groups.get(x.day) || []), x]);
    return groups;
  }, [extras]);
  const agendaDays = useMemo(() => {
    const keys = new Set([...agenda.map(([day]) => day), ...extrasByDay.keys()]);
    return Array.from(keys).sort().map((day) => [day, agenda.find(([d]) => d === day)?.[1] || []] as [string, CalEvent[]]);
  }, [agenda, extrasByDay]);
  const dayExtras = extrasByDay.get(selectedDay) || [];
  function toggleKind(kind: ExtraKind) {
    setHiddenKinds((prev) => {
      const next = new Set(prev);
      if (next.has(kind)) next.delete(kind);
      else next.add(kind);
      return next;
    });
  }
  // View-only personal calendars take no proposals on the server (services.create_event), so they are not offered.
  const writable = calendars.filter((c) => !c.is_archived && (c.my_access === "edit" || c.my_access === "manage" || (c.my_access === "view" && c.category !== "personal" && !c.read_only)));

  function toggle(id: string) {
    setHidden((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  }

  /** Calendar settings and sharing: the server had them; the console had no way in. */
  function calendarSettings(c: Calendar) {
    void askForm({
      title: `Settings for ${c.name}`,
      submitLabel: "Save",
      fields: [
        { name: "name", label: "Name", type: "text", required: true, defaultValue: c.name },
        { name: "description", label: "Description", type: "textarea", defaultValue: c.description || "" },
        { name: "visibility", label: "Who can see it", type: "select", required: true, defaultValue: c.visibility,
          options: [{ value: "private", label: "Only people it is shared with" }, { value: "family", label: "Every active family member" }] },
        { name: "colour", label: "Colour", type: "color", defaultValue: c.colour || "#2E7D32" },
      ],
      onSubmit: async (v: FormValues) => {
        await apiFetch(`/calendar/calendars/${c.id}/`, { method: "PATCH", token: getToken(), familyGroupId: getFamilyGroupId(),
          body: JSON.stringify({ name: text(v, "name"), description: text(v, "description"), visibility: text(v, "visibility"), colour: text(v, "colour") }) });
        setDone("Calendar saved.");
        load();
      },
    });
  }

  async function openSharing(c: Calendar) {
    setError(null);
    try {
      const grants = await apiFetch<Grant[]>(`/calendar/calendars/${c.id}/access/`, { token: getToken(), familyGroupId: getFamilyGroupId() });
      setSharing({ cal: c, grants });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load who it's shared with");
    }
  }

  function shareCalendar(c: Calendar) {
    void askForm({
      title: `Share ${c.name}`,
      submitLabel: "Share",
      fields: [
        { name: "usernames", label: "People", type: "people", valueKey: "username", required: true, taken: (sharing?.cal.id === c.id ? sharing.grants : []).map((g) => g.username) },
        { name: "level", label: "They may", type: "select", required: true, defaultValue: "view", options: LEVELS },
        { name: "expires_at", label: "Until (optional)", type: "date", min: isoDate(new Date()) },
      ],
      onSubmit: async (v: FormValues) => {
        const until = text(v, "expires_at");
        const usernames = Array.isArray(v.usernames) ? v.usernames : [];
        const send = (username: string) => apiFetch(`/calendar/calendars/${c.id}/access/`, { method: "POST", token: getToken(), familyGroupId: getFamilyGroupId(),
          body: JSON.stringify({ username, level: text(v, "level"), expires_at: until ? new Date(`${until}T23:59:59`).toISOString() : null }) });
        try {
          await addEach("usernames", usernames, personName, send);
        } finally {
          await openSharing(c);
        }
        setDone("Calendar shared.");
      },
    });
  }

  async function unshare(c: Calendar, g: Grant) {
    if (!(await askConfirm(`${g.username} will lose access to ${c.name}.`, { title: "Stop sharing?", confirmLabel: "Stop sharing", destructive: true }))) return;
    setError(null);
    try {
      await apiFetch(`/calendar/calendars/${c.id}/access/${g.id}/`, { method: "DELETE", token: getToken(), familyGroupId: getFamilyGroupId() });
      setDone("Sharing stopped.");
      await openSharing(c);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Something went wrong");
    }
  }

  async function archiveCalendar(c: Calendar) {
    if (!(await askConfirm(`${c.name} and its events leave the calendar view. You can restore it later.`, { title: "Archive this calendar?", confirmLabel: "Archive" }))) return;
    await post(`/calendar/calendars/${c.id}/archive/`, {}, "Calendar archived.");
  }

  async function post(path: string, body: unknown, done?: string) {
    setError(null);
    setDone(null);
    try {
      await apiFetch(path, { method: "POST", token: getToken(), familyGroupId: getFamilyGroupId(), body: JSON.stringify(body) });
      if (done) setDone(done);
      load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Something went wrong");
    }
  }

  function newEvent() {
    void askForm({
      title: "New event",
      intro: "An event happens at a time and people attend it. Work to finish is a task; a reminder only nudges you.",
      submitLabel: "Add event",
      fields: [
        { name: "title", label: "Title", type: "text", required: true },
        {
          name: "calendar_id", label: "Calendar", type: "select", required: true,
          defaultValue: writable[0]?.id || "",
          options: writable.map((c) => ({ value: c.id, label: `${c.name}${c.my_access === "view" ? " (as a proposal)" : ""}` })),
        },
        { name: "date", label: "Date", type: "date", required: true, defaultValue: selectedDay },
        { name: "all_day", label: "All day", type: "checkbox" },
        { name: "start", label: "Starts", type: "time", defaultValue: "09:00", help: "Ignored for an all-day event." },
        { name: "end", label: "Ends", type: "time", defaultValue: "10:00" },
        { name: "location", label: "Location", type: "text" },
        { name: "event_type", label: "Type", type: "select", defaultValue: "other", options: EVENT_TYPES.map(([value, label]) => ({ value, label })) },
        { name: "details_private", label: "Keep details private (others see only busy)", type: "checkbox", help: "If the event needs a yes, whoever approves it can read it until they answer." },
      ],
      onSubmit: async (v: FormValues) => {
        const allDay = v.all_day === true;
        const date = text(v, "date");
        const created = await apiFetch<{ conflicts?: Conflict[] }>("/calendar/events/", {
          method: "POST",
          token: getToken(),
          familyGroupId: getFamilyGroupId(),
          body: JSON.stringify({
            calendar_id: text(v, "calendar_id"),
            title: text(v, "title"),
            all_day: allDay,
            starts_at: allDay ? date : `${date}T${text(v, "start")}:00`,
            ends_at: allDay ? date : `${date}T${text(v, "end")}:00`,
            timezone: Intl.DateTimeFormat().resolvedOptions().timeZone,
            location: text(v, "location"),
            event_type: text(v, "event_type") || "other",
            details_private: v.details_private === true,
          }),
        });
        setConflicts(created.conflicts || []);
        load();
      },
    });
  }

  function newCalendar() {
    void askForm({
      title: "New personal calendar",
      intro: "Personal calendars are private unless you share them.",
      submitLabel: "Create calendar",
      fields: [{ name: "name", label: "Name", type: "text", required: true }],
      onSubmit: async (v: FormValues) => {
        await apiFetch("/calendar/calendars/", {
          method: "POST",
          token: getToken(),
          familyGroupId: getFamilyGroupId(),
          body: JSON.stringify({ name: text(v, "name"), category: "personal", timezone: Intl.DateTimeFormat().resolvedOptions().timeZone }),
        });
        load();
      },
    });
  }

  function shiftMonth(delta: number) {
    setCursor(new Date(cursor.getFullYear(), cursor.getMonth() + delta, 1));
  }

  function goToday() {
    const now = new Date();
    setCursor(now);
    setSelectedDay(isoDate(now));
  }

  function free(e: CalEvent) {
    void askForm({
      title: "Free this time?", intro: `Whoever made this private event has left the family.${e.repeats ? " It repeats, and every one of them goes." : ""}`, submitLabel: "Free this time", destructive: true, fields: [],
      onSubmit: () => post(`/calendar/events/${e.id}/free/`, {}, "The time is free."),
    });
  }

  function eventRow(e: CalEvent, withTime = true) {
    const cal = byId.get(e.calendar_id);
    const canConfirm = e.status === "proposed" && ["edit", "manage"].includes(cal?.my_access || "");
    return (
      <li key={`${e.id}-${e.occurrence_start ?? ""}`} className="cal-event">
        {withTime ? <span className="cal-event-time num">{timeRange(e)}</span> : null}
        {e.busy_only ? (
          <>
            <span className="cal-event-main"><span className="cal-event-title muted">Busy</span></span>
            {e.can_free ? <Button type="button" size="small" variant="quiet" onClick={() => free(e)}>Free this time</Button> : null}
          </>
        ) : (
          <button type="button" className="cal-event-main" onClick={() => setOpen({ id: e.id, occurrence: e.occurrence_start ?? null })}>
            <span className="cal-event-title">
              {e.kind === "birthday" ? <Cake size={12} aria-hidden="true" className="cal-repeat" /> : null}
              {e.title}
              {e.repeats ? <Repeat size={12} aria-label="Repeats" className="cal-repeat" /> : null}
            </span>
            <span className="cal-event-meta">
              {[whoseEvent(e, people) ? `For ${whoseEvent(e, people)}` : null, e.location, cal?.name || "Shared with you"].filter(Boolean).join(" · ")}
            </span>
          </button>
        )}
        {e.status && e.status !== "confirmed" && !e.busy_only ? <Status tone={statusTone(e.status)}>{labelFor(e.status)}</Status> : null}
        {canConfirm ? (
          <Button type="button" size="small" variant="secondary" onClick={() => void post(`/calendar/events/${e.id}/status/`, { status: "confirmed" }, "Event confirmed.")}>Confirm</Button>
        ) : null}
      </li>
    );
  }

  function extraRow(x: Extra) {
    const { Icon, colour } = EXTRA_KINDS[x.kind];
    const inner = (
      <>
        <span className="cal-event-title"><Icon size={12} aria-hidden="true" className="cal-repeat" style={{ color: colour }} />{x.title}</span>
        <span className="cal-event-meta">{x.meta}</span>
      </>
    );
    return (
      <li key={x.key} className="cal-event">
        <span className="cal-event-time num">{x.time || "All day"}</span>
        {x.href ? <button type="button" className="cal-event-main" onClick={() => router.push(x.href!)}>{inner}</button> : <span className="cal-event-main">{inner}</span>}
      </li>
    );
  }

  const monthLabel = cursor.toLocaleDateString("en-GB", { month: "long", year: "numeric" });

  return (
    <div className="calendar-page">
      <PageHeader
        title="Calendar"
        intro="Every family event, for anyone in the family. Personal calendars stay private unless their owner shares them or grants you read-only access."
        action={
          <div className="cluster">
            <Button type="button" variant="quiet" onClick={() => setPlanner(true)}>Find a time</Button>
            <Button type="button" variant="quiet" onClick={() => setLinks(true)}>Calendar on other apps</Button>
            {writable.length ? <NewButton onClick={newEvent}>New event</NewButton> : null}
          </div>
        }
      />
      {error ? <Notice tone="error" onDismiss={() => setError(null)}>{error}</Notice> : null}
      {done ? <Notice onDismiss={() => setDone(null)}>{done}</Notice> : null}
      <ConflictNote conflicts={conflicts} />
      {capped ? <Notice>The server stopped at 1,000 events, so this range may be incomplete.</Notice> : null}

      <div className="filters" role="group" aria-label="Filter events">
        <div className="filters-people">
          <PeopleField label="People" value={people} onChange={setPeople} />
        </div>
        {people.length ? (
          <label className="ui-field inline">
            <span className="sr-only">Their reply</span>
            <SearchSelect value={reply} onChange={(event) => setReply(event.target.value)} aria-label="Their reply">
              <option value="">Any involvement</option>
              <option value="pending">Invited, not answered</option>
              <option value="accepted">Coming</option>
              <option value="tentative">Maybe</option>
              <option value="declined">Not coming</option>
            </SearchSelect>
          </label>
        ) : null}
        <label className="ui-field inline">
          <span className="sr-only">Event type</span>
          <SearchSelect value={eventType} onChange={(event) => setEventType(event.target.value)} aria-label="Event type">
            <option value="">Any type</option>
            {EVENT_TYPES.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
          </SearchSelect>
        </label>
        <label className="ui-field inline">
          <span className="sr-only">Status</span>
          <SearchSelect value={eventStatus} onChange={(event) => setEventStatus(event.target.value)} aria-label="Status">
            <option value="">Any status</option>
            <option value="draft">Draft</option>
            <option value="proposed">Proposed</option>
            <option value="pending">Pending</option>
            <option value="confirmed">Confirmed</option>
            <option value="rescheduled">Rescheduled</option>
            <option value="cancelled">Cancelled</option>
            <option value="completed">Completed</option>
          </SearchSelect>
        </label>
        {filtered ? (
          <button type="button" className="link small" onClick={() => { setPeople([]); setReply(""); setEventType(""); setEventStatus(""); }}>Clear filters</button>
        ) : null}
        <span className="filters-count muted">{counted} {counted === 1 ? "event" : "events"}</span>
      </div>

      <div className="cal-toolbar">
        <div className="cal-nav">
          {view === "month" ? (
            <>
              <button type="button" className="ui-icon-btn" aria-label="Previous month" onClick={() => shiftMonth(-1)}><ChevronLeft size={18} aria-hidden="true" /></button>
              <button type="button" className="ui-icon-btn" aria-label="Next month" onClick={() => shiftMonth(1)}><ChevronRight size={18} aria-hidden="true" /></button>
              <h2 className="cal-month" aria-live="polite">{monthLabel}</h2>
              <Button type="button" size="small" variant="secondary" onClick={goToday}>Today</Button>
            </>
          ) : (
            <h2 className="cal-month">The next 60 days</h2>
          )}
        </div>
        <div className="segmented" role="radiogroup" aria-label="View">
          <button type="button" role="radio" aria-checked={view === "month"} onClick={() => setView("month")}>Month</button>
          <button type="button" role="radio" aria-checked={view === "agenda"} onClick={() => setView("agenda")}>Agenda</button>
        </div>
      </div>

      <div className="cal-layout">
        <div className="cal-main">
          {view === "month" ? (
            <MonthGrid cursor={cursor} events={visible} extrasByDay={extrasByDay} selectedDay={selectedDay} onSelect={setSelectedDay} people={people} />
          ) : agendaDays.length ? (
            <div className="cal-agenda">
              {agendaDays.map(([day, items]) => (
                <section key={day} className="cal-agenda-day" aria-label={dayHeading(day)}>
                  <h3 className="cal-agenda-date">
                    <span className="cal-agenda-num">{new Date(`${day}T12:00:00`).getDate()}</span>
                    <span>{new Date(`${day}T12:00:00`).toLocaleDateString("en-GB", { weekday: "long", month: "long" })}</span>
                  </h3>
                  <ul className="cal-events">{items.map((e) => eventRow(e))}{(extrasByDay.get(day) || []).map(extraRow)}</ul>
                </section>
              ))}
            </div>
          ) : (
            <p className="empty-line">Nothing in the next 60 days.</p>
          )}
        </div>

        <aside className="cal-side" aria-label="Day and calendars">
          {view === "month" ? (
            <section className="cal-day" aria-label={dayHeading(selectedDay)}>
              <h3 className="cal-day-title">{dayHeading(selectedDay)}</h3>
              {dayEvents.length || dayExtras.length ? (
                <ul className="cal-events">{dayEvents.map((e) => eventRow(e))}{dayExtras.map(extraRow)}</ul>
              ) : (
                <p className="empty-line">Nothing on this day.</p>
              )}
            </section>
          ) : null}

          <section className="cal-calendars" aria-label="Calendars">
            <div className="section-head">
              <h3>Calendars</h3>
              <Button type="button" size="small" variant="quiet" onClick={newCalendar}>New</Button>
            </div>
            {calendars.length ? (
              <ul className="cal-toggle-list">
                {calendars.map((c) => (
                  <li key={c.id}>
                    <label className="check">
                      <input type="checkbox" checked={!hidden.has(c.id)} onChange={() => toggle(c.id)} />
                      <span>
                        <span className="cal-toggle-name">{c.name}</span>
                        <span className="cal-toggle-meta">{c.read_only ? "Day and month only" : `${c.who_sees || labelFor(c.category)} · ${ACCESS[c.my_access]}`}{c.is_archived ? " · Archived" : ""}</span>
                      </span>
                    </label>
                    {c.my_access === "manage" ? (
                      <ActionMenu label={`Manage ${c.name}`} actions={[
                        { label: "Settings", onSelect: () => calendarSettings(c), hidden: c.is_archived },
                        { label: "Sharing", onSelect: () => void openSharing(c) },
                        { label: "Archive", onSelect: () => void archiveCalendar(c), hidden: c.is_archived },
                        { label: "Restore", onSelect: () => void post(`/calendar/calendars/${c.id}/restore/`, {}, "Calendar restored."), hidden: !c.is_archived },
                      ]} />
                    ) : null}
                  </li>
                ))}
              </ul>
            ) : (
              <p className="empty-line">No calendars yet.</p>
            )}
            <label className="check small"><input type="checkbox" checked={showArchived} onChange={(x) => setShowArchived(x.target.checked)} /> Show archived calendars</label>
            {sharing ? (
              <div className="cal-sharing" aria-label={`Sharing for ${sharing.cal.name}`}>
                <div className="section-head">
                  <h3>Shared: {sharing.cal.name}</h3>
                  <Button type="button" size="small" variant="quiet" onClick={() => shareCalendar(sharing.cal)}>Share</Button>
                  <Button type="button" size="small" variant="quiet" onClick={() => setSharing(null)}>Close</Button>
                </div>
                {sharing.grants.length ? (
                  <ul className="plain-list">
                    {sharing.grants.map((g) => (
                      <li key={g.id}>
                        <span>{g.username}<span className="muted small"> · {LEVELS.find((l) => l.value === g.level)?.label || g.level}{g.expires_at ? ` · until ${formatDate(g.expires_at)}` : ""}</span></span>
                        <Button type="button" size="small" variant="quiet" onClick={() => void unshare(sharing.cal, g)}>Stop sharing</Button>
                      </li>
                    ))}
                  </ul>
                ) : <p className="empty-line">Not shared with anyone yet.</p>}
              </div>
            ) : null}
          </section>

          <section className="cal-deadlines" aria-label="Also on the calendar">
            <div className="section-head">
              <h3>Also on the calendar</h3>
            </div>
            <p className="muted small section-lead">Tasks come from Tasks and meetings from Governance. Reminders are only yours.</p>
            <ul className="cal-toggle-list">
              {(Object.keys(EXTRA_KINDS) as ExtraKind[]).map((kind) => {
                const { label, Icon, colour } = EXTRA_KINDS[kind];
                return (
                  <li key={kind}>
                    <label className="check">
                      <input type="checkbox" checked={!hiddenKinds.has(kind)} onChange={() => toggleKind(kind)} />
                      <span><span className="cal-toggle-name"><Icon size={13} aria-hidden="true" style={{ color: colour, marginRight: 6 }} />{label}</span></span>
                    </label>
                  </li>
                );
              })}
            </ul>
          </section>
        </aside>
      </div>

      <Drawer open={Boolean(open)} title="Event" onClose={() => setOpen(null)}>
        {open ? <EventDetail key={`${open.id}-${open.occurrence ?? ""}`} id={open.id} occurrence={open.occurrence} onChanged={load} onClose={() => setOpen(null)} /> : null}
      </Drawer>
      <Drawer open={links} title="Calendar on other apps" onClose={() => setLinks(false)}>
        {links ? <CalendarLinks /> : null}
      </Drawer>
      <Drawer open={planner} title="Find a time" onClose={() => setPlanner(false)}>
        <PlannerSection />
      </Drawer>
    </div>
  );
}

function MonthGrid({
  cursor,
  events,
  extrasByDay,
  selectedDay,
  onSelect,
  people,
}: {
  cursor: Date;
  events: CalEvent[];
  extrasByDay: Map<string, Extra[]>;
  selectedDay: string;
  onSelect: (day: string) => void;
  people: string[];
}) {
  const first = new Date(cursor.getFullYear(), cursor.getMonth(), 1);
  const start = new Date(first);
  start.setDate(1 - first.getDay());
  const today = isoDate(new Date());
  const cells = Array.from({ length: 42 }, (_, index) => {
    const day = new Date(start);
    day.setDate(start.getDate() + index);
    return day;
  });
  return (
    <div className="month" role="group" aria-label="Month">
      <div className="month-head" aria-hidden="true">
        {WEEKDAYS.map((d) => <span key={d}>{d}</span>)}
      </div>
      <div className="month-grid">
        {cells.map((day) => {
          const key = isoDate(day);
          const mine = events.filter((event) => localDay(event.starts_at) === key);
          const more = extrasByDay.get(key) || [];
          const total = mine.length + more.length;
          const outside = day.getMonth() !== cursor.getMonth();
          const label = `${day.toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "long" })}${total ? `, ${total} item${total === 1 ? "" : "s"}` : ""}`;
          return (
            <button
              key={key}
              type="button"
              className={["month-cell", outside ? "outside" : "", key === today ? "today" : ""].filter(Boolean).join(" ")}
              aria-pressed={selectedDay === key}
              aria-label={label}
              onClick={() => onSelect(key)}
            >
              <span className="month-num">{day.getDate()}</span>
              {mine.slice(0, 3).map((event) => (
                <span key={`${event.id}-${event.occurrence_start ?? ""}`} className={event.busy_only ? "month-title busy" : "month-title"}>
                  {!event.all_day && !event.busy_only ? <span className="month-time">{startTime(event)}</span> : null}
                  {event.busy_only ? "Busy" : event.title}
                  {!event.busy_only && whoseEvent(event, people, true) ? <span className="month-who"> · {whoseEvent(event, people, true)}</span> : null}
                </span>
              ))}
              {more.slice(0, Math.max(0, 3 - mine.length)).map((x) => {
                const { Icon, colour } = EXTRA_KINDS[x.kind];
                return (
                  <span key={x.key} className="month-title">
                    <Icon size={10} aria-hidden="true" style={{ color: colour, marginRight: 3 }} />{x.title}
                  </span>
                );
              })}
              {total > 3 ? <span className="month-more">{total - 3} more</span> : null}
            </button>
          );
        })}
      </div>
    </div>
  );
}
