import { Text, View } from "react-native";
import { FONT } from "./fonts";
import { useTheme } from "./theme";
import { greenText } from "./ui";

/** A day as a small tile: SUN over 20. The row's own words say the date, so it isn't read out twice. */
export function DateTile({ at }: { at: string }) {
  const { colors } = useTheme();
  const day = new Date(at);
  return (
    <View accessibilityElementsHidden importantForAccessibility="no-hide-descendants"
      style={{ width: 48, minHeight: 50, borderRadius: 12, backgroundColor: colors["surface-2"], alignItems: "center", justifyContent: "center", paddingVertical: 5 }}>
      <Text allowFontScaling={false} style={{ color: greenText(colors), fontFamily: FONT.bold, fontSize: 11, letterSpacing: 0.8 }}>{day.toLocaleDateString("en-GB", { weekday: "short" }).toUpperCase()}</Text>
      <Text allowFontScaling={false} style={{ color: colors.text, fontFamily: FONT.serif, fontSize: 19, lineHeight: 23 }}>{day.getDate()}</Text>
    </View>
  );
}
