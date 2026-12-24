import { useEffect, useRef, useState, type ReactNode } from "react";
import { Animated, Easing, Pressable, Text, useWindowDimensions, View } from "react-native";
import { Mic, MicOff, Speech, Volume2, VolumeX, X } from "lucide-react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import Svg, { Circle, Defs, Path, RadialGradient, Rect, Stop } from "react-native-svg";
import type { Live } from "@/lib/useLive";
import { Press, tick } from "./anim";
import { FONT } from "./fonts";
import { useReducedMotion } from "./motion";
import { useLevels, type Listening } from "./TalkButton";
import { useTheme } from "./theme";

// Live talk's shared pieces (the floating panel and the full app), in FamilyAI's black and green.
export const GLOW = ["#FBE3A1", "#E0A94A", "#B9782A"] as const; // the screen-edge flash
export const TEXT = "#F3EBDD"; // chip label, the resting mic
export const SURFACE_TOP = "#100E0A"; // #0E0C09, a shade lighter at the top
export const STROKE = 1.75; // thin outline icons, like Gemini's
export const LIVE_IDLE_MS = 60_000; // Gemini Live gave up after about a minute of quiet
export const TOAST_BG = "#F3EBDD"; // Gemini's is white; FamilyAI's cream
export const TOAST_TEXT = "#1A1712";
export const TOAST_ACTION = "#8A5A10"; // a deep green that reads on cream
const WAVE = "#FFF3D2"; // the brightest part of a wave

/** The microphone level (0..1, decibels) as speech only: the room's own sound is about 0.15-0.3. */
export const speech = (level: number) => Math.max(0, Math.min((level - 0.32) / 0.4, 1));

/** Live talk's icon: a head speaking, from the same icon set and line weight as the mic. Its drawing sits a little
 * left of and above its box's centre, so it is nudged onto the mic's centre line. */
export function LiveIcon({ size, color }: { size: number; color: string }) {
  return (
    <View style={{ transform: [{ translateX: size * 0.045 }, { translateY: size * 0.025 }] }}>
      <Speech size={size} color={color} strokeWidth={STROKE} />
    </View>
  );
}

/** Gemini Live's captions icon, traced from a test phone: a rounded square with two lines of "text" in its lower half
 * (a long one above a short one); captions off adds a slash, cut clear of the square. */
export function CaptionsIcon({ size, color, off }: { size: number; color: string; off: boolean }) {
  return (
    <Svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke={color} strokeWidth={STROKE} strokeLinecap="round" strokeLinejoin="round">
      <Rect x={4.5} y={4.5} width={15} height={15} rx={4} />
      <Path d="M8.5 12.8h8M8.5 16.2h3.7" />
      {off ? (
        <>
          <Path d="M3 3l18 18" stroke={SURFACE_TOP} strokeWidth={STROKE * 3} />
          <Path d="M3 3l18 18" />
        </>
      ) : null}
    </Svg>
  );
}

/** Two soft waves of light along the pill's floor, drifting past each other and lifting with the voice. */
function Waves({ w, h, rise, think }: { w: number; h: number; rise: Animated.Value; think: Animated.Value }) {
  const still = useReducedMotion();
  const t = useRef(new Animated.Value(0)).current;
  useEffect(() => {
    if (still) return;
    const loop = Animated.loop(Animated.timing(t, { toValue: 1, duration: 7000, easing: Easing.linear, useNativeDriver: true }));
    loop.start();
    return () => loop.stop();
  }, [still, t]);
  return (
    <>
      {[{ at: 0.2, reach: 0.16, phase: 0, loops: 1 }, { at: 0.76, reach: 0.15, phase: 0.35, loops: 2 }].map((o, i) => {
        const ww = w * 0.62;
        const x = t.interpolate({ inputRange: DROP_STEPS, outputRange: DROP_STEPS.map((k) => w * (o.at + o.reach * Math.sin((k * o.loops + o.phase) * Math.PI * 2)) - ww / 2) });
        const y = t.interpolate({ inputRange: DROP_STEPS, outputRange: DROP_STEPS.map((k) => h * (0.46 + 0.1 * Math.sin((k * (o.loops + 1) + o.phase) * Math.PI * 2))) });
        return (
          <Animated.View key={i} pointerEvents="none" style={{ position: "absolute", left: 0, top: 0, width: ww, height: h,
            opacity: think.interpolate({ inputRange: [0, 1], outputRange: [0.85, 0] }),
            transform: [{ translateX: x }, { translateY: Animated.add(y, Animated.multiply(rise, -h * 0.26)) }] }}>
            <Svg width={ww} height={h}>
              <Defs>
                <RadialGradient id={`wave${i}`} cx="50%" cy="50%" rx="50%" ry="50%">
                  <Stop offset="0" stopColor={WAVE} stopOpacity={0.95} />
                  <Stop offset="0.4" stopColor={GLOW[0]} stopOpacity={0.6} />
                  <Stop offset="1" stopColor={GLOW[1]} stopOpacity={0} />
                </RadialGradient>
              </Defs>
              <Rect x={0} y={0} width={ww} height={h} fill={`url(#wave${i})`} />
            </Svg>
          </Animated.View>
        );
      })}
    </>
  );
}

/** The pill: near-black on top, a soft green light at the bottom that rises and brightens with the voice. While it
 * works on an answer, green drops swirl and melt into each other like liquid instead. */
export function LivePill({ L, level, hearing, speaking, thinking, waves }: {
  L: { pillW: number; pillH: number }; level: number; hearing: boolean; speaking: boolean; thinking: boolean;
  /** The full app's: two waves of light drift across it, like Gemini's app. */
  waves?: boolean;
}) {
  const think = useRef(new Animated.Value(thinking ? 1 : 0)).current;
  const flow = useRef(new Animated.Value(0)).current;
  useEffect(() => {
    Animated.timing(think, { toValue: thinking ? 1 : 0, duration: 260, easing: Easing.out(Easing.quad), useNativeDriver: true }).start();
    if (!thinking) return;
    const loop = Animated.loop(Animated.timing(flow, { toValue: 1, duration: 3200, easing: Easing.linear, useNativeDriver: true }));
    loop.start();
    return () => loop.stop();
  }, [thinking, think, flow]);
  const rise = useRef(new Animated.Value(0)).current;
  const breathe = useRef(new Animated.Value(0)).current;
  useEffect(() => {
    Animated.timing(rise, { toValue: speech(level), duration: 140, easing: Easing.out(Easing.quad), useNativeDriver: true }).start();
  }, [level, rise]);
  useEffect(() => {
    const loop = Animated.loop(Animated.timing(breathe, { toValue: 1, duration: speaking ? 1200 : 2600, easing: Easing.linear, useNativeDriver: true }));
    loop.start();
    return () => {
      loop.stop();
      breathe.setValue(0);
    };
  }, [speaking, breathe]);
  const w = L.pillW;
  const h = L.pillH;
  const wave = breathe.interpolate({ inputRange: [0, 0.5, 1], outputRange: [0, speaking ? 1 : 0.5, 0] });
  // the light sits low and lifts: up to a third of the pill with the voice, a little with the breathing
  const lift = Animated.add(Animated.multiply(rise, -h * 0.34), Animated.multiply(wave, -h * 0.1));
  const grow = Animated.add(Animated.multiply(rise, 0.25), Animated.add(1, Animated.multiply(wave, 0.08)));
  return (
    <View style={{ width: w, height: h, borderRadius: h / 2, overflow: "hidden", backgroundColor: SURFACE_TOP, opacity: hearing || speaking || thinking ? 1 : 0.85 }}>
      <Animated.View style={{
        position: "absolute", left: 0, top: 0, width: w, height: h, transform: [{ translateY: lift }, { scale: grow }],
        opacity: think.interpolate({ inputRange: [0, 1], outputRange: [waves ? 0.6 : 1, 0.25] }),
      }}>
        {/* Taller than the pill, so no dark line shows under the light when it lifts. */}
        <Svg width={w} height={h * 1.5}>
          <Defs>
            <RadialGradient id="livePill" cx="50%" cy="79.7%" rx="88%" ry={waves ? "44%" : "62.9%"}>
              <Stop offset="0" stopColor={GLOW[0]} stopOpacity={1} />
              <Stop offset="0.3" stopColor={GLOW[1]} stopOpacity={0.95} />
              <Stop offset="0.68" stopColor={GLOW[2]} stopOpacity={0.4} />
              <Stop offset="1" stopColor={GLOW[2]} stopOpacity={0} />
            </RadialGradient>
          </Defs>
          <Rect x={0} y={0} width={w} height={h * 1.5} fill="url(#livePill)" />
        </Svg>
      </Animated.View>
      {waves ? <Waves w={w} h={h} rise={rise} think={think} /> : null}
      {DROPS.map((d, i) => {
        const size = h * d.size;
        // each drop drifts along its own loop; one shared clock, so they meet, merge and part again
        const turn = (k: number) => (d.phase + k) % 1;
        const steps = DROP_STEPS;
        const x = flow.interpolate({ inputRange: steps, outputRange: steps.map((k) => w / 2 + Math.cos(turn(k) * Math.PI * 2 * d.loops) * w * d.reach - size / 2) });
        const y = flow.interpolate({ inputRange: steps, outputRange: steps.map((k) => h * 0.58 + Math.sin(turn(k) * Math.PI * 2 * d.loops * 1.5) * h * 0.18 - size / 2) });
        const s = flow.interpolate({ inputRange: steps, outputRange: steps.map((k) => 0.85 + 0.25 * Math.sin((turn(k) + i * 0.3) * Math.PI * 4)) });
        return (
          <Animated.View key={i} pointerEvents="none" style={{
            position: "absolute", left: 0, top: 0, width: size, height: size, opacity: think,
            transform: [{ translateX: x }, { translateY: y }, { scale: s }],
          }}>
            <Svg width={size} height={size}>
              <Defs>
                <RadialGradient id={`drop${i}`} cx="50%" cy="50%" rx="50%" ry="50%">
                  <Stop offset="0" stopColor={d.colour} stopOpacity={1} />
                  <Stop offset="0.45" stopColor={d.colour} stopOpacity={0.6} />
                  <Stop offset="1" stopColor={d.colour} stopOpacity={0} />
                </RadialGradient>
              </Defs>
              <Circle cx={size / 2} cy={size / 2} r={size / 2} fill={`url(#drop${i})`} />
            </Svg>
          </Animated.View>
        );
      })}
    </View>
  );
}

const DROP_STEPS = Array.from({ length: 25 }, (_, k) => k / 24); // smooth paths

/** The liquid "working on it" drops in the Live pill: size (of the pill's height), how far they roam, where each
 * starts, how many loops per cycle, and colour. */
const DROPS = [
  { size: 1.15, reach: 0.3, phase: 0, loops: 1, colour: "#FBE3A1" },
  { size: 1.0, reach: 0.34, phase: 0.4, loops: 2, colour: "#E0A94A" },
  { size: 1.25, reach: 0.22, phase: 0.75, loops: 1, colour: "#C98A35" },
];

/** After a minute of Live with nothing said or tapped it goes back to the bar, and this pill floats above the chip
 * for a few seconds: "Are you still using Live?" with Resume, then fades (like Gemini). */
type ToastLayout = { toastW: number; toastH: number; toastGap: number; toastPadL: number; toastPadR: number; toastText: number };
export function StillLive({ L, onResume, onDone }: { L: ToastLayout; onResume: () => void; onDone: () => void }) {
  const fade = useRef(new Animated.Value(0)).current;
  useEffect(() => {
    const run = Animated.sequence([
      Animated.timing(fade, { toValue: 1, duration: 200, easing: Easing.out(Easing.quad), useNativeDriver: true }),
      Animated.delay(4700),
      Animated.timing(fade, { toValue: 0, duration: 400, easing: Easing.in(Easing.quad), useNativeDriver: true }),
    ]);
    run.start(({ finished }) => finished && onDone());
    return () => run.stop();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [fade]);
  return (
    <Animated.View style={{
      width: L.toastW, height: L.toastH, borderRadius: L.toastH / 2, marginBottom: L.toastGap, opacity: fade,
      backgroundColor: TOAST_BG, flexDirection: "row", alignItems: "center", paddingLeft: L.toastPadL,
    }}>
      <Text numberOfLines={1} style={{ flex: 1, color: TOAST_TEXT, fontFamily: FONT.panel, fontSize: L.toastText, includeFontPadding: false }}>
        Are you still using Live?
      </Text>
      <Pressable accessibilityRole="button" onPress={onResume} hitSlop={8}
        style={{ height: L.toastH, justifyContent: "center", paddingLeft: L.toastPadL, paddingRight: L.toastPadR }}>
        <Text style={{ color: TOAST_ACTION, fontFamily: FONT.strong, fontSize: L.toastText, includeFontPadding: false }}>Resume</Text>
      </Pressable>
    </Animated.View>
  );
}

function DockPill({ L, listen, muted, speaking, thinking }: { L: { pillW: number; pillH: number }; listen: Listening; muted: boolean; speaking: boolean; thinking: boolean }) {
  const level = useLevels(listen).at(-1) ?? 0;
  return <LivePill L={L} waves level={muted ? 0 : level} hearing={listen.hearing && !muted} speaking={speaking} thinking={thinking} />;
}

/**
 * Live in the full app, as Gemini's opens and closes (measured on a test phone): the question box shrinks into
 * a black pill, the outer buttons grow from beside it and settle, the inner ones follow a moment later, then light
 * rises in the pill. Ending runs it backwards and the box widens again. It lies over the box (`children`), which
 * keeps its place. Gemini's camera and screen-share places hold captions and FamilyAI's voice.
 */
export function LiveDock({ live, listen, speaking, thinking, children }: {
  live: Live; listen: Listening; speaking: boolean; thinking: boolean; children: ReactNode;
}) {
  const { colors } = useTheme();
  const insets = useSafeAreaInsets();
  const still = useReducedMotion();
  const k = useWindowDimensions().width / 360;
  const [shown, setShown] = useState(false);
  const box = useRef(new Animated.Value(0)).current;
  const outer = useRef(new Animated.Value(0)).current;
  const inner = useRef(new Animated.Value(0)).current;
  const light = useRef(new Animated.Value(0)).current;
  const on = live.on;
  useEffect(() => {
    if (on) setShown(true);
    const all = [box, outer, inner, light];
    if (still) {
      all.forEach((v) => v.setValue(on ? 1 : 0));
      if (!on) setShown(false);
      return;
    }
    const to = (v: Animated.Value, toValue: number, duration: number, easing = Easing.out(Easing.cubic)) =>
      Animated.timing(v, { toValue, duration, easing, useNativeDriver: true });
    const pop = (v: Animated.Value) => Animated.spring(v, { toValue: 1, speed: 22, bounciness: 11, useNativeDriver: true });
    const run = on
      ? Animated.parallel([
        to(box, 1, 260),
        Animated.sequence([Animated.delay(70), pop(outer)]),
        Animated.sequence([Animated.delay(170), pop(inner)]),
        Animated.sequence([Animated.delay(200), to(light, 1, 420, Easing.inOut(Easing.quad))]),
      ])
      : Animated.parallel([
        to(light, 0, 110), to(inner, 0, 130),
        Animated.sequence([Animated.delay(60), Animated.parallel([to(box, 0, 280), to(outer, 0, 200)])]),
      ]);
    run.start(({ finished }) => { if (finished && !on) setShown(false); });
    return () => run.stop();
  }, [box, inner, light, on, outer, still]);

  const d = 48 * k;
  const L = { pillW: 112 * k, pillH: 64 * k };
  const centre = insets.bottom + 46; // the box's own centre line
  const place = (x: number, w: number, h: number) => ({ position: "absolute" as const, left: x * k - w / 2, bottom: centre - h / 2, width: w, height: h });
  const button = (x: number, v: Animated.Value, label: string, icon: ReactNode, onPress: () => void, filled = false) => (
    <Animated.View key={label} style={{ ...place(x, d, d), opacity: v.interpolate({ inputRange: [0, 0.4], outputRange: [0, 1], extrapolate: "clamp" }),
      transform: [{ translateX: v.interpolate({ inputRange: [0, 1], outputRange: [(180 - x) * k * 0.16, 0] }) }, { scale: v }] }}>
      <Press scale={0.86} accessibilityRole="button" accessibilityLabel={label} accessibilityState={{ selected: filled }} hitSlop={4}
        onPress={() => { tick(); onPress(); }}
        style={{ width: d, height: d, borderRadius: d / 2, alignItems: "center", justifyContent: "center", backgroundColor: filled ? colors.accent : colors["surface-2"] }}>
        {icon}
      </Press>
    </Animated.View>
  );
  const size = 23 * k;
  const ink = (filled: boolean) => (filled ? colors["accent-text"] : colors.text);
  const said = listen.partial.trim();
  return (
    <View>
      <Animated.View pointerEvents={on ? "none" : "auto"} importantForAccessibility={on ? "no-hide-descendants" : "auto"}
        style={{ opacity: box.interpolate({ inputRange: [0, 0.55, 1], outputRange: [1, 0, 0] }), transform: [{ scaleX: box.interpolate({ inputRange: [0, 1], outputRange: [1, 0.4] }) }] }}>
        {children}
      </Animated.View>
      {shown ? (
        <View pointerEvents={on ? "box-none" : "none"} style={{ position: "absolute", left: 0, right: 0, top: 0, bottom: 0 }}>
          <Animated.View accessible accessibilityLabel={live.muted ? "Muted" : speaking ? "FamilyAI is speaking" : thinking ? "Working on it" : "Listening"}
            style={{ ...place(180, L.pillW, L.pillH), opacity: box.interpolate({ inputRange: [0, 0.4], outputRange: [0, 1], extrapolate: "clamp" }),
              transform: [{ scaleX: box.interpolate({ inputRange: [0, 1], outputRange: [2.4, 1] }) }, { scaleY: box.interpolate({ inputRange: [0, 1], outputRange: [1.06, 1] }) }] }}>
            <View style={{ position: "absolute", left: 0, right: 0, top: 0, bottom: 0, borderRadius: L.pillH / 2, backgroundColor: SURFACE_TOP }} />
            <Animated.View style={{ opacity: light }}>
              <DockPill L={L} listen={listen} muted={live.muted} speaking={speaking} thinking={thinking} />
            </Animated.View>
          </Animated.View>
          {button(32, outer, live.captions ? "Hide captions" : "Show captions", <CaptionsIcon size={size} color={colors.text} off={!live.captions} />, live.toggleCaptions)}
          {button(88, inner, live.quiet ? "Turn FamilyAI's voice on" : "Mute FamilyAI's voice",
            live.quiet ? <VolumeX size={size} color={ink(true)} strokeWidth={STROKE} /> : <Volume2 size={size} color={ink(false)} strokeWidth={STROKE} />, live.toggleQuiet, live.quiet)}
          {button(272, inner, live.muted ? "Unmute" : "Mute",
            live.muted ? <MicOff size={size} color={ink(true)} strokeWidth={STROKE} /> : <Mic size={size} color={ink(false)} strokeWidth={STROKE} />, live.toggleMute, live.muted)}
          {button(328, outer, "End live talk", <X size={size} color={colors.text} strokeWidth={STROKE} />, live.end)}
        </View>
      ) : null}
      {on && live.captions && listen.listening && said ? (
        // What you're saying, as you say it; sent, it becomes the question in the chat above.
        <View pointerEvents="none" style={{ position: "absolute", left: 16, right: 16, bottom: centre + 54 * k, borderRadius: 24, paddingHorizontal: 21, paddingVertical: 19, backgroundColor: colors["surface-2"] }}>
          <Text accessibilityLiveRegion="polite" numberOfLines={4} ellipsizeMode="head" style={{ color: colors.text, fontFamily: FONT.panel, fontSize: 17, lineHeight: 24, fontStyle: "italic" }}>{said}</Text>
        </View>
      ) : null}
      {live.askStill && !on ? (
        <View style={{ position: "absolute", left: 16, right: 16, bottom: centre + 46 }}>
          <StillLive key={live.askStill} onDone={live.dismiss} onResume={() => void live.start()}
            L={{ toastW: 328 * k, toastH: 48, toastGap: 0, toastPadL: 20, toastPadR: 32, toastText: 15 }} />
        </View>
      ) : null}
    </View>
  );
}
