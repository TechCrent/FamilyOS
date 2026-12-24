import { useEffect, useState } from "react";
import { View } from "react-native";
import { Dropdown, ErrorNote, Meta, PrimaryButton, Screen, Skeleton, ToggleRow, useToast } from "@/design/ui";
import { errorText } from "@/lib/api";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";
import { LockScreenToggle } from "@/design/LockScreenToggle";
import { PushToggle } from "@/design/PushToggle";
import { MutedList } from "@/design/MutedList";

type Prefs = { quiet_hours_enabled: boolean; quiet_hours_start: string | null; quiet_hours_end: string | null; timezone: string };

const HALF_HOURS = Array.from({ length: 48 }, (_, i) => `${String(Math.floor(i / 2)).padStart(2, "0")}:${i % 2 ? "30" : "00"}`);
/** Every half hour, plus a time already saved that falls between them. */
const times = (saved: string) => [...new Set([...HALF_HOURS, saved])].sort().map((t) => ({ id: t, label: t }));
const hhmm = (v: string | null) => (v ? v.slice(0, 5) : "");

/** Quiet hours: notifications wait until the window ends, except urgent ones. */
export default function QuietHoursScreen() {
  const { call } = useSession();
  const toast = useToast();
  const prefs = useApi<Prefs>("/notifications/preferences/");
  const [on, setOn] = useState(false);
  const [start, setStart] = useState("22:00");
  const [end, setEnd] = useState("07:00");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!prefs.data) return;
    setOn(prefs.data.quiet_hours_enabled);
    if (prefs.data.quiet_hours_start) setStart(hhmm(prefs.data.quiet_hours_start));
    if (prefs.data.quiet_hours_end) setEnd(hhmm(prefs.data.quiet_hours_end));
  }, [prefs.data]);

  async function save() {
    setBusy(true);
    setError(null);
    try {
      const zone = Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";
      await call("/notifications/preferences/", { method: "PATCH", body: JSON.stringify({ quiet_hours_enabled: on, quiet_hours_start: start, quiet_hours_end: end, timezone: zone }) });
      toast("Saved");
      await prefs.refresh();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Screen back title="Notifications" bell={false} lead="Urgent notifications still come through.">
      {prefs.loading ? <Skeleton rows={2} /> : prefs.error ? <ErrorNote message={prefs.error} onRetry={prefs.refresh} /> : (
        <View style={{ marginTop: 16 }}>
          <ToggleRow label="Quiet hours" value={on} onChange={setOn} />
          {on ? (
            <View style={{ flexDirection: "row", gap: 12, marginTop: 12, marginBottom: 16 }}>
              <View style={{ flex: 1 }}><Meta style={{ marginBottom: 6 }}>From</Meta><Dropdown label="From" value={start} onChange={setStart} options={times(start)} /></View>
              <View style={{ flex: 1 }}><Meta style={{ marginBottom: 6 }}>Until</Meta><Dropdown label="Until" value={end} onChange={setEnd} options={times(end)} /></View>
            </View>
          ) : null}
          {error ? <View style={{ marginBottom: 12 }}><ErrorNote message={error} /></View> : null}
          <PrimaryButton label="Save" onPress={() => void save()} busy={busy} />
          <Meta style={{ marginTop: 8 }}>Uses this phone's time zone.</Meta>
          <View style={{ marginTop: 24 }}><PushToggle /></View>
          <View style={{ marginTop: 24 }}><LockScreenToggle /></View>
          <View style={{ marginTop: 24 }}><Meta style={{ marginBottom: 8 }}>Muted</Meta><MutedList /></View>
        </View>
      )}
    </Screen>
  );
}
