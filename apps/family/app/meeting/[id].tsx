import { Linking, Text, View } from "react-native";
import { ArrowDown, ArrowUp, Check, Trash2, X } from "lucide-react-native";
import { Appear, Pop, Tap } from "@/design/Motion";
import { DateField } from "@/design/DateField";
import { DateTile } from "@/design/DateTile";
import { TimeField } from "@/design/TimeField";
import { useDetailParams } from "@/design/Split";
import { useTheme } from "@/design/theme";
import { FONT } from "@/design/fonts";
import { Body, Empty, ErrorNote, Facts, Meta, PrimaryButton, Row, Rows, Screen, SecondaryButton, SectionHead, Skeleton, TextField, Title, useToast } from "@/design/ui";
import { errorText } from "@/lib/api";
import { formatDateTime, labelFor } from "@/lib/format";
import { answerWords, moveItem, splitMeetings, whenIso, type Meeting } from "@/lib/governance";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";
import { useState } from "react";

/** One meeting: when and where, what is on the agenda, whether you are coming, and what was minuted. */
export default function MeetingScreen() {
  const { id } = useDetailParams<{ id: string }>();
  const { call } = useSession();
  const toast = useToast();
  const { colors } = useTheme();
  const list = useApi<Meeting[]>("/governance/meetings/");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [editing, setEditing] = useState(false);
  const [moving, setMoving] = useState(false);
  const m = (list.data || []).find((x) => x.id === id);
  if (!m) return <Screen back title="Meeting">{list.error ? <ErrorNote message={list.error} onRetry={list.refresh} /> : list.loading ? <Skeleton rows={4} /> : <Empty>This meeting can't be found.</Empty>}</Screen>;
  const coming = splitMeetings([m]).coming.length > 0;
  const going = m.my_status === "coming";
  const here = m.attendance.filter((a) => (coming ? a.status === "coming" : a.status === "present" || a.status === "remote")).map((a) => a.person);

  async function answer(yes: boolean) {
    setBusy(true);
    setError(null);
    try {
      await call(`/governance/meetings/${id}/`, { method: "POST", body: JSON.stringify({ action: "rsvp", coming: yes }) });
      toast(yes ? "See you there" : "They'll know you can't come");
      await list.reload();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Screen name={m.title} back onRefresh={list.refresh} refreshing={list.refreshing}>
      <Appear>
        <View style={{ flexDirection: "row", gap: 14, alignItems: "center" }}>
          <DateTile at={m.starts_at} />
          <View style={{ flex: 1 }}>
            <Title size={25}>{m.title}</Title>
            <Meta>{m.body.name}</Meta>
          </View>
        </View>
      </Appear>
      <View style={{ marginTop: 14 }}>
        <Facts items={[["When", formatDateTime(m.starts_at)], ["Where", m.location || null], ["Kind", labelFor(m.kind)], ["Status", m.status === "scheduled" ? null : labelFor(m.status)]]} />
      </View>
      {m.virtual_link ? <View style={{ marginTop: 10 }}><SecondaryButton label="Join online" onPress={() => void Linking.openURL(m.virtual_link as string)} /></View> : null}
      {error ? <View style={{ marginTop: 12 }}><ErrorNote message={error} /></View> : null}
      {m.can_rsvp ? (
        <View style={{ marginTop: 16 }}>
          <SectionHead title="Will you come?" />
          <View style={{ flexDirection: "row", gap: 10 }}>
            <Choice label="I'll be there" icon={Check} on={going} disabled={busy} onPress={() => void answer(true)} />
            <Choice label="I can't come" icon={X} on={m.my_status === "apologies"} disabled={busy} onPress={() => void answer(false)} />
          </View>
        </View>
      ) : m.my_status !== "coming" && answerWords(m.my_status) ? <Meta style={{ marginTop: 12 }}>{answerWords(m.my_status)}</Meta> : null}
      {moving ? <WhenWhereEditor meeting={m} onClose={() => setMoving(false)} onSaved={async () => { setMoving(false); toast("Meeting changed"); await list.reload(); }} /> : null}
      {!editing && !moving && m.can_edit ? <View style={{ marginTop: 12 }}><SecondaryButton label="Change time or place" onPress={() => setMoving(true)} /></View> : null}
      {editing ? <AgendaEditor meetingId={m.id} start={m.agenda} onClose={() => setEditing(false)} onSaved={async () => { setEditing(false); await list.reload(); }} /> : null}
      {!editing && !moving && m.can_edit ? <View style={{ marginTop: 12 }}><SecondaryButton label={m.agenda.length ? "Change the agenda" : "Add an agenda"} onPress={() => setEditing(true)} /></View> : null}
      {!editing && m.agenda.length ? (
        <>
          <SectionHead title="Agenda" aside={m.agenda.length} />
          <Rows>{m.agenda.map((a, n) => <Row key={n} title={a} arrow={false} leading={<Step n={n + 1} />} />)}</Rows>
        </>
      ) : null}
      {coming && here.length ? <><SectionHead title="Coming" aside={here.length} /><Body tone="secondary">{here.join(", ")}</Body></> : null}
      {m.minutes ? (
        <>
          <SectionHead title="Minutes" aside={m.minutes_status === "approved" ? "Approved" : "Draft"} />
          <Text selectable style={{ color: colors.text, fontFamily: FONT.body, fontSize: 16, lineHeight: 25 }}>{m.minutes}</Text>
        </>
      ) : null}
    </Screen>
  );
}

/** A new time or place. Everyone invited is told. */
function WhenWhereEditor({ meeting, onClose, onSaved }: { meeting: Meeting; onClose: () => void; onSaved: () => Promise<void> }) {
  const { call } = useSession();
  const at = new Date(meeting.starts_at);
  const two = (n: number) => String(n).padStart(2, "0");
  const [day, setDay] = useState(`${at.getFullYear()}-${two(at.getMonth() + 1)}-${two(at.getDate())}`);
  const [time, setTime] = useState(`${two(at.getHours())}:${two(at.getMinutes())}`);
  const [place, setPlace] = useState(meeting.location || "");
  const [first] = useState({ day, time, place });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function save() {
    const movedTime = day !== first.day || time !== first.time;
    const startsAt = whenIso(day, time);
    if (!startsAt) return setError("Choose the date and the time.");
    if (!movedTime && place.trim() === first.place.trim()) return onClose();
    setBusy(true);
    setError(null);
    try {
      await call(`/governance/meetings/${meeting.id}/`, { method: "POST", body: JSON.stringify({
        action: "update", ...(movedTime ? { starts_at: startsAt } : {}), ...(place.trim() !== first.place.trim() ? { location: place.trim() } : {}),
      }) });
      await onSaved();
    } catch (err) {
      setError(errorText(err));
      setBusy(false);
    }
  }

  return (
    <View style={{ marginTop: 12, gap: 12 }}>
      <SectionHead title="Time and place" />
      <DateField label="Date" value={day} onChange={setDay} min={new Date().toISOString().slice(0, 10)} />
      <TimeField label="Time" value={time} onChange={setTime} />
      <TextField label="Place (optional)" value={place} onChangeText={setPlace} error={error} />
      <View style={{ flexDirection: "row", gap: 10 }}>
        <View style={{ flex: 1 }}><SecondaryButton label="Cancel" onPress={onClose} disabled={busy} /></View>
        <View style={{ flex: 1 }}><PrimaryButton label="Save" onPress={() => void save()} busy={busy} /></View>
      </View>
    </View>
  );
}

/** Add, move and remove agenda items before the meeting. Nobody is told about an agenda change. */
function AgendaEditor({ meetingId, start, onClose, onSaved }: { meetingId: string; start: string[]; onClose: () => void; onSaved: () => Promise<void> }) {
  const { call } = useSession();
  const { colors } = useTheme();
  const [items, setItems] = useState<string[]>(start);
  const [next, setNext] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const add = () => { if (next.trim()) { setItems([...items, next.trim()]); setNext(""); } };

  async function save() {
    setBusy(true);
    setError(null);
    try {
      await call(`/governance/meetings/${meetingId}/`, { method: "POST", body: JSON.stringify({ action: "agenda", agenda: next.trim() ? [...items, next.trim()] : items }) });
      await onSaved();
    } catch (err) {
      setError(errorText(err));
      setBusy(false);
    }
  }

  return (
    <View style={{ marginTop: 12 }}>
      <SectionHead title="Agenda" aside={items.length} />
      {items.map((a, n) => (
        <View key={`${n}-${a}`} style={{ flexDirection: "row", alignItems: "center", gap: 6, paddingVertical: 6 }}>
          <Step n={n + 1} />
          <Text style={{ flex: 1, color: colors.text, fontFamily: FONT.body, fontSize: 15 }}>{a}</Text>
          <Tap accessibilityRole="button" accessibilityLabel={`Move ${a} up`} disabled={n === 0} onPress={() => setItems(moveItem(items, n, n - 1))} style={{ padding: 8, opacity: n === 0 ? 0.3 : 1 }}><ArrowUp size={18} color={colors.text} /></Tap>
          <Tap accessibilityRole="button" accessibilityLabel={`Move ${a} down`} disabled={n === items.length - 1} onPress={() => setItems(moveItem(items, n, n + 1))} style={{ padding: 8, opacity: n === items.length - 1 ? 0.3 : 1 }}><ArrowDown size={18} color={colors.text} /></Tap>
          <Tap accessibilityRole="button" accessibilityLabel={`Remove ${a}`} onPress={() => setItems(items.filter((_, i) => i !== n))} style={{ padding: 8 }}><Trash2 size={18} color={colors.text} /></Tap>
        </View>
      ))}
      <TextField label="New item" value={next} onChangeText={setNext} onSubmitEditing={add} returnKeyType="done" error={error} />
      <View style={{ flexDirection: "row", gap: 10, marginTop: 4 }}>
        <View style={{ flex: 1 }}><SecondaryButton label="Add item" onPress={add} disabled={!next.trim()} /></View>
        <View style={{ flex: 1 }}><SecondaryButton label="Cancel" onPress={onClose} /></View>
      </View>
      <View style={{ marginTop: 10 }}><PrimaryButton label="Save the agenda" onPress={() => void save()} busy={busy} /></View>
    </View>
  );
}

function Step({ n }: { n: number }) {
  const { colors } = useTheme();
  return (
    <View style={{ width: 28, height: 28, borderRadius: 14, backgroundColor: colors["surface-2"], alignItems: "center", justifyContent: "center" }}>
      <Text style={{ color: colors.text, fontFamily: FONT.bold, fontSize: 13 }}>{n}</Text>
    </View>
  );
}

/** A big answer button that settles when chosen. */
function Choice({ label, icon: I, on, disabled, onPress }: { label: string; icon: typeof Check; on: boolean; disabled: boolean; onPress: () => void }) {
  const { colors } = useTheme();
  return (
    <Tap accessibilityRole="radio" accessibilityState={{ checked: on, disabled }} accessibilityLabel={label} disabled={disabled} onPress={onPress}
      style={{ flex: 1, minHeight: 52, borderRadius: 26, flexDirection: "row", gap: 8, alignItems: "center", justifyContent: "center", paddingHorizontal: 10,
        backgroundColor: on ? colors.text : colors.surface, borderWidth: 1, borderColor: on ? colors.text : colors.border, opacity: disabled ? 0.6 : 1 }}>
      <Pop on={on}><I size={18} color={on ? colors.bg : colors.text} strokeWidth={2.2} /></Pop>
      <Text style={{ color: on ? colors.bg : colors.text, fontFamily: FONT.bold, fontSize: 15 }}>{label}</Text>
    </Tap>
  );
}
