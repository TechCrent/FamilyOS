/** The days of the week as round buttons: tap to choose, tap again to leave out. 0 is Monday. */
import { Text, View } from "react-native";
import { FONT } from "./fonts";
import { Tap } from "./Motion";
import { useTheme } from "./theme";
import { toggleDay, WEEKDAYS } from "@/lib/repeat";

export function WeekdayPicker({ value, onChange }: { value: number[]; onChange: (days: number[]) => void }) {
  const { colors } = useTheme();
  return (
    <View accessibilityLabel="Days of the week" style={{ flexDirection: "row", flexWrap: "wrap", gap: 8, marginTop: 8 }}>
      {WEEKDAYS.map((w, i) => {
        const on = value.includes(i);
        return (
          <Tap key={w} accessibilityRole="checkbox" accessibilityState={{ checked: on }} accessibilityLabel={w} onPress={() => onChange(toggleDay(value, i))}
            style={{ minHeight: 44, minWidth: 44, paddingHorizontal: 10, borderRadius: 22, alignItems: "center", justifyContent: "center", backgroundColor: on ? colors.text : colors["surface-2"] }}>
            <Text style={{ color: on ? colors.bg : colors.text, fontFamily: FONT.strong, fontSize: 13 }}>{w}</Text>
          </Tap>
        );
      })}
    </View>
  );
}
