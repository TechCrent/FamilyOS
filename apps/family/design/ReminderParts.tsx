import { useState } from "react";
import { Linking, Text, View } from "react-native";
import { Bell, Check, Navigation } from "lucide-react-native";
import { errorText } from "@/lib/api";
import { directionsTo } from "@/lib/directions";
import { MOST, beforeLabel, choices, said, toggled } from "@/lib/reminderTimes";
import { setRings } from "@/lib/rings";
import { useSession } from "@/lib/session";
import { ReminderAlarm } from "@/modules/reminder-alarm";
import { FONT } from "./fonts";
import { Appear, Tap } from "./Motion";
import { useTheme } from "./theme";
import { Card, Meta, PrimaryButton, SectionHead, Sheet, ToggleRow, useToast } from "./ui";

/** Opens the phone's map app with the way there. */
export function Directions({ place }: { place: string }) {
  const { colors } = useTheme();
  const toast = useToast();
  if (!place.trim()) return null;
  return (
    <Tap accessibilityRole="button" accessibilityLabel="Directions" onPress={() => void Linking.openURL(directionsTo(place)).catch(() => toast("Maps didn't open."))}
      style={{ flexDirection: "row", alignSelf: "flex-start", alignItems: "center", gap: 8, minHeight: 44, paddingHorizontal: 18, borderRadius: 22, marginTop: 12, backgroundColor: colors["surface-2"] }}>
      <Navigation size={16} color={colors.accent} />
      <Text style={{ color: colors.text, fontFamily: FONT.strong, fontSize: 14 }}>Directions</Text>
    </Tap>
  );
}

/** The times to be reminded at, one or several. */
export function ReminderTimes({ chosen, dated = false, onChange }: { chosen: number[]; dated?: boolean; onChange: (next: number[]) => void }) {
  const { colors } = useTheme();
  const full = chosen.length >= MOST;
  return (
    <View style={{ flexDirection: "row", flexWrap: "wrap", gap: 8, paddingVertical: 4 }}>
      {choices(chosen, dated).map((m) => {
        const on = chosen.includes(m);
        return (
          <Tap key={m} accessibilityRole="checkbox" accessibilityLabel={beforeLabel(m, dated)} accessibilityState={{ checked: on, disabled: full && !on }}
            disabled={full && !on} onPress={() => onChange(toggled(chosen, m))}
            style={{ flexDirection: "row", alignItems: "center", gap: 6, minHeight: 44, paddingHorizontal: 14, borderRadius: 22, opacity: full && !on ? 0.4 : 1,
              backgroundColor: on ? colors.text : colors["surface-2"] }}>
            {on ? <Check size={14} color={colors.bg} /> : null}
            <Text style={{ color: on ? colors.bg : colors.text, fontFamily: FONT.strong, fontSize: 14 }}>{beforeLabel(m, dated)}</Text>
          </Tap>
        );
      })}
    </View>
  );
}

/** When an event or a task reminds people, and whether this person's phone rings at its time. `dated`: it has only a date. */
export function RemindersOn({ record, times, dated, canChange, rings, canRing, save, onDone }: {
  record: { type: "Event" | "Task"; id: string };
  times: number[];
  dated: boolean;
  canChange: boolean;
  rings: boolean;
  canRing: boolean;
  save: (minutes: number[]) => Promise<unknown>;
  onDone: () => void;
}) {
  const { call } = useSession();
  const { colors } = useTheme();
  const toast = useToast();
  const [editing, setEditing] = useState<number[] | null>(null);
  const [busy, setBusy] = useState(false);

  async function run(what: () => Promise<unknown>, done: string) {
    setBusy(true);
    try {
      await what();
      setEditing(null);
      toast(done);
      onDone();
    } catch (err) {
      toast(errorText(err, "That didn't work. Try again."));
    } finally {
      setBusy(false);
    }
  }
  const ring = (on: boolean) => run(async () => {
    await call("/notifications/rings/", { method: "POST", body: JSON.stringify({ ...record, on }) });
    await setRings(call);
  }, on ? "Your phone rings at the time." : "It won't ring.");

  return (
    <View>
      <SectionHead title="Reminders" action={canChange ? { label: "Change", onPress: () => setEditing(times) } : undefined} />
      <Card style={{ paddingHorizontal: 16, paddingVertical: 12 }}>
        {times.length ? (
          <View accessible accessibilityLabel={said(times, dated)} style={{ flexDirection: "row", flexWrap: "wrap", columnGap: 16, rowGap: 8 }}>
            {[...times].sort((a, b) => b - a).map((m, i) => (
              <Appear key={m} index={i} style={{ flexDirection: "row", alignItems: "center", gap: 6 }}>
                <Bell size={14} color={colors.accent} />
                <Text style={{ color: colors.text, fontFamily: FONT.body, fontSize: 14 }}>{beforeLabel(m, dated)}</Text>
              </Appear>
            ))}
          </View>
        ) : <Meta>None</Meta>}
        {canRing && ReminderAlarm ? <ToggleRow label="Ring at the time" value={rings} disabled={busy} onChange={(on) => void ring(on)} style={{ marginTop: 8 }} /> : null}
      </Card>
      <Sheet open={editing !== null} title="Reminders" onClose={() => setEditing(null)}>
        <ReminderTimes chosen={editing || []} dated={dated} onChange={setEditing} />
        <View style={{ marginTop: 16 }}><PrimaryButton label="Save" busy={busy} onPress={() => void run(() => save(editing || []), "Reminders saved.")} /></View>
      </Sheet>
    </View>
  );
}
