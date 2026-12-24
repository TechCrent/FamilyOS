import { useEffect, useRef } from "react";
import { Animated, Easing, Pressable, Text, View } from "react-native";
import { ChevronRight } from "lucide-react-native";
import { router } from "expo-router";
import type { MyUsage } from "@/lib/assistant";
import { usageView } from "@/lib/usageView";
import { FONT } from "./fonts";
import { useReducedMotion } from "./motion";
import { useTheme } from "./theme";

/** The top of Settings: how much of this month's share is used, from the real usage, and how many questions are left today. */
export function UsageStrip({ usage }: { usage: MyUsage | null }) {
  const { colors } = useTheme();
  const still = useReducedMotion();
  const fill = useRef(new Animated.Value(0)).current;
  const view = usage ? usageView(usage) : null;
  const percent = view?.monthPercent ?? 0;
  useEffect(() => {
    const run = Animated.timing(fill, { toValue: percent, duration: still ? 0 : 700, easing: Easing.out(Easing.cubic), useNativeDriver: false });
    run.start();
    return () => run.stop();
  }, [fill, percent, still]);
  return (
    <Pressable onPress={() => router.push("/settings/usage")} accessibilityRole="button"
      accessibilityLabel={view ? `Usage. ${view.monthPercent}% of this month used. ${view.line}` : "Usage"}
      style={({ pressed }) => ({ backgroundColor: colors.surface, borderRadius: 24, padding: 18, gap: 12, minHeight: 48, opacity: pressed ? 0.85 : 1 })}>
      <View style={{ flexDirection: "row", alignItems: "center", gap: 8 }}>
        <Text style={{ flex: 1, color: colors.text, fontFamily: FONT.strong, fontSize: 16.5 }}>Usage</Text>
        <Text style={{ color: colors["text-muted"], fontFamily: FONT.body, fontSize: 14 }}>{view ? `${view.monthPercent}% of this month` : " "}</Text>
        <ChevronRight size={18} color={colors["text-muted"]} />
      </View>
      <View style={{ height: 8, borderRadius: 4, backgroundColor: colors.border, overflow: "hidden" }}>
        <Animated.View style={{ height: 8, borderRadius: 4, backgroundColor: view?.low ? colors.warning : colors.accent,
          width: fill.interpolate({ inputRange: [0, 100], outputRange: ["0%", "100%"] }) }} />
      </View>
      <Text style={{ color: colors["text-muted"], fontFamily: FONT.body, fontSize: 14 }}>{view ? view.line : "Loading…"}</Text>
    </Pressable>
  );
}
