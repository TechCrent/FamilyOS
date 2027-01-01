/** A time of day: typed as HH:MM, or chosen on a digital clock. `value` is "HH:MM" in 24-hour time, "" when there is none, or what
 *  was typed while it isn't a whole time yet, so a form's own check refuses it. */
import { useState } from "react";
import { Pressable, Text, TextInput, View } from "react-native";
import { Clock, X } from "lucide-react-native";
import { TIME, maskTime } from "@/lib/clock";
import { ClockPopup } from "./ClockPopup";
import { TourTarget } from "./Tour";
import { FONT } from "./fonts";
import { useTheme } from "./theme";
import { Meta } from "./ui";

export function TimeField({ label, value, onChange, hint, optional }: {
  label: string;
  value: string;
  onChange: (value: string) => void;
  hint?: string;
  /** Lets a chosen time be cleared again. */
  optional?: boolean;
}) {
  const { colors } = useTheme();
  const [open, setOpen] = useState(false);
  const [focused, setFocused] = useState(false);
  const wrong = value !== "" && !TIME.test(value) && (value.length >= 5 || !focused);
  const button = { width: 44, alignSelf: "stretch", alignItems: "center", justifyContent: "center" } as const;
  return (
    <TourTarget id={`field:${label}`} style={{ marginBottom: 16 }}>
      <Text style={{ color: colors["text-secondary"], fontFamily: FONT.strong, fontSize: 13, marginBottom: 6 }}>{label}</Text>
      <View style={{ flexDirection: "row", alignItems: "center", minHeight: 52, borderWidth: focused ? 2 : 1, borderColor: wrong ? colors.danger : focused ? colors.focus : colors.border, borderRadius: 16, backgroundColor: colors.surface, paddingLeft: focused ? 13 : 14 }}>
        <TextInput accessibilityLabel={`${label}, hours and minutes`} value={value} onChangeText={(t) => onChange(maskTime(t))} placeholder="14:30" keyboardType="number-pad"
          placeholderTextColor={colors["text-muted"]} selectionColor={colors.accent} cursorColor={colors.text} onFocus={() => setFocused(true)} onBlur={() => setFocused(false)}
          style={{ flex: 1, minWidth: 0, paddingVertical: 12, fontSize: 15, fontFamily: FONT.body, color: colors.text }} />
        {optional && value ? (
          <Pressable accessibilityRole="button" accessibilityLabel={`Clear ${label.toLowerCase()}`} onPress={() => onChange("")} style={button}><X size={18} color={colors["text-secondary"]} /></Pressable>
        ) : null}
        <Pressable accessibilityRole="button" accessibilityLabel={`Choose ${label.toLowerCase()} on a clock`} onPress={() => setOpen(true)} style={button}>
          <Clock size={20} color={colors["text-secondary"]} strokeWidth={1.75} />
        </Pressable>
      </View>
      {wrong ? <Text style={{ color: colors.danger, fontFamily: FONT.body, fontSize: 13, marginTop: 4 }}>Write it like 14:30.</Text> : hint ? <Meta style={{ marginTop: 4 }}>{hint}</Meta> : null}
      {open ? <ClockPopup label={label} value={value} onPick={onChange} onClose={() => setOpen(false)} /> : null}
    </TourTarget>
  );
}
