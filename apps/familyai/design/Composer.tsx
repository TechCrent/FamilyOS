import { useEffect, useRef, useState, type RefObject } from "react";
import { TourTarget } from "./Tour";
import { Animated, Easing, Text, TextInput, View } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import { ArrowUp, Check, Mic, Square, Trash2 } from "lucide-react-native";
import { FadingHint, Grow, Pop, Press, Rise, tick } from "./anim";
import { LiveIcon } from "./live";
import { FONT } from "./fonts";
import { useReducedMotion } from "./motion";
import { useLevels, type Listening } from "./TalkButton";
import { useTheme } from "./theme";
import { LinkButton } from "./ui";

/**
 * The question box, docked at the bottom like Gemini's: one rounded pill with the words, the
 * microphone (hold to talk, or tap to start and tap again to stop) and Send. While listening, the sound and time
 * take the place of the words.
 */
export function Composer({ l, value, onChange, onSend, onStop, onLive, asking, speaking, onStopSpeaking, placeholder, hints, boxRef, onTouch, replying }: {
  /** In a conversation, where a word as short as "ok" is a fair reply. */
  replying?: boolean;
  l: Listening; value: string; onChange: (t: string) => void; onSend: () => void; asking: boolean;
  /** Stops the question being answered; Send becomes this while it works. */
  onStop: () => void;
  /** Opens Live talk; its button holds Send's place until there is something to send. */
  onLive?: () => void;
  speaking: boolean; onStopSpeaking: () => void; placeholder: string;
  /** Things to try, taking turns with the placeholder in the empty box. */
  hints?: string[];
  /** The box was tapped or the microphone started: Home sends its wave of dots up. */
  onTouch?: () => void; boxRef: RefObject<TextInput>;
}) {
  const { colors } = useTheme();
  const insets = useSafeAreaInsets();
  const canSend = !asking && !l.listening && value.trim().length >= (replying ? 1 : 3);
  const mode = asking ? "stop" : canSend || !onLive ? "send" : "live";
  const still = useReducedMotion();
  const [focused, setFocused] = useState(false);
  // The box slides up as Home opens, then widens and gets a green edge while it's in use.
  const enter = useRef(new Animated.Value(0)).current;
  const wide = useRef(new Animated.Value(0)).current;
  const edge = useRef(new Animated.Value(0)).current;
  useEffect(() => {
    Animated.timing(enter, { toValue: 1, duration: still ? 0 : 520, easing: Easing.bezier(0.2, 0.9, 0.25, 1), useNativeDriver: true }).start();
  }, [enter, still]);
  const inUse = focused || l.listening;
  useEffect(() => {
    const to = inUse ? 1 : 0;
    if (inUse) onTouch?.();
    Animated.timing(wide, { toValue: to, duration: still ? 0 : 260, easing: Easing.out(Easing.cubic), useNativeDriver: false }).start();
    Animated.timing(edge, { toValue: to, duration: still ? 0 : 260, useNativeDriver: true }).start();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [edge, inUse, still, wide]);
  const send = () => {
    tick();
    onSend();
  };
  const time = `${Math.floor(l.seconds / 60)}:${String(l.seconds % 60).padStart(2, "0")}`;
  return (
    <Animated.View style={{ opacity: enter, transform: [{ translateY: enter.interpolate({ inputRange: [0, 1], outputRange: [46, 0] }) }, { scaleX: enter.interpolate({ inputRange: [0, 1], outputRange: [0.86, 1] }) }] }}>
    <Animated.View style={{ paddingHorizontal: wide.interpolate({ inputRange: [0, 1], outputRange: [18, 10] }), paddingTop: 8, paddingBottom: 12 + insets.bottom }}>
      {speaking ? <Rise style={{ alignItems: "center" }}><LinkButton label="Stop speaking" onPress={onStopSpeaking} /></Rise> : null}
      {l.listening ? (
        <Rise>
        <Text accessibilityLiveRegion="polite" numberOfLines={3}
          style={{ color: l.partial ? colors.text : colors["text-muted"], fontFamily: FONT.body, fontSize: 16, lineHeight: 22, paddingHorizontal: 12, marginBottom: 10 }}>
          {l.partial || (l.hearing ? "Start speaking. It's sent when you stop talking for 3 seconds." : "Getting ready…")}
        </Text>
        </Rise>
      ) : null}
      <View style={{ flexDirection: "row", alignItems: "flex-end", gap: 4, padding: 8, borderRadius: 34, backgroundColor: colors["surface-2"] }}>
        <Animated.View pointerEvents="none" style={{ position: "absolute", left: 0, right: 0, top: 0, bottom: 0, borderRadius: 34, borderWidth: 1.5, borderColor: colors.accent, opacity: edge }} />
        {l.listening ? (
          <Rise from={0} style={{ flex: 1, minHeight: 52, flexDirection: "row", alignItems: "center", gap: 8 }}>
            <Press scale={0.84} accessibilityRole="button" accessibilityLabel="Cancel" onPress={l.cancel}
              style={{ width: 48, height: 48, alignItems: "center", justifyContent: "center" }}>
              <Trash2 size={21} color={colors["text-secondary"]} strokeWidth={1.7} />
            </Press>
            <View accessible accessibilityLabel={`Listening, ${l.seconds} seconds`}
              style={{ flex: 1, height: 32, flexDirection: "row", alignItems: "center", gap: 2 }}>
              <Bars l={l} />
            </View>
            <Text style={{ color: colors["text-secondary"], fontFamily: FONT.strong, fontSize: 14, minWidth: 34, textAlign: "right", fontVariant: ["tabular-nums"] }}>{time}</Text>
          </Rise>
        ) : (
          <TourTarget id="chat.box" style={{ flex: 1 }}>
          {value ? null : <FadingHint key={`${placeholder}${asking}`} hints={[placeholder, ...((!asking && hints) || [])]} style={{ color: colors["text-muted"], fontFamily: FONT.body, fontSize: 17, lineHeight: 24, paddingHorizontal: 16 }} />}
          <TextInput ref={boxRef} accessibilityLabel={placeholder} value={value} onChangeText={onChange}
            onFocus={() => setFocused(true)} onBlur={() => setFocused(false)} selectionColor={colors.accent} cursorColor={colors.accent}
            multiline maxLength={1000} editable={!asking} returnKeyType="send" submitBehavior="blurAndSubmit"
            onSubmitEditing={() => { if (canSend) send(); }}
            style={{ minHeight: 52, maxHeight: 140, paddingHorizontal: 16, paddingVertical: 14, fontSize: 17, lineHeight: 24, fontFamily: FONT.body, color: colors.text }} />
          </TourTarget>
        )}
        {/* Stays mounted while listening, so letting go after a hold is still noticed. */}
        <TourTarget id="chat.mic"><MicButton l={l} disabled={asking} /></TourTarget>
        <Grow show={canSend || asking || Boolean(onLive)} width={52}>
          <TourTarget id="chat.go">
          <Press scale={0.88} accessibilityRole="button" accessibilityLabel={mode === "stop" ? "Stop" : mode === "send" ? "Ask" : "Talk live"}
            disabled={mode === "live" && l.listening} onPress={mode === "stop" ? () => { tick(); onStop(); } : mode === "send" ? send : () => { tick(); onLive?.(); }}
            style={{ width: 52, height: 52, borderRadius: 26, alignItems: "center", justifyContent: "center", backgroundColor: mode === "live" ? `${colors.accent}2E` : colors.accent, opacity: mode === "live" && l.listening ? 0.35 : 1 }}>
            <Pop key={mode}>
              {mode === "stop" ? <Square size={18} color={colors["accent-text"]} fill={colors["accent-text"]} />
                : mode === "send" ? <ArrowUp size={24} color={colors["accent-text"]} strokeWidth={2.2} />
                : <LiveIcon size={25} color={colors.accent} />}
            </Pop>
          </Press>
          </TourTarget>
        </Grow>
      </View>
    </Animated.View>
    </Animated.View>
  );
}

function Bars({ l }: { l: Listening }) {
  const { colors } = useTheme();
  return (
    <>
      {useLevels(l).map((v, i) => (
        <View key={i} style={{ flex: 1, height: 3 + Math.round(v * 29), borderRadius: 2, backgroundColor: v > 0.05 ? colors.accent : colors["text-muted"] }} />
      ))}
    </>
  );
}

/** A green ring round the microphone that swells with your voice. */
function Halo({ l }: { l: Listening }) {
  const level = useLevels(l).at(-1) || 0;
  const { colors } = useTheme();
  const still = useReducedMotion();
  const a = useRef(new Animated.Value(0)).current;
  useEffect(() => {
    if (!still) Animated.timing(a, { toValue: Math.min(1, level * 1.6), duration: 110, useNativeDriver: true }).start();
  }, [a, level, still]);
  return (
    <Animated.View pointerEvents="none" style={{ position: "absolute", left: 0, top: 0, width: 52, height: 52, borderRadius: 26, backgroundColor: colors.accent,
      opacity: a.interpolate({ inputRange: [0, 1], outputRange: [0.12, 0.42] }), transform: [{ scale: a.interpolate({ inputRange: [0, 1], outputRange: [1.04, 1.5] }) }] }} />
  );
}

/**
 * Push-to-talk. Hold and speak, then let go; or tap once to start and tap again to stop, which is easier with a
 * screen reader. Listening also stops after a pause.
 */
function MicButton({ l, disabled }: { l: Listening; disabled?: boolean }) {
  const { colors } = useTheme();
  const pressedAt = useRef(0);
  const held = useRef(false);
  // Let go after a hold, but before listening had really started: stop as soon as it does.
  const letGo = useRef(false);
  const { listening, stop } = l;
  // The microphone turns into a tick while it listens.
  const still = useReducedMotion();
  const turn = useRef(new Animated.Value(0)).current;
  useEffect(() => {
    if (still) turn.setValue(listening ? 1 : 0);
    else Animated.spring(turn, { toValue: listening ? 1 : 0, speed: 16, bounciness: 8, useNativeDriver: true }).start();
  }, [listening, still, turn]);
  useEffect(() => {
    if (!listening || !letGo.current) return;
    letGo.current = false;
    stop();
  }, [listening, stop]);
  if (!l.available) return null;

  function pressIn() {
    if (disabled) return;
    if (l.listening) {
      tick();
      l.stop(); // second tap
      held.current = false;
      return;
    }
    pressedAt.current = Date.now();
    held.current = true;
    letGo.current = false;
    tick();
    void l.start();
  }
  function pressOut() {
    // A long press ends when the finger lifts; a short tap keeps listening until the next tap or a pause.
    if (held.current && Date.now() - pressedAt.current > 500) {
      if (l.listening) l.stop();
      else letGo.current = true;
    }
    held.current = false;
  }

  return (
    <View>
    {l.listening ? <Halo l={l} /> : null}
    <Press scale={0.88} accessibilityRole="button"
      accessibilityLabel={l.listening ? "Stop listening" : l.ready ? "Hold to talk, or tap" : "Set up voice"}
      accessibilityState={{ disabled: Boolean(disabled), busy: l.listening }} disabled={disabled}
      onPressIn={pressIn} onPressOut={pressOut}
      style={{ width: 52, height: 52, borderRadius: 26, alignItems: "center", justifyContent: "center",
        backgroundColor: l.listening ? colors.accent : "transparent", opacity: disabled ? 0.4 : 1 }}>
      <Animated.View style={{ position: "absolute", opacity: turn.interpolate({ inputRange: [0, 0.5], outputRange: [1, 0], extrapolate: "clamp" }),
        transform: [{ scale: turn.interpolate({ inputRange: [0, 1], outputRange: [1, 0.4] }) }] }}>
        <Mic size={24} color={colors.text} strokeWidth={1.8} />
      </Animated.View>
      <Animated.View style={{ opacity: turn.interpolate({ inputRange: [0.5, 1], outputRange: [0, 1], extrapolate: "clamp" }),
        transform: [{ scale: turn.interpolate({ inputRange: [0, 1], outputRange: [0.4, 1] }) }, { rotate: turn.interpolate({ inputRange: [0, 1], outputRange: ["-60deg", "0deg"] }) }] }}>
        <Check size={24} color={colors["accent-text"]} strokeWidth={2.2} />
      </Animated.View>
    </Press>
    </View>
  );
}
