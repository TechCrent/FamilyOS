import { useEffect, useRef } from "react";
import { Animated, Easing, Text, View } from "react-native";
import { FONT } from "./fonts";
import { useTheme } from "./theme";
import { useReducedMotion } from "./motionSetting";

/** At most this many bubbles; anyone beyond is counted in one small line above them. */
const MAX_SHOWN = 3;

/** Three dots rising one after another, as long as the bubble is shown. */
function Dots({ color }: { color: string }) {
  const dots = useRef([0, 1, 2].map(() => new Animated.Value(0))).current;
  const still = useReducedMotion();
  useEffect(() => {
    if (still) return;
    const loops = dots.map((v, i) =>
      Animated.loop(Animated.sequence([
        Animated.delay(i * 160),
        Animated.timing(v, { toValue: 1, duration: 320, easing: Easing.out(Easing.quad), useNativeDriver: true }),
        Animated.timing(v, { toValue: 0, duration: 320, easing: Easing.in(Easing.quad), useNativeDriver: true }),
        Animated.delay((2 - i) * 160),
      ])),
    );
    loops.forEach((l) => l.start());
    return () => loops.forEach((l) => l.stop());
  }, [dots, still]);
  return (
    <View style={{ flexDirection: "row", alignItems: "center", gap: 4, height: 14 }}>
      {dots.map((v, i) => (
        <Animated.View key={i} style={{ width: 6, height: 6, borderRadius: 3, backgroundColor: color,
          opacity: v.interpolate({ inputRange: [0, 1], outputRange: [0.35, 1] }),
          transform: [{ translateY: v.interpolate({ inputRange: [0, 1], outputRange: [0, -3] }) }] }} />
      ))}
    </View>
  );
}

/** One typer's bubble: fades and slides in when they start. */
function TypingBubble({ name }: { name: string | null }) {
  const { colors } = useTheme();
  const shown = useRef(new Animated.Value(0)).current;
  useEffect(() => {
    Animated.timing(shown, { toValue: 1, duration: 180, useNativeDriver: true }).start();
  }, [shown]);
  return (
    <Animated.View style={{ alignSelf: "flex-start", flexDirection: "row", alignItems: "center", gap: 8, paddingHorizontal: 12, paddingVertical: 7,
      borderRadius: 16, borderBottomLeftRadius: 4, borderWidth: 1, borderColor: `${colors.border}99`,
      // See-through, so the messages behind still read.
      backgroundColor: `${colors.surface}B3`,
      opacity: shown, transform: [{ translateY: shown.interpolate({ inputRange: [0, 1], outputRange: [8, 0] }) }] }}>
      {name ? <Text numberOfLines={1} style={{ color: colors.accent, fontFamily: FONT.strong, fontSize: 12, maxWidth: 140 }}>{name}</Text> : null}
      <Dots color={colors["text-muted"]} />
    </Animated.View>
  );
}

/**
 * Who is typing, floating over the bottom of the chat (this app's own take on the typing dots). Each
 * typer has a bubble with the three dots and their first name; the newest sits at the bottom and the
 * earlier ones move up. Past three, the oldest fold into "+N more typing" so it never fills the screen.
 * The bubbles are see-through and ignore touches, so nothing behind them is blocked.
 */
export function TypingBubbles({ names, showNames }: { names: string[]; showNames: boolean }) {
  const { colors } = useTheme();
  if (!names.length) return null;
  const shown = names.slice(-MAX_SHOWN);
  const more = names.length - shown.length;
  const label = names.length === 1 ? `${names[0]} is typing` : `${names.slice(0, -1).join(", ")} and ${names[names.length - 1]} are typing`;
  return (
    <View pointerEvents="none" accessible accessibilityLiveRegion="polite" accessibilityLabel={showNames ? label : "Typing"}
      style={{ position: "absolute", left: 12, bottom: 8, gap: 6, maxWidth: "70%" }}>
      {more ? (
        <Text style={{ color: colors["text-muted"], fontFamily: FONT.body, fontSize: 12, paddingHorizontal: 6, paddingVertical: 2,
          borderRadius: 10, backgroundColor: `${colors.surface}B3`, alignSelf: "flex-start" }}>
          +{more} more typing
        </Text>
      ) : null}
      {shown.map((n) => <TypingBubble key={n} name={showNames ? n.split(" ")[0] : null} />)}
    </View>
  );
}
