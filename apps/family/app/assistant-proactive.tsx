import { useEffect, useRef, useState } from "react";
import { Linking, View } from "react-native";
import { router, useLocalSearchParams } from "expo-router";
import { BellRing } from "lucide-react-native";
import {
  ActionSheet, CheckRow, Empty, ErrorNote, Meta, Rows, Row, Screen, SecondaryButton, SectionHead, Skeleton,
  ToggleRow, useToast,
} from "@/design/ui";
import { TimeField } from "@/design/TimeField";
import { errorText } from "@/lib/api";
import { setRings } from "@/lib/rings";
import { TIME } from "@/lib/clock";
import type { ProactiveSettings, Reminder } from "@/lib/assistant";
import { directionsTo } from "@/lib/directions";
import { AlarmSettings } from "@/design/AlarmSettings";
import { ReminderAlarm } from "@/modules/reminder-alarm";
import { formatDateTime } from "@/lib/format";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";
import { useRefocus } from "@/lib/useRefocus";

const STATUS: Record<Reminder["status"], string> = { scheduled: "Waiting", sent: "Sent", cancelled: "Cancelled" };

/** Briefing and reminders (stage 6): each off until you turn it on. Both come as notifications, and quiet hours apply. */
export default function AssistantProactiveScreen() {
  const data = useApi<ProactiveSettings>("/assistant/proactive/");
  const reminders = useApi<Reminder[]>("/assistant/reminders/");
  useRefocus(() => void Promise.all([data.reload(), reminders.reload()]));
  const { call } = useSession();
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  const [cancelling, setCancelling] = useState<Reminder | null>(null);
  // Opened from one reminder on the calendar: that one comes up, once.
  const { reminder } = useLocalSearchParams<{ reminder?: string }>();
  const asked = useRef<string | null>(null);
  useEffect(() => {
    const r = reminder && asked.current !== reminder ? reminders.data?.find((x) => x.id === reminder) : undefined;
    if (!r) return;
    asked.current = r.id;
    setCancelling(r);
  }, [reminder, reminders.data]);

  async function save(body: object, done?: string) {
    setBusy(true);
    try {
      await call("/assistant/proactive/", { method: "PUT", body: JSON.stringify(body) });
      if (done) toast(done);
      await Promise.all([data.reload(), reminders.reload()]);
    } catch (err) {
      toast(errorText(err, "That didn't work. Try again."));
    } finally {
      setBusy(false);
    }
  }

  async function ring(r: Reminder, on: boolean) {
    try {
      await call(`/assistant/reminders/${r.id}/`, { method: "PATCH", body: JSON.stringify({ ring: on }) });
      toast(on ? "It rings at the time." : "It won't ring.");
      await Promise.all([setRings(call), reminders.reload()]);
    } catch (err) {
      toast(errorText(err));
    }
  }

  async function cancel(r: Reminder) {
    try {
      await call(`/assistant/reminders/${r.id}/`, { method: "DELETE" });
      toast(r.repeat ? "Stopped. No more of this reminder will come." : "Reminder cancelled.");
      void setRings(call);
      await reminders.reload();
    } catch (err) {
      toast(errorText(err));
    }
  }

  const d = data.data;
  const b = d?.briefing;
  return (
    <Screen back title="FamilyAI briefing and reminders" onRefresh={() => void Promise.all([data.reload(), reminders.reload()])}
      refreshing={data.loading}>
      {data.loading && !d ? <Skeleton rows={4} /> : data.error ? <ErrorNote message={data.error} onRetry={data.reload} /> : d && b ? (
        <View>
          {!d.available ? <Meta>Turn the assistant on first.</Meta> : null}
          <SectionHead title="Daily briefing" />
          <ToggleRow label="Send me a daily briefing" value={b.enabled} disabled={busy || !d.available}
            onChange={(on) => void save({ briefing: { enabled: on } }, on ? `Your briefing comes at ${b.time}.` : "Briefing off.")} />
          {b.enabled ? (
            <View style={{ marginTop: 12, gap: 12 }}>
              <BriefingTime value={b.time} onSave={(time) => void save({ briefing: { time } })} />
              <Meta>What it covers</Meta>
              {d.sections.map((s) => {
                const on = b.covers.includes(s.key);
                return (
                  <CheckRow key={s.key} label={s.label} checked={on} disabled={busy || (on && b.covers.length === 1)}
                    onToggle={() => void save({ briefing: { covers: on ? b.covers.filter((c) => c !== s.key) : [...b.covers, s.key] } })} />
                );
              })}
              <ToggleRow label="Add a one-line summary" value={b.summary} disabled={busy}
                onChange={(on) => void save({ briefing: { summary: on } })} />
              <Meta>The summary counts towards the family's monthly limit.</Meta>
              <SecondaryButton label="See the latest briefing" onPress={() => router.push("/assistant-briefing")} />
            </View>
          ) : <Meta style={{ marginTop: 6 }}>{`One notification a day with what's on today.`}</Meta>}

          <SectionHead title="Reminders" />
          <ToggleRow label={'Let me ask for reminders ("remind me to…")'} value={d.reminders.enabled} disabled={busy || !d.available}
            onChange={(on) => void save({ reminders: { enabled: on } }, on ? "Reminders on." : "Reminders off. Waiting ones are cancelled.")} />
          <Meta style={{ marginTop: 6 }}>
            {d.reminders.enabled ? "You confirm each one first." : "Off. Waiting reminders are cancelled."}
          </Meta>
          {reminders.data?.length ? (
            <View style={{ marginTop: 12 }}>
              <Rows>
                {reminders.data.map((r) => (
                  <Row key={r.id} title={r.text} meta={[formatDateTime(r.remind_at), r.place, STATUS[r.status], r.status === "scheduled" ? r.when : null, r.repeats, r.ring && r.status === "scheduled" ? "Rings" : null].filter(Boolean).join(" · ")}
                    onPress={r.status === "scheduled" || r.repeat || r.place ? () => setCancelling(r) : undefined} />
                ))}
              </Rows>
            </View>
          ) : d.reminders.enabled ? (
            <View style={{ marginTop: 12 }}><Empty icon={BellRing}>No reminders yet.</Empty></View>
          ) : null}
          <AlarmSettings />
        </View>
      ) : null}

      <ActionSheet open={cancelling !== null} title={cancelling ? `${cancelling.text}, ${formatDateTime(cancelling.remind_at)}` : "Reminder"} onClose={() => setCancelling(null)}
        actions={cancelling ? [
          ...(cancelling.place ? [{ label: "Directions", hint: cancelling.place, onPress: () => { void Linking.openURL(directionsTo(cancelling.place)); setCancelling(null); } }] : []),
          ...(cancelling.status === "scheduled" && ReminderAlarm ? [{ label: cancelling.ring ? "Don't ring" : "Ring at the time", onPress: () => { void ring(cancelling, !cancelling.ring); setCancelling(null); } }] : []),
          ...(cancelling.status === "scheduled" || cancelling.repeat ? [{ label: cancelling.repeat ? "Stop this reminder" : "Cancel this reminder", hint: cancelling.repeat ? "This and all the ones after it" : undefined, destructive: true, onPress: () => { void cancel(cancelling); setCancelling(null); } }] : []),
        ] : []} />
    </Screen>
  );
}

/** Saved once it is a whole time, so typing one doesn't save the halves. */
function BriefingTime({ value, onSave }: { value: string; onSave: (time: string) => void }) {
  const [time, setTime] = useState(value);
  useEffect(() => setTime(value), [value]);
  return <TimeField label="Time" value={time} onChange={(t) => { setTime(t); if (TIME.test(t) && t !== value) onSave(t); }} />;
}
