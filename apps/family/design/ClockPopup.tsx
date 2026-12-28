import { useEffect, useRef, useState } from "react";
import { Modal, Pressable, ScrollView, Text, View } from "react-native";
import { AM_PM, HOURS, MINUTES, fromClock, toClock, type Clock } from "@/lib/clock";
import { FONT } from "./fonts";
import { useTheme } from "./theme";
import { PrimaryButton, SecondaryButton } from "./ui";

const ROW = 48;
const SHOWN = 5; // rows of each wheel in view; the middle one is chosen

/** A digital clock to choose a time from: hour, minute, and AM or PM. `value` and `onPick` use HH:MM in
 *  24-hour time. The family app and FamilyAI have the same file. */
export function ClockPopup({ label, value, onPick, onClose }: { label: string; value: string; onPick: (value: string) => void; onClose: () => void }) {
  const { colors } = useTheme();
  const [now, setNow] = useState<Clock>(() => toClock(value));
  const set = (part: Partial<Clock>) => setNow((c) => ({ ...c, ...part }));
  return (
    <Modal visible transparent animationType="fade" onRequestClose={onClose} statusBarTranslucent>
      <View style={{ flex: 1, alignItems: "center", justifyContent: "center", padding: 24, backgroundColor: colors.overlay }}>
        <Pressable accessibilityLabel="Close" onPress={onClose} style={{ position: "absolute", top: 0, right: 0, bottom: 0, left: 0 }} />
        <View accessibilityViewIsModal style={{ width: "100%", maxWidth: 360, borderRadius: 28, padding: 20, backgroundColor: colors.elevated }}>
          <Text style={{ color: colors["text-secondary"], fontFamily: FONT.strong, fontSize: 14, textAlign: "center" }}>{label}</Text>
          <Text accessibilityLiveRegion="polite" style={{ color: colors.text, fontFamily: FONT.bold, fontSize: 40, lineHeight: 50, textAlign: "center", marginTop: 4, marginBottom: 12, fontVariant: ["tabular-nums"] }}>
            {`${HOURS[now.hour]}:${MINUTES[now.minute]} ${AM_PM[now.half]}`}
          </Text>
          <View style={{ height: ROW * SHOWN, flexDirection: "row" }}>
            <View pointerEvents="none" style={{ position: "absolute", left: 0, right: 0, top: ROW * 2, height: ROW, borderRadius: 14, backgroundColor: colors["surface-2"] }} />
            <Wheel label="Hour" items={HOURS} index={now.hour} onIndex={(hour) => set({ hour })} />
            <Wheel label="Minute" items={MINUTES} index={now.minute} onIndex={(minute) => set({ minute })} />
            <Wheel label="AM or PM" items={AM_PM} index={now.half} onIndex={(half) => set({ half })} />
          </View>
          <View style={{ flexDirection: "row", gap: 10, marginTop: 16 }}>
            <View style={{ flex: 1 }}><SecondaryButton label="Cancel" onPress={onClose} /></View>
            <View style={{ flex: 1 }}><PrimaryButton label="Set" onPress={() => { onPick(fromClock(now)); onClose(); }} /></View>
          </View>
        </View>
      </View>
    </Modal>
  );
}

/** One column: turn it, or tap a row. The row in the middle is the one chosen. */
function Wheel({ label, items, index, onIndex }: { label: string; items: readonly string[]; index: number; onIndex: (i: number) => void }) {
  const { colors } = useTheme();
  const wheel = useRef<ScrollView>(null);
  const first = useRef(index);
  useEffect(() => {
    const t = setTimeout(() => wheel.current?.scrollTo({ y: first.current * ROW, animated: false }), 0);
    return () => clearTimeout(t);
  }, []);
  return (
    <ScrollView ref={wheel} style={{ flex: 1 }} contentContainerStyle={{ paddingVertical: ROW * 2 }} contentOffset={{ x: 0, y: first.current * ROW }}
      showsVerticalScrollIndicator={false} snapToInterval={ROW} decelerationRate="fast" scrollEventThrottle={32} accessibilityRole="radiogroup" accessibilityLabel={label}
      onScroll={(e) => {
        const at = Math.max(0, Math.min(items.length - 1, Math.round(e.nativeEvent.contentOffset.y / ROW)));
        if (at !== index) onIndex(at);
      }}>
      {items.map((item, i) => (
        <Pressable key={item} accessibilityRole="radio" accessibilityLabel={`${label} ${item}`} accessibilityState={{ checked: i === index }}
          onPress={() => { onIndex(i); wheel.current?.scrollTo({ y: i * ROW, animated: false }); }}
          style={{ height: ROW, alignItems: "center", justifyContent: "center" }}>
          <Text style={{ fontSize: i === index ? 22 : 18, fontFamily: i === index ? FONT.bold : FONT.body, color: i === index ? colors.text : colors["text-muted"], fontVariant: ["tabular-nums"] }}>{item}</Text>
        </Pressable>
      ))}
    </ScrollView>
  );
}
