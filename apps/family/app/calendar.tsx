/**
 * D08 as an area: Month, Agenda, New event in the centre, Invites
 * and Calendars. Every calendar this person may see; hidden calendars are remembered on the phone.
 */
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Pressable, Text, View } from "react-native";
import { router, useLocalSearchParams } from "expo-router";
import * as SecureStore from "expo-secure-store";
import { Bell, Cake, CalendarDays, CalendarRange, CalendarSync, ChevronLeft, ChevronRight, Layers, ListTodo, Mail, Plus, Repeat, Sprout, Users } from "lucide-react-native";
import { clearParams } from "@/lib/usedParams";
import { ON_WEB } from "@/lib/onWeb";
import { shareCalendar } from "@/lib/calendarFile";
import { AreaBar, useAreaPage } from "@/design/AreaBar";
import { LocalPages, PagedList } from "@/design/PagedList";
import { Body, Card, CheckRow, Chips, Empty, ErrorNote, IconButton, LinkButton, Meta, PrimaryButton, Row, Rows, OfflineNote, Screen, SectionHead, Segmented, Sheet, Skeleton, TextField, ToggleRow, useToast } from "@/design/ui";
import { ReasonSheet } from "@/design/forms";
import { FONT } from "@/design/fonts";
import { useTheme } from "@/design/theme";
import { Appear } from "@/design/Motion";
import { ReminderTimes } from "@/design/ReminderParts";
import { TimeField } from "@/design/TimeField";
import { DateField } from "@/design/DateField";
import { errorText } from "@/lib/api";
import { byDay, isTime, isoDate, monthGrid, startOf, timeRange, type CalEvent, type Calendar, type Conflict } from "@/lib/calendar";
import { ISO_DATE } from "@/lib/dates";
import { useMemberNames } from "@/lib/members";
import { USUAL, USUAL_DAYS, said } from "@/lib/reminderTimes";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";
import { usePaged } from "@/lib/usePaged";
import { useRefocus } from "@/lib/useRefocus";
import { undoAction } from "@/lib/undo";

const WEEKDAYS = ["M", "T", "W", "T", "F", "S", "S"];
const PAGES = ["month", "agenda", "invites", "calendars"] as const;
type Page = (typeof PAGES)[number];
const HIDDEN_KEY = "calendar.hidden";

type Invite = { id: string; response: string; note: string; event: { id: string; title: string; starts_at: string; ends_at: string; all_day: boolean; location: string; calendar: string } };
type TaskDue = { id: string; title: string; due_date: string; status: string };
type ReminderDue = { id: string; title: string; remind_at: string; place: string };
type MeetingDue = { id: string; title: string; starts_at: string; body: string; location: string };
type AlsoOn = { tasks: TaskDue[]; reminders: ReminderDue[]; meetings: MeetingDue[] };
type ExtraKind = "task" | "reminder" | "meeting";
/** One more thing on the calendar: a due task, one of your own reminders, or a meeting you are invited to. */
type Extra = { key: string; kind: ExtraKind; title: string; day: string; meta: string; open: () => void };
/** A date money can be taken from an investment you're tagged on or manage. */
type MoneyDate = { date: string; what: string; investment_id: string; title: string };
type Slot = { starts_at: string; ends_at: string };

const REPLIES = [{ id: "accepted", label: "Yes" }, { id: "tentative", label: "Maybe" }, { id: "declined", label: "No" }] as const;
const REPEATS = [{ id: "", label: "Doesn't repeat" }, { id: "daily", label: "Daily" }, { id: "weekly", label: "Weekly" }, { id: "monthly", label: "Monthly" }, { id: "yearly", label: "Yearly" }];
const LENGTHS = [{ id: "30", label: "30 min" }, { id: "60", label: "1 hour" }, { id: "120", label: "2 hours" }];

function dayHeading(key: string) {
  const today = isoDate(new Date());
  const tomorrow = isoDate(new Date(Date.now() + 86_400_000));
  if (key === today) return "Today";
  if (key === tomorrow) return "Tomorrow";
  return new Date(`${key}T12:00:00`).toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "long" });
}
const hhmm = (iso: string) => new Date(iso).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" });
const EXTRA_LABEL: Record<ExtraKind, string> = { task: "Tasks that are due", reminder: "My reminders", meeting: "Meetings" };

/** The icon tile of a task, reminder or meeting: each has its own icon and colour. */
function ExtraMark({ kind }: { kind: ExtraKind }) {
  const { colors } = useTheme();
  const Icon = kind === "task" ? ListTodo : kind === "reminder" ? Bell : Users;
  const color = kind === "task" ? colors.info : kind === "reminder" ? colors.warning : colors.success;
  return (
    <View style={{ width: 36, height: 36, borderRadius: 11, backgroundColor: colors["surface-2"], alignItems: "center", justifyContent: "center" }}>
      <Icon size={19} color={color} strokeWidth={1.75} />
    </View>
  );
}

/** Hidden calendars, remembered on this phone. */
function useHiddenCalendars() {
  const [hidden, setHidden] = useState<string[]>([]);
  useEffect(() => {
    void SecureStore.getItemAsync(HIDDEN_KEY).then((v) => { if (v) setHidden(JSON.parse(v) as string[]); }).catch(() => undefined);
  }, []);
  const toggle = useCallback((id: string) => {
    setHidden((cur) => {
      const next = cur.includes(id) ? cur.filter((x) => x !== id) : [...cur, id];
      void SecureStore.setItemAsync(HIDDEN_KEY, JSON.stringify(next)).catch(() => undefined);
      return next;
    });
  }, []);
  return { hidden, toggle };
}

export default function CalendarScreen() {
  // Undo for 10 seconds after adding an event (Batch 8.3).
  const undoToken = useRef<string | undefined>(undefined);
  const { colors } = useTheme();
  const { call, session } = useSession();
  const toast = useToast();
  const { members, me } = useMemberNames();
  const [page, setPage] = useAreaPage<Page>("calendar", PAGES);
  const { hidden, toggle } = useHiddenCalendars();
  const [month, setMonth] = useState(() => new Date(new Date().getFullYear(), new Date().getMonth(), 1));
  const [selected, setSelected] = useState(() => isoDate(new Date()));
  // Which of the extras show; each has its own switch.
  const [shown, setShown] = useState<Record<ExtraKind, boolean>>({ task: true, reminder: true, meeting: true });
  const [past, setPast] = useState(false);
  const grid = useMemo(() => monthGrid(month), [month]);

  // Month: the six weeks on screen. Agenda: the next 60 days, or the last 90.
  const range = page === "agenda"
    ? past
      ? { from: isoDate(new Date(Date.now() - 90 * 864e5)), to: isoDate(new Date()) }
      : { from: isoDate(new Date()), to: isoDate(new Date(Date.now() + 60 * 864e5)) }
    : { from: isoDate(grid[0]), to: isoDate(new Date(grid[41].getFullYear(), grid[41].getMonth(), grid[41].getDate() + 1)) };
  const events = useApi<CalEvent[]>(`/calendar/events/?from=${range.from}&to=${range.to}`, { offline: true });
  const calendars = useApi<Calendar[]>("/calendar/calendars/");
  const alsoOn = useApi<AlsoOn>(page === "month" || page === "agenda" ? `/calendar/also-on/?start=${encodeURIComponent(new Date(`${range.from}T00:00:00`).toISOString())}&end=${encodeURIComponent(new Date(`${range.to}T23:59:59`).toISOString())}` : null);
  const waiting = usePaged<Invite>("/calendar/invitations/mine/?status=pending");
  const moneyDates = useApi<MoneyDate[]>(page === "month" ? `/finance/investments/dates/?from=${range.from}&to=${range.to}` : null);
  useRefocus(() => { void events.reload(); void waiting.reload(); void alsoOn.reload(); refreshAnswered.current(); });
  // Opening the Invites tab fetches afresh, so an invitation sent a moment ago shows.
  useEffect(() => {
    if (page === "invites") void waiting.reload();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [page]);
  const refreshAnswered = useRef<() => void>(() => undefined);

  const shownEvents = useMemo(() => (events.data || []).filter((e) => !hidden.includes(e.calendar_id)), [events.data, hidden]);
  const days = useMemo(() => byDay(shownEvents), [shownEvents]);
  const extrasByDay = useMemo(() => {
    const all: Extra[] = [
      ...(alsoOn.data?.tasks || []).map((t): Extra => ({ key: `task-${t.id}`, kind: "task", title: t.title, day: String(t.due_date).slice(0, 10), meta: "Task due",
        open: () => router.push({ pathname: "/task/[id]", params: { id: t.id } }) })),
      ...(alsoOn.data?.reminders || []).map((x): Extra => ({ key: `reminder-${x.id}`, kind: "reminder", title: x.title, day: isoDate(new Date(x.remind_at)),
        meta: ["Your reminder", hhmm(x.remind_at), x.place].filter(Boolean).join(" · "), open: () => router.push({ pathname: "/assistant-proactive", params: { reminder: x.id } }) })),
      ...(alsoOn.data?.meetings || []).map((m): Extra => ({ key: `meeting-${m.id}`, kind: "meeting", title: m.title, day: isoDate(new Date(m.starts_at)),
        meta: ["Meeting", hhmm(m.starts_at), m.body, m.location].filter(Boolean).join(" · "), open: () => router.push({ pathname: "/meeting/[id]", params: { id: m.id } }) })),
    ].filter((x) => shown[x.kind]);
    const m = new Map<string, Extra[]>();
    for (const x of all) m.set(x.day, [...(m.get(x.day) || []), x]);
    return m;
  }, [alsoOn.data, shown]);
  const datesByDay = useMemo(() => {
    const m = new Map<string, MoneyDate[]>();
    for (const x of moneyDates.data || []) m.set(String(x.date).slice(0, 10), [...(m.get(String(x.date).slice(0, 10)) || []), x]);
    return m;
  }, [moneyDates.data]);
  const today = isoDate(new Date());
  const chosen = days.get(selected) || [];
  const chosenDates = datesByDay.get(selected) || [];
  const chosenExtras = extrasByDay.get(selected) || [];
  const agendaDays = useMemo(() => {
    const keys = [...new Set([...days.keys(), ...extrasByDay.keys()])].sort();
    return past ? keys.reverse() : keys;
  }, [days, extrasByDay, past]);

  function moveMonth(delta: number) {
    const next = new Date(month.getFullYear(), month.getMonth() + delta, 1);
    setMonth(next);
    setSelected(isoDate(next.getMonth() === new Date().getMonth() && next.getFullYear() === new Date().getFullYear() ? new Date() : next));
  }

  const open = (e: CalEvent) => router.push({ pathname: "/event/[id]", params: { id: e.id, at: startOf(e) } });
  const [freeing, setFreeing] = useState<CalEvent | null>(null);
  const eventRow = (e: CalEvent) => (
    <Row
      key={`${e.id}-${startOf(e)}`}
      icon={e.kind === "birthday" ? Cake : e.repeats ? Repeat : CalendarDays}
      title={e.busy_only ? "Busy" : e.title || "Untitled event"}
      meta={[timeRange({ ...e, starts_at: startOf(e) }), e.location].filter(Boolean).join(" · ")}
      status={e.status && e.status !== "confirmed" && e.status !== "scheduled" ? { label: e.status.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase()), tone: e.status === "cancelled" ? "danger" : "warning" } : null}
      onPress={e.busy_only ? (e.can_free ? () => setFreeing(e) : undefined) : () => open(e)}
    />
  );

  const extraRow = (x: Extra) => <Row key={x.key} leading={<ExtraMark kind={x.kind} />} strong={false} title={x.title} meta={x.meta} onPress={x.open} />;

  // ---------------------------------------------------------------- new event
  // Edit or manage; a shared calendar you can only view takes proposals; someone else's personal calendar takes nothing.
  const writable = (calendars.data || []).filter((c) => c.my_access === "edit" || c.my_access === "manage" || (c.my_access === "view" && c.category !== "personal" && !c.read_only));
  const people = (members.data || []).filter((m) => m.username && m.username !== me && !m.is_deceased).map((m) => ({ username: m.username as string, name: m.display_name }));
  const [creating, setCreating] = useState(false);
  const [title, setTitle] = useState("");
  const [calendarId, setCalendarId] = useState("");
  const [date, setDate] = useState(selected);
  const [allDay, setAllDay] = useState<"timed" | "allday">("timed");
  const [start, setStart] = useState("09:00");
  const [end, setEnd] = useState("10:00");
  const [location, setLocation] = useState("");
  const [privacy, setPrivacy] = useState<"open" | "private">("open");
  const [invitees, setInvitees] = useState<string[]>([]);
  const [findPeople, setFindPeople] = useState("");
  const [repeat, setRepeat] = useState("");
  const [until, setUntil] = useState("");
  // Null: the usual times, which are the server's own.
  const [reminders, setReminders] = useState<number[] | null>(null);
  const [choosingTimes, setChoosingTimes] = useState(false);
  const dated = allDay !== "timed";
  const times = reminders ?? (dated ? USUAL_DAYS : USUAL);
  const [limit, setLimit] = useState("");
  const [length, setLength] = useState("60");
  const [slots, setSlots] = useState<Slot[] | null>(null);
  const [notShared, setNotShared] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const [conflicts, setConflicts] = useState<Conflict[]>([]);
  // An event already made on an earlier try, and the extra steps already done for it.
  const [madeId, setMadeId] = useState<string | null>(null);
  const [stepsDone, setStepsDone] = useState<string[]>([]);

  // A quick action (Home, search) opens this form straight away (Batch 8.1).
  const { new: askedNew } = useLocalSearchParams<{ new?: string }>();
  useEffect(() => {
    if (!askedNew || !calendars.data) return; // which calendars take events decides what happens
    if (writable.length) startNew();
    else {
      setPage("calendars");
      toast("There's no calendar to add events to yet.");
    }
    // Used once: a revisit doesn't reopen it, and the next quick action does.
    clearParams({ new: undefined });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [askedNew, calendars.data]);

  function startNew() {
    setTitle("");
    setCalendarId(writable[0]?.id || "");
    setDate(selected);
    setAllDay("timed");
    setStart("09:00");
    setEnd("10:00");
    setLocation("");
    setPrivacy("open");
    setInvitees([]);
    setFindPeople("");
    setRepeat("");
    setUntil("");
    setReminders(null);
    setChoosingTimes(false);
    setLimit("");
    setSlots(null);
    setFormError(null);
    setMadeId(null);
    setStepsDone([]);
    setCreating(true);
  }

  /** Times in the next week when everyone invited is free (from the server's suggestions). */
  async function findTime() {
    setFormError(null);
    try {
      const day = ISO_DATE.test(date) ? date : isoDate(new Date());
      const tz = Intl.DateTimeFormat().resolvedOptions().timeZone;
      const res = await call<{ slots: Slot[]; not_shared: string[] }>(`/calendar/suggest/?users=${invitees.join(",")}&duration=${length}&date=${day}&tz=${encodeURIComponent(tz)}`);
      setSlots(res.slots.slice(0, 6));
      setNotShared(res.not_shared);
    } catch (err) {
      setFormError(errorText(err));
    }
  }

  function pickSlot(s: Slot) {
    setAllDay("timed");
    setDate(isoDate(new Date(s.starts_at)));
    setStart(hhmm(s.starts_at));
    setEnd(hhmm(s.ends_at));
    setSlots(null);
  }

  async function create() {
    if (!title.trim()) return setFormError("Give the event a title.");
    if (!calendarId) return setFormError("Choose a calendar.");
    if (!ISO_DATE.test(date)) return setFormError("Write the date as day/month/year, e.g. 24/12/2026.");
    if (allDay === "timed" && (!isTime(start) || !isTime(end))) return setFormError("Write times as hours and minutes, e.g. 09:30.");
    if (allDay === "timed" && end.trim() <= start.trim()) return setFormError("The event must end after it starts.");
    if (repeat && until && !ISO_DATE.test(until)) return setFormError("Write the repeat end date as day/month/year.");
    if (limit.trim() && (!/^\d+$/.test(limit.trim()) || Number(limit.trim()) < 1)) return setFormError("Write how many can come as a number, 1 or more.");
    setBusy(true);
    setFormError(null);
    try {
      const d = date.trim();
      const whole = allDay === "allday";
      // Same payload as the console's New event form. A retry after a failed extra step
      // doesn't make the event again: it only finishes the steps that are left.
      let id = madeId;
      let found: Conflict[] = [];
      if (!id) {
      const made = await call<{ id: string; conflicts?: Conflict[]; undo?: string }>("/calendar/events/", {
        method: "POST",
        body: JSON.stringify({
          calendar_id: calendarId, title: title.trim(), all_day: whole,
          starts_at: whole ? d : `${d}T${start.trim()}:00`, ends_at: whole ? d : `${d}T${end.trim()}:00`,
          timezone: Intl.DateTimeFormat().resolvedOptions().timeZone, location: location.trim(), details_private: privacy === "private",
        }),
      });
        id = made.id;
        found = made.conflicts || [];
        undoToken.current = made.undo;
        setMadeId(id);
        void events.reload();
      }
      // The extras go through the server's own endpoints, as in the console.
      const base = `/calendar/events/${id}`;
      const done = [...stepsDone];
      const step = async (name: string, path: string, body: object) => {
        if (done.includes(name)) return;
        try {
          await call(`${base}/${path}/`, { method: "POST", body: JSON.stringify(body) });
        } catch (err) {
          throw new Error(`The event was added, but ${name} didn't go through: ${errorText(err)} Change it and tap Add again to finish.`);
        }
        done.push(name);
        setStepsDone([...done]);
      };
      if (invitees.length) await step("the invitations", "invitations", { usernames: invitees });
      if (repeat) await step("the repeat", "repeat", { frequency: repeat, until: until || null });
      if (reminders) await step("the reminders", "reminders", { minutes: reminders });
      if (limit.trim()) await step("the number who can come", "capacity", { capacity: Number(limit.trim()) });
      setConflicts(found);
      setCreating(false);
      // Undo only for a bare event made just now: once people are invited, it's cancelled from its page.
      const bare = !invitees.length && !repeat && !reminders && !limit.trim();
      toast(invitees.length ? `Event added and ${invitees.length} invited` : "Event added",
        bare ? undoAction(call, undoToken.current, () => void events.reload(), toast) : undefined);
      undoToken.current = undefined;
      setSelected(d);
      void events.reload();
    } catch (err) {
      setFormError(err instanceof Error && err.message.startsWith("The event was added") ? err.message : errorText(err));
    } finally {
      setBusy(false);
    }
  }

  // ---------------------------------------------------------------- invites
  const [answered, setAnswered] = useState(false);
  const answeredList = usePaged<Invite>(page === "invites" && answered ? "/calendar/invitations/mine/?status=answered" : null);
  refreshAnswered.current = () => void answeredList.reload();
  async function reply(inv: Invite, response: string) {
    // Same answer again, or Yes while already waiting for a place: nothing to send.
    if (response === inv.response || (response === "accepted" && inv.response === "waitlisted")) return;
    try {
      await call(`/calendar/events/${inv.event.id}/rsvp/`, { method: "POST", body: JSON.stringify({ response, note: inv.note || "" }) });
      toast(response === "accepted" ? "You're going" : response === "tentative" ? "Marked as maybe" : "Declined");
      void waiting.reload();
      void answeredList.reload();
    } catch (err) {
      toast(errorText(err));
    }
  }
  const inviteRow = (inv: Invite) => (
    <View key={inv.id} style={{ paddingVertical: 12, paddingHorizontal: 14, borderBottomWidth: 1, borderBottomColor: colors.border, gap: 8 }}>
      <Pressable accessibilityRole="button" onPress={() => router.push({ pathname: "/event/[id]", params: { id: inv.event.id } })}>
        <Text style={{ color: colors.text, fontFamily: FONT.strong, fontSize: 15 }}>{inv.event.title || "Untitled event"}</Text>
        <Meta>{[dayHeading(inv.event.all_day ? String(inv.event.starts_at).slice(0, 10) : isoDate(new Date(inv.event.starts_at))), timeRange(inv.event), inv.event.location, inv.event.calendar].filter(Boolean).join(" · ")}</Meta>
        {inv.response === "waitlisted" ? <Meta style={{ color: colors.warning }}>On the waiting list. You'll be told if a place opens.</Meta> : null}
      </Pressable>
      <Segmented label={`Your answer to ${inv.event.title}`} value={(inv.response === "waitlisted" ? "accepted" : inv.response || "pending") as "accepted"} onChange={(v) => void reply(inv, v)} options={[...REPLIES]} />
    </View>
  );

  // ---------------------------------------------------------------- calendars
  async function exportIcs() {
    try {
      await shareCalendar(session);
    } catch (err) {
      toast(errorText(err, "Could not export the calendar"));
    }
  }

  const monthName = month.toLocaleDateString("en-GB", { month: "long", year: "numeric" });
  const TITLES: Record<Page, string> = { month: "Calendar", agenda: "Agenda", invites: "Invites", calendars: "Calendars" };
  const pending = waiting.data?.count || 0;

  return (
    <Screen
      back
      title={TITLES[page]}
      onRefresh={() => { void events.refresh(); void waiting.reload(); void calendars.reload(); }}
      refreshing={events.refreshing}
      footer={
        <AreaBar
          value={page}
          onChange={setPage}
          pages={[
            { id: "month", label: "Month", icon: CalendarDays },
            { id: "agenda", label: "Agenda", icon: CalendarRange },
            { id: "invites", label: "Invites", icon: Mail, badge: pending || undefined },
            { id: "calendars", label: "Calendars", icon: Layers },
          ]}
          action={writable.length ? { label: "New event", icon: Plus, onPress: startNew } : undefined}
        />
      }
    >
      <OfflineNote at={events.offlineAt} />
      {page === "month" ? (
        <>
          <Card style={{ marginTop: 12 }}>
            <View style={{ flexDirection: "row", alignItems: "center", justifyContent: "space-between", paddingHorizontal: 4, paddingTop: 4 }}>
              <IconButton icon={ChevronLeft} label="Previous month" onPress={() => moveMonth(-1)} />
              <Pressable accessibilityRole="button" accessibilityLabel={`${monthName}. Go to today`} onPress={() => { setMonth(new Date(new Date().getFullYear(), new Date().getMonth(), 1)); setSelected(today); }}>
                <Text accessibilityRole="header" style={{ color: colors.text, fontFamily: FONT.bold, fontSize: 16 }}>{monthName}</Text>
              </Pressable>
              <IconButton icon={ChevronRight} label="Next month" onPress={() => moveMonth(1)} />
            </View>
            <View style={{ flexDirection: "row", paddingHorizontal: 8 }}>
              {WEEKDAYS.map((w, i) => (
                <Text key={i} style={{ flex: 1, textAlign: "center", color: colors["text-muted"], fontFamily: FONT.strong, fontSize: 12, paddingVertical: 6 }}>{w}</Text>
              ))}
            </View>
            <View style={{ flexDirection: "row", flexWrap: "wrap", paddingHorizontal: 8, paddingBottom: 8 }}>
              {grid.map((d) => {
                const key = isoDate(d);
                const inMonth = d.getMonth() === month.getMonth();
                const isSel = key === selected;
                const isToday = key === today;
                const count = (days.get(key)?.length || 0) + (extrasByDay.get(key)?.length || 0) + (datesByDay.get(key)?.length || 0);
                return (
                  <Pressable
                    key={key}
                    accessibilityRole="button"
                    accessibilityState={{ selected: isSel }}
                    accessibilityLabel={`${d.toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "long" })}${count ? `, ${count} ${count === 1 ? "item" : "items"}` : ""}`}
                    onPress={() => setSelected(key)}
                    style={{ width: "14.28%", height: 48, alignItems: "center", justifyContent: "center" }}
                  >
                    <View style={{ width: 38, height: 38, borderRadius: 19, alignItems: "center", justifyContent: "center", backgroundColor: isSel ? colors.text : "transparent", borderWidth: isToday && !isSel ? 1.5 : 0, borderColor: colors.accent }}>
                      <Text style={{ color: isSel ? colors.surface : inMonth ? colors.text : colors["text-muted"], fontFamily: isSel || isToday ? FONT.bold : FONT.body, fontSize: 14, opacity: inMonth ? 1 : 0.6 }}>{d.getDate()}</Text>
                    </View>
                    {count ? <View style={{ position: "absolute", bottom: 3, width: 5, height: 5, borderRadius: 3, backgroundColor: colors.accent }} /> : null}
                  </Pressable>
                );
              })}
            </View>
          </Card>
          {(["task", "reminder", "meeting"] as const).map((kind, i) => (
            <ToggleRow key={kind} label={`Show ${EXTRA_LABEL[kind].toLowerCase()}`} value={shown[kind]} onChange={(v) => setShown((cur) => ({ ...cur, [kind]: v }))} style={{ marginTop: i === 0 ? 10 : 0 }} />
          ))}

          {conflicts.length ? <View style={{ marginTop: 12 }}><ErrorNote message={`Saved, but it overlaps: ${conflicts.map((c) => c.title).join(", ")}.`} /></View> : null}

          <SectionHead title={dayHeading(selected)} aside={chosen.length + chosenExtras.length + chosenDates.length || undefined} />
          {events.loading ? <Skeleton rows={2} /> : events.error ? <ErrorNote message={events.error} onRetry={events.refresh} /> : chosen.length || chosenExtras.length || chosenDates.length ? (
            <Rows>
              {chosen.map(eventRow)}
              {chosenDates.map((x) => (
                <Row key={`inv-${x.investment_id}-${x.what}`} icon={Sprout} strong={false} title={x.title} meta="Investment, all day" onPress={() => router.push({ pathname: "/investment/[id]", params: { id: x.investment_id } })} />
              ))}
              {chosenExtras.map(extraRow)}
            </Rows>
          ) : (
            <Empty icon={CalendarDays}>Nothing on this day.</Empty>
          )}
        </>
      ) : page === "agenda" ? (
        <>
          <Segmented label="Which events" value={past ? "past" : "coming"} onChange={(v) => setPast(v === "past")} options={[{ id: "coming", label: "Coming up" }, { id: "past", label: "Past" }]} />
          <View style={{ height: 8 }} />
          {events.loading ? <Skeleton rows={4} /> : events.error ? <ErrorNote message={events.error} onRetry={events.refresh} /> : agendaDays.length ? (
            <LocalPages rows={agendaDays} resetKey={past ? "past" : "coming"}>
              {(keys) => keys.map((k) => (
                <View key={k} style={{ marginTop: 14 }}>
                  <Meta style={{ marginBottom: 6, marginLeft: 2, fontFamily: FONT.strong }}>{dayHeading(k)}</Meta>
                  <Rows>{(days.get(k) || []).map(eventRow)}{(extrasByDay.get(k) || []).map(extraRow)}</Rows>
                </View>
              ))}
            </LocalPages>
          ) : (
            <Empty icon={CalendarRange}>{past ? "Nothing in the last 90 days." : "Nothing in the next 60 days."}</Empty>
          )}
        </>
      ) : page === "invites" ? (
        <>
          <SectionHead title="Waiting for your answer" aside={pending || undefined} />
          <PagedList load={waiting} empty="No invitations waiting." emptyIcon={Mail}>
            {(rows) => <Card>{rows.map(inviteRow)}</Card>}
          </PagedList>
          <SectionHead title="Answered" action={{ label: answered ? "Hide" : "Show", onPress: () => setAnswered((v) => !v) }} />
          {answered ? (
            <PagedList load={answeredList} empty="Nothing answered yet." emptyIcon={Mail}>
              {(rows) => <Card>{rows.map(inviteRow)}</Card>}
            </PagedList>
          ) : null}
        </>
      ) : (
        <>
          <Meta style={{ marginTop: 4, marginBottom: 8 }}>Choose which calendars show.</Meta>
          {calendars.loading ? <Skeleton rows={3} /> : calendars.error ? <ErrorNote message={calendars.error} onRetry={calendars.refresh} /> : (calendars.data || []).length ? (
            <Card style={{ paddingHorizontal: 14 }}>
              {(calendars.data || []).map((c) => (
                <ToggleRow
                  key={c.id}
                  label={`${c.name}${c.who_sees ? ` · ${c.who_sees}` : ""}${c.my_access === "busy" ? " (busy times only)" : c.my_access === "manage" ? " · you manage it" : ""}`}
                  value={!hidden.includes(c.id)}
                  onChange={() => toggle(c.id)}
                />
              ))}
            </Card>
          ) : <Empty icon={Layers}>No calendars you can see.</Empty>}
          <SectionHead title={ON_WEB ? "In your own calendar" : "On your phone's calendar"} />
          <Rows>
            <Row icon={CalendarSync} title="Calendar on other apps" meta="Google Calendar, Apple Calendar and more. Stays up to date." onPress={() => router.push("/calendar-links")} />
            <Row icon={CalendarDays} title={ON_WEB ? "Get family events as a calendar file" : "Add family events to my phone's calendar"} meta="A one-time copy; it doesn't stay in sync." onPress={() => void exportIcs()} />
          </Rows>
        </>
      )}

      <Sheet open={creating} title="New event" onClose={() => setCreating(false)}>
        <Meta style={{ marginBottom: 12 }}>An event happens at a time and people attend it. Work to finish is a task; a reminder only nudges you.</Meta>
        <TextField label="Title" value={title} onChangeText={setTitle} placeholder="What's happening?" error={formError} />
        <Meta style={{ marginBottom: 2 }}>Calendar</Meta>
        <Chips label="Calendar" value={calendarId} onChange={setCalendarId} options={writable.map((c) => ({ id: c.id, label: c.my_access === "view" ? `${c.name} (proposal)` : c.name }))} />

        <Meta style={{ marginTop: 14, marginBottom: 2 }}>Invite people (optional)</Meta>
        <TextField label="Find people" value={findPeople} onChangeText={setFindPeople} placeholder="Name or @username" autoCapitalize="none" />
        {people
          .filter((p) => invitees.includes(p.username) || (findPeople.trim() && (p.name.toLowerCase().includes(findPeople.trim().toLowerCase().replace(/^@/, "")) || p.username.includes(findPeople.trim().toLowerCase().replace(/^@/, "")))))
          .slice(0, 8)
          .map((p) => (
            <CheckRow key={p.username} label={p.name} meta={`@${p.username}`} checked={invitees.includes(p.username)} onToggle={() => setInvitees((cur) => (cur.includes(p.username) ? cur.filter((x) => x !== p.username) : [...cur, p.username]))} />
          ))}
        {invitees.length ? (
          <View style={{ marginTop: 8, gap: 8 }}>
            <Meta>{`Find a time when all ${invitees.length + 1} of you are free:`}</Meta>
            <Chips label="How long" value={length} onChange={setLength} options={LENGTHS} />
            <LinkButton label="Suggest times" onPress={() => void findTime()} />
            {slots ? (
              slots.length ? (
                <Rows>
                  {slots.map((s) => (
                    <Row key={s.starts_at} strong={false} title={`${dayHeading(isoDate(new Date(s.starts_at)))}, ${hhmm(s.starts_at)} to ${hhmm(s.ends_at)}`} meta="Tap to use this time" onPress={() => pickSlot(s)} />
                  ))}
                </Rows>
              ) : <Meta>No time in the next week suits everyone.</Meta>
            ) : null}
            {slots && notShared.length ? <Meta>{`${notShared.length === 1 ? "One person doesn't" : `${notShared.length} people don't`} share their free time, so they aren't counted.`}</Meta> : null}
          </View>
        ) : null}

        <View style={{ marginTop: 14 }}>
          <DateField label="Date" value={date} onChange={setDate} />
        </View>
        <Segmented label="Timing" value={allDay} onChange={setAllDay} options={[{ id: "timed", label: "At a time" }, { id: "allday", label: "All day" }]} />
        {allDay === "timed" ? (
          <View style={{ flexDirection: "row", gap: 12, marginTop: 14 }}>
            <View style={{ flex: 1 }}><TimeField label="Starts" value={start} onChange={setStart} /></View>
            <View style={{ flex: 1 }}><TimeField label="Ends" value={end} onChange={setEnd} /></View>
          </View>
        ) : <View style={{ height: 14 }} />}
        <TextField label="Location (optional)" value={location} onChangeText={setLocation} />

        <Meta style={{ marginBottom: 2 }}>Repeat</Meta>
        <Chips label="Repeat" value={repeat} onChange={setRepeat} options={REPEATS} />
        {repeat ? <View style={{ marginTop: 8 }}><DateField label="Until (optional)" value={until} onChange={setUntil} /></View> : null}
        <Meta style={{ marginTop: 14, marginBottom: 2 }}>Reminders</Meta>
        {choosingTimes ? <Appear><ReminderTimes chosen={times} dated={dated} onChange={setReminders} /></Appear> : (
          <>
            <Body>{said(times, dated)}</Body>
            <LinkButton label="Change the reminders" onPress={() => setChoosingTimes(true)} />
          </>
        )}
        <View style={{ height: 14 }} />
        <TextField label="How many can come (optional)" value={limit} onChangeText={setLimit} keyboardType="number-pad" placeholder="No limit" />

        <Segmented label="Who sees the details" value={privacy} onChange={setPrivacy} options={[{ id: "open", label: "Show details" }, { id: "private", label: "Busy only" }]} />
        <Meta style={{ marginTop: 6, marginBottom: 16 }}>
          {privacy === "private" && writable.find((c) => c.id === calendarId)?.my_access === "view"
            ? "Whoever approves it can read it until they answer. Everyone else sees only that you're busy."
            : "Busy only hides what it is from everyone you don't invite."}
        </Meta>
        <PrimaryButton label={invitees.length ? `Add event and invite ${invitees.length}` : "Add event"} onPress={create} busy={busy} />
      </Sheet>
      <ReasonSheet open={Boolean(freeing)} title="Free this time?" intro={`Whoever made this private event has left the family.${freeing?.repeats ? " It repeats, and every one of them goes." : ""}`} submitLabel="Free this time" destructive
        onClose={() => setFreeing(null)} onSubmit={async () => { await call(`/calendar/events/${freeing!.id}/free/`, { method: "POST" }); toast("The time is free."); await events.reload(); }} />
    </Screen>
  );
}
