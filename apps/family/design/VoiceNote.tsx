import { useCallback, useEffect, useRef, useState } from "react";
import { Animated, Easing, PanResponder, Pressable, Text, View } from "react-native";
import { Audio } from "expo-av";
import { ChevronUp, Lock, Mic, Pause, Play, SendHorizontal, Square, Trash2 } from "lucide-react-native";
import { ON_WEB } from "@/lib/onWeb";
import { FONT } from "./fonts";
import { useTheme } from "./theme";
import { useReducedMotion } from "./motionSetting";

function clock(ms: number) {
  const s = Math.max(0, Math.round(ms / 1000));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}

const BARS = 28;

/** In a browser: the format phones play too, where the browser can record it (Safari records nothing else). */
function webRecording() {
  if (!ON_WEB) return {};
  const mp4 = MediaRecorder.isTypeSupported("audio/mp4");
  return { web: { mimeType: mp4 ? "audio/mp4" : "audio/webm", bitsPerSecond: 64000 } };
}

/**
 * Recording a voice note: hold to record, let go to send, or swipe up
 * to lock and record hands-free. Locked, Stop ends the recording so it can be played back before it is
 * sent or thrown away. While recording, the time runs and the
 * bars follow the voice (the microphone's level). A note under a second is dropped, as a slip.
 */
export function useRecorder({ onRecorded, onError }: { onRecorded: (uri: string, ms: number) => void; onError: (message: string) => void }) {
  const recording = useRef<Audio.Recording | null>(null);
  const started = useRef(0);
  // The finger can lift before recording has started (the first-time microphone question): then the
  // recording that starts afterwards is stopped and thrown away, never left running.
  const held = useRef(false);
  // A slide up to lock can come before the microphone has started; it's kept until it does.
  const lockWanted = useRef(false);
  const [live, setLive] = useState(false);
  const [locked, setLocked] = useState(false);
  // A stopped recording waiting to be listened to, then sent or thrown away.
  const [review, setReview] = useState<{ uri: string; ms: number } | null>(null);
  const [elapsed, setElapsed] = useState(0);
  const [levels, setLevels] = useState<number[]>(() => Array(BARS).fill(0.08));

  useEffect(() => {
    if (!live) return;
    const t = setInterval(() => setElapsed(Date.now() - started.current), 200);
    return () => clearInterval(t);
  }, [live]);

  const start = useCallback(async () => {
    held.current = true;
    lockWanted.current = false;
    try {
      const allowed = await Audio.requestPermissionsAsync();
      if (!allowed.granted) return onError(`The microphone isn't allowed. Allow it in the ${ON_WEB ? "browser" : "phone"}'s settings.`);
      await Audio.setAudioModeAsync({ allowsRecordingIOS: true, playsInSilentModeIOS: true });
      const { recording: rec } = await Audio.Recording.createAsync(
        { ...Audio.RecordingOptionsPresets.HIGH_QUALITY, isMeteringEnabled: true, ...webRecording() },
        (status) => {
          if (!status.isRecording || status.metering === undefined) return;
          // Metering is in decibels (about -60 quiet to 0 loud); shown as a bar from 8% to 100%.
          const level = Math.min(1, Math.max(0.08, (status.metering + 60) / 60));
          setLevels((prev) => [...prev.slice(1), level]);
        },
        100,
      );
      if (!held.current) {
        await rec.stopAndUnloadAsync().catch(() => undefined);
        await Audio.setAudioModeAsync({ allowsRecordingIOS: false }).catch(() => undefined);
        onError("Hold the button to record, and let go to send.");
        return;
      }
      recording.current = rec;
      started.current = Date.now();
      setElapsed(0);
      setLevels(Array(BARS).fill(0.08));
      setLive(true);
      if (lockWanted.current) setLocked(true);
    } catch {
      onError("Recording didn't start.");
    }
  }, [onError]);

  /** Stop recording: send it, or (send = false) throw it away. With a recording under review, the same. */
  const stop = useCallback(async (send = true) => {
    held.current = false;
    lockWanted.current = false;
    if (review) {
      setReview(null);
      if (send) onRecorded(review.uri, review.ms);
      return;
    }
    const rec = recording.current;
    recording.current = null;
    setLive(false);
    setLocked(false);
    if (!rec) return;
    const ms = Date.now() - started.current;
    try {
      await rec.stopAndUnloadAsync();
      await Audio.setAudioModeAsync({ allowsRecordingIOS: false });
      if (!send) return;
      const uri = rec.getURI();
      if (uri && ms >= 1000) onRecorded(uri, ms);
      else onError("Hold the button to record, and let go to send.");
    } catch {
      onError("The recording couldn't be saved.");
    }
  }, [onRecorded, onError, review]);

  /** Stop without sending, to listen back first. */
  const finish = useCallback(async () => {
    held.current = false;
    lockWanted.current = false;
    const rec = recording.current;
    recording.current = null;
    setLive(false);
    setLocked(false);
    if (!rec) return;
    const ms = Date.now() - started.current;
    try {
      await rec.stopAndUnloadAsync();
      await Audio.setAudioModeAsync({ allowsRecordingIOS: false });
      const uri = rec.getURI();
      if (uri && ms >= 1000) setReview({ uri, ms });
      else onError("That was too short to keep.");
    } catch {
      onError("The recording couldn't be saved.");
    }
  }, [onError]);

  // Leaving the chat mid-recording stops it without sending.
  useEffect(() => () => {
    void recording.current?.stopAndUnloadAsync().catch(() => undefined);
  }, []);

  const lock = useCallback(() => {
    lockWanted.current = true;
    if (recording.current) setLocked(true);
  }, []);

  return { live, locked, review, elapsed, levels, start, stop, finish, lock };
}

const LOCK_AT = 70; // how far up, in points, the finger slides to lock
const CANCEL_AT = 110; // how far left, in points, the finger slides to throw the note away

/**
 * The mic button: hold to record, let go to send. Sliding up to the lock keeps it recording after the
 * finger lifts; the button then becomes Send. Screen readers get a tap to start and a tap to send.
 */
export function MicButton({ live, locked, onStart, onStop, onLock, onCancel }: {
  live: boolean; locked: boolean; onStart: () => void; onStop: () => void; onLock: () => void; onCancel?: () => void;
}) {
  const { colors } = useTheme();
  const scale = useRef(new Animated.Value(1)).current;
  const lift = useRef(new Animated.Value(0)).current;
  // The responder is made once; it reads the latest props through this ref.
  const latest = useRef({ locked, onStart, onStop, onLock, onCancel });
  latest.current = { locked, onStart, onStop, onLock, onCancel };
  const lockedNow = useRef(false);
  const cancelledNow = useRef(false);

  useEffect(() => {
    Animated.spring(scale, { toValue: live && !locked ? 1.25 : 1, useNativeDriver: true, friction: 5 }).start();
  }, [live, locked, scale]);

  const pan = useRef(PanResponder.create({
    onStartShouldSetPanResponder: () => true,
    onPanResponderTerminationRequest: () => false,
    onPanResponderGrant: () => {
      lockedNow.current = false;
      cancelledNow.current = false;
      lift.setValue(0);
      latest.current.onStart();
    },
    onPanResponderMove: (_e, g) => {
      if (lockedNow.current || cancelledNow.current) return;
      // Sliding left throws the note away, as in other chat apps.
      if (g.dx <= -CANCEL_AT && latest.current.onCancel) {
        cancelledNow.current = true;
        lift.setValue(0);
        latest.current.onCancel();
        return;
      }
      lift.setValue(Math.max(-LOCK_AT, Math.min(0, g.dy)));
      if (g.dy <= -LOCK_AT) {
        lockedNow.current = true;
        lift.setValue(0);
        latest.current.onLock();
      }
    },
    onPanResponderRelease: () => {
      lift.setValue(0);
      if (!lockedNow.current && !cancelledNow.current) latest.current.onStop();
    },
    onPanResponderTerminate: () => {
      lift.setValue(0);
      if (!lockedNow.current && !cancelledNow.current) latest.current.onStop();
    },
  })).current;

  if (locked) {
    return (
      <Pressable accessibilityRole="button" accessibilityLabel="Send the voice note" onPress={onStop}
        style={{ width: 48, height: 48, borderRadius: 24, alignItems: "center", justifyContent: "center", backgroundColor: colors.accent }}>
        <SendHorizontal size={22} color={colors["accent-text"]} />
      </Pressable>
    );
  }
  return (
    <View>
      {live ? (
        // The lock to slide up to, rising with the finger.
        <Animated.View pointerEvents="none" style={{ position: "absolute", bottom: 58, left: 6, width: 36, paddingVertical: 8, borderRadius: 18,
          alignItems: "center", gap: 2, backgroundColor: colors.surface, borderWidth: 1, borderColor: colors.border, transform: [{ translateY: lift }] }}>
          <Lock size={16} color={colors["text-muted"]} />
          <ChevronUp size={16} color={colors["text-muted"]} />
        </Animated.View>
      ) : null}
      <View
        {...pan.panHandlers}
        accessible
        accessibilityRole="button"
        accessibilityLabel={live ? "Recording. Let go to send, slide left to throw it away, or slide up to lock." : "Hold to record a voice note"}
        accessibilityActions={[{ name: "activate", label: live ? "Send" : "Record hands-free" }]}
        onAccessibilityAction={() => {
          if (live) onStop();
          else {
            onStart();
            onLock();
          }
        }}
      >
        <Animated.View style={{ width: 48, height: 48, borderRadius: 24, alignItems: "center", justifyContent: "center",
          backgroundColor: live ? colors.danger : colors.accent, transform: [{ scale }, { translateY: lift }] }}>
          <Mic size={22} color={colors["accent-text"]} />
        </Animated.View>
      </View>
    </View>
  );
}

/** What shows in place of the message box while recording: a pulsing dot, the time, and the voice's bars. */
export function RecordingStrip({ elapsed, levels, locked, onCancel, onFinish }: {
  elapsed: number; levels: number[]; locked: boolean; onCancel: () => void; onFinish: () => void;
}) {
  const { colors } = useTheme();
  const pulse = useRef(new Animated.Value(1)).current;
  const still = useReducedMotion();
  useEffect(() => {
    if (still) return;
    const loop = Animated.loop(Animated.sequence([
      Animated.timing(pulse, { toValue: 0.25, duration: 600, easing: Easing.inOut(Easing.ease), useNativeDriver: true }),
      Animated.timing(pulse, { toValue: 1, duration: 600, easing: Easing.inOut(Easing.ease), useNativeDriver: true }),
    ]));
    loop.start();
    return () => loop.stop();
  }, [pulse, still]);
  return (
    <View
      accessibilityLiveRegion="polite"
      accessibilityLabel={`Recording, ${clock(elapsed)}. ${locked ? "Locked." : "Let go to send."}`}
      style={{ flex: 1, minHeight: 48, flexDirection: "row", alignItems: "center", gap: 10, paddingHorizontal: 16, borderRadius: 24,
        borderWidth: 1, borderColor: colors.border, backgroundColor: colors.bg }}
    >
      <Animated.View style={{ width: 10, height: 10, borderRadius: 5, backgroundColor: colors.danger, opacity: pulse }} />
      <Text style={{ color: colors.text, fontFamily: FONT.strong, fontSize: 14, minWidth: 38 }}>{clock(elapsed)}</Text>
      <View style={{ flex: 1, height: 28, flexDirection: "row", alignItems: "center", gap: 2, overflow: "hidden" }}>
        {levels.map((l, i) => (
          <View key={i} style={{ flex: 1, height: Math.max(3, l * 28), borderRadius: 2, backgroundColor: colors.accent, opacity: 0.5 + l / 2 }} />
        ))}
      </View>
      {locked ? (
        <View style={{ flexDirection: "row", alignItems: "center", gap: 14 }}>
          <Pressable accessibilityRole="button" accessibilityLabel="Throw away the voice note" onPress={onCancel} hitSlop={10}>
            <Trash2 size={20} color={colors.danger} />
          </Pressable>
          <Pressable accessibilityRole="button" accessibilityLabel="Stop recording, to listen before sending" onPress={onFinish} hitSlop={10}
            style={{ width: 30, height: 30, borderRadius: 15, borderWidth: 2, borderColor: colors.danger, alignItems: "center", justifyContent: "center" }}>
            <Square size={12} color={colors.danger} fill={colors.danger} />
          </Pressable>
        </View>
      ) : (
        <Text style={{ color: colors["text-muted"], fontFamily: FONT.body, fontSize: 12 }}>Slide left to cancel · up to lock</Text>
      )}
    </View>
  );
}

/** A stopped recording: play it back, then send it (the button beside) or throw it away. */
export function ReviewStrip({ uri, ms, onCancel }: { uri: string; ms: number; onCancel: () => void }) {
  const { colors } = useTheme();
  return (
    <View style={{ flex: 1, minHeight: 48, flexDirection: "row", alignItems: "center", gap: 12, paddingHorizontal: 12, borderRadius: 24,
      borderWidth: 1, borderColor: colors.border, backgroundColor: colors.bg }}>
      <Pressable accessibilityRole="button" accessibilityLabel="Throw away the voice note" onPress={onCancel} hitSlop={10}>
        <Trash2 size={20} color={colors.danger} />
      </Pressable>
      <View style={{ flex: 1 }}>
        <VoiceNotePlayer uri={uri} label={`Your voice note, ${clock(ms)}`} />
      </View>
    </View>
  );
}

/** WhatsApp's speeds: normal, one and a half, and double. */
const SPEEDS = [1, 1.5, 2] as const;

/**
 * Play a voice note sent in a chat: fetched with the session's token, never stored elsewhere. It
 * plays once and stops at the start again; the speed chip steps through 1x, 1.5x and 2x.
 */
export function VoiceNotePlayer({ uri, getUri, label }: {
  uri?: string;
  /** For a note on the server: a fresh short-lived link, asked for when Play is pressed (§3b). */
  getUri?: () => Promise<string>;
  label: string;
}) {
  const { colors } = useTheme();
  const sound = useRef<Audio.Sound | null>(null);
  const loading = useRef(false);
  const [playing, setPlaying] = useState(false);
  const [position, setPosition] = useState(0);
  const [duration, setDuration] = useState(0);
  const [speed, setSpeed] = useState<(typeof SPEEDS)[number]>(1);

  useEffect(() => () => {
    void sound.current?.unloadAsync();
    sound.current = null;
  }, []);

  async function toggle() {
    if (!sound.current) {
      if (loading.current) return; // a second tap while it loads would make a second player
      loading.current = true;
      try {
        const source = getUri ? await getUri() : uri;
        if (!source) return;
        const { sound: s } = await Audio.Sound.createAsync(
          { uri: source },
          { shouldPlay: true, rate: speed, shouldCorrectPitch: true, isLooping: false },
          (st) => {
            if (!st.isLoaded) return;
            setPosition(st.positionMillis);
            setDuration(st.durationMillis || 0);
            setPlaying(st.isPlaying);
            // Played to the end: stop there and go back to the start, rather than playing again.
            if (st.didJustFinish) {
              setPlaying(false);
              void s.pauseAsync().then(() => s.setPositionAsync(0)).catch(() => undefined);
            }
          },
        );
        sound.current = s;
      } finally {
        loading.current = false;
      }
      return;
    }
    const st = await sound.current.getStatusAsync();
    if (st.isLoaded && st.isPlaying) await sound.current.pauseAsync();
    else await sound.current.playAsync();
  }

  async function nextSpeed() {
    const next = SPEEDS[(SPEEDS.indexOf(speed) + 1) % SPEEDS.length];
    setSpeed(next);
    await sound.current?.setRateAsync(next, true).catch(() => undefined);
  }

  const progress = duration ? Math.min(1, position / duration) : 0;
  return (
    <View style={{ flexDirection: "row", alignItems: "center", gap: 10, minWidth: 180, paddingVertical: 4 }}>
      <Pressable onPress={() => void toggle()} accessibilityRole="button" accessibilityLabel={`${label}. ${playing ? "Pause" : "Play"}.`}
        style={{ width: 36, height: 36, borderRadius: 18, alignItems: "center", justifyContent: "center", backgroundColor: colors.accent }}>
        {playing ? <Pause size={18} color={colors["accent-text"]} /> : <Play size={18} color={colors["accent-text"]} />}
      </Pressable>
      <View style={{ flex: 1, gap: 4 }}>
        <View style={{ height: 4, borderRadius: 2, backgroundColor: colors.border }}>
          <View style={{ width: `${progress * 100}%`, height: 4, borderRadius: 2, backgroundColor: colors.accent }} />
        </View>
        <Text style={{ color: colors["text-muted"], fontFamily: FONT.body, fontSize: 12 }}>{duration ? `${clock(position)} / ${clock(duration)}` : label}</Text>
      </View>
      <Pressable onPress={() => void nextSpeed()} hitSlop={8} accessibilityRole="button"
        accessibilityLabel={`Playback speed ${speed} times. Tap to change.`}
        style={{ minWidth: 40, paddingHorizontal: 8, paddingVertical: 4, borderRadius: 12, alignItems: "center",
          backgroundColor: speed === 1 ? colors["surface-2"] : colors.accent }}>
        <Text style={{ color: speed === 1 ? colors.text : colors["accent-text"], fontFamily: FONT.strong, fontSize: 12 }}>{speed}×</Text>
      </Pressable>
    </View>
  );
}
