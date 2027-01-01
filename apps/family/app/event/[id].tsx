import { AskAboutThis } from "@/design/AskAboutThis";
import { useCallback, useEffect, useState } from "react";
import { RecordDocuments } from "@/design/RecordDocuments";
import { View } from "react-native";
import { router, useLocalSearchParams } from "expo-router";
import { MoreHorizontal, Users } from "lucide-react-native";
import { ActionSheet, Body, Card, Empty, ErrorNote, Facts, Meta, Row, Rows, Screen, SectionHead, Segmented, Sheet, Skeleton, StatusDot, TextField, Title, useToast } from "@/design/ui";
import { ChoiceSheet, type ChoiceField } from "@/design/ChoiceSheet";
import { ReasonSheet } from "@/design/forms";
import { formatRelative } from "@/lib/format";
import { errorText, loadError } from "@/lib/api";
import { addEach } from "@/lib/addMany";
import { timeRange, type Conflict } from "@/lib/calendar";
import { formatDate, labelFor } from "@/lib/format";
import { useMemberNames } from "@/lib/members";
import { useSession } from "@/lib/session";
import { useRecordNav } from "@/lib/navigation";
import { AddToPhoneCalendar } from "@/design/AddToPhoneCalendar";
import { Directions, RemindersOn } from "@/design/ReminderParts";

type Full = {
  id: string;
  /** Private, and not for this person: only when it is. */
  busy_only?: boolean;
  title: string;
  starts_at: string;
  ends_at: string;
  all_day?: boolean;
  location: string;
  description?: string;
  reminder_minutes: number[];
  rings?: boolean;
  can_ring?: boolean;
  status: string;
  owner: string;
  organisers?: { id: string; username: string; role: string }[];
  /** What this person may do now, from the server. */
  can?: Record<string, boolean>;
  my_invitation?: { id: string; response: string; muted: boolean } | null;
  my_edit: "manage" | "contribute" | null;
  repeat: { frequency: string; interval: number; until: string | null } | null;
  capacity: number | null;
};
type Invitation = { id: string; who: string; username: string | null; guest: boolean; response: string; note: string; is_me: boolean };
type Reply = "accepted" | "tentative" | "declined";

const RESPONSE: Record<string, string> = { pending: "Awaiting reply", accepted: "Coming", tentative: "Maybe", declined: "Not coming", waitlisted: "Waiting list" };
const RESPONSE_TONE: Record<string, "success" | "warning" | "danger" | "neutral"> = { accepted: "success", tentative: "warning", declined: "danger", pending: "neutral", waitlisted: "warning" };

/** One event: when and where, your reply, and who else is invited. */
export default function EventScreen() {
  const { id, at } = useLocalSearchParams<{ id: string; at?: string }>();
  const nav = useRecordNav("Event", id);
  const { call } = useSession();
  const toast = useToast();
  const { nameOf, members } = useMemberNames();
  const [ev, setEv] = useState<Full | null>(null);
  const [invites, setInvites] = useState<Invitation[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [note, setNote] = useState("");
  const [saving, setSaving] = useState(false);
  const [conflicts, setConflicts] = useState<Conflict[]>([]);
  const [refreshing, setRefreshing] = useState(false);
  const [menu, setMenu] = useState(false);
  const [form, setForm] = useState<{ title: string; intro?: string; submitLabel: string; fields: ChoiceField[];
    run: (v: Record<string, string>) => Promise<void> } | null>(null);
  const [cancelling, setCancelling] = useState(false);
  const [removing, setRemoving] = useState<Invitation | null>(null);
  const [history, setHistory] = useState<{ action: string; actor: string | null; reason: string; at: string }[] | null>(null);

  const load = useCallback(async () => {
    try {
      const [e, inv] = await Promise.all([
        call<Full>(`/calendar/events/${id}/`),
        call<Invitation[]>(`/calendar/events/${id}/invitations/`).catch(() => [] as Invitation[]),
      ]);
      setEv(e);
      setInvites(inv);
      setError(null);
    } catch (err) {
      setError(loadError(err, "Could not load the event"));
    }
  }, [call, id]);
  useEffect(() => {
    void load();
  }, [load]);

  if (!ev) return <Screen back pin={nav} title=" ">{error ? <ErrorNote message={error} onRetry={() => void load()} /> : <Skeleton rows={3} />}</Screen>;

  if (ev.busy_only) {
    return (
      <Screen back pin={nav} title="Busy">
        <Meta style={{ marginTop: 8 }}>{`${formatDate(at || ev.starts_at, { weekday: true })} · ${timeRange({ all_day: Boolean(ev.all_day), starts_at: ev.starts_at, ends_at: ev.ends_at })}`}</Meta>
        <Body style={{ marginTop: 12 }}>This event is private.</Body>
      </Screen>
    );
  }

  const mine = invites.find((i) => i.is_me);
  const coming = invites.filter((i) => i.response === "accepted").length;
  // A repeating event opened from one occurrence shows that occurrence's day.
  const shownStart = at || ev.starts_at;
  const allDay = Boolean(ev.all_day) || (/^\d{4}-\d{2}-\d{2}$/.test(ev.starts_at));
  // Its end keeps the event's length from the occurrence's own start.
  const shownEnd = at ? new Date(new Date(at).getTime() + (new Date(ev.ends_at).getTime() - new Date(ev.starts_at).getTime())).toISOString() : ev.ends_at;
  const can = ev.can || {};
  const base = `/calendar/events/${id}`;
  const send = (path: string, body?: unknown, method = "POST") => call(path, { method, body: body === undefined ? undefined : JSON.stringify(body) });
  const saveFrom = async (fn: () => Promise<unknown>, done: string) => {
    const now = await fn();
    toast(done);
    // A private event someone else made: once it is answered it is closed to whoever answered.
    if ((now as { busy_only?: boolean } | null)?.busy_only) return router.canGoBack() ? router.back() : router.replace("/calendar");
    await load();
  };
  async function quick(fn: () => Promise<unknown>, done: string) {
    setError(null);
    try {
      await saveFrom(fn, done);
    } catch (err) {
      setError(errorText(err));
    }
  }
  const people = (members.data || []).filter((m) => m.username).map((m) => ({ id: m.username as string, label: m.display_name }));
  const day = (iso: string) => new Date(iso).toLocaleDateString("en-CA");
  const time = (iso: string) => new Date(iso).toTimeString().slice(0, 5);
  const hhmm = (v: string) => (/^([01]\d|2[0-3]):[0-5]\d$/.test(v) ? null : "Write the time as HH:MM, e.g. 14:30.");
  const series = ev.repeat ? " Changes apply to every occurrence." : "";
  const actions: { label: string; destructive?: boolean; onPress: () => void }[] = [
    ...(can.edit || can.contribute ? [{
      label: "Edit details",
      onPress: () => setForm({
        title: "Edit the event", intro: series.trim() || undefined, submitLabel: "Save",
        fields: [
          ...(can.edit ? [{ name: "title", label: "Title", initial: ev.title, required: true }] : []),
          { name: "location", label: "Where", initial: ev.location || "" },
          { name: "description", label: "Details", initial: ev.description || "", multiline: true },
        ],
        run: (v) => saveFrom(() => send(`${base}/`, v, "PATCH"), "Saved."),
      }),
    }] : []),
    ...(can.edit && !allDay ? [{
      label: "Change the time",
      onPress: () => setForm({
        title: "Change the time", intro: `Everyone invited is told.${series}`, submitLabel: "Save",
        fields: [
          { name: "day", label: "Day", kind: "date" as const, initial: day(ev.starts_at), required: true },
          { name: "start", label: "Starts (HH:MM)", initial: time(ev.starts_at), required: true, check: hhmm },
          { name: "end", label: "Ends (HH:MM)", initial: time(ev.ends_at), required: true, check: hhmm },
        ],
        run: (v) => saveFrom(() => send(`${base}/`, {
          starts_at: new Date(`${v.day}T${v.start}`).toISOString(), ends_at: new Date(`${v.day}T${v.end}`).toISOString(),
        }, "PATCH"), "Time changed; they've been told."),
      }),
    }] : []),
    ...(can.invite ? [{
      label: "Invite someone",
      onPress: () => setForm({
        title: "Invite someone", submitLabel: "Invite",
        fields: [{ name: "username", label: "People", kind: "people" as const, required: true, options: people, taken: invites.map((i) => i.username || "").filter(Boolean) }],
        run: (v) => saveFrom(() => send(`${base}/invitations/`, { usernames: v.username.split(",") }), "Invited."),
      }),
    }] : []),
    ...(can.organisers ? [{
      label: "Add an organiser",
      onPress: () => setForm({
        title: "Add an organiser", submitLabel: "Add",
        fields: [{ name: "username", label: "People", kind: "people" as const, required: true, options: people, taken: (ev.organisers || []).map((o) => o.username) },
          { name: "role", label: "They may", kind: "choice" as const, required: true, initial: "organiser",
            options: [{ id: "organiser", label: "Change the event" }, { id: "contributor", label: "Change the details and place" }] }],
        run: (v) => saveFrom(() => addEach(v.username.split(","), (k) => people.find((x) => x.id === k)?.label || k, (username) => send(`${base}/organisers/`, { username, role: v.role }), errorText), "Organisers added."),
      }),
    }] : []),
    ...(can.repeat ? (ev.repeat ? [{
      label: "Stop repeating", onPress: () => void quick(() => send(`${base}/repeat/`, { frequency: "" }), "It no longer repeats."),
    }] : [{
      label: "Repeat",
      onPress: () => setForm({
        title: "Repeat the event", submitLabel: "Repeat",
        fields: [
          { name: "frequency", label: "How often", kind: "choice" as const, required: true, initial: "weekly",
            options: ["daily", "weekly", "monthly", "yearly"].map((x) => ({ id: x, label: labelFor(x) })) },
          { name: "until", label: "Until (optional)", kind: "date" as const },
        ],
        run: (v) => saveFrom(() => send(`${base}/repeat/`, { frequency: v.frequency, until: v.until || null }), "It now repeats."),
      }),
    }]) : []),
    ...(ev.my_invitation ? [{
      label: ev.my_invitation.muted ? "Turn my reminders back on" : "Mute my reminders",
      onPress: () => void quick(() => send(`${base}/reminders/`, { muted: !ev.my_invitation?.muted }),
        ev.my_invitation?.muted ? "Reminders on." : "Reminders muted."),
    }] : []),
    ...(can.confirm ? [{ label: "Confirm it", onPress: () => void quick(() => send(`${base}/status/`, { status: "confirmed" }), "Confirmed.") }] : []),
    ...(can.history ? [{
      label: "History",
      onPress: () => void call<{ action: string; actor: string | null; reason: string; at: string }[]>(`${base}/history/`)
        .then(setHistory).catch((err) => setError(errorText(err))),
    }] : []),
    ...(can.archive ? [{ label: "Archive", onPress: () => void quick(() => send(`${base}/archive/`), "Archived.") }] : []),
    ...(can.restore ? [{ label: "Restore", onPress: () => void quick(() => send(`${base}/restore/`), "Restored.") }] : []),
    ...(can.cancel ? [{ label: "Cancel the event", destructive: true, onPress: () => setCancelling(true) }] : []),
  ];

  async function reply(response: Reply) {
    setSaving(true);
    setError(null);
    try {
      // Same payload as the console.
      const res = await call<{ conflicts?: Conflict[] }>(`/calendar/events/${id}/rsvp/`, { method: "POST", body: JSON.stringify({ response, note }) });
      setConflicts(res?.conflicts || []);
      toast(response === "accepted" ? "You're coming" : response === "tentative" ? "Marked as maybe" : "You're not coming");
      await load();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setSaving(false);
    }
  }

  return (
    <Screen name={ev.title || "Untitled event"}
      pin={nav}
      back
      action={actions.length ? { icon: MoreHorizontal, label: "Event actions", onPress: () => setMenu(true) } : undefined}
      onRefresh={async () => {
        setRefreshing(true);
        await load();
        setRefreshing(false);
      }}
      refreshing={refreshing}
    >
      <Title size={25}>{ev.title || "Untitled event"}</Title>
      <AskAboutThis area="calendar" type="Event" id={String(ev.id)} />
      <View style={{ flexDirection: "row", gap: 12, marginTop: 8, alignItems: "center", flexWrap: "wrap" }}>
        <Meta>{`${formatDate(shownStart, { weekday: true })} · ${timeRange({ all_day: allDay, starts_at: shownStart, ends_at: shownEnd })}`}</Meta>
        {ev.status && ev.status !== "confirmed" && ev.status !== "scheduled" ? <StatusDot label={labelFor(ev.status)} tone={ev.status === "cancelled" ? "danger" : "warning"} /> : null}
      </View>
      {error ? <View style={{ marginTop: 12 }}><ErrorNote message={error} /></View> : null}
      {conflicts.length ? <View style={{ marginTop: 12 }}><ErrorNote message={`This overlaps: ${conflicts.map((c) => c.title).join(", ")}.`} /></View> : null}

      {mine ? (
        <Card style={{ marginTop: 16 }}>
          <View style={{ padding: 16, gap: 12 }}>
            <Body style={{ fontSize: 16 }}>Are you coming?</Body>
            <Segmented
              label="Your reply"
              value={(["accepted", "tentative", "declined"].includes(mine.response) ? mine.response : "") as Reply}
              onChange={(r) => !saving && void reply(r)}
              options={[{ id: "accepted", label: "Yes" }, { id: "tentative", label: "Maybe" }, { id: "declined", label: "No" }]}
            />
            <TextField label="Note to the organiser (optional)" value={note} onChangeText={setNote} hint="Sent with your reply." />
          </View>
        </Card>
      ) : null}

      <SectionHead title="Details" />
      <Facts
        items={[
          ["Where", ev.location || null],
          ["Organiser", ev.owner ? nameOf(ev.owner) : null],
          ["Repeats", ev.repeat ? `${ev.repeat.interval > 1 ? `Every ${ev.repeat.interval} ` : ""}${labelFor(ev.repeat.frequency).toLowerCase()}${ev.repeat.until ? ` until ${formatDate(ev.repeat.until)}` : ""}` : null],
          ["Places", ev.capacity ? `${coming} of ${ev.capacity} taken` : null],
        ]}
      />

      <Directions place={ev.location || ""} />
      <AddToPhoneCalendar event={{ title: ev.title, starts_at: shownStart, ends_at: shownEnd, all_day: allDay, location: ev.location, description: ev.description, repeat: ev.repeat }} />
      <RemindersOn record={{ type: "Event", id }} rings={Boolean(ev.rings)} canRing={Boolean(ev.can_ring)} times={ev.reminder_minutes || []} dated={Boolean(ev.all_day)} canChange={Boolean(can.edit)}
        save={(minutes) => send(`${base}/reminders/`, { minutes })} onDone={() => void load()} />

      <SectionHead title="Invited" aside={invites.length || undefined} />
      {invites.length ? (
        <Rows>
          {invites.map((i) => (
            <Row
              key={i.id}
              icon={Users}
              title={i.is_me ? "You" : i.username ? nameOf(i.username) : i.who}
              meta={[i.guest ? "Guest" : null, i.note || null].filter(Boolean).join(" · ") || null}
              status={{ label: RESPONSE[i.response] || labelFor(i.response), tone: RESPONSE_TONE[i.response] || "neutral" }}
              onPress={ev.my_edit === "manage" && !i.is_me ? () => setRemoving(i) : undefined}
            />
          ))}
        </Rows>
      ) : (
        <Empty>Nobody invited yet.</Empty>
      )}
      {/* Documents on this record; hidden when not allowed. */}
      <RecordDocuments recordType="Event" recordId={id} />
      <ActionSheet open={menu} title="Event actions" onClose={() => setMenu(false)} actions={actions} />
      <ChoiceSheet open={Boolean(form)} title={form?.title || ""} intro={form?.intro} fields={form?.fields || []} submitLabel={form?.submitLabel || ""}
        onSubmit={(v) => form?.run(v) ?? Promise.resolve()} onClose={() => setForm(null)} />
      <ReasonSheet open={cancelling} title="Cancel the event" intro={ev.title} prompt="Why is it cancelled? Everyone invited is told." submitLabel="Cancel the event" destructive
        onClose={() => setCancelling(false)} onSubmit={(reason) => saveFrom(() => send(`${base}/status/`, { status: "cancelled", reason }), "Cancelled; they've been told.")} />
      <ActionSheet open={Boolean(removing)} title={removing ? `Take ${removing.username ? nameOf(removing.username) : removing.who} off the list?` : ""} onClose={() => setRemoving(null)}
        actions={removing ? [{ label: "Remove the invitation", destructive: true, onPress: () => void quick(() => send(`/calendar/invitations/${removing.id}/`, undefined, "DELETE"), "Invitation removed.") }] : []} />
      <Sheet open={Boolean(history)} title="History" onClose={() => setHistory(null)}>
        {history?.length ? history.map((h, i) => (
          <View key={i} style={{ paddingVertical: 8 }}>
            <Body>{`${labelFor(h.action)}${h.actor ? ` · ${nameOf(h.actor)}` : ""}`}</Body>
            <Meta>{`${formatRelative(h.at)}${h.reason ? ` · ${h.reason}` : ""}`}</Meta>
          </View>
        )) : <Empty>Nothing recorded yet.</Empty>}
      </Sheet>
    </Screen>
  );
}
