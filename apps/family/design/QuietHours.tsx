import { useEffect, useState } from "react";
import { View } from "react-native";
import { ErrorNote, Meta, PrimaryButton, Skeleton, ToggleRow, useToast } from "./ui";
import { TimeField } from "./TimeField";
import { errorText } from "@/lib/api";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";

type Prefs = { quiet_hours_enabled: boolean; quiet_hours_start: string | null; quiet_hours_end: string | null; timezone: string };

const TIME = /^([01]\d|2[0-3]):[0-5]\d$/;
const hhmm = (v: string | null) => (v ? v.slice(0, 5) : "");

/**
 * Quiet hours, as in Family Circle:
 * notifications that arrive in the window wait until it ends; urgent ones still come through.
 */
export function QuietHours() {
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

  const bad = on && (!TIME.test(start) || !TIME.test(end));
  const changed = !!prefs.data && (on !== prefs.data.quiet_hours_enabled
    || (on && (start !== hhmm(prefs.data.quiet_hours_start) || end !== hhmm(prefs.data.quiet_hours_end))));

  async function save() {
    setBusy(true);
    setError(null);
    try {
      const zone = Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";
      await call("/notifications/preferences/", {
        method: "PATCH",
        body: JSON.stringify({ quiet_hours_enabled: on, quiet_hours_start: start, quiet_hours_end: end, timezone: zone }),
      });
      toast("Saved");
      await prefs.refresh();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  if (prefs.loading) return <Skeleton rows={1} />;
  if (prefs.error) return <ErrorNote message={prefs.error} onRetry={prefs.refresh} />;
  return (
    <View>
      <ToggleRow label="Quiet hours" value={on} onChange={setOn} />
      {on ? (
        <View style={{ flexDirection: "row", gap: 12, marginTop: 12 }}>
          <View style={{ flex: 1 }}><TimeField label="From" value={start} onChange={setStart} /></View>
          <View style={{ flex: 1 }}><TimeField label="Until" value={end} onChange={setEnd} /></View>
        </View>
      ) : null}
      {bad ? <Meta style={{ marginBottom: 8 }}>Use 24-hour times, like 22:00 and 07:00.</Meta> : null}
      {error ? <View style={{ marginBottom: 12 }}><ErrorNote message={error} /></View> : null}
      {changed ? <PrimaryButton label="Save" onPress={() => void save()} busy={busy} disabled={bad} /> : null}
      <Meta style={{ marginTop: 8 }}>Urgent notifications still come through.</Meta>
    </View>
  );
}
