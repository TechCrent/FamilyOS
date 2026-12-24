import { Text, View } from "react-native";
import { FONT } from "./fonts";
import type { ReactNode } from "react";
import { BRAND, INK } from "./ui";
import { useTheme } from "./theme";

/** Initials in a circle: the brand's black and green for the living, quiet grey for those remembered. */
export function Avatar({ letters, size = 40, muted }: { letters: string; size?: number; muted?: boolean }) {
  const { colors } = useTheme();
  return (
    <View
      accessibilityElementsHidden
      importantForAccessibility="no"
      style={{ width: size, height: size, borderRadius: size / 2, backgroundColor: muted ? colors["surface-2"] : INK, alignItems: "center", justifyContent: "center", borderWidth: 1, borderColor: muted ? colors.border : "#3A3A3A" }}
    >
      <Text allowFontScaling={false} style={{ color: muted ? colors["text-muted"] : BRAND, fontFamily: FONT.serif, fontSize: size * 0.38 }}>{letters || "?"}</Text>
    </View>
  );
}

/** A thin green ring around someone with something new to read. */
export function Ringed({ on, children }: { on: boolean; children: ReactNode }) {
  const { colors } = useTheme();
  return <View style={{ borderRadius: 999, borderWidth: 2, padding: 1, borderColor: on ? colors.accent : "transparent" }}>{children}</View>;
}
