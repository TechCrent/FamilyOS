"use client";

import { useCallback, useEffect, useState } from "react";
import { RecordDocuments } from "@/components/RecordDocuments";
import { CalendarClock, MapPin, Repeat, User } from "lucide-react";
import { API_BASE, apiFetch, authFetch } from "@/lib/api";
import { askForm } from "@/components/ui/ask";
import { ActionMenu } from "@/components/ui/ActionMenu";
import { Button } from "@/components/ui/Button";
import { DetailSection } from "@/components/ui/Detail";
import { list, text, type FormValues } from "@/components/ui/FormDialog";
import { LoadState } from "@/components/ui/LoadState";
import { Notice } from "@/components/ui/Notice";
import { PersonPicker } from "@/components/ui/PersonPicker";
import { Status } from "@/components/ui/Status";
import { getFamilyGroupId, getToken } from "@/lib/session";
import { formatDate, formatTime, labelFor, statusTone } from "@/lib/format";
import { DATE_MIN, dateMax } from "@/lib/dates";
import { directionsTo } from "@/lib/directions";
import { beforeLabel, choices, said } from "@/lib/reminderTimes";
import { SearchSelect } from "@/components/ui/SearchSelect";
import { addEach, usePersonNames } from "@/lib/addMany";
import { useCrumb } from "@/components/ui/Crumbs";
import { CRUMB_LEVEL } from "@/lib/crumbs";

type Full = {
  id: string;
  title: string;
  starts_at: string;
  ends_at: string;
  location: string;
  description?: string;
  all_day?: boolean;
  event_type?: string;
  status: string;
  owner: string;
  owner_name?: string;
  my_edit: "manage" | "contribute" | null;
  /** Private, and not for this person. */
  busy_only?: boolean;
  first_occurrence?: boolean;
  can?: Record<string, boolean>;
  my_invitation?: { id: string; response: string; muted: boolean } | null;
  repeat: { frequency: string; interval: number; weekdays: number[]; until: string | null; count: number | null } | null;
  reminder_minutes: number[];
  capacity: number | null;
};
type Invitation = { id: string; who: string; username: string | null; guest: boolean; guest_email: string | null; response: string; note: string; attendance: string; is_me: boolean };
type Conflict = { title: string; starts_at: string; ends_at: string };

const RESPONSE: Record<string, string> = { pending: "Awaiting reply", accepted: "Coming", tentative: "Maybe", declined: "Not coming", waitlisted: "Waiting list" };
const RESPONSE_TONE: Record<string, "success" | "warning" | "danger" | "neutral"> = { accepted: "success", tentative: "warning", declined: "danger", pending: "neutral", waitlisted: "warning" };
/** The server's event types (calendars/models.py Event.EventType). */
export const EVENT_TYPES = [
  { value: "appointment", label: "Appointment" }, { value: "meeting", label: "Meeting" }, { value: "ceremony", label: "Ceremony" },
  { value: "celebration", label: "Celebration" }, { value: "conference", label: "Conference" }, { value: "gathering", label: "Family gathering" },
  { value: "business", label: "Business event" }, { value: "official_function", label: "Official function" },
  { value: "educational", label: "Educational event" }, { value: "virtual", label: "Virtual meeting" },
  { value: "programme", label: "Multi-day programme" }, { value: "other", label: "Other" },
];
const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

function call<T>(path: string, method = "GET", body?: unknown) {
  return apiFetch<T>(`/calendar${path}`, { method, token: getToken(), familyGroupId: getFamilyGroupId(), body: body === undefined ? undefined : JSON.stringify(body) });
}

function when(iso: string) {
  return new Date(iso).toLocaleString("en-GB", { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
}

export function ConflictNote({ conflicts }: { conflicts: Conflict[] }) {
  if (!conflicts.length) return null;
  return (
    <Notice>
      Heads up: this overlaps {conflicts.map((c) => `${c.title} (${when(c.starts_at)})`).join(", ")}. It was still saved.
    </Notice>
  );
}

export function EventDetail({ id, occurrence, onChanged, onClose }: { id: string; occurrence: string | null; onChanged: () => void; onClose: () => void }) {
  const [e, setE] = useState<Full | null>(null);
  useCrumb(CRUMB_LEVEL.record, e?.title, onClose);
  const [invites, setInvites] = useState<Invitation[]>([]);
  const personName = usePersonNames("username");
  const [error, setError] = useState<string | null>(null);
  const [conflicts, setConflicts] = useState<Conflict[]>([]);
  const [loadedAt, setLoadedAt] = useState(0);
  const [note, setNote] = useState("");
  const [info, setInfo] = useState<string | null>(null);
  const [history, setHistory] = useState<{ action: string; actor: string | null; reason: string; at: string }[] | null>(null);

  const load = useCallback(async () => {
    try {
      // One occurrence of a repeating event comes with its own date and times.
      const at = occurrence ? `?occurrence=${encodeURIComponent(occurrence)}` : "";
      const [ev, inv] = await Promise.all([call<Full>(`/events/${id}/${at}`), call<Invitation[]>(`/events/${id}/invitations/`).catch(() => [] as Invitation[])]);
      setE(ev);
      setInvites(inv);
      setLoadedAt(Date.now());
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load the event");
    }
  }, [id, occurrence]);

  useEffect(() => {
    void Promise.resolve().then(load);
  }, [load]);

  /** Writes from dialogs rethrow so the dialog keeps its input; others show here. */
  async function run(fn: () => Promise<unknown>, fromDialog = false, done?: string) {
    setError(null);
    setInfo(null);
    try {
      const now = await fn();
      if ((now as { busy_only?: boolean } | null)?.busy_only) {
        // A private event someone else made: once it is answered it is closed to whoever answered.
        onChanged();
        onClose();
        return;
      }
      if (done) setInfo(done);
    } catch (err) {
      if (fromDialog) throw err;
      setError(err instanceof Error ? err.message : "Something went wrong");
      return;
    }
    await load();
    onChanged();
  }

  if (!e) return error ? <p className="ui-error" role="alert">{error}</p> : <LoadState label="Loading the event" />;
  if (e.busy_only) return <p className="muted">Busy. This event is private.</p>;
  const ev = e;
  const manage = ev.my_edit === "manage";
  const mine = invites.find((i) => i.is_me);
  const started = new Date(ev.starts_at).getTime() < loadedAt;
  const occ = occurrence ? { original_start: occurrence } : null;
  const coming = invites.filter((i) => i.response === "accepted").length;
  const sameDay = new Date(ev.starts_at).toDateString() === new Date(ev.ends_at).toDateString();

  function inviteFamily() {
    void askForm({
      title: "Invite family",
      submitLabel: "Invite",
      fields: [{ name: "usernames", label: "People", type: "people", valueKey: "username", required: true, taken: invites.map((i) => i.username || "").filter(Boolean) }],
      onSubmit: (v: FormValues) => run(() => call(`/events/${ev.id}/invitations/`, "POST", { usernames: list(v, "usernames") }), true),
    });
  }

  function inviteGuest() {
    void askForm({
      title: "Invite a guest",
      intro: "For someone without an account. They get an email with a link to reply.",
      submitLabel: "Email the invitation",
      fields: [
        { name: "name", label: "Name", type: "text", required: true },
        { name: "email", label: "Email", type: "email", required: true },
      ],
      onSubmit: async (v: FormValues) => {
        let failed = false;
        await run(async () => {
          const rows = await call<{ email_failed?: boolean }[]>(`/events/${ev.id}/invitations/`, "POST", { guests: [{ name: text(v, "name"), email: text(v, "email") }] });
          failed = rows.some((r) => r.email_failed);
        }, true);
        // Say so when the email didn't go.
        if (failed) setError("The guest is on the list, but the invitation email couldn't be sent. Let them know another way.");
      },
    });
  }

  function setCapacity() {
    void askForm({
      title: "Places",
      submitLabel: "Save",
      fields: [{ name: "capacity", label: "How many places", type: "number", min: 1, defaultValue: ev.capacity ? String(ev.capacity) : "", help: "Leave blank for no limit." }],
      onSubmit: (v: FormValues) => run(() => call(`/events/${ev.id}/capacity/`, "POST", { capacity: text(v, "capacity") }), true),
    });
  }

  function setReminders() {
    void askForm({
      title: "Reminders",
      submitLabel: "Save",
      fields: choices(ev.reminder_minutes, ev.all_day).map((m) => ({ name: `m${m}`, label: beforeLabel(m, ev.all_day), type: "checkbox" as const, defaultValue: ev.reminder_minutes.includes(m) })),
      onSubmit: (v: FormValues) =>
        run(() => call(`/events/${ev.id}/reminders/`, "POST", { minutes: choices(ev.reminder_minutes, ev.all_day).filter((m) => v[`m${m}`] === true) }), true),
    });
  }

  function makeRepeat() {
    void askForm({
      title: "Make it repeat",
      submitLabel: "Repeat",
      fields: [
        { name: "frequency", label: "How often", type: "select", required: true, defaultValue: "weekly", options: ["daily", "weekly", "monthly", "yearly"].map((f) => ({ value: f, label: labelFor(f) })) },
        { name: "interval", label: "Every", type: "number", min: 1, defaultValue: "1", help: "1 means every time, 2 every other, and so on." },
        ...DAYS.map((d, i) => ({ name: `wd${i}`, label: `On ${d} (weekly only)`, type: "checkbox" as const })),
        { name: "until", label: "Until", type: "date", min: ev.starts_at.slice(0, 10), help: "On or after the event's first day." },
      ],
      onSubmit: (v: FormValues) => {
        const frequency = text(v, "frequency");
        const weekdays = DAYS.map((_, i) => i).filter((i) => v[`wd${i}`] === true);
        return run(() => call(`/events/${ev.id}/repeat/`, "POST", {
          frequency, interval: Number(text(v, "interval")) || 1, weekdays: frequency === "weekly" ? weekdays : [], until: text(v, "until") || null,
        }), true);
      },
    });
  }

  function skipOccurrence() {
    void askForm({
      title: "Skip this occurrence",
      submitLabel: "Skip it",
      fields: [{ name: "reason", label: "Why", type: "textarea", help: "Invitees will see this. Optional." }],
      onSubmit: async (v: FormValues) => {
        await run(() => call(`/events/${ev.id}/occurrences/`, "POST", { action: "skip", ...occ, reason: text(v, "reason") }), true);
        onClose();
      },
    });
  }

  function moveOccurrence() {
    void askForm({
      title: "Move this occurrence",
      submitLabel: "Move it",
      fields: [
        { name: "day", label: "Date", type: "date", required: true },
        { name: "time", label: "Time", type: "time", required: true, defaultValue: "09:00" },
      ],
      onSubmit: (v: FormValues) =>
        run(() => call(`/events/${ev.id}/occurrences/`, "POST", { action: "change", ...occ, starts_at: new Date(`${text(v, "day")}T${text(v, "time")}`).toISOString() }), true),
    });
  }

  const can = ev.can || {};
  const day = (iso: string) => new Date(iso).toLocaleDateString("en-CA");
  const clock = (iso: string) => new Date(iso).toTimeString().slice(0, 5);
  const everyOne = ev.repeat ? " This changes every occurrence." : "";

  function editEvent() {
    void askForm({
      title: "Edit the event",
      intro: everyOne.trim() || undefined,
      submitLabel: "Save",
      fields: [
        ...(can.edit ? [{ name: "title", label: "Title", type: "text" as const, required: true, defaultValue: ev.title }] : []),
        { name: "location", label: "Where", type: "text", defaultValue: ev.location || "" },
        { name: "description", label: "Details", type: "textarea", defaultValue: ev.description || "" },
        ...(can.edit ? [{ name: "event_type", label: "Type", type: "select" as const, defaultValue: ev.event_type || "other", options: EVENT_TYPES }] : []),
      ],
      onSubmit: (v: FormValues) => run(() => call(`/events/${ev.id}/`, "PATCH", can.edit
        ? { title: text(v, "title"), location: text(v, "location"), description: text(v, "description"), event_type: text(v, "event_type") }
        : { location: text(v, "location"), description: text(v, "description") }), true, "Event saved."),
    });
  }

  function retime() {
    void askForm({
      title: "Change the time",
      intro: `Everyone invited is told.${everyOne}`,
      submitLabel: "Save",
      fields: [
        { name: "day", label: "Day", type: "date", required: true, defaultValue: day(ev.starts_at) },
        { name: "start", label: "Starts", type: "time", required: true, defaultValue: clock(ev.starts_at) },
        { name: "end", label: "Ends", type: "time", required: true, defaultValue: clock(ev.ends_at) },
      ],
      onSubmit: (v: FormValues) => run(() => call(`/events/${ev.id}/`, "PATCH", {
        starts_at: new Date(`${text(v, "day")}T${text(v, "start")}`).toISOString(), ends_at: new Date(`${text(v, "day")}T${text(v, "end")}`).toISOString(),
      }), true, "Time changed; everyone invited is told."),
    });
  }

  function cancelEvent() {
    void askForm({
      title: "Cancel the event",
      intro: "Everyone invited is told.",
      submitLabel: "Cancel the event",
      destructive: true,
      fields: [{ name: "reason", label: "Why is it cancelled?", type: "textarea", required: ev.status === "confirmed" }],
      onSubmit: (v: FormValues) => run(() => call(`/events/${ev.id}/status/`, "POST", { status: "cancelled", reason: text(v, "reason") }), true, "Event cancelled."),
    });
  }

  function addOrganiser() {
    void askForm({
      title: "Add an organiser",
      submitLabel: "Add",
      fields: [
        { name: "usernames", label: "People", type: "people", valueKey: "username", required: true },
        { name: "role", label: "They may", type: "select", required: true, defaultValue: "organiser",
          options: [{ value: "organiser", label: "Change the event" }, { value: "contributor", label: "Change the details and place" }] },
      ],
      onSubmit: (v: FormValues) => run(() => addEach("usernames", list(v, "usernames"), personName, (username) => call(`/events/${ev.id}/organisers/`, "POST", { username, role: text(v, "role") })), true, "Organisers added."),
    });
  }

  async function showHistory() {
    try {
      const rows = await call<{ action: string; actor: string | null; reason: string; at: string }[]>(`/events/${ev.id}/history/`);
      setHistory(rows);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load the history");
    }
  }

  function splitOccurrence() {
    void askForm({
      title: "Change this and later ones",
      submitLabel: "Change",
      fields: [{ name: "location", label: "From this occurrence on, the location becomes", type: "text" }],
      onSubmit: (v: FormValues) => run(() => call(`/events/${ev.id}/occurrences/`, "POST", { action: "split", ...occ, location: text(v, "location") }), true),
    });
  }

  return (
    <article aria-label="Event details" className="event-detail">
      <header className="event-head">
        <p className="event-date">{formatDate(ev.starts_at, { weekday: true })}</p>
        <h2 className="event-title">{ev.title}</h2>
        {ev.status && ev.status !== "confirmed" ? <Status tone={statusTone(ev.status)}>{labelFor(ev.status)}</Status> : null}
        <ActionMenu actions={[
          { label: "Edit details", onSelect: editEvent, hidden: !(can.edit || can.contribute) },
          { label: "Change the time", onSelect: retime, hidden: !can.edit || Boolean(ev.all_day) },
          { label: "Confirm it", onSelect: () => void run(() => call(`/events/${ev.id}/status/`, "POST", { status: "confirmed" }), false, "Event confirmed."), hidden: !can.confirm },
          { label: "Add an organiser", onSelect: addOrganiser, hidden: !can.organisers },
          { label: "History", onSelect: () => void showHistory(), hidden: !can.history },
          { label: "Archive", onSelect: () => void run(() => call(`/events/${ev.id}/archive/`, "POST"), false, "Event archived."), hidden: !can.archive },
          { label: "Restore", onSelect: () => void run(() => call(`/events/${ev.id}/restore/`, "POST"), false, "Event restored."), hidden: !can.restore },
          { label: "Cancel the event", destructive: true, onSelect: cancelEvent, hidden: !can.cancel },
        ]} />
      </header>
      {error ? <p role="alert" className="ui-error">{error}</p> : null}
      {info ? <Notice onDismiss={() => setInfo(null)}>{info}</Notice> : null}
      {history ? (
        <DetailSection title="History" action={<Button type="button" size="small" variant="quiet" onClick={() => setHistory(null)}>Hide</Button>}>
          {history.length ? (
            <ul className="plain-list">
              {history.map((h, i) => (
                <li key={i}><span>{labelFor(h.action)}{h.actor ? ` · ${h.actor}` : ""}{h.reason ? <span className="muted small"> · {h.reason}</span> : null}</span>
                  <span className="muted small">{when(h.at)}</span></li>
              ))}
            </ul>
          ) : <p className="muted">Nothing recorded yet.</p>}
        </DetailSection>
      ) : null}
      <ConflictNote conflicts={conflicts} />

      <ul className="event-facts">
        <li><CalendarClock size={16} aria-hidden="true" />{ev.all_day ? "All day" : <>{formatTime(ev.starts_at)} to {sameDay ? formatTime(ev.ends_at) : when(ev.ends_at)}</>}</li>
        {ev.location ? <li><MapPin size={16} aria-hidden="true" />{ev.location} <a href={directionsTo(ev.location)} target="_blank" rel="noreferrer">Directions</a></li> : null}
        <li><User size={16} aria-hidden="true" />Organised by {ev.owner_name || ev.owner}</li>
        {ev.repeat ? (
          <li>
            <Repeat size={16} aria-hidden="true" />
            Repeats {ev.repeat.interval > 1 ? `every ${ev.repeat.interval} ` : ""}{labelFor(ev.repeat.frequency).toLowerCase()}
            {ev.repeat.weekdays.length ? ` on ${ev.repeat.weekdays.map((d) => DAYS[d]).join(", ")}` : ""}
            {ev.repeat.until ? ` until ${formatDate(ev.repeat.until)}` : ""}
          </li>
        ) : null}
      </ul>

      {mine ? (
        <section className="rsvp-block" aria-label="Your reply">
          <p className="rsvp-question">Are you coming?</p>
          <div className="segmented" role="radiogroup" aria-label="Your reply">
            {(["accepted", "tentative", "declined"] as const).map((r) => (
              <button
                key={r}
                type="button"
                role="radio"
                aria-checked={mine.response === r}
                onClick={() => void run(async () => {
                  const res = await call<{ conflicts: Conflict[] }>(`/events/${ev.id}/rsvp/`, "POST", { response: r, note });
                  setConflicts(res.conflicts || []);
                }, false, "Reply sent.")}
              >
                {r === "accepted" ? "Yes" : r === "tentative" ? "Maybe" : "No"}
              </button>
            ))}
          </div>
          <input aria-label="Note to the organiser" value={note} onChange={(x) => setNote(x.target.value)} placeholder="Note to the organiser (optional, sent with your reply)" />
        </section>
      ) : null}

      <DetailSection
        title={ev.capacity ? `Invited · ${coming} of ${ev.capacity} places taken` : "Invited"}
        isEmpty={!invites.length}
        empty="Nobody invited yet."
        action={manage ? (
          <ActionMenu
            label="Invite"
            actions={[
              { label: "Invite family", onSelect: inviteFamily },
              { label: "Invite a guest by email", onSelect: inviteGuest },
            ]}
          />
        ) : null}
      >
        <ul className="plain-list">
          {invites.map((i) => (
            <li key={i.id}>
              <span>
                <strong>{i.who}</strong>
                {i.note ? <span className="muted small"> · “{i.note}”</span> : null}
              </span>
              <span className="cluster">
                <Status tone={RESPONSE_TONE[i.response] || "neutral"}>{RESPONSE[i.response] || labelFor(i.response)}</Status>
                {manage && started ? (
                  <SearchSelect aria-label={`Attendance of ${i.who}`} value={i.attendance} onChange={(x) => void run(() => call(`/invitations/${i.id}/`, "POST", { attendance: x.target.value }))}>
                    <option value="">Attendance</option>
                    <option value="in_person">Came in person</option>
                    <option value="virtual">Joined online</option>
                    <option value="absent">Didn&apos;t come</option>
                  </SearchSelect>
                ) : i.attendance ? <span className="muted small">{labelFor(i.attendance)}</span> : null}
                {manage ? <Button type="button" size="small" variant="quiet" onClick={() => void run(() => call(`/invitations/${i.id}/`, "DELETE"))}>Remove</Button> : null}
              </span>
            </li>
          ))}
        </ul>
      </DetailSection>

      {manage ? (
        <DetailSection title="Settings">
          <dl className="setting-rows">
            <div>
              <dt>Places</dt>
              <dd>{ev.capacity ? ev.capacity : "No limit"}</dd>
              <dd><Button type="button" size="small" variant="quiet" onClick={setCapacity}>Change</Button></dd>
            </div>
            <div>
              <dt>Reminders</dt>
              <dd>{said(ev.reminder_minutes, ev.all_day)}</dd>
              <dd><Button type="button" size="small" variant="quiet" onClick={setReminders}>Change</Button></dd>
            </div>
            <div>
              <dt>Repeat</dt>
              <dd>{ev.repeat ? "Repeats" : "Doesn't repeat"}</dd>
              <dd>
                {ev.repeat ? (
                  <Button type="button" size="small" variant="quiet" onClick={() => void run(() => call(`/events/${ev.id}/repeat/`, "POST", { frequency: "" }))}>Stop repeating</Button>
                ) : (
                  <Button type="button" size="small" variant="quiet" onClick={makeRepeat}>Make it repeat</Button>
                )}
              </dd>
            </div>
          </dl>
          {ev.repeat && occ ? (
            <div className="occurrence-actions">
              <p className="muted small">This occurrence only:</p>
              <div className="cluster">
                <Button type="button" size="small" variant="secondary" onClick={moveOccurrence}>Move it</Button>
                {ev.first_occurrence ? null : <Button type="button" size="small" variant="secondary" onClick={splitOccurrence}>Change this and later ones</Button>}
                <Button type="button" size="small" variant="destructive" onClick={skipOccurrence}>Skip it</Button>
              </div>
            </div>
          ) : null}
        </DetailSection>
      ) : null}
      {ev.my_invitation ? (
        <p className="muted small">
          {ev.my_invitation.muted ? "Your reminders for this event are muted. " : null}
          <Button type="button" size="small" variant="quiet" onClick={() => void run(() => call(`/events/${ev.id}/reminders/`, "POST", { muted: !ev.my_invitation?.muted }), false,
            ev.my_invitation?.muted ? "Your reminders are back on." : "Your reminders are muted.")}>
            {ev.my_invitation.muted ? "Unmute" : "Mute reminders for me"}
          </Button>
        </p>
      ) : null}
      {/* Documents on this record; hidden when not allowed. */}
      <RecordDocuments recordType="Event" recordId={id} />
    </article>
  );
}

type Busy = { username: string; shared: boolean; busy: { starts_at: string; ends_at: string; kind: string }[] };

/** Find a time, share free/busy (never what), and export. */
export function PlannerSection() {
  const [users, setUsers] = useState<string[]>([]);
  const [duration, setDuration] = useState("60");
  const [day, setDay] = useState(new Date().toISOString().slice(0, 10));
  const [result, setResult] = useState<{ slots: { starts_at: string; ends_at: string }[]; not_shared: string[] } | null>(null);
  const [busy, setBusy] = useState<Busy[]>([]);
  const [error, setError] = useState<string | null>(null);

  async function find() {
    setError(null);
    const listed = users.join(",");
    const tz = Intl.DateTimeFormat().resolvedOptions().timeZone;
    try {
      const [s, b] = await Promise.all([
        call<{ slots: { starts_at: string; ends_at: string }[]; not_shared: string[] }>(`/suggest/?users=${encodeURIComponent(listed)}&duration=${duration}&date=${day}&tz=${encodeURIComponent(tz)}`),
        call<Busy[]>(`/availability/?users=${encodeURIComponent(listed)}&start=${day}`),
      ]);
      setResult(s);
      setBusy(b);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not check availability");
    }
  }

  function exportIcs() {
    // Choose the dates to export; it used to be fixed at the next 90 days.
    const today = new Date().toLocaleDateString("en-CA");
    const later = new Date(Date.now() + 90 * 864e5).toLocaleDateString("en-CA");
    void askForm({
      title: "Export my calendar (.ics)",
      submitLabel: "Export",
      fields: [
        { name: "from", label: "From", type: "date", required: true, defaultValue: today },
        { name: "to", label: "To", type: "date", required: true, defaultValue: later },
      ],
      onSubmit: async (v: FormValues) => {
        if (text(v, "to") < text(v, "from")) throw new Error("The end date has to be on or after the start date.");
        await downloadIcs(new Date(`${text(v, "from")}T00:00:00`).toISOString(), new Date(`${text(v, "to")}T23:59:59`).toISOString());
      },
    });
  }

  async function downloadIcs(start: string, end: string) {
    const res = await authFetch(`${API_BASE}/calendar/export.ics?start=${encodeURIComponent(start)}&end=${encodeURIComponent(end)}`, { headers: { "X-Family-Group-Id": getFamilyGroupId() ?? "" } });
    if (!res.ok) return setError("Export failed.");
    const url = URL.createObjectURL(await res.blob());
    const a = document.createElement("a");
    a.href = url;
    a.download = "familyos.ics";
    a.click();
    URL.revokeObjectURL(url);
  }

  return (
    <div className="planner">
      <p className="muted small">Uses only the busy times people already share with you, never what their events are.</p>
      {error ? <p role="alert" className="ui-error">{error}</p> : null}
      <form className="stack tight" onSubmit={(x) => { x.preventDefault(); void find(); }}>
        <PersonPicker label="With whom" multiple valueKey="username" value={users} onChange={setUsers} />
        <div className="form-grid">
          <label className="ui-field">
            How long
            <SearchSelect value={duration} onChange={(x) => setDuration(x.target.value)}>
              {[30, 60, 90, 120, 180].map((m) => <option key={m} value={m}>{m} minutes</option>)}
            </SearchSelect>
          </label>
          <label className="ui-field">
            From
            <input type="date" min={DATE_MIN} max={dateMax()} value={day} onChange={(x) => setDay(x.target.value)} />
          </label>
        </div>
        <div className="cluster">
          <Button type="submit">Suggest times</Button>
          <Button type="button" variant="quiet" onClick={() => void exportIcs()}>Export my calendar (.ics)</Button>
        </div>
      </form>
      {result ? (
        <section className="planner-results" aria-label="Suggested times">
          {result.slots.length ? (
            <ul className="plain-list">
              {result.slots.map((s) => (
                <li key={s.starts_at}>
                  <span>{when(s.starts_at)}</span>
                  <span className="muted small">to {formatTime(s.ends_at)}</span>
                </li>
              ))}
            </ul>
          ) : (
            <p className="empty-line">No shared free time found in the next week between 8:00 and 20:00.</p>
          )}
          {result.not_shared.length ? <p className="muted small">Not counted (they don&apos;t share their availability with you): {result.not_shared.join(", ")}.</p> : null}
          {busy.filter((b) => b.shared).map((b) => (
            <p key={b.username} className="muted small">{b.username}: busy {b.busy.length ? b.busy.slice(0, 6).map((x) => when(x.starts_at)).join(", ") : "nothing"}{b.busy.length > 6 ? " and more" : ""}</p>
          ))}
        </section>
      ) : null}
    </div>
  );
}
