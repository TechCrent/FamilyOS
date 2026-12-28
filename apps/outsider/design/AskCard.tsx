import { useEffect, useRef } from "react";
import { Animated, Easing, Text, View } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import { useTheme } from "./theme";
import { FONT } from "./fonts";
import { BRAND, INK } from "./ui";
import { Tap } from "./Motion";
import { useReducedMotion } from "./motionSetting";

/** A short question that rises over the page without covering it. The family app and Family Circle have the same file. */
export function AskCard({ title, text, yes = "Yes", no = "Not now", onYes, onNo }: {
  title: string; text?: string; yes?: string; no?: string; onYes: () => void; onNo: () => void;
}) {
  const { colors } = useTheme();
  const insets = useSafeAreaInsets();
  const still = useReducedMotion();
  const rise = useRef(new Animated.Value(still ? 1 : 0)).current;
  useEffect(() => {
    if (still) { rise.setValue(1); return; }
    const run = Animated.timing(rise, { toValue: 1, duration: 320, easing: Easing.out(Easing.back(1.1)), useNativeDriver: true });
    run.start();
    return () => run.stop();
  }, [rise, still]);
  return (
    <Animated.View
      accessibilityLiveRegion="polite"
      style={{
        position: "absolute", left: 16, right: 16, bottom: insets.bottom + 96, zIndex: 800, elevation: 800, borderRadius: 22, padding: 16, gap: 12,
        backgroundColor: colors.elevated, borderWidth: 1, borderColor: colors.border,
        opacity: rise, transform: [{ translateY: rise.interpolate({ inputRange: [0, 1], outputRange: [24, 0] }) }],
      }}
    >
      <Text style={{ color: colors.text, fontFamily: FONT.bold, fontSize: 17 }}>{title}</Text>
      {text ? <Text style={{ color: colors["text-muted"], fontFamily: FONT.body, fontSize: 14, lineHeight: 20, marginTop: -6 }}>{text}</Text> : null}
      <View style={{ flexDirection: "row", gap: 10, justifyContent: "flex-end" }}>
        <Tap accessibilityRole="button" accessibilityLabel={no} onPress={onNo} style={{ minHeight: 44, minWidth: 96, paddingHorizontal: 16, borderRadius: 22, alignItems: "center", justifyContent: "center", borderWidth: 1, borderColor: colors.border }}>
          <Text style={{ color: colors.text, fontFamily: FONT.strong, fontSize: 15 }}>{no}</Text>
        </Tap>
        <Tap accessibilityRole="button" accessibilityLabel={yes} onPress={onYes} style={{ minHeight: 44, minWidth: 96, paddingHorizontal: 16, borderRadius: 22, alignItems: "center", justifyContent: "center", backgroundColor: BRAND }}>
          <Text style={{ color: INK, fontFamily: FONT.bold, fontSize: 15 }}>{yes}</Text>
        </Tap>
      </View>
    </Animated.View>
  );
}
