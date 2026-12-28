/**
 * Small, quick movements shared by every screen: a press gives a little, cards
 * settle in one after another, a switch slides and a tick pops. Everything runs on the phone's
 * native side, is over in a moment, and stays still when "reduce motion" is on.
 */
import { createContext, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { Animated, Easing, Pressable, View, type PressableProps, type StyleProp, type ViewStyle } from "react-native";
import { useTourPart, type Grow } from "./Tour";
import { useReducedMotion } from "./motionSetting";
import { useTheme } from "./theme";

const AnimatedPressable = Animated.createAnimatedComponent(Pressable);
/** Only the first few cards arrive one by one; the rest of a long list is simply there. */
const STAGGERED = 7;

function springTo(value: Animated.Value, toValue: number, still: boolean) {
  if (still) value.setValue(toValue);
  else Animated.spring(value, { toValue, speed: 40, bounciness: 5, useNativeDriver: true }).start();
}

/** A pressable that gives a little under the finger. */
export function Tap({ style, pressedStyle, to = 0.96, children, onPressIn, onPressOut, part, partGrow, ...rest }: Omit<PressableProps, "style" | "children"> & {
  style?: StyleProp<ViewStyle>; pressedStyle?: ViewStyle; to?: number; children?: ReactNode; part?: string; partGrow?: Grow;
}) {
  // The tour finds a button by its label (or `part`, when the label isn't said).
  const { onPress, disabled } = rest;
  const name = part ?? rest.accessibilityLabel;
  const node = useTourPart(name ? `tap:${name}` : undefined, onPress && !disabled ? () => (onPress as () => void)() : null, false, partGrow);
  const still = useReducedMotion();
  const scale = useRef(new Animated.Value(1)).current;
  const [down, setDown] = useState(false);
  return (
    <AnimatedPressable
      ref={node}
      {...rest}
      onPressIn={(e) => { setDown(true); springTo(scale, to, still); onPressIn?.(e); }}
      onPressOut={(e) => { setDown(false); springTo(scale, 1, still); onPressOut?.(e); }}
      style={[style, down ? pressedStyle : null, { transform: [{ scale }] }]}
    >
      {children}
    </AnimatedPressable>
  );
}

/** Settles in from just below, once, when first shown. */
export function Appear({ index = 0, children, style }: { index?: number; children: ReactNode; style?: StyleProp<ViewStyle> }) {
  const still = useReducedMotion();
  const shown = useRef(new Animated.Value(still || index >= STAGGERED ? 1 : 0)).current;
  const first = useRef(index);
  useEffect(() => {
    if (still || first.current >= STAGGERED) { shown.setValue(1); return; }
    const run = Animated.timing(shown, { toValue: 1, duration: 260, delay: first.current * 35, easing: Easing.out(Easing.cubic), useNativeDriver: true });
    run.start();
    return () => run.stop();
  }, [shown, still]);
  return (
    <Animated.View style={[style, { opacity: shown, transform: [{ translateY: shown.interpolate({ inputRange: [0, 1], outputRange: [12, 0] }) }] }]}>
      {children}
    </Animated.View>
  );
}

const CardPress = createContext<((down: boolean) => void) | null>(null);
/** Inside a row's own card: tells the card it is being pressed. Null when the row has no card of its own. */
export function useCardPress() {
  return useContext(CardPress);
}

/** One row's card: settles in, and gives a little when the row inside is pressed. */
export function RowCard({ index, children, style }: { index: number; children: ReactNode; style?: StyleProp<ViewStyle> }) {
  const still = useReducedMotion();
  const scale = useRef(new Animated.Value(1)).current;
  const quiet = useRef(still);
  quiet.current = still;
  const press = useRef((down: boolean) => springTo(scale, down ? 0.975 : 1, quiet.current)).current;
  return (
    <CardPress.Provider value={press}>
      <Appear index={index}>
        <Animated.View style={[style, { transform: [{ scale }] }]}>{children}</Animated.View>
      </Appear>
    </CardPress.Provider>
  );
}

/** Springs up from small when `on` becomes true, e.g. a tick. */
export function Pop({ on = true, children, style }: { on?: boolean; children: ReactNode; style?: StyleProp<ViewStyle> }) {
  const still = useReducedMotion();
  const size = useRef(new Animated.Value(1)).current;
  const before = useRef(on);
  useEffect(() => {
    if (on && !before.current && !still) {
      size.setValue(0.6);
      Animated.spring(size, { toValue: 1, speed: 22, bounciness: 12, useNativeDriver: true }).start();
    }
    before.current = on;
  }, [on, size, still]);
  return <Animated.View style={[style, { transform: [{ scale: size }] }]}>{children}</Animated.View>;
}

/** Swings like a bell when `count` goes up. */
export function Ring({ count, children }: { count: number; children: ReactNode }) {
  const still = useReducedMotion();
  const turn = useRef(new Animated.Value(0)).current;
  const before = useRef(count);
  useEffect(() => {
    if (count > before.current && !still) {
      turn.setValue(1);
      Animated.spring(turn, { toValue: 0, speed: 6, bounciness: 22, useNativeDriver: true }).start();
    }
    before.current = count;
  }, [count, turn, still]);
  return <Animated.View style={{ transform: [{ rotate: turn.interpolate({ inputRange: [-1, 1], outputRange: ["-18deg", "18deg"] }) }] }}>{children}</Animated.View>;
}

/** The green pill behind the open tab's icon, opening from its middle. */
export function TabPill({ on, children }: { on: boolean; children: ReactNode }) {
  const { colors } = useTheme();
  const still = useReducedMotion();
  const open = useRef(new Animated.Value(on ? 1 : 0)).current;
  useEffect(() => {
    if (still) { open.setValue(on ? 1 : 0); return; }
    Animated.timing(open, { toValue: on ? 1 : 0, duration: on ? 220 : 120, easing: Easing.out(Easing.cubic), useNativeDriver: true }).start();
  }, [on, open, still]);
  return (
    <View style={{ width: 52, height: 30, alignItems: "center", justifyContent: "center" }}>
      <Animated.View style={{ position: "absolute", top: 0, bottom: 0, left: 0, right: 0, borderRadius: 15, backgroundColor: colors.accent, opacity: open, transform: [{ scaleX: open.interpolate({ inputRange: [0, 1], outputRange: [0.4, 1] }) }] }} />
      {/* In a browser a bare icon is drawn under the pill; inside a View it stays on top. */}
      <View>{children}</View>
    </View>
  );
}

/** The on/off switch: a knob sliding along a track that turns green. The row around it takes the press. */
export function Toggle({ value, disabled }: { value: boolean; disabled?: boolean }) {
  const { colors } = useTheme();
  const still = useReducedMotion();
  const at = useRef(new Animated.Value(value ? 1 : 0)).current;
  useEffect(() => {
    if (still) { at.setValue(value ? 1 : 0); return; }
    Animated.spring(at, { toValue: value ? 1 : 0, speed: 24, bounciness: 4, useNativeDriver: true }).start();
  }, [value, at, still]);
  return (
    <View importantForAccessibility="no-hide-descendants" style={{ width: 48, height: 28, borderRadius: 14, backgroundColor: colors["surface-2"], borderWidth: 1, borderColor: colors["text-muted"], opacity: disabled ? 0.5 : 1, justifyContent: "center" }}>
      <Animated.View style={{ position: "absolute", top: -1, bottom: -1, left: -1, right: -1, borderRadius: 14, backgroundColor: colors.accent, opacity: at }} />
      <Animated.View style={{ width: 20, height: 20, borderRadius: 10, marginLeft: 3, backgroundColor: value ? colors["accent-text"] : colors["text-muted"], transform: [{ translateX: at.interpolate({ inputRange: [0, 1], outputRange: [0, 20] }) }] }} />
    </View>
  );
}

/** A sheet's panel, rising from the bottom edge each time it opens. */
export function Rise({ open, children, style }: { open: boolean; children: ReactNode; style?: StyleProp<ViewStyle> }) {
  const still = useReducedMotion();
  const y = useRef(new Animated.Value(still ? 0 : 420)).current;
  useEffect(() => {
    if (!open) return;
    if (still) { y.setValue(0); return; }
    y.setValue(420);
    Animated.spring(y, { toValue: 0, speed: 16, bounciness: 0, useNativeDriver: true }).start();
  }, [open, y, still]);
  return <Animated.View accessibilityViewIsModal style={[style, { transform: [{ translateY: y }] }]}>{children}</Animated.View>;
}
