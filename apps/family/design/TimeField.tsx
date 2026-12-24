/** A time of day, chosen on the phone's clock (24-hour). `value` is "HH:MM", or "" when nothing is chosen. */
import { Platform, Pressable, Text, View } from "react-native";
import { DateTimePickerAndroid } from "@react-native-community/datetimepicker";
import { Clock, X } from "lucide-react-native";
import { TourTarget } from "./Tour";
import { FONT } from "./fonts";
import { useTheme } from "./theme";
import { Meta, TextField } from "./ui";

const TIME = /^([01]\d|2[0-3]):([0-5]\d)$/;
const two = (n: number) => String(n).padStart(2, "0");

export function TimeField({ label, value, onChange, hint, optional }: {
  label: string;
  value: string;
  onChange: (value: string) => void;
  hint?: string;
  /** Lets a chosen time be cleared again. */
  optional?: boolean;
}) {
  const { colors } = useTheme();
  if (Platform.OS !== "android") {
    return <TextField label={label} value={value} onChangeText={onChange} placeholder="14:30" keyboardType="numbers-and-punctuation" hint={hint} />;
  }

  function choose() {
    const now = TIME.exec(value);
    const at = new Date();
    at.setHours(now ? Number(now[1]) : at.getHours(), now ? Number(now[2]) : 0, 0, 0);
    DateTimePickerAndroid.open({
      value: at,
      mode: "time",
      is24Hour: true,
      onChange: (event, picked) => {
        if (event.type === "set" && picked) onChange(`${two(picked.getHours())}:${two(picked.getMinutes())}`);
      },
    });
  }

  return (
    <TourTarget id={`field:${label}`} style={{ marginBottom: 16 }}>
      <Text style={{ color: colors["text-secondary"], fontFamily: FONT.strong, fontSize: 13, marginBottom: 6 }}>{label}</Text>
      <View style={{ flexDirection: "row", alignItems: "center", minHeight: 52, borderWidth: 1, borderColor: colors.border, borderRadius: 16, backgroundColor: colors.surface }}>
        <Pressable
          accessibilityRole="button"
          accessibilityLabel={`${label}: ${value || "none chosen"}`}
          accessibilityHint="Opens a clock to choose from"
          onPress={choose}
          style={{ flex: 1, flexDirection: "row", alignItems: "center", gap: 10, minHeight: 52, paddingHorizontal: 14 }}
        >
          <Text style={{ flex: 1, fontSize: 15, fontFamily: FONT.body, color: value ? colors.text : colors["text-muted"] }}>{value || "Choose…"}</Text>
          {optional && value ? null : <Clock size={20} color={colors["text-secondary"]} strokeWidth={1.75} />}
        </Pressable>
        {optional && value ? (
          <Pressable accessibilityRole="button" accessibilityLabel={`Clear ${label.toLowerCase()}`} onPress={() => onChange("")} hitSlop={6} style={{ width: 48, minHeight: 52, alignItems: "center", justifyContent: "center" }}>
            <X size={18} color={colors["text-secondary"]} />
          </Pressable>
        ) : null}
      </View>
      {hint ? <Meta style={{ marginTop: 4 }}>{hint}</Meta> : null}
    </TourTarget>
  );
}
