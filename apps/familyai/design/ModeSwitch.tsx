import { useEffect, useRef } from "react";
import { Animated, Easing, Text, View } from "react-native";
import { Press, Rise, tick } from "./anim";
import { FONT } from "./fonts";
import { useReducedMotion } from "./motion";
import { useTheme } from "./theme";
import { TourTarget } from "./Tour";

export type Mode = "chat" | "action";
const MODES: { key: Mode; label: string }[] = [{ key: "chat", label: "Chat" }, { key: "action", label: "Action" }];
const WIDTH = 76;
const HEIGHT = 36;

/** Chat or Action, above the box on an empty Home, like Gemini's Chat and Task. The outline
 * slides to the one chosen. It only changes what Home shows: either can be asked for anything. */
export function ModeSwitch({ mode, onChange }: { mode: Mode; onChange: (m: Mode) => void }) {
  const { colors } = useTheme();
  const still = useReducedMotion();
  const at = useRef(new Animated.Value(mode === "chat" ? 0 : 1)).current;
  useEffect(() => {
    Animated.timing(at, { toValue: mode === "chat" ? 0 : 1, duration: still ? 0 : 220, easing: Easing.bezier(0.2, 0.9, 0.25, 1), useNativeDriver: true }).start();
  }, [at, mode, still]);
  return (
    <Rise delay={260} from={10} style={{ alignItems: "center" }}>
      <TourTarget id="chat.modes">
      <View accessibilityRole="tablist" style={{ flexDirection: "row" }}>
        <Animated.View pointerEvents="none" style={{
          position: "absolute", width: WIDTH, height: HEIGHT, borderRadius: HEIGHT / 2, borderWidth: 1,
          borderColor: `${colors.accent}66`, backgroundColor: colors["surface-2"],
          transform: [{ translateX: at.interpolate({ inputRange: [0, 1], outputRange: [0, WIDTH] }) }],
        }} />
        {MODES.map((m) => (
          <Press key={m.key} scale={0.94} accessibilityRole="tab" accessibilityLabel={m.label} accessibilityState={{ selected: mode === m.key }}
            hitSlop={{ top: 8, bottom: 6 }} onPress={() => { if (m.key !== mode) { tick(); onChange(m.key); } }}
            style={{ width: WIDTH, height: HEIGHT, alignItems: "center", justifyContent: "center" }}>
            <Text maxFontSizeMultiplier={1.3} style={{ color: mode === m.key ? colors.text : colors["text-secondary"], fontFamily: FONT.body, fontSize: 16 }}>{m.label}</Text>
          </Press>
        ))}
      </View>
      </TourTarget>
    </Rise>
  );
}
