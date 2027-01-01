import { Pictures } from "@/design/Pictures";
import { openWeb } from "@/lib/web";
import { useEffect, useRef, useState } from "react";
import { Animated, AppState, BackHandler, Dimensions, Easing, Keyboard, PanResponder, Pressable, ScrollView, Text, TextInput, useWindowDimensions, View } from "react-native";
import { router, Stack, useLocalSearchParams } from "expo-router";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import Svg, { Defs, LinearGradient, Path, Rect, Stop } from "react-native-svg";
import { ArrowUp, Maximize2, Mic, MicOff, Minimize2, Square, Volume2, VolumeX, X } from "lucide-react-native";
import { ActionCardView } from "@/design/ActionCardView";
import { JobView } from "@/design/JobView";
import { LaterButton } from "@/design/Later";
import { Pop, Press, tick } from "@/design/anim";
import { FONT } from "@/design/fonts";
import { Answer } from "@/design/Answer";
import { MoreButton } from "@/design/MoreButton";
import { useReducedMotion } from "@/design/motion";
import { useLevels, useListening, type Listening } from "@/design/TalkButton";
import { useTheme } from "@/design/theme";
import { WorkingNotes } from "@/design/WorkingNotes";
import { CaptionsIcon, GLOW, LIVE_IDLE_MS, LiveIcon, LivePill, speech, StillLive, STROKE, SURFACE_TOP, TEXT } from "@/design/live";
import { TELL_MORE, useAssistantStatus } from "@/lib/assistant";
import { panelOpen } from "@/lib/panelOpen";
import { greetAloud, greetingWords, LIVE_GREET_AFTER_MS, liveGreetingWords } from "@/lib/greet";
import { useAsk } from "@/lib/useAsk";
import { saidOf, useVoice } from "@/lib/voice";
import { Voice } from "@/modules/voice";

/**
 * The floating panel (styled after Gemini's): opened by the wake word over whatever app is
 * open, with nothing dimmed behind it. A floating bar to ask by voice or typing, or talk live; the answer floats
 * in a card above it, with "read aloud" and Minimize. Pull the card up, or the chip, for the full app; tap
 * outside or Back to return to the app underneath. Each wake starts a fresh conversation, unless the panel is
 * still open.
 */
/** Counts wakes, so a late close from an earlier one can't take a new panel away. */
/** On a wake, how long it waits for words before greeting the person. */
const GREET_AFTER_MS = 6000;
let wakes = 0;

export default function Assist() {
  const { colors } = useTheme();
  const insets = useSafeAreaInsets();
  const { t, show, k } = useLocalSearchParams<{ t?: string; show?: string; k?: string }>();
  const asker = useAsk();
  const { conversation, setConversation, asking } = asker;
  const listen = useListening(() => undefined);
  const [typed, setTyped] = useState("");
  const [live, setLive] = useState(false);
  const [greeting, setGreeting] = useState(false); // Live is greeting: its light moves as it does for an answer
  const speaking = asker.speaking || greeting;
  const [muted, setMuted] = useState(false);
  const mutedRef = useRef(false);
  const [lives, setLives] = useState(0); // each Live start flashes the edges again, like Gemini
  const [minimized, setMinimized] = useState(false);
  const liveRef = useRef(false);
  const liveGen = useRef(0); // each Live session's number: an older session's loop stops when it sees a newer one
  // Live's top-right buttons, like Gemini Live: FamilyAI's own voice off (its words still show), and captions.
  const [aiMuted, setAiMuted] = useState(false);
  const aiMutedRef = useRef(false);
  const [captions, setCaptions] = useState(captionsPref);
  const [liveCaption, setLiveCaption] = useState<{ text: string; italic: boolean } | null>(null);
  const liveFrom = useRef<string | undefined>(undefined); // the answer showing when Live began: not a caption
  const lastActive = useRef(0); // Live ends after a minute with nothing said or tapped
  const [stillLive, setStillLive] = useState(0); // the "Are you still using Live?" pill, keyed per showing
  // Live minimised to a floating orb over other apps (tap an empty part of the screen).
  const [bubble, setBubble] = useState(false);
  const bubbleRef = useRef(false);
  const closed = useRef(true); // a wake after the panel was closed (or on first open) starts fresh
  const talks = useRef(0); // each listen's number: calling it again takes over from an older one
  const askingRef = useRef(false);
  askingRef.current = asking;
  const toEdit = useRef(false); // the mic was tapped while listening: show the words to edit instead of sending
  const toType = useRef(false); // the box was tapped while listening: stop and type instead
  const toGreet = useRef(false); // summoned and nothing said for a while: greet, then listen again
  // Read when the greeting is spoken: the name usually arrives after the wake began listening.
  const firstName = useRef("");
  firstName.current = useAssistantStatus().data?.first_name || "";
  const voice = useVoice();
  const box = useRef<TextInput>(null);
  // The see-through window doesn't shrink for the keyboard, so the panel lifts itself above it.
  const [lift, setLift] = useState(0);
  const [boxFocused, setBoxFocused] = useState(false);
  useEffect(() => {
    if (!boxFocused) {
      setLift(0);
      return;
    }
    const t = setInterval(() => {
      const h = Math.round(Voice?.keyboardHeight?.() ?? 0);
      setLift((old) => (old === h ? old : h));
    }, 100);
    return () => clearInterval(t);
  }, [boxFocused]);

  // See-through while the panel shows; solid again when it closes or opens the full app.
  useEffect(() => {
    Voice?.seeThrough?.(true);
    // The window has stayed invisible since the wake opened it; show it once the panel has drawn, so the full app
    // never flashes first.
    requestAnimationFrame(() => requestAnimationFrame(() => Voice?.panelReady?.()));
    return () => {
      Voice?.seeThrough?.(false);
    };
  }, []);

  // The bar springs up from below on a wake and sinks away on closing; after Live it widens back out of the pill.
  const still = useReducedMotion();
  const rise = useRef(new Animated.Value(0)).current;
  const widen = useRef(new Animated.Value(1)).current;
  const wasLive = useRef(false);
  useEffect(() => {
    if (wasLive.current && !live && !still) {
      widen.setValue(0);
      Animated.spring(widen, { toValue: 1, speed: 20, bounciness: 5, useNativeDriver: true }).start();
    }
    wasLive.current = live;
  }, [live, still, widen]);

  // Opened (again) by the wake word: fresh unless still open, unlock if needed, then listen.
  useEffect(() => {
    let gone = false;
    wakes += 1;
    const how = panelOpen({ t, show }, Voice?.panelMine?.(String(t ?? ""), String(k ?? "")) ?? false);
    if (how === "answer") {
      // Opened over an app FamilyAI just worked in: the answer, and no listening (C74).
      closed.current = false;
      asker.catchUp();
      setMinimized(false);
      rise.setValue(1);
      requestAnimationFrame(() => Voice?.panelReady?.());
      return;
    }
    if (!closed.current) {
      // Called while still open: the same chat, listening again.
      requestAnimationFrame(() => Voice?.panelReady?.());
      if (how === "wait") return;
      if (liveRef.current) {
        touched();
        asker.stopSpeaking();
        if (mutedRef.current) toggleMute();
        return;
      }
      asker.stopSpeaking();
      if (!listen.listening) void talkOnce();
      return;
    }
    setConversation(null);
    setMinimized(false);
    if (!still) {
      rise.setValue(0);
      Animated.spring(rise, { toValue: 1, delay: 60, speed: 14, bounciness: 7, useNativeDriver: true }).start();
    } else rise.setValue(1);
    closed.current = false;
    requestAnimationFrame(() => Voice?.panelReady?.());
    void (async () => {
      const unlocked = (await Voice?.phoneUnlocked?.()) ?? true;
      if (gone) return;
      if (!unlocked) return close(); // completely off while the phone is locked
      if (how === "listen") await talkOnce(GREET_AFTER_MS);
    })();
    return () => {
      gone = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [t]);

  // Left with Home or another app: the panel is done, so opening FamilyAI later shows the full app, not this.
  useEffect(() => {
    const sub = AppState.addEventListener("change", (state) => {
      // Back in front with the orb out (tapped, or FamilyAI opened another way): Live shows in full again.
      if (state === "active" && bubbleRef.current) leaveBubble(false);
    });
    // Not AppState's "background": that also comes when the panel is called again while open, which closed the chat.
    const gone = Voice?.addListener?.("onPanelGone", () => {
      if (bubbleRef.current) return;
      Voice?.panelGone?.(); // invisible first, so the full app doesn't show for an instant as it goes
      quiet();
      closed.current = true;
      Voice?.seeThrough?.(false);
      toFullApp();
    });
    return () => {
      sub.remove();
      gone?.remove();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    const sub = Voice?.addListener?.("onBubble", (e) => leaveBubble(e.action === "close"));
    return () => sub?.remove();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    const sub = BackHandler.addEventListener("hardwareBackPress", () => {
      close();
      return true;
    });
    return () => sub.remove();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // The panel can be gone by the time a held timer runs (the app locked or unlinked meanwhile): then there is nothing to take
  // off, and moving anywhere without the screens there ends the app.
  const mounted = useRef(true);
  useEffect(() => {
    mounted.current = true;
    return () => { mounted.current = false; };
  }, []);

  /** To the full app: the panel is taken off the screens behind it (replacing it left one more copy of the home
   * screen each time, so Back had to be pressed several times to leave). */
  function toFullApp() {
    if (router.canDismiss()) router.dismissAll();
    else router.replace("/");
  }

  function quiet() {
    liveGen.current += 1;
    liveRef.current = false;
    setLive(false);
    mutedRef.current = false;
    setMuted(false);
    aiMutedRef.current = false;
    setAiMuted(false);
    if (bubbleRef.current) {
      bubbleRef.current = false;
      setBubble(false);
      Voice?.bubbleHide?.();
    }
    listen.cancel();
    asker.stopSpeaking();
  }

  function close() {
    quiet();
    closed.current = true;
    Keyboard.dismiss();
    if (!still) Animated.timing(rise, { toValue: 0, duration: 190, easing: Easing.in(Easing.cubic), useNativeDriver: true }).start();
    Voice?.toBack?.();
    // Android can hold this timer while FamilyAI is in the background; if the name was said again meanwhile,
    // the panel is open again and must stay (it used to jump to the full app).
    const at = wakes;
    setTimeout(() => {
      if (mounted.current && wakes === at) toFullApp();
    }, 600); // after the fade-out, once it's behind the other app
  }

  function expand() {
    quiet();
    Keyboard.dismiss();
    toFullApp();
    setTimeout(() => Keyboard.dismiss(), 400); // Android may focus a box as the window turns solid
  }

  /** Listen once. `greetAfter` (ms, on a wake): if nothing is said by then, stop, greet the person by name, and
   * listen again. */
  // The bar's handle: pulling it up stretches the bar slowly with the finger; letting go opens the full app. A small pull springs back.
  const stretch = useRef(new Animated.Value(0)).current;
  const expandRef = useRef(expand);
  expandRef.current = expand;
  const pull = useRef(PanResponder.create({
    onStartShouldSetPanResponder: () => true,
    onMoveShouldSetPanResponder: (_e, g) => Math.abs(g.dy) > 4,
    onPanResponderMove: (_e, g) => stretch.setValue(Math.max(0, -g.dy * 0.55)),
    onPanResponderRelease: (_e, g) => {
      if (-g.dy > 40) expandRef.current();
      Animated.spring(stretch, { toValue: 0, speed: 18, bounciness: 4, useNativeDriver: false }).start();
    },
    onPanResponderTerminate: () => Animated.spring(stretch, { toValue: 0, useNativeDriver: false }).start(),
  })).current;

  async function talkOnce(greetAfter?: number) {
    const mine = ++talks.current;
    setMinimized(false);
    toEdit.current = false;
    toType.current = false;
    toGreet.current = false;
    const timer = greetAfter ? setTimeout(() => {
      if (heardRef.current || toEdit.current || toType.current) return;
      toGreet.current = true;
      listen.cancel();
    }, greetAfter) : undefined;
    const text = await listen.start({ quiet: true }); // no "Nothing was heard" note over other apps, like Gemini
    clearTimeout(timer);
    if (liveRef.current || closed.current || talks.current !== mine) return; // called again, Live took over, or the panel closed: this listen is done
    // Nothing said on a wake (the listener stopped on the silence, or the wait ran out): greet, then listen again.
    if (greetAfter && !text && !toType.current && !toEdit.current) toGreet.current = true;
    if (toGreet.current) {
      toGreet.current = false;
      if (closed.current) return;
      await greet();
      if (!closed.current && !liveRef.current && talks.current === mine) await talkOnce();
      return;
    }
    if (toType.current) {
      // Tapped the box while it listened: type instead, like Gemini.
      toType.current = false;
      setTimeout(() => box.current?.focus(), 250);
      return;
    }
    if (!text) return;
    if (toEdit.current) {
      // Tapped the mic: the words go in the box to fix or add to; nothing is sent until Send.
      toEdit.current = false;
      setTyped(text);
      setTimeout(() => box.current?.focus(), 250);
      return;
    }
    // Called again while the last question was still being answered: this one waits for it.
    while (askingRef.current && !closed.current && talks.current === mine) await new Promise((r) => setTimeout(r, 200));
    if (closed.current || talks.current !== mine) return;
    await asker.ask(text, true);
  }

  async function greet() {
    if (!Voice || !voice.status?.ready) return;
    const mine = talks.current;
    await greetAloud(greetingWords(firstName.current), voice.prefs, () => closed.current || talks.current !== mine);
  }

  /** The box while listening: stop listening and open the keyboard (words already heard are kept to edit). */
  function typeInstead() {
    if (heard) return stopToEdit();
    toType.current = true;
    listen.cancel();
  }

  /** The green mic while listening: stop, and show what was heard to edit. */
  function stopToEdit() {
    toEdit.current = true;
    listen.stop();
  }

  // Live: listen, answer aloud, listen again, until End, or a minute with nothing said or tapped. Then it goes back to
  // the bar and asks "Are you still using Live?" for a few seconds, like Gemini.
  async function runLive() {
    if (liveRef.current) return;
    const gen = ++liveGen.current;
    const mine = () => liveRef.current && liveGen.current === gen;
    liveRef.current = true;
    setLive(true);
    setLives((n) => n + 1);
    setMinimized(false);
    setStillLive(0);
    setLiveCaption(null);
    liveFrom.current = last?.id;
    lastActive.current = Date.now();
    let idle = false;
    let greeted = false;
    while (mine()) {
      if (Date.now() - lastActive.current >= LIVE_IDLE_MS) {
        idle = true;
        break;
      }
      if (mutedRef.current) {
        await new Promise((r) => setTimeout(r, 200)); // muted: Live stays open, nothing is heard
        continue;
      }
      const began = Date.now();
      // Nothing said as Live starts: it greets by name, once, then listens.
      const hush = greeted ? undefined : setTimeout(() => {
        if (!heardRef.current) listen.cancel();
      }, LIVE_GREET_AFTER_MS);
      const text = await listen.start({ quiet: true });
      clearTimeout(hush);
      if (!mine()) break;
      if (mutedRef.current) continue;
      if (!greeted) {
        greeted = true;
        if (!text && !aiMutedRef.current) {
          const words = liveGreetingWords(firstName.current);
          setLiveCaption({ text: words.join(" "), italic: false });
          setGreeting(true);
          await greetAloud(words, voice.prefs, () => !mine() || aiMutedRef.current);
          setGreeting(false);
          lastActive.current = Date.now();
          continue;
        }
      }
      if (!text) {
        // The microphone wasn't free yet (it answers at once): wait a moment instead of asking again and again,
        // which froze the panel.
        if (Date.now() - began < 500) await new Promise((r) => setTimeout(r, 400));
        continue;
      }
      lastActive.current = Date.now();
      setLiveCaption({ text, italic: true });
      await asker.ask(text, !aiMutedRef.current);
      lastActive.current = Date.now();
    }
    // Ended with End, the orb's close target, the panel closing, or a newer session: no question.
    if (!idle || !mine() || closed.current) return;
    if (bubbleRef.current) return leaveBubble(true);
    quiet();
    setStillLive(Date.now());
  }

  /** Something done in Live: it stays open another minute. */
  function touched() {
    lastActive.current = Date.now();
  }

  function toggleMute() {
    touched();
    const next = !mutedRef.current;
    mutedRef.current = next;
    setMuted(next);
    if (next) listen.cancel();
  }

  /** FamilyAI's own voice off or on; while off its answers show as words. */
  function toggleAiMute() {
    touched();
    const next = !aiMutedRef.current;
    aiMutedRef.current = next;
    setAiMuted(next);
    if (next) asker.stopSpeaking();
  }

  function toggleCaptions() {
    touched();
    captionsPref = !captionsPref;
    setCaptions(captionsPref);
  }

  /** Tap an empty part of the screen in Live: it shrinks to a floating orb and you can use other apps while it keeps
   * listening. Needs "display over other apps"; without it Live simply stays open. */
  function toBubble() {
    if (!Voice?.bubbleShow?.()) return;
    touched();
    bubbleRef.current = true;
    setBubble(true);
    Keyboard.dismiss();
    Voice.toBack();
  }

  /** The orb goes: Live shows in full again (`end` false), or Live ends (dropped on the close target). */
  function leaveBubble(end: boolean) {
    if (!bubbleRef.current) return;
    bubbleRef.current = false;
    setBubble(false);
    Voice?.bubbleHide?.();
    touched();
    if (!end) {
      requestAnimationFrame(() => Voice?.panelReady?.()); // also when FamilyAI was opened another way
      return;
    }
    quiet();
    closed.current = true;
    Voice?.seeThrough?.(false);
    toFullApp();
  }

  function send() {
    const q = typed.trim();
    if (q.length < (conversation ? 1 : 3)) return;
    setTyped("");
    setMinimized(false);
    void asker.ask(q);
  }

  // Outside the panel: a tap closes it, a swipe up opens the full app, other movement does nothing.
  const outsideY = useRef(0);
  // On the answer card: pull up for the full app, pull down to minimize. It follows the finger, and springs back.
  const cardIn = useRef(new Animated.Value(0)).current; // 0 away, 1 in place
  const cardY = useRef(new Animated.Value(0)).current;
  const minimize = useRef(() => undefined as void);
  minimize.current = () => {
    tick();
    if (still) return setMinimized(true);
    Animated.timing(cardIn, { toValue: 0, duration: 170, easing: Easing.in(Easing.cubic), useNativeDriver: true }).start(() => setMinimized(true));
  };
  const settle = () => Animated.spring(cardY, { toValue: 0, speed: 18, bounciness: 6, useNativeDriver: true }).start();
  const drag = useRef(PanResponder.create({
    onMoveShouldSetPanResponder: (_e, g) => Math.abs(g.dy) > 14 && Math.abs(g.dy) > Math.abs(g.dx),
    onPanResponderMove: (_e, g) => cardY.setValue(g.dy > 0 ? g.dy * 0.7 : g.dy * 0.35),
    onPanResponderRelease: (_e, g) => {
      if (g.dy < -60) expandRef.current();
      else if (g.dy > 80) minimize.current();
      if (g.dy <= 80) settle();
    },
    onPanResponderTerminate: settle,
  })).current;

  const last = conversation ? [...conversation.messages].reverse().find((m) => m.role === "answer") : undefined;
  const asked = conversation ? [...conversation.messages].reverse().find((m) => m.role === "question") : undefined;
  const showCard = !minimized && (asking || Boolean(last));
  useEffect(() => {
    if (!showCard) return;
    cardY.setValue(0);
    if (still) return cardIn.setValue(1);
    cardIn.setValue(0);
    Animated.spring(cardIn, { toValue: 1, speed: 14, bounciness: 5, useNativeDriver: true }).start();
  }, [cardIn, cardY, showCard, still]);
  // A light double tick when the answer lands, as in the full app.
  const landed = useRef(last?.id);
  useEffect(() => {
    if (last && last.id !== landed.current) tick("done");
    landed.current = last?.id;
  }, [last]);
  const typing = typed.length > 0;
  const L = layout(useWindowDimensions().width);
  // Summoned, it shows "Ask FamilyAI" with the mic pulsing; only once it hears a voice does the meter take over,
  // for the rest of that listen.
  const [heard, setHeard] = useState(false);
  const talking = listen.listening && heard;
  const heardRef = useRef(false);
  heardRef.current = heard;
  const capStart = useRef(0); // when the answer showing began to be spoken
  // Live's captions: what you're saying as you say it (slanted, like Gemini), then FamilyAI's answer.
  useEffect(() => {
    if (live && last && last.id !== liveFrom.current) {
      capStart.current = Date.now();
      setLiveCaption({ text: [...last.parts.map((p) => saidOf(p).replace(/\n/g, " ")), last.offer].filter(Boolean).join(" "), italic: false });
    }
  }, [live, last]);
  const partial = listen.listening ? listen.partial.trim() : "";
  const caption = live ? (partial ? { text: partial, italic: true } : liveCaption) : null;
  const showCaptions = captions || aiMuted;
  // FamilyAI's answer appears word by word at about the pace it's spoken (all at once when its voice is off).
  // Timed from when it began, so minimising or reopening mid-answer carries on from the same word.
  const revealMs = caption && !caption.italic && !aiMuted && speaking ? spokenMs(caption.text, voice.prefs.speed) : 0;
  // In Live, talking over FamilyAI stops it and it listens; only the owner's voice does.
  useEffect(() => {
    Voice?.bargeIn?.(live);
    return () => Voice?.bargeIn?.(false);
  }, [live]);
  useEffect(() => {
    if (bubble) Voice?.bubbleCaption?.(showCaptions && caption ? caption.text : "", caption?.italic ?? false, revealMs, Date.now() - capStart.current);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [bubble, showCaptions, caption?.text, caption?.italic]);
  const panelText = { fontFamily: FONT.panel, fontSize: L.text, lineHeight: L.textLine, includeFontPadding: false, padding: 0 } as const;

  return (
    <View style={{ flex: 1, justifyContent: "flex-end", alignItems: "center", paddingTop: insets.top + 12, paddingBottom: lift > 0 ? lift + 10 : 10 + insets.bottom }}>
      <Stack.Screen options={{ contentStyle: { backgroundColor: "transparent" }, animation: "none" }} />
      <EdgeGlow wake={`${t}-${lives}`} />
      <Ears listen={listen} onHeard={setHeard} bubble={bubble} muted={muted} speaking={speaking} thinking={asking} />
      <Pressable accessibilityLabel="Close FamilyAI"
        onPressIn={(e) => { outsideY.current = e.nativeEvent.pageY; }}
        onPressOut={(e) => {
          const dy = e.nativeEvent.pageY - outsideY.current;
          if (liveRef.current) {
            if (Math.abs(dy) < 15) toBubble(); // Live doesn't close: it becomes the floating orb
            return;
          }
          if (dy < -60) expand();
          else if (Math.abs(dy) < 15) close();
        }}
        style={{ position: "absolute", top: 0, left: 0, right: 0, bottom: 0 }} />

      {live ? (
        <LiveControls L={L} listen={listen} hearing={listen.hearing && !muted} speaking={speaking} thinking={asking}
          muted={muted} onMute={toggleMute} onEnd={quiet} bottom={insets.bottom}
          aiMuted={aiMuted} onAiMute={toggleAiMute} captions={captions} onCaptions={toggleCaptions}
          caption={showCaptions ? caption : null} revealMs={revealMs} startedAt={capStart.current} />
      ) : (<>
      {stillLive ? (
        <StillLive key={stillLive} L={L} onDone={() => setStillLive(0)} onResume={() => { setStillLive(0); void runLive(); }} />
      ) : null}
      {/* The chip above, left edge on the bar's left edge, like Gemini's */}
      <Animated.View pointerEvents="box-none" style={{ width: L.barW, flexDirection: "row", justifyContent: showCard ? "flex-end" : "flex-start", marginBottom: L.gap,
        opacity: Animated.multiply(rise, widen), transform: [{ translateY: rise.interpolate({ inputRange: [0, 1], outputRange: [90, 0] }) }] }}>
        <Pop key={showCard ? "minimize" : "open"} delay={60}>
        {showCard ? (
          <Chip L={L} label="Minimize" onPress={() => minimize.current()}>
            <Minimize2 size={L.chipIcon} color={ACCENT} strokeWidth={STROKE} />
          </Chip>
        ) : (
          <Chip L={L} label="Open FamilyAI" onPress={expand}>
            <Maximize2 size={L.chipIcon} color={ACCENT} strokeWidth={STROKE} />
          </Chip>
        )}
        </Pop>
      </Animated.View>

      {showCard ? (
        <Animated.View style={{ width: L.barW, marginBottom: L.gap, flexShrink: 1, opacity: cardIn.interpolate({ inputRange: [0, 0.6], outputRange: [0, 1], extrapolate: "clamp" }),
          transform: [{ translateY: Animated.add(cardY, cardIn.interpolate({ inputRange: [0, 1], outputRange: [56, 0] })) }, { scale: cardIn.interpolate({ inputRange: [0, 1], outputRange: [0.94, 1] }) }] }}>
        <Glass style={{ flexShrink: 1 }}>
          <View {...drag.panHandlers}>
            <Pressable accessibilityRole="button" accessibilityLabel="Open the full app" onPress={expand}
              style={{ alignItems: "center", paddingTop: 10, paddingBottom: 6 }}>
              <View style={{ width: 40, height: 4, borderRadius: 2, backgroundColor: colors.border }} />
            </Pressable>
          </View>
          <ScrollView style={{ flexShrink: 1 }} contentContainerStyle={{ paddingHorizontal: 28, paddingBottom: 8 }}>
            {asked ? (
              <Pressable accessibilityRole="button" accessibilityHint="Puts the question in the box to change it"
                onPress={() => setTyped(asked.text)}>
                <Text numberOfLines={2} style={{ color: colors["text-secondary"], fontFamily: FONT.body, fontSize: 15, marginBottom: 10 }}>
                  {asked.text}
                </Text>
              </Pressable>
            ) : null}
            {asking ? <WorkingNotes notes={asker.notes} /> : last ? (
              <View style={{ gap: 12 }}>
                {last.parts.map((p, i) => <Answer key={i} text={p.text} muted={p.kind === "guess"} />)}
                {last.offer ? <Answer text={last.offer} /> : null}
                {last.offer && !live ? (
                  <View style={{ alignItems: "flex-start" }}><MoreButton onPress={() => { tick(); void asker.ask(TELL_MORE); }} /></View>
                ) : null}
                {last.pictures?.length && conversation ? <Pictures conversation={conversation.id} pictures={last.pictures} /> : null}
                {last.suggestions.filter((g) => g.area === "web" && !g.go).map((g) => (
                  <Pressable key={g.url} accessibilityRole="link" onPress={() => { tick(); void openWeb(g.url); }}>
                    <Text style={{ color: GLOW[1], fontFamily: FONT.strong, fontSize: 16 }}>{g.label}</Text>
                  </Pressable>
                ))}
                {last.job ? <JobView key={last.job.id} job={last.job} onMoved={close} /> : null}
                {(last.cards || []).map((c) => (
                  <ActionCardView key={c.id} card={c} onChange={(next) => setConversation((cv) => cv && {
                    ...cv, messages: cv.messages.map((x) => x.id === last.id
                      ? { ...x, cards: (x.cards || []).map((k) => (k.id === next.id ? next : k)) } : x),
                  })} />
                ))}
                {asked && last.suggestions.filter((g) => g.area === "usage_later").map((g) => <LaterButton key={last.id} label={g.label} question={asked.text} />)}
                {last.suggestions.some((g) => g.area === "use_apps") ? (
                  <Pressable accessibilityRole="button" onPress={() => { expand(); router.push("/settings/apps"); }}>
                    <Text style={{ color: GLOW[1], fontFamily: FONT.strong, fontSize: 16 }}>Let FamilyAI use apps</Text>
                  </Pressable>
                ) : null}
                {(last.tasks || []).length ? (
                  <Pressable onPress={expand}><Text style={{ color: GLOW[1], fontFamily: FONT.strong, fontSize: 16 }}>See the plan in the full app</Text></Pressable>
                ) : null}
              </View>
            ) : null}
          </ScrollView>
          {last && !asking ? (
            <View style={{ flexDirection: "row", justifyContent: "flex-end", paddingHorizontal: 20, paddingBottom: 12, paddingTop: 4 }}>
              <Press scale={0.86} accessibilityRole="button" accessibilityLabel={speaking ? "Stop reading aloud" : "Read aloud"}
                onPress={() => { tick(); if (speaking) asker.stopSpeaking(); else void asker.readAloud(); }}
                style={{
                  width: 46, height: 46, borderRadius: 23, alignItems: "center", justifyContent: "center",
                  backgroundColor: speaking ? GLOW[1] : "transparent", borderWidth: 1, borderColor: `${GLOW[1]}88`,
                }}>
                {speaking ? <Square size={16} color={colors.bg} fill={colors.bg} /> : <Volume2 size={21} color={colors.text} />}
              </Press>
            </View>
          ) : null}
        </Glass>
        </Animated.View>
      ) : null}

      {/* The bar, laid out like Gemini's: a handle on top, an empty slot where Gemini has "+", "Ask FamilyAI",
          then the mic and Live. The mic is a plain outline until it listens, then a green circle grows from it.
          Live: a green glow that swells as you talk, with mute and end in the mic's and Live's places. Typing: the
          bar grows into a box and Send takes Live's place. */}
      <Animated.View style={{ opacity: Animated.multiply(rise.interpolate({ inputRange: [0, 0.5], outputRange: [0, 1], extrapolate: "clamp" }), widen.interpolate({ inputRange: [0, 0.6], outputRange: [0, 1], extrapolate: "clamp" })),
        transform: [{ translateY: rise.interpolate({ inputRange: [0, 1], outputRange: [64, 0] }) },
          { scaleX: Animated.multiply(rise.interpolate({ inputRange: [0, 1], outputRange: [0.84, 1] }), widen.interpolate({ inputRange: [0, 1], outputRange: [0.42, 1] })) }] }}>
      <Glass radius={L.barH / 2} style={{ width: L.barW }} glow={listen.listening && listen.hearing}>
        <View style={{ minHeight: L.barH }}>
          <Animated.View style={{ height: stretch }} />
          <View pointerEvents="none" style={{
            position: "absolute", top: L.handleTop, left: (L.barW - L.handleW) / 2,
            width: L.handleW, height: L.handleH, borderRadius: L.handleH / 2, backgroundColor: HANDLE,
          }} />
          <>
              {/* Gemini's "+" sits here; FamilyAI keeps the space empty so the text starts where Gemini's does. */}
              <View pointerEvents="none" importantForAccessibility="no" style={{ position: "absolute", left: L.slotX, bottom: L.rowCentre - L.icon / 2, width: L.icon, height: L.icon }} />
              <View style={{
                minHeight: L.barH, paddingTop: L.rowTop, paddingBottom: L.rowBottom, paddingLeft: L.textX,
                paddingRight: typing ? L.textRightTyping : L.textRightIdle,
                justifyContent: "center",
              }}>
                {talking ? null : listen.listening ? (
                  <Text numberOfLines={1} style={[panelText, { color: PLACEHOLDER }]}>Ask FamilyAI</Text>
                ) : (
                  <TextInput ref={box} value={typed} onFocus={() => setBoxFocused(true)} onBlur={() => setBoxFocused(false)} onChangeText={setTyped} placeholder="Ask FamilyAI" maxLength={1000} multiline
                    placeholderTextColor={PLACEHOLDER} returnKeyType="send" submitBehavior="blurAndSubmit"
                    onSubmitEditing={send} editable={!asking}
                    style={[panelText, { color: TEXT, maxHeight: 160, textAlignVertical: "center" },
                      typing && { fontFamily: FONT.panelTyped, fontSize: L.typed, lineHeight: L.typedLine, color: TYPED }]} />
                )}
              </View>
              {talking ? <VoiceMeter L={L} listen={listen} /> : null}
              {listen.listening ? (
                <Pressable accessibilityRole="button" accessibilityLabel="Type instead" onPress={typeInstead}
                  style={{ position: "absolute", left: 0, top: 0, bottom: 0, right: L.textRightIdle }} />
              ) : null}
              {asking && !talking && !listen.listening ? (
                <Spot L={L} at="live" size={L.send} label="Stop" filled onPress={() => { const q = asker.stop(); if (q) setTyped(q); }}>
                  <Pop key="stop"><Square size={L.icon - 8} color={colors.bg} fill={colors.bg} /></Pop>
                </Spot>
              ) : typing && !listen.listening ? (
                <Spot L={L} at="live" size={L.send} label="Send" onPress={send} disabled={typed.trim().length < (conversation ? 1 : 3)} filled>
                  <Pop key="send"><ArrowUp size={L.icon - 2} color={colors.bg} strokeWidth={2} /></Pop>
                </Spot>
              ) : (
                <>
                  {talking ? null : (
                    <Spot L={L} at="live" label="Talk live" disabled={asking} onPress={() => { listen.cancel(); Voice?.stopSpeaking(); void runLive(); }}>
                      <LiveIcon size={L.icon} color={ACCENT} />
                    </Spot>
                  )}
                  <MicButton L={L} active={listen.listening} moved={talking} disabled={asking && !listen.listening}
                    onPress={() => (listen.listening ? stopToEdit() : void talkOnce())} />
                </>
              )}
          </>
          <View {...pull.panHandlers} accessibilityLabel="Pull up to open the full app"
            style={{ position: "absolute", top: 0, left: L.barW * 0.2, right: L.barW * 0.2, height: L.grab }} />
        </View>
      </Glass>
      </Animated.View>
      </>)}
    </View>
  );
}

// FamilyAI's black and green; every size and gap follows Gemini's panel.
const ACCENT = "#E0A84A"; // chip icon, Live icon, the listening mic's circle
const RIM = "#D8BC86"; // the soft green edge: #C89B4E lifted paler, since faint saturated green reads brown on black
const PLACEHOLDER = "rgba(233,225,211,0.9)"; // "Ask FamilyAI"
const TYPED = "#ECE5D8"; // words in the box
const HANDLE = "#6B6458";
const SURFACE_BOTTOM = "#0A0907"; // and a shade darker at the bottom
/** The rim: how deep it reaches in from the sides (dp), how bright it is at the very edge, and its layers. */
const RIM_DEPTH = 9;
const RIM_PEAK = 0.3;
const RIM_LAYERS = Array.from({ length: 24 }, (_, i) => i / 24);

/** Gemini's panel measured on a test phone (360dp wide), scaled to this screen. Icon spots are centres measured from the
 * bar's right edge; the row's centre sits 41dp below the bar's top, a little under the middle because of the handle. */
function layout(width: number) {
  const k = width / 360;
  const barH = 80 * k;
  const rowCentre = barH - 41 * k; // from the bottom, so the icons stay on the last line while typing
  return {
    k,
    barW: Math.round(width * 0.86),
    barH,
    gap: 12 * k,
    chipH: 47 * k,
    chipPadL: 12 * k, // the icon's stroke starts 14dp in
    chipGap: 8 * k, // 10dp from the icon's stroke to the label
    chipPadR: 16 * k,
    chipIcon: 19.5 * k,
    chipText: 15.5 * k,
    handleTop: 6 * k,
    handleW: 32 * k,
    handleH: 2.5 * k,
    grab: 20 * k, // the handle's touch area
    rowTop: 14 * k,
    rowBottom: 12 * k,
    rowCentre,
    slotX: 28 * k,
    textX: 56 * k, // a little left of Gemini's, into the empty slot
    text: 19 * k, // ends clear of the mic, even its listening circle
    textLine: 24 * k,
    typed: 17 * k, // typed or heard words: Gemini's are about 0.8 of its placeholder
    typedLine: 23 * k,
    icon: 24 * k,
    micFromRight: 88 * k,
    liveFromRight: 41 * k,
    micCircle: 43 * k, // Gemini's listening circle
    // Live, from Gemini Live on a test phone: round buttons 47dp, their centres 96dp above the screen's bottom edge
    liveBtn: 47 * k,
    liveFromBottom: 96 * k,
    muteX: 264 * k,
    endX: 320 * k,
    pillX: 180 * k,
    pillW: 104 * k,
    pillH: 64 * k,
    liveScrim: 265 * k, // how far up the darkening reaches
    // Live's top-right buttons (Gemini's captions button: 48dp, centre 58dp from the top, 314dp across)
    topRowY: 58 * k,
    captionsX: 314 * k,
    aiMuteX: 258 * k,
    // Gemini Live's captions card: 16dp from the sides, its bottom 148dp above the screen's bottom edge
    capX: 16 * k,
    capFromBottom: 148 * k,
    capRadius: 24 * k,
    capPadX: 21 * k,
    capPadY: 19 * k,
    capText: 17 * k,
    capLine: 24 * k,
    // "Are you still using Live?": 16dp from the sides, 48dp tall, just above the chip
    toastW: width - 32 * k,
    toastH: 48 * k,
    toastGap: 7 * k,
    toastPadL: 20 * k,
    toastPadR: 32 * k,
    toastText: 15 * k,
    meterBar: 2 * k,
    meterGap: 8 * k,
    meterMin: 5 * k,
    meterMax: 17 * k,
    spot: 48 * k,
    send: 44 * k,
    textRightIdle: 98 * k, // up to the resting mic's outline
    textRightTyping: 70 * k, // clear of Send
  };
}
type Layout = ReturnType<typeof layout>;

/** A floating near-black pill with a soft green rim like Gemini's (in green, not blue): a light just inside the edge
 * that fades into the black, deeper along the bottom curve than the top, nothing outside the edge. Drawn as nested
 * opaque shapes, each a shade nearer the black: Android rounds faint see-through layers into stripes and a red
 * cast. `glow` brightens it slightly while listening. */
function Glass({ children, style, radius = 32, glow = false, depth = RIM_DEPTH, rim = RIM_PEAK }: {
  children: React.ReactNode; style?: object; radius?: number; glow?: boolean; depth?: number; rim?: number;
}) {
  const [size, setSize] = useState({ w: 0, h: 0 });
  const id = useRef(`g${Math.random().toString(36).slice(2, 8)}`).current;
  const { w, h } = size;
  const r = Math.min(radius, h / 2 || radius);
  const peak = glow ? rim * 1.25 : rim;
  // inset d on the sides; the band is thinner at the top and deeper at the bottom
  const shape = (d: number) => {
    const top = d * 0.55;
    const bottom = d * 1.5;
    const height = h - top - bottom;
    const rx = Math.max(Math.min(r - d, height / 2), 0);
    return { x: d, y: top, width: w - d * 2, height, rx, ry: rx };
  };
  return (
    <View style={style} onLayout={(e) => setSize({ w: e.nativeEvent.layout.width, h: e.nativeEvent.layout.height })}>
      {w > 0 ? (
        <View pointerEvents="none" style={{ position: "absolute", left: 0, top: 0 }}>
          <Svg width={w} height={h}>
            <Defs>
              <LinearGradient id={`${id}f`} x1="0" y1="0" x2="0" y2="1">
                <Stop offset="0" stopColor={SURFACE_TOP} />
                <Stop offset="1" stopColor={SURFACE_BOTTOM} />
              </LinearGradient>
            </Defs>
            {RIM_LAYERS.map((u) => (
              <Rect key={u} {...shape(u * depth)} fill={mix(SURFACE_BOTTOM, RIM, peak * (1 - u) ** 1.35)} />
            ))}
            <Rect {...shape(depth)} fill={`url(#${id}f)`} />
          </Svg>
        </View>
      ) : null}
      <View style={{ borderRadius: r, overflow: "hidden", flexShrink: 1 }}>{children}</View>
    </View>
  );
}

/** Colour a moved part of the way (t, 0..1) towards colour b. */
function mix(a: string, b: string, t: number) {
  const ch = (c: string, i: number) => parseInt(c.slice(1 + i * 2, 3 + i * 2), 16);
  const out = [0, 1, 2].map((i) => Math.round(ch(a, i) + (ch(b, i) - ch(a, i)) * Math.min(Math.max(t, 0), 1)));
  return `#${out.map((v) => v.toString(16).padStart(2, "0")).join("")}`;
}

/** The edge light's layers, outermost first: how far each reaches in from the top and sides (dp), how far up from the
 * bottom, and how solid it is. The first is the crisp line; the rest are its soft fall-off. */
const EDGE_LAYERS = [
  { side: 2.2, foot: 5, o: 0.95, c: 0 }, { side: 3.4, foot: 8, o: 0.5, c: 0 }, { side: 4.8, foot: 12, o: 0.34, c: 1 },
  { side: 6.4, foot: 16.5, o: 0.24, c: 1 }, { side: 8.2, foot: 21.5, o: 0.17, c: 1 }, { side: 10.2, foot: 27, o: 0.12, c: 1 },
  { side: 12.4, foot: 33, o: 0.09, c: 1 }, { side: 15, foot: 40, o: 0.06, c: 1 },
] as const;

/** The space between the screen's own outline and the same outline pulled in: `side` at the top and sides, `foot` at
 * the bottom. The bottom corners are drawn taller than wide, so the band thins smoothly as it turns up the sides. */
function edgeRing(w: number, h: number, r: number, side: number, foot: number) {
  const box = (x0: number, y0: number, x1: number, y1: number, top: number, bx: number, by: number) =>
    `M${x0 + top} ${y0}H${x1 - top}A${top} ${top} 0 0 1 ${x1} ${y0 + top}V${y1 - by}A${bx} ${by} 0 0 1 ${x1 - bx} ${y1}` +
    `H${x0 + bx}A${bx} ${by} 0 0 1 ${x0} ${y1 - by}V${y0 + top}A${top} ${top} 0 0 1 ${x0 + top} ${y0}Z`;
  const inner = Math.max(r - side, 4);
  return box(0, 0, w, h, r, r, r) + box(side, side, w - side, h - foot, inner, inner + foot * 0.6, inner);
}

/** On each wake green light runs round the screen's edges: thin and bright along the top and sides, deeper along the
 * bottom. It climbs from the bottom edge to meet at the top, swells once, then fades. Touches
 * pass through. */
function EdgeGlow({ wake }: { wake?: string }) {
  const { width: w, height: h } = Dimensions.get("screen"); // the whole screen, bars included
  const r = useRef(Voice?.screenCorner?.() || 44).current; // the phone's own corner, where Android reports it
  const show = useRef(new Animated.Value(0)).current;
  const climb = useRef(new Animated.Value(1)).current;
  useEffect(() => {
    show.setValue(0);
    climb.setValue(1);
    const to = (toValue: number, duration: number, easing: (v: number) => number) =>
      Animated.timing(show, { toValue, duration, easing, useNativeDriver: true });
    const soft = Easing.inOut(Easing.quad);
    const run = Animated.parallel([
      Animated.timing(climb, { toValue: 0, duration: 620, easing: Easing.out(Easing.cubic), useNativeDriver: true }),
      Animated.sequence([to(1, 160, soft), Animated.delay(560), to(0.72, 420, soft), to(1, 420, soft), to(0, 900, Easing.in(Easing.quad))]),
    ]);
    run.start();
    return () => run.stop();
  }, [wake, show, climb]);
  // The window slides up while the drawing inside slides down by the same amount, so the light stays put and is uncovered
  const down = climb.interpolate({ inputRange: [0, 1], outputRange: [0, h * 0.94] });
  const up = climb.interpolate({ inputRange: [0, 1], outputRange: [0, -h * 0.94] });
  return (
    <Animated.View pointerEvents="none"
      style={{ position: "absolute", left: 0, top: 0, width: w, height: h, opacity: show, overflow: "hidden", transform: [{ translateY: down }] }}>
      <Animated.View style={{ width: w, height: h, transform: [{ translateY: up }] }}>
        <Svg width={w} height={h}>
          {[...EDGE_LAYERS].reverse().map((g) => (
            <Path key={g.side} d={edgeRing(w, h, r, g.side, g.foot)} fillRule="evenodd" fill={GLOW[g.c]} fillOpacity={g.o} />
          ))}
        </Svg>
      </Animated.View>
    </Animated.View>
  );
}

function Chip({ L, label, onPress, children }: { L: Layout; label: string; onPress: () => void; children: React.ReactNode }) {
  return (
    <Glass radius={L.chipH / 2}>
      <Press scale={0.88} accessibilityRole="button" accessibilityLabel={label} onPress={() => { tick(); onPress(); }}
        style={{ flexDirection: "row", alignItems: "center", gap: L.chipGap, paddingLeft: L.chipPadL, paddingRight: L.chipPadR, height: L.chipH }}>
        {children}
        <Text numberOfLines={1} style={{ color: TEXT, fontFamily: FONT.panel, fontSize: L.chipText, includeFontPadding: false }}>{label}</Text>
      </Press>
    </Glass>
  );
}

/** A round button centred on one of the bar's two icon places: the mic's or Live's. */
function Spot({ L, at, size, label, onPress, children, filled, disabled }: {
  L: Layout; at: "mic" | "live"; size?: number; label: string; onPress: () => void; children: React.ReactNode; filled?: boolean; disabled?: boolean;
}) {
  const d = size ?? L.spot;
  const from = at === "mic" ? L.micFromRight : L.liveFromRight;
  return (
    <Press scale={0.88} accessibilityRole="button" accessibilityLabel={label} onPress={() => { tick(); onPress(); }} disabled={disabled} hitSlop={4}
      style={{
        position: "absolute", right: from - d / 2, bottom: L.rowCentre - d / 2, width: d, height: d, borderRadius: d / 2,
        alignItems: "center", justifyContent: "center", opacity: disabled ? 0.4 : 1, backgroundColor: filled ? ACCENT : "transparent",
      }}>
      {children}
    </Press>
  );
}

/** The mic: a plain cream outline at rest, like Gemini's. While it listens the
 * mic becomes a green circle, growing in over 200ms and then breathing at a steady pace, whatever the voice does.
 * It stays on the mic until a voice is heard (`moved`), then glides to Live's place as the meter appears. Tap: talk, or done. */
function MicButton({ L, active, moved, disabled, onPress }: { L: Layout; active: boolean; moved: boolean; disabled?: boolean; onPress: () => void }) {
  const on = useRef(new Animated.Value(active ? 1 : 0)).current;
  const slide = useRef(new Animated.Value(moved ? 1 : 0)).current;
  useEffect(() => {
    Animated.timing(slide, { toValue: moved ? 1 : 0, duration: 220, easing: Easing.out(Easing.cubic), useNativeDriver: true }).start();
  }, [moved, slide]);
  const breathe = useRef(new Animated.Value(0)).current;
  useEffect(() => {
    Animated.timing(on, { toValue: active ? 1 : 0, duration: 200, easing: Easing.out(Easing.cubic), useNativeDriver: true }).start();
    if (!active) {
      breathe.setValue(0);
      return;
    }
    const loop = Animated.loop(Animated.timing(breathe, { toValue: 1, duration: 1600, easing: Easing.linear, useNativeDriver: true }));
    loop.start();
    return () => loop.stop();
  }, [active, on, breathe]);
  const d = L.micCircle;
  const grow = on.interpolate({ inputRange: [0, 1], outputRange: [0.5, 1] });
  // one smooth swell and settle per cycle (close to a sine), so every beat is the same
  const beat = breathe.interpolate({
    inputRange: [0, 0.15, 0.35, 0.5, 0.65, 0.85, 1],
    outputRange: [1, 1.013, 1.057, 1.07, 1.057, 1.013, 1],
  });
  const restOpacity = on.interpolate({ inputRange: [0, 1], outputRange: [1, 0] });
  return (
    <>
      <Animated.View pointerEvents={active ? "none" : "auto"} style={{
        position: "absolute", right: L.micFromRight - L.spot / 2, bottom: L.rowCentre - L.spot / 2, opacity: restOpacity,
      }}>
        <Press scale={0.88} accessibilityRole="button" accessibilityLabel="Talk" onPress={() => { tick(); onPress(); }} disabled={disabled || active} hitSlop={4}
          style={{ width: L.spot, height: L.spot, alignItems: "center", justifyContent: "center", opacity: disabled ? 0.4 : 1 }}>
          <Mic size={L.icon} color={TEXT} strokeWidth={STROKE} />
        </Press>
      </Animated.View>
      <Animated.View pointerEvents={active ? "auto" : "none"} style={{
        position: "absolute", right: L.liveFromRight - d / 2, bottom: L.rowCentre - d / 2, width: d, height: d,
        opacity: on, transform: [
          { translateX: slide.interpolate({ inputRange: [0, 1], outputRange: [L.liveFromRight - L.micFromRight, 0] }) },
          { scale: Animated.multiply(grow, beat) },
        ],
      }}>
        <Press scale={0.88} accessibilityRole="button" accessibilityLabel="Done" onPress={() => { tick(); onPress(); }} hitSlop={4}
          style={{ width: d, height: d, borderRadius: d / 2, backgroundColor: ACCENT, alignItems: "center", justifyContent: "center" }}>
          <Mic size={L.icon} color="#FFFFFF" strokeWidth={STROKE} />
        </Press>
      </Animated.View>
    </>
  );
}

/** The Live pill with the sound in it; alone in reading the level, so nothing else is redrawn with it. */
function SoundPill({ L, listen, muted, ...rest }: { L: Layout; listen: Listening; muted: boolean; hearing: boolean; speaking: boolean; thinking: boolean }) {
  const level = useLevels(listen).at(-1) ?? 0;
  return <LivePill L={L} level={muted ? 0 : level} {...rest} />;
}

/** Follows the sound for the panel without drawing anything: whether a voice has been heard this time, and the
 * floating orb's glow. */
function Ears({ listen, onHeard, bubble, muted, speaking, thinking }: {
  listen: Listening; onHeard: (heard: boolean) => void; bubble: boolean; muted: boolean; speaking: boolean; thinking: boolean;
}) {
  const levels = useLevels(listen);
  const level = levels.at(-1) ?? 0;
  const { listening, hearing, partial } = listen;
  useEffect(() => {
    if (!listening) onHeard(false);
    else if (hearing && (partial.trim().length >= 2 || levels.slice(-2).every((v) => speech(v) > 0.35))) onHeard(true);
  }, [hearing, levels, listening, onHeard, partial]);
  useEffect(() => {
    if (bubble) Voice?.bubbleState?.(muted ? 0 : speech(level), speaking, thinking);
  }, [bubble, level, muted, speaking, thinking]);
  return null;
}

/** Live talk, laid out like Gemini Live: no bar, just a row of round buttons near the bottom of the screen, with a
 * glowing pill in the middle. The pill's light rises from its bottom edge as you speak and breathes while
 * FamilyAI talks. Mute and End sit where Gemini has its mic and X. Gemini's camera and
 * share-screen buttons are left out: FamilyAI has neither. */
function LiveControls({ L, listen, hearing, speaking, thinking, muted, onMute, onEnd, bottom, aiMuted, onAiMute, captions, onCaptions, caption, revealMs, startedAt }: {
  L: Layout; listen: Listening; hearing: boolean; speaking: boolean; thinking: boolean; muted: boolean; onMute: () => void; onEnd: () => void; bottom: number;
  aiMuted: boolean; onAiMute: () => void; captions: boolean; onCaptions: () => void; caption: { text: string; italic: boolean } | null;
  revealMs: number; startedAt: number;
}) {
  const centreY = L.liveFromBottom; // the row's centre, from the screen's bottom edge
  const spot = (x: number, w: number, h = w) => ({ position: "absolute" as const, left: x - w / 2, bottom: centreY - h / 2 - bottom - 10 });
  const fade = useRef(new Animated.Value(0)).current;
  useEffect(() => {
    Animated.timing(fade, { toValue: 1, duration: 300, easing: Easing.out(Easing.quad), useNativeDriver: true }).start();
  }, [fade]);
  const { width: sw } = Dimensions.get("screen");
  const scrimH = L.liveScrim;
  // Opening, like Gemini's: the bar becomes the pill, the outer button grows in, then the inner one, then the light.
  const still = useReducedMotion();
  const v = useRef({ box: new Animated.Value(0), outer: new Animated.Value(0), inner: new Animated.Value(0), light: new Animated.Value(0) }).current;
  useEffect(() => {
    if (still) return Object.values(v).forEach((a) => a.setValue(1));
    const pop = (a: Animated.Value, delay: number) => Animated.spring(a, { toValue: 1, delay, speed: 22, bounciness: 11, useNativeDriver: true });
    const run = Animated.parallel([
      Animated.timing(v.box, { toValue: 1, duration: 260, easing: Easing.out(Easing.cubic), useNativeDriver: true }),
      pop(v.outer, 70), pop(v.inner, 170),
      Animated.timing(v.light, { toValue: 1, delay: 200, duration: 420, easing: Easing.inOut(Easing.quad), useNativeDriver: true }),
    ]);
    run.start();
    return () => run.stop();
  }, [still, v]);
  const grow = (a: Animated.Value) => ({ opacity: a.interpolate({ inputRange: [0, 0.4], outputRange: [0, 1], extrapolate: "clamp" as const }), transform: [{ scale: a }] });
  return (
    <View pointerEvents="box-none" style={{ position: "absolute", left: 0, right: 0, bottom: 10 + bottom, top: 0 }}>
      {/* the screen darkens towards the bottom behind the controls, like Gemini Live */}
      <Animated.View pointerEvents="none" style={{ position: "absolute", left: 0, bottom: -(10 + bottom), width: sw, height: scrimH, opacity: fade }}>
        <Svg width={sw} height={scrimH}>
          <Defs>
            <LinearGradient id="liveScrim" x1="0" y1="0" x2="0" y2="1">
              <Stop offset="0" stopColor="#000000" stopOpacity={0} />
              <Stop offset="0.35" stopColor="#000000" stopOpacity={0.25} />
              <Stop offset="0.6" stopColor="#000000" stopOpacity={0.65} />
              <Stop offset="0.8" stopColor="#000000" stopOpacity={0.6} />
              <Stop offset="1" stopColor="#000000" stopOpacity={0.42} />
            </LinearGradient>
          </Defs>
          <Rect x={0} y={0} width={sw} height={scrimH} fill="url(#liveScrim)" />
        </Svg>
      </Animated.View>
      <Animated.View style={{ ...spot(L.pillX, L.pillW, L.pillH), width: L.pillW, height: L.pillH,
        opacity: v.box.interpolate({ inputRange: [0, 0.4], outputRange: [0, 1], extrapolate: "clamp" }),
        transform: [{ scaleX: v.box.interpolate({ inputRange: [0, 1], outputRange: [L.barW / L.pillW, 1] }) }] }}>
        <View style={{ position: "absolute", left: 0, right: 0, top: 0, bottom: 0, borderRadius: L.pillH / 2, backgroundColor: SURFACE_TOP }} />
        <Animated.View style={{ opacity: v.light }}>
          <SoundPill L={L} listen={listen} muted={muted} hearing={hearing} speaking={speaking} thinking={thinking} />
        </Animated.View>
      </Animated.View>
      {caption && caption.text ? (
        <View style={{ position: "absolute", left: L.capX, right: L.capX, bottom: L.capFromBottom - bottom - 10 }}>
          <CaptionCard L={L} text={caption.text} italic={caption.italic} revealMs={revealMs} startedAt={startedAt} />
        </View>
      ) : null}
      {/* top right, like Gemini Live: FamilyAI's voice, then captions */}
      <Animated.View style={{ position: "absolute", left: L.aiMuteX - L.liveBtn / 2, top: L.topRowY - L.liveBtn / 2, ...grow(v.inner) }}>
        <LiveButton L={L} label={aiMuted ? "Turn FamilyAI's voice on" : "Mute FamilyAI's voice"} onPress={onAiMute} on={aiMuted}>
          {aiMuted ? <VolumeX size={L.icon} color={SURFACE_BOTTOM} strokeWidth={STROKE} /> : <Volume2 size={L.icon} color={TEXT} strokeWidth={STROKE} />}
        </LiveButton>
      </Animated.View>
      <Animated.View style={{ position: "absolute", left: L.captionsX - L.liveBtn / 2, top: L.topRowY - L.liveBtn / 2, ...grow(v.outer) }}>
        <LiveButton L={L} label={captions ? "Hide captions" : "Show captions"} onPress={onCaptions}>
          <CaptionsIcon size={L.icon} color={TEXT} off={!captions} />
        </LiveButton>
      </Animated.View>
      <Animated.View style={{ ...spot(L.muteX, L.liveBtn), ...grow(v.inner) }}>
        <LiveButton L={L} label={muted ? "Unmute" : "Mute"} onPress={onMute} on={muted}>
          {muted ? <MicOff size={L.icon} color={SURFACE_BOTTOM} strokeWidth={STROKE} /> : <Mic size={L.icon} color={TEXT} strokeWidth={STROKE} />}
        </LiveButton>
      </Animated.View>
      <Animated.View style={{ ...spot(L.endX, L.liveBtn), ...grow(v.outer) }}>
        <LiveButton L={L} label="End live talk" onPress={onEnd}>
          <X size={L.icon} color={TEXT} strokeWidth={STROKE} />
        </LiveButton>
      </Animated.View>
    </View>
  );
}

/** Live's captions card: up to four lines; a longer answer scrolls inside it, following the newest words as they
 * are spoken. A scroll by hand pauses the following for a few seconds. */
function CaptionCard({ L, text, italic, revealMs, startedAt }: { L: Layout; text: string; italic: boolean; revealMs: number; startedAt: number }) {
  // revealMs 0: all of it (your words, its voice off, or it has stopped talking)
  const upTo = () => (revealMs ? Math.min(text.length, Math.round(text.length * Math.max(0, Date.now() - startedAt) / revealMs)) : text.length);
  const [shown, setShown] = useState(upTo);
  const scroll = useRef<ScrollView>(null);
  const handAt = useRef(0);
  useEffect(() => {
    setShown(upTo());
    if (!revealMs) return;
    const id = setInterval(() => {
      const n = upTo();
      setShown(n);
      if (n >= text.length) clearInterval(id);
    }, 80);
    return () => clearInterval(id);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [text, revealMs, startedAt]);
  return (
    <View style={{ backgroundColor: CAPTION_BG, borderRadius: L.capRadius, maxHeight: L.capLine * 4 + L.capPadY * 2, overflow: "hidden" }}>
      <ScrollView ref={scroll} showsVerticalScrollIndicator={false} overScrollMode="never"
        onScrollBeginDrag={() => { handAt.current = Date.now(); }}
        onContentSizeChange={() => { if (Date.now() - handAt.current > 4000) scroll.current?.scrollToEnd({ animated: true }); }}
        contentContainerStyle={{ paddingHorizontal: L.capPadX, paddingVertical: L.capPadY }}>
        <Text style={{
          color: TEXT, fontFamily: FONT.panel, fontSize: L.capText, lineHeight: L.capLine, includeFontPadding: false,
          fontStyle: italic ? "italic" : "normal",
        }}>{text.slice(0, shown)}</Text>
      </ScrollView>
    </View>
  );
}

/** About how long FamilyAI takes to say this, in ms: its voice manages roughly 2.7 words a second at speed 1. */
function spokenMs(text: string, speed = 1) {
  const words = text.trim().split(/\s+/).filter(Boolean).length;
  return Math.round((words / (2.7 * (speed || 1))) * 1000);
}

/** A round Live button; `on` (muted) fills it green, like Gemini's filled blue. */
function LiveButton({ L, label, onPress, children, on }: { L: Layout; label: string; onPress: () => void; children: React.ReactNode; on?: boolean }) {
  const d = L.liveBtn;
  if (on) {
    return (
      <Press scale={0.88} accessibilityRole="button" accessibilityLabel={label} accessibilityState={{ selected: true }} onPress={() => { tick(); onPress(); }} hitSlop={4}
        style={{ width: d, height: d, borderRadius: d / 2, backgroundColor: ACCENT, alignItems: "center", justifyContent: "center" }}>
        {children}
      </Press>
    );
  }
  return (
    <Glass radius={d / 2} style={{ width: d, height: d }} depth={5} rim={0.2}>
      <Press scale={0.88} accessibilityRole="button" accessibilityLabel={label} onPress={() => { tick(); onPress(); }} hitSlop={4}
        style={{ width: d, height: d, alignItems: "center", justifyContent: "center" }}>
        {children}
      </Press>
    </Glass>
  );
}

const CAPTION_BG = "rgba(20,18,15,0.91)"; // Gemini's captions card, in FamilyAI's warm black
/** Captions stay on or off for the rest of the session, like Gemini remembers them. */
let captionsPref = false;

/** Gemini's voice meter, in place of the words while someone talks: eleven thin bars across the middle of the bar.
 * Quiet, they are short dashes; speaking, the middle five rise together with the voice and the outer ones stay
 * short. The level is smoothed so the bars glide instead of jumping. */
const METER = [0.12, 0.18, 0.35, 0.85, 1, 1, 1, 0.85, 0.35, 0.18, 0.12];
function VoiceMeter({ L, listen }: { L: Layout; listen: Listening }) {
  const level = useLevels(listen).at(-1) ?? 0;
  const v = useRef(new Animated.Value(0)).current;
  useEffect(() => {
    Animated.timing(v, { toValue: speech(level), duration: 120, easing: Easing.out(Easing.quad), useNativeDriver: true }).start();
  }, [level, v]);
  const max = L.meterMax;
  return (
    <View pointerEvents="none" accessibilityLabel="Listening" style={{
      position: "absolute", left: 0, right: 0, bottom: L.rowCentre - max / 2, height: max,
      flexDirection: "row", alignItems: "center", justifyContent: "center", gap: L.meterGap,
    }}>
      {METER.map((w, i) => (
        <Animated.View key={i} style={{
          width: L.meterBar, height: max, borderRadius: L.meterBar / 2, backgroundColor: TEXT,
          transform: [{ scaleY: v.interpolate({ inputRange: [0, 1], outputRange: [L.meterMin / max, (L.meterMin + (max - L.meterMin) * w) / max] }) }],
        }} />
      ))}
    </View>
  );
}
