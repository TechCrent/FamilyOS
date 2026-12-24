import { useEffect, useRef, useState, type ReactNode } from "react";
import { Animated, Easing, Image, Pressable, StyleSheet, Text, useWindowDimensions, View, type PressableProps, type StyleProp, type TextStyle, type ViewStyle } from "react-native";
import Svg, { Path } from "react-native-svg";
import { Voice } from "@/modules/voice";
import { useTourPart } from "./Tour";
import { useReducedMotion } from "./motion";

/**
 * FamilyAI's motion. Everything here stays
 * still when the phone's "reduce motion" setting is on.
 */

/** A light tap felt in the finger, when the phone has touch feedback on. */
export function tick(kind: "tap" | "done" = "tap") {
  try {
    Voice?.tick?.(kind);
  } catch {
    // Only a nicety.
  }
}

/** Fades in while rising into place. `delay` staggers several. */
export function Rise({ children, delay = 0, from = 14, style }: { children: ReactNode; delay?: number; from?: number; style?: StyleProp<ViewStyle> }) {
  const still = useReducedMotion();
  const a = useRef(new Animated.Value(0)).current;
  useEffect(() => {
    if (still) {
      a.setValue(1);
      return;
    }
    const run = Animated.timing(a, { toValue: 1, duration: 420, delay, easing: Easing.bezier(0.2, 0.9, 0.25, 1), useNativeDriver: true });
    run.start();
    return () => run.stop();
    // Once, as it appears.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [still]);
  return (
    <Animated.View style={[style, { opacity: a, transform: [{ translateY: a.interpolate({ inputRange: [0, 1], outputRange: [from, 0] }) }] }]}>
      {children}
    </Animated.View>
  );
}

/** Springs up from small: a badge, a tick, a button that just became useful. */
export function Pop({ children, delay = 0, style }: { children: ReactNode; delay?: number; style?: StyleProp<ViewStyle> }) {
  const still = useReducedMotion();
  const a = useRef(new Animated.Value(0)).current;
  useEffect(() => {
    if (still) {
      a.setValue(1);
      return;
    }
    const run = Animated.spring(a, { toValue: 1, delay, speed: 16, bounciness: 10, useNativeDriver: true });
    run.start();
    return () => run.stop();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [still]);
  return (
    <Animated.View style={[style, { opacity: a.interpolate({ inputRange: [0, 0.4, 1], outputRange: [0, 1, 1], extrapolate: "clamp" }), transform: [{ scale: a }] }]}>
      {children}
    </Animated.View>
  );
}

const AnimatedPressable = Animated.createAnimatedComponent(Pressable);

/** A Pressable that gives under the finger and springs back. */
export function Press({ scale = 0.96, style, onPressIn, onPressOut, children, part, ...rest }: Omit<PressableProps, "children"> & { scale?: number; children?: ReactNode; part?: string }) {
  // The tour finds a button by its label (or `part`, when the label isn't said).
  const { onPress, disabled } = rest;
  const name = part ?? rest.accessibilityLabel;
  const node = useTourPart(name ? `tap:${name}` : undefined, onPress && !disabled ? () => (onPress as () => void)() : null);
  const still = useReducedMotion();
  const a = useRef(new Animated.Value(1)).current;
  const [pressed, setPressed] = useState(false);
  const to = (v: number) => Animated.spring(a, { toValue: v, speed: v < 1 ? 50 : 18, bounciness: v < 1 ? 0 : 9, useNativeDriver: true }).start();
  const base = typeof style === "function" ? style({ pressed, hovered: false } as Parameters<typeof style>[0]) : style;
  return (
    <AnimatedPressable ref={node} {...rest}
      onPressIn={(e) => { setPressed(true); if (!still) to(scale); onPressIn?.(e); }}
      onPressOut={(e) => { setPressed(false); to(1); onPressOut?.(e); }}
      style={[base, { transform: [{ scale: a }] }]}>
      {children}
    </AnimatedPressable>
  );
}

/** Grows in and shrinks away sideways, so its neighbours slide instead of jumping. */
export function Grow({ show, width, children }: { show: boolean; width: number; children: ReactNode }) {
  const still = useReducedMotion();
  const a = useRef(new Animated.Value(show ? 1 : 0)).current;
  const [mounted, setMounted] = useState(show);
  useEffect(() => {
    if (show) setMounted(true);
    if (still) {
      a.setValue(show ? 1 : 0);
      if (!show) setMounted(false);
      return;
    }
    const run = show
      ? Animated.spring(a, { toValue: 1, speed: 18, bounciness: 9, useNativeDriver: false })
      : Animated.timing(a, { toValue: 0, duration: 200, easing: Easing.in(Easing.quad), useNativeDriver: false });
    run.start(({ finished }) => { if (finished && !show) setMounted(false); });
    return () => run.stop();
  }, [a, show, still]);
  if (!mounted && !show) return null;
  return (
    <Animated.View pointerEvents={show ? "auto" : "none"} importantForAccessibility={show ? "auto" : "no-hide-descendants"}
      style={{
        width: a.interpolate({ inputRange: [0, 1], outputRange: [0, width], extrapolate: "clamp" }), alignItems: "flex-end",
        opacity: a.interpolate({ inputRange: [0, 1], outputRange: [0, 1], extrapolate: "clamp" }),
        // comes up from below; leaves upwards, like something sent
        transform: [{ translateY: a.interpolate({ inputRange: [0, 1], outputRange: [show ? 12 : -22, 0] }) }, { scale: a }],
      }}>
      {children}
    </Animated.View>
  );
}

const C = require("../assets/brand/logo-c.png");
const SPARK = require("../assets/brand/logo-spark.png");
// The spark's place in the 255 x 301 logo: the corner of its 140 x 140 cut-out.
const LOGO = { w: 255, h: 301, x: 82, y: 61, s: 140 };

/** The logo alive: the spark spins in as it opens, twinkles now and then, and keeps turning while thinking. */
export function LiveMark({ size, thinking }: { size: number; thinking?: boolean }) {
  const still = useReducedMotion();
  const open = useRef(new Animated.Value(0)).current;
  const spin = useRef(new Animated.Value(0)).current;
  const k = size / LOGO.h;
  useEffect(() => {
    if (still) {
      open.setValue(1);
      return;
    }
    const run = Animated.spring(open, { toValue: 1, speed: 5, bounciness: 8, useNativeDriver: true });
    run.start();
    return () => run.stop();
  }, [open, still]);
  useEffect(() => {
    spin.setValue(0);
    if (still) return;
    const turn = Animated.timing(spin, { toValue: 1, duration: thinking ? 1100 : 1400, easing: Easing.inOut(Easing.cubic), useNativeDriver: true });
    // Half a turn brings a four-pointed spark back to where it was, so the loop has no seam.
    const loop = Animated.loop(thinking ? turn : Animated.sequence([Animated.delay(5000), turn]));
    loop.start();
    return () => loop.stop();
  }, [spin, still, thinking]);
  return (
    <Animated.View accessibilityElementsHidden importantForAccessibility="no-hide-descendants"
      style={{ width: LOGO.w * k, height: size, opacity: open.interpolate({ inputRange: [0, 0.6], outputRange: [0, 1], extrapolate: "clamp" }),
        transform: [{ scale: open.interpolate({ inputRange: [0, 1], outputRange: [0.82, 1] }) }] }}>
      <Image source={C} accessibilityIgnoresInvertColors fadeDuration={0} style={{ width: LOGO.w * k, height: size }} />
      <Animated.Image source={SPARK} accessibilityIgnoresInvertColors fadeDuration={0}
        style={{ position: "absolute", left: LOGO.x * k, top: LOGO.y * k, width: LOGO.s * k, height: LOGO.s * k,
          transform: [
            { rotate: open.interpolate({ inputRange: [0, 1], outputRange: ["-180deg", "0deg"] }) },
            { rotate: spin.interpolate({ inputRange: [0, 1], outputRange: ["0deg", "180deg"] }) },
            { scale: Animated.multiply(open, spin.interpolate({ inputRange: [0, 0.5, 1], outputRange: [1, thinking ? 0.72 : 1.2, 1] })) },
          ] }} />
    </Animated.View>
  );
}

const GLOW = require("../assets/brand/glow.png");
const DOT = 10;
const ROWS = 30;

/** Gemini's answer to a touch: a wave of small dots rising from the question box, in green. `at` changes = one wave. */
function DotWave({ at }: { at: number }) {
  const { width } = useWindowDimensions();
  const clock = useRef(new Animated.Value(0)).current;
  const [on, setOn] = useState(false);
  useEffect(() => {
    if (!at) return;
    setOn(true);
    clock.setValue(0);
    const run = Animated.timing(clock, { toValue: 1, duration: 1150, easing: Easing.out(Easing.quad), useNativeDriver: true });
    run.start(({ finished }) => { if (finished) setOn(false); });
    return () => run.stop();
  }, [at, clock]);
  if (!on) return null;
  const across = Math.ceil(width / DOT) + 1;
  return (
    <>
      {Array.from({ length: ROWS }, (_, row) => {
        const p = row / ROWS;
        const starts = 0.01 + p * 0.6;
        const r = 2.1 - 1.3 * p;
        const y = DOT / 2;
        const shift = row % 2 ? DOT / 2 : 0;
        // One path per row, so the whole wave is only 30 small drawings.
        const d = Array.from({ length: across }, (_, i) => `M${(i * DOT + shift - r).toFixed(1)} ${y}a${r} ${r} 0 1 0 ${2 * r} 0a${r} ${r} 0 1 0 ${-2 * r} 0`).join("");
        return (
          <Animated.View key={row} style={{ position: "absolute", left: 0, right: 0, bottom: row * DOT, height: DOT,
            opacity: clock.interpolate({ inputRange: [0, starts, starts + 0.12, starts + 0.38, 1], outputRange: [0, 0, 0.75 * (1 - p), 0, 0] }) }}>
            <Svg width={width} height={DOT}><Path d={d} fill="#E3B45C" /></Svg>
          </Animated.View>
        );
      })}
    </>
  );
}

/** Gemini's glow from the bottom of the screen, in green. It blooms as Home opens, dims behind a chat, and breathes
 * while FamilyAI listens or works. */
export function Glow({ level, alive, touch = 0 }: { level: number; alive: boolean; touch?: number }) {
  const still = useReducedMotion();
  const { width, height } = useWindowDimensions();
  const a = useRef(new Animated.Value(0)).current;
  const breath = useRef(new Animated.Value(1)).current;
  useEffect(() => {
    const run = Animated.timing(a, { toValue: level, duration: still ? 0 : 900, easing: Easing.out(Easing.cubic), useNativeDriver: true });
    run.start();
    return () => run.stop();
  }, [a, level, still]);
  useEffect(() => {
    if (!alive || still) {
      Animated.timing(breath, { toValue: 1, duration: 300, useNativeDriver: true }).start();
      return;
    }
    const ease = Easing.inOut(Easing.sin);
    const loop = Animated.loop(Animated.sequence([
      Animated.timing(breath, { toValue: 0.55, duration: 1100, easing: ease, useNativeDriver: true }),
      Animated.timing(breath, { toValue: 1, duration: 1100, easing: ease, useNativeDriver: true }),
    ]));
    loop.start();
    return () => loop.stop();
  }, [alive, breath, still]);
  const h = Math.round(Math.max(width, height) * 0.6);
  return (
    <View pointerEvents="none" style={{ position: "absolute", left: 0, right: 0, bottom: 0, height: h }}>
    <Animated.View style={{ flex: 1, opacity: Animated.multiply(a, breath) }}>
      <Image source={GLOW} accessibilityIgnoresInvertColors fadeDuration={0} resizeMode="stretch" style={{ width: "100%", height: "100%" }} />
    </Animated.View>
    {still ? null : <DotWave at={touch} />}
    </View>
  );
}

/** A line of text with light passing along it: what FamilyAI is doing right now. */
export function Shimmer({ text, style }: { text: string; style?: StyleProp<TextStyle> }) {
  const still = useReducedMotion();
  const clock = useRef(new Animated.Value(0)).current;
  useEffect(() => {
    if (still) return;
    const loop = Animated.loop(Animated.timing(clock, { toValue: 1, duration: 1500, easing: Easing.linear, useNativeDriver: true }));
    loop.start();
    return () => loop.stop();
  }, [clock, still]);
  if (still) return <Text style={style}>{text}</Text>;
  let at = 0;
  return (
    <View accessible accessibilityLabel={text} style={{ flexDirection: "row", flexWrap: "wrap" }}>
      {text.split(" ").map((word, w) => (
        <View key={w} style={{ flexDirection: "row", marginRight: 4 }}>
          {[...word].map((ch, i) => {
            const p = 0.2 + 0.6 * (at++ / Math.max(1, text.length));
            return (
              <Animated.Text key={i} style={[style, { opacity: clock.interpolate({ inputRange: [0, p - 0.18, p, p + 0.18, 1], outputRange: [0.45, 0.45, 1, 0.45, 0.45] }) }]}>{ch}</Animated.Text>
            );
          })}
        </View>
      ))}
    </View>
  );
}

/** Words that change now and then, one fading into the next (Gemini's question box). */
export function FadingHint({ hints, style }: { hints: string[]; style?: StyleProp<TextStyle> }) {
  const still = useReducedMotion();
  const a = useRef(new Animated.Value(1)).current;
  const [n, setN] = useState(0);
  useEffect(() => {
    if (still || hints.length < 2) return;
    const t = setInterval(() => {
      Animated.timing(a, { toValue: 0, duration: 260, useNativeDriver: true }).start(({ finished }) => {
        if (!finished) return;
        setN((v) => v + 1);
        Animated.timing(a, { toValue: 1, duration: 340, useNativeDriver: true }).start();
      });
    }, 4500);
    return () => clearInterval(t);
  }, [a, hints.length, still]);
  return (
    <View pointerEvents="none" importantForAccessibility="no-hide-descendants" style={[StyleSheet.absoluteFill, { justifyContent: "center" }]}>
      <Animated.Text numberOfLines={1} style={[style, { opacity: a }]}>{hints[still ? 0 : n % hints.length]}</Animated.Text>
    </View>
  );
}
