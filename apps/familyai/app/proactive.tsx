import { useEffect, useState } from "react";
import { Linking, View } from "react-native";
import { router } from "expo-router";
import { BellRing } from "lucide-react-native";
import {
  ActionSheet, CheckRow, Empty, ErrorNote, Group, Meta, Rows, Row, Screen, SecondaryButton, SectionHead, Skeleton,
  useToast,
} from "@/design/ui";
import { Fact, Setting } from "@/design/SettingsKit";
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

const STATUS: Record<Reminder["status"], string> = { scheduled: "Waiting", sent: "Sent", cancelled: "Cancelled" };

/** Briefing and reminders (stage 6): each off until you turn it on. Both come as notifications, and quiet hours apply. */
export default function ProactiveScreen() {
  const data = useApi<ProactiveSettings>("/assistant/proactive/");
  const reminders = useApi<Reminder[]>("/assistant/reminders/");
  const { call } = useSession();
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  const [cancelling, setCancelling] = useState<Reminder | null>(null);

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
      toast("Reminder cancelled.");
      void setRings(call);
      await reminders.reload();
    } catch (err) {
      toast(errorText(err));
    }
  }

  const d = data.data;
  const b = d?.briefing;
  return (
    <Screen back title="Briefing and reminders" onRefresh={() => void Promise.all([data.reload(), reminders.reload()])}
      refreshing={data.loading} lead="It only reaches out the ways you turn on.">
      {data.loading && !d ? <Skeleton rows={4} /> : data.error ? <ErrorNote message={data.error} onRetry={data.reload} /> : d && b ? (
        <View>
          {!d.available ? <Meta>Turn the assistant on in the family app first.</Meta> : null}
          <SectionHead title="Daily briefing" />
          <Group><Setting label="Send me a daily briefing" value={b.enabled} disabled={busy || !d.available}
            short="One notification a day."
            more={<Fact>{`Today's events, tasks, payments and approvals. Times are in ${d.timezone}.`}</Fact>}
            onChange={(on) => void save({ briefing: { enabled: on } }, on ? `Your briefing comes at ${b.time}.` : "Briefing off.")} /></Group>
          {b.enabled ? (
            <View style={{ marginTop: 12, gap: 12 }}>
              <BriefingTime value={b.time} onSave={(time) => void save({ briefing: { time } })} />
              <SectionHead title="What it covers" />
              <Group>{d.sections.map((s) => {
                const on = b.covers.includes(s.key);
                return (
                  <CheckRow key={s.key} label={s.label} checked={on} disabled={busy || (on && b.covers.length === 1)}
                    onToggle={() => void save({ briefing: { covers: on ? b.covers.filter((c) => c !== s.key) : [...b.covers, s.key] } })} />
                );
              })}</Group>
              <Group><Setting label="Add a one-line summary" value={b.summary} disabled={busy}
                short="Written by the AI."
                more={<Fact>It counts towards the family's monthly limit. The lists don't.</Fact>}
                onChange={(on) => void save({ briefing: { summary: on } })} /></Group>
              <SecondaryButton label="See the latest briefing" onPress={() => router.push("/briefing")} />
            </View>
          ) : null}

          <SectionHead title="Reminders" />
          <Group><Setting label="Let me ask for reminders" value={d.reminders.enabled} disabled={busy || !d.available}
            onChange={(on) => void save({ reminders: { enabled: on } }, on ? "Reminders on." : "Reminders off. Waiting ones are cancelled.")}
            short={'Say "remind me to…".'}
            more={<Fact>Turning this off cancels any reminders still waiting.</Fact>} /></Group>
          {reminders.data?.length ? (
            <View style={{ marginTop: 12 }}>
              <Rows>
                {reminders.data.map((r) => (
                  <Row key={r.id} title={r.text} meta={[formatDateTime(r.remind_at), r.place, STATUS[r.status], r.status === "scheduled" ? r.when : null, r.ring && r.status === "scheduled" ? "Rings" : null].filter(Boolean).join(" · ")}
                    onPress={r.status === "scheduled" || r.place ? () => setCancelling(r) : undefined} />
                ))}
              </Rows>
            </View>
          ) : d.reminders.enabled ? (
            <View style={{ marginTop: 12 }}><Empty icon={BellRing}>No reminders yet.</Empty></View>
          ) : null}
          <AlarmSettings />
        </View>
      ) : null}

      <ActionSheet open={cancelling !== null} title={cancelling?.text || "Reminder"} onClose={() => setCancelling(null)}
        actions={cancelling ? [
          ...(cancelling.place ? [{ label: "Directions", hint: cancelling.place, onPress: () => { void Linking.openURL(directionsTo(cancelling.place)); setCancelling(null); } }] : []),
          ...(cancelling.status === "scheduled" && ReminderAlarm ? [{ label: cancelling.ring ? "Don't ring" : "Ring at the time", onPress: () => { void ring(cancelling, !cancelling.ring); setCancelling(null); } }] : []),
          ...(cancelling.status === "scheduled" ? [{ label: "Cancel this reminder", destructive: true, onPress: () => { void cancel(cancelling); setCancelling(null); } }] : []),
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
