/**
 * Tutorials: the spotlight tour (the same engine as the family app, with this app's own motion helpers; the steps are in lib/tourSteps.ts).
 * It moves through the real screens. A dimmed layer with a rounded cut-out sits over the live screen and
 * glides from one part to the next with a short caption. Nothing under the layer can be touched: a step marked
 * `press` opens what comes next when the person taps Next or the lit part. Shared buttons, fields and rows make
 * themselves findable by their own label (useTourPart), and the layer moves into a pop-up sheet when one is open.
 */
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { AccessibilityInfo, Animated, BackHandler, Easing, Keyboard, Pressable, ScrollView, StyleSheet, Text, useWindowDimensions, View, type PressableProps, type ScrollViewProps, type StyleProp, type ViewStyle } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import { NavigationContext } from "@react-navigation/native";
import { type Href, router, usePathname } from "expo-router";
import { useTheme } from "./theme";
import { FONT } from "./fonts";
import { BRAND, INK } from "./ui";
import { Press } from "./anim";
import { useReducedMotion } from "./motion";
import {
  canSee, captionPlacement, closeTopLayer, findStep, inView, layerCount, measure, openLayer, pressOf, progressOf, registerTarget, roomForCaption, samePath, spotlightRect, topLayer, topmost,
  usableSteps, waitForTargets, watchLayers, type Measurable, type Rect as Box, type TourStep,
} from "@/lib/tour";

/** A screen takes a moment to open and load; a part of one already open is there at once. */
const OPEN_WAIT_MS = 2600;
const SAME_SCREEN_WAIT_MS = 900;
const SCROLL_STARTS_MS = 150;
/** The dimmed layer: light enough to read the screen under it. */
const DIM = "rgba(0,0,0,0.42)";
/** The dim is one shape's own border, this thick, round the cut-out: nothing is redrawn as a picture. */
const DIM_REACH = 2600;
const EDGE = 12;
/** How long a pressed part gets to start opening something. */
const OPENING_MS = 380;
const NOTHING_YET = "Nothing here yet. This shows once there is something.";

// ---------------------------------------------------------------- parts and scrollers

type Scroller = ScrollView | null;
const scrollers: { current: Scroller; focused: () => boolean; layer: number }[] = [];

/** Which sheet a part is in: 0 is the screen itself, and NOT_A_PART is the tour's own buttons. */
const LayerContext = createContext(0);
const NOT_A_PART = -1;
let layerIds = 0;
let active = false;
/** A field doesn't raise the keyboard by itself while a guide is pointing at it. */
export const isTourRunning = () => active;

type Nav = { isFocused?: () => boolean; getParent?: () => Nav | undefined };

/**
 * Whether the screen this hook runs in is the one in front, checked when asked (never stored). `bar`: for a button of
 * a bottom bar, which belongs to its own tab but is on show whichever tab is open; only what holds the bar counts.
 */
function useFocusCheck(bar = false): () => boolean {
  const navigation = useContext(NavigationContext); // none outside a screen
  const ref = useRef(navigation);
  ref.current = navigation;
  return useCallback(() => {
    const own = ref.current as unknown as Nav | undefined;
    let node: Nav | undefined = bar ? own?.getParent?.() : own;
    while (node) {
      if (node.isFocused && !node.isFocused()) return false;
      node = node.getParent?.();
    }
    return true;
  }, [bar]);
}

/** How far a part reaches beyond its own box: a label under an icon, a button raised above its bar. */
export type Grow = { top?: number; bottom?: number };

/** A part of a screen the tour can point at. Does nothing visible; `style` is for the part's own layout. */
export function TourTarget({ id, children, style, bar, press, grow }: { id: string; children: ReactNode; style?: StyleProp<ViewStyle>; bar?: boolean; press?: () => void; grow?: Grow }) {
  const node = useTourPart(id, press, bar, grow);
  return <View ref={node} collapsable={false} style={style}>{children}</View>;
}

/** Makes a part findable by the tour under `id` (or several, one to a line); put the ref on it. No id: does nothing. */
export function useTourPart(id: string | undefined, press?: (() => void) | null, bar?: boolean, grow?: Grow) {
  const node = useRef<View>(null);
  const focused = useFocusCheck(bar);
  const layer = useContext(LayerContext);
  const latest = useRef(press);
  latest.current = press;
  const pressable = Boolean(press);
  const top = grow?.top || 0;
  const bottom = grow?.bottom || 0;
  useEffect(() => {
    if (!id || layer === NOT_A_PART || !node.current) return;
    const own = node.current as unknown as Measurable;
    const it = !top && !bottom ? own : { measureInWindow: (done: (x: number, y: number, w: number, h: number) => void) => own.measureInWindow((x, y, w, h) => done(x, y - top, w, h + top + bottom)) };
    const offs = id.split("\n").map((one) => registerTarget(one, it, focused, pressable ? () => latest.current?.() : undefined, layer));
    return () => offs.forEach((off) => off());
  }, [id, focused, layer, pressable, top, bottom]);
  return node;
}

/** A Pressable the tour can point at, by `part` (its label). */
export function TourPress({ part, ...rest }: PressableProps & { part: string }) {
  const node = useTourPart(`tap:${part}`, rest.onPress && !rest.disabled ? () => (rest.onPress as () => void)() : null);
  return <Pressable ref={node} {...rest} />;
}

/** The inside of a pop-up sheet: its parts belong to it, and a running tour is drawn over it. */
export function TourSheet({ onClose, children }: { onClose: () => void; children: ReactNode }) {
  const [id] = useState(() => ++layerIds);
  const close = useRef(onClose);
  close.current = onClose;
  useEffect(() => openLayer({ id, close: () => close.current() }), [id]);
  const over = useContext(OverContext);
  return (
    <LayerContext.Provider value={id}>
      {children}
      {over.layer === id ? over.element : null}
    </LayerContext.Provider>
  );
}

/** A sheet's ScrollView, which the tour can scroll. */
export function TourScroll(props: ScrollViewProps) {
  const ref = useRef<ScrollView>(null);
  useTourScroller(ref);
  return <ScrollView ref={ref} {...props} />;
}

/** A screen's scrolling area, so the tour can bring a part into view. */
export function useTourScroller(ref: { current: ScrollView | null }) {
  const focused = useFocusCheck();
  const layer = useContext(LayerContext);
  useEffect(() => {
    const entry = { get current() { return ref.current; }, focused, layer };
    scrollers.push(entry);
    return () => {
      const at = scrollers.indexOf(entry);
      if (at >= 0) scrollers.splice(at, 1);
    };
  }, [ref, focused, layer]);
}

function sleep(ms: number) {
  return new Promise((r) => setTimeout(r, ms));
}

/** Where a part is once it has stopped moving (screens slide and settle as they open). */
async function measureStill(node: Measurable): Promise<Box | null> {
  let last = await measure(node);
  for (let i = 0; i < 12; i++) {
    await sleep(70);
    const now = await measure(node);
    if (last && now && Math.abs(now.x - last.x) < 1 && Math.abs(now.y - last.y) < 1 && Math.abs(now.height - last.height) < 1) return now;
    last = now;
  }
  return last;
}

/** Scrolls the screen in front so the part is in view; the part keeps its place when nothing scrolls. */
async function bringIntoView(node: Measurable, area: { top: number; bottom: number }): Promise<void> {
  const first = await measure(node);
  if (!first || inView(first, area)) return;
  const view = node as unknown as { measureLayout?: (to: unknown, ok: (x: number, y: number) => void, fail: () => void) => void };
  for (let i = scrollers.length - 1; i >= 0; i--) {
    const scroller = scrollers[i];
    const sv = scroller.current as unknown as { scrollTo: (o: { y: number; animated: boolean }) => void; getInnerViewRef?: () => unknown; getInnerViewNode?: () => unknown } | null;
    if (!sv || scroller.layer !== topLayer() || !scroller.focused() || !view.measureLayout) continue;
    const inner = sv.getInnerViewRef?.() ?? sv.getInnerViewNode?.();
    if (!inner) continue;
    const done = await new Promise<boolean>((resolve) => {
      try {
        view.measureLayout!(inner, (_x, y) => { sv.scrollTo({ y: Math.max(0, y - 140), animated: true }); resolve(true); }, () => resolve(false));
      } catch {
        resolve(false);
      }
    });
    if (done) { await sleep(SCROLL_STARTS_MS); return; }
  }
}

/** Closes the sheets a tour opened, the front one first. */
async function closeDownTo(count: number): Promise<void> {
  for (let i = 0; i < 6 && layerCount() > count; i++) {
    closeTopLayer();
    await sleep(OPENING_MS);
  }
}

type HoleBox = { x: Animated.Value; y: Animated.Value; w: Animated.Value; h: Animated.Value };
/** Puts the cut-out somewhere at once; null is no cut-out. */
function setHole(box: HoleBox, rect: Box | null) {
  box.w.setValue(rect ? rect.width : 0);
  box.h.setValue(rect ? rect.height : 0);
  box.x.setValue(rect ? rect.x : -40);
  box.y.setValue(rect ? rect.y : -40);
}

// ---------------------------------------------------------------- the tour itself

type Shown = { index: number; at: number; of: number; text: string; first: boolean; last: boolean; press?: () => void; ended?: boolean };
type Control = { start: (steps: readonly TourStep[], can: ReadonlySet<string>, returnTo?: string) => void; stop: () => void; running: boolean };
const TourContext = createContext<Control | null>(null);
/** The tour's layer and where to draw it: on the screen (0) or inside the sheet in front. */
const OverContext = createContext<{ layer: number; element: ReactNode }>({ layer: 0, element: null });
/** Where a step was shown, so Back can close what was opened after it. */
type Stop = { index: number; layers: number; path: string };

export function useTour(): Control {
  const value = useContext(TourContext);
  if (!value) throw new Error("TourProvider is missing");
  return value;
}

export function TourProvider({ children }: { children: ReactNode }) {
  const path = usePathname();
  const pathRef = useRef(path);
  pathRef.current = path;
  const screen = useWindowDimensions();
  const insets = useSafeAreaInsets();
  const still = useReducedMotion();
  // The tour's own layer, as laid out: the window's size leaves out Android's bars, so it isn't used once this is known.
  const [size, setSize] = useState<{ width: number; height: number } | null>(null);
  const win = size ?? screen;
  const [running, setRunning] = useState(false);
  const [shown, setShown] = useState<Shown | null>(null);
  const run = useRef({ id: 0, steps: [] as ReturnType<typeof usableSteps>, skipped: new Set<number>(), history: [] as Stop[], returnTo: undefined as string | undefined, under: 0 });
  const [layer, setTop] = useState(0);
  useEffect(() => watchLayers(() => setTop(topLayer())), []);
  const overlay = useRef<View>(null);
  const box = useRef({ x: new Animated.Value(win.width / 2), y: new Animated.Value(win.height / 2), w: new Animated.Value(0), h: new Animated.Value(0) }).current;
  const [captionHeight, setCaptionHeight] = useState(150);
  const [spot, setSpot] = useState<Box | null>(null);
  // The dim goes away while something opens or scrolls, so the person sees it happen, and comes back on the next part.
  const dim = useRef(new Animated.Value(0)).current;
  const tall = useRef(captionHeight);
  tall.current = captionHeight;
  const clear = useCallback(() => {
    Animated.timing(dim, { toValue: 0, duration: still ? 0 : 140, useNativeDriver: true }).start();
  }, [dim, still]);

  const light = useCallback((rect: Box) => {
    setSpot(rect);
    // It appears in place: sliding a hole this size across the screen stutters on slower phones.
    Animated.timing(dim, { toValue: 1, duration: still ? 0 : 200, useNativeDriver: true }).start();
    box.x.setValue(rect.x); box.y.setValue(rect.y); box.w.setValue(rect.width); box.h.setValue(rect.height);
  }, [box, dim, still]);

  /** Ends the tour. `stay`: the person carries on where it ended; otherwise what it opened is closed again. */
  const finish = useCallback((stay = false) => {
    const { returnTo, under } = run.current;
    run.current.id += 1;
    active = false;
    setRunning(false);
    setShown(null);
    setSpot(null);
    if (stay) return;
    void closeDownTo(under).then(() => {
      if (returnTo) router.dismissTo(returnTo as Href);
    });
  }, []);

  /** Shows the first step that can really be shown from `from`, going `direction`; ends the tour past the last. */
  const go = useCallback(async (from: number, direction: 1 | -1, restore?: Stop[], opening = false) => {
    const mine = run.current.id;
    const { steps, skipped } = run.current;
    // The layer's own place in the window, asked for each step: it may have only just appeared, or moved into a sheet.
    const place = async () => {
      let frame: Box | null = null;
      for (let i = 0; i < 20 && !frame; i++) {
        frame = overlay.current ? await measure(overlay.current as unknown as Measurable) : null;
        if (!frame) await sleep(40);
      }
      return frame ?? { x: 0, y: 0, width: win.width, height: win.height };
    };
    let fresh = opening; // what the last step opened needs time to arrive
    const result = await findStep(steps, from, direction, async (step) => {
      if (mine !== run.current.id) return null;
      let wait = fresh ? OPEN_WAIT_MS : SAME_SCREEN_WAIT_MS;
      fresh = false;
      if (step.go && !samePath(pathRef.current, step.go)) {
        clear();
        router.navigate(step.go as Href);
        wait = OPEN_WAIT_MS;
        for (let i = 0; i < 30 && !samePath(pathRef.current, step.go); i++) await sleep(80);
        await sleep(160);
      }
      const nodes = await waitForTargets(step.target, wait);
      if (mine !== run.current.id) return null;
      if (!nodes.length) return step.press && !step.maybe && direction === 1 ? { rect: null, space: null, text: step.none || NOTHING_YET, press: undefined } : null;
      Keyboard.dismiss();
      // Several (the rows of a list): the highest one. Bring it into view, then measure again.
      const rects = await Promise.all(nodes.map(async (n) => ({ n, r: await measure(n) })));
      const top = topmost(rects.flatMap((x) => (x.r ? [x.r] : [])));
      const node = rects.find((x) => x.r === top)?.n;
      if (!node || !top) return null;
      const before = await place();
      const clearOf = tall.current + 40;
      const view = { top: before.y + insets.top + 56, bottom: before.y + before.height - insets.bottom - clearOf };
      if (!inView(top, view)) {
        await bringIntoView(node, view);
      }
      const now = await measureStill(node);
      const around = await place();
      if (!now || !canSee(now, { top: around.y + insets.top, bottom: around.y + around.height - insets.bottom })) return null;
      return now ? { rect: now, space: await place(), text: step.text, press: step.press ? pressOf(step.target, node) : undefined } : null;
    }, skipped);
    if (mine !== run.current.id) return;
    if (!result) {
      if (direction === 1) return finish();
      if (restore) run.current.history = restore; // nothing earlier can be shown: stay where it was
      return;
    }
    const { index, found } = result;
    run.current.history.push({ index, layers: layerCount(), path: pathRef.current });
    const progress = progressOf(index, steps.length, skipped);
    if (!found.rect || !found.space) {
      setSpot(null);
      setHole(box, null);
      Animated.timing(dim, { toValue: 1, duration: 200, useNativeDriver: true }).start();
      setShown({ index, at: progress.at, of: progress.at, text: found.text, first: run.current.history.length <= 1, last: true, ended: true });
      AccessibilityInfo.announceForAccessibility(found.text);
      return;
    }
    const { space } = found;
    const lightUp = spotlightRect({ x: found.rect.x - space.x, y: found.rect.y - space.y, width: found.rect.width, height: found.rect.height }, space);
    light(roomForCaption(lightUp, { top: insets.top + 4, bottom: space.height - insets.bottom - EDGE }, tall.current));
    const last = !steps.slice(index + 1).some((_, k) => !skipped.has(index + 1 + k));
    setShown({ index, at: progress.at, of: progress.of, text: found.text, first: run.current.history.length <= 1, last, press: found.press });
    AccessibilityInfo.announceForAccessibility(`${progress.at} of ${progress.of}. ${found.text}`);
  }, [box, clear, dim, finish, light, insets.bottom, insets.top, win]);

  const start = useCallback((all: readonly TourStep[], can: ReadonlySet<string>, returnTo?: string) => {
    const steps = usableSteps(all, can);
    if (!steps.length) return;
    run.current = { id: run.current.id + 1, steps, skipped: new Set(), history: [], returnTo, under: layerCount() };
    active = true;
    setHole(box, null);
    dim.setValue(0);
    setShown(null);
    setSpot(null);
    setRunning(true);
    void go(0, 1);
  }, [box, dim, go]);

  const stop = useCallback(() => finish(), [finish]);

  const next = useCallback(() => {
    if (!shown) return;
    if (shown.last) return finish();
    if (shown.press) {
      // Pressed for them: what it opens is the next step.
      const press = shown.press;
      setShown(null);
      clear();
      press();
      void sleep(OPENING_MS).then(() => go(shown.index + 1, 1, undefined, true));
      return;
    }
    void go(shown.index + 1, 1);
  }, [clear, finish, go, shown]);

  const back = useCallback(() => {
    if (!shown || run.current.history.length <= 1) return;
    const saved = [...run.current.history];
    run.current.history.pop(); // the one on show
    const before = run.current.history.pop() as Stop; // go() records it again
    const mine = run.current.id;
    if (layerCount() > before.layers || !samePath(pathRef.current, before.path)) { setShown(null); clear(); }
    void closeDownTo(before.layers).then(async () => {
      if (mine !== run.current.id) return;
      if (!samePath(pathRef.current, before.path)) {
        if (router.canGoBack()) router.back();
        await sleep(OPENING_MS);
        if (!samePath(pathRef.current, before.path)) router.navigate(before.path as Href);
      }
      void go(before.index, -1, saved, true);
    });
  }, [clear, go, shown]);

  // Android Back leaves the tour, never the screen behind.
  useEffect(() => {
    if (!running) return;
    const sub = BackHandler.addEventListener("hardwareBackPress", () => { finish(); return true; });
    return () => sub.remove();
  }, [finish, running]);

  const control = useMemo(() => ({ start, stop, running }), [start, stop, running]);
  const tapped = (x: number, y: number) => {
    if (spot && x >= spot.x && x <= spot.x + spot.width && y >= spot.y && y <= spot.y + spot.height) next();
  };
  const element = running ? (
        <LayerContext.Provider value={NOT_A_PART}>
        <View
          ref={overlay}
          style={[StyleSheet.absoluteFill, { zIndex: 900, elevation: 900 }]}
          // Swallows every touch: nothing under the tour can be saved, sent, deleted or called.
          onStartShouldSetResponder={() => true}
          // Tapping the lit part goes on, as if it had been pressed.
          onResponderRelease={(e) => tapped(e.nativeEvent.pageX, e.nativeEvent.pageY)}
          onLayout={(e) => {
            const { width, height } = e.nativeEvent.layout;
            setSize((l) => (l && l.width === width && l.height === height ? l : { width, height }));
          }}
        >
          <Shade box={box} dim={dim} />
          {shown ? (
            <Caption key={shown.index} shown={shown} spot={spot} area={{ top: insets.top + 4, bottom: win.height - insets.bottom - EDGE }} height={captionHeight} onHeight={setCaptionHeight} still={still} onNext={next} onBack={back} onSkip={stop} onStay={() => finish(true)} />
          ) : (
            <Waiting />
          )}
        </View>
        </LayerContext.Provider>
      ) : null;
  const over = { layer, element };
  return (
    <TourContext.Provider value={control}>
      <OverContext.Provider value={over}>
        {children}
        {layer === 0 ? element : null}
      </OverContext.Provider>
    </TourContext.Provider>
  );
}

/** The dimmed layer with its rounded cut-out, and a green ring round it. */
function Shade({ box, dim }: { box: HoleBox; dim: Animated.Value }) {
  const out = (v: Animated.Value) => Animated.subtract(v, DIM_REACH);
  const grown = (v: Animated.Value) => Animated.add(v, DIM_REACH * 2);
  return (
    <Animated.View pointerEvents="none" style={[StyleSheet.absoluteFill, { opacity: dim, overflow: "hidden" }]}>
      <Animated.View style={{ position: "absolute", left: out(box.x), top: out(box.y), width: grown(box.w), height: grown(box.h), borderWidth: DIM_REACH, borderRadius: DIM_REACH + 16, borderColor: DIM }} />
      <Animated.View style={{ position: "absolute", left: box.x, top: box.y, width: box.w, height: box.h, borderWidth: 2.5, borderRadius: 16, borderColor: BRAND }} />
    </Animated.View>
  );
}

/** Between steps, while a screen opens. */
function Waiting() {
  const { colors } = useTheme();
  // Only when it takes long: most screens open before this would be read.
  const [long, setLong] = useState(false);
  useEffect(() => {
    const timer = setTimeout(() => setLong(true), 900);
    return () => clearTimeout(timer);
  }, []);
  if (!long) return null;
  return (
    <View style={[StyleSheet.absoluteFill, { alignItems: "center", justifyContent: "flex-end", paddingBottom: 96 }]} pointerEvents="none">
      <Text accessibilityLiveRegion="polite" style={{ color: "#FFFFFF", fontFamily: FONT.strong, fontSize: 14, opacity: 0.85, backgroundColor: colors.overlay, paddingHorizontal: 14, paddingVertical: 8, borderRadius: 16, overflow: "hidden" }}>One moment…</Text>
    </View>
  );
}

function Caption({ shown, spot, area, height, onHeight, still, onNext, onBack, onSkip, onStay }: {
  shown: Shown; spot: Box | null; area: { top: number; bottom: number }; height: number; onHeight: (h: number) => void;
  still: boolean; onNext: () => void; onBack: () => void; onSkip: () => void; onStay: () => void;
}) {
  const { colors } = useTheme();
  // Its own value, made with each caption. One shared by all stopped at invisible when one caption replaced another.
  const lift = useRef(new Animated.Value(still ? 1 : 0)).current;
  useEffect(() => {
    if (!still) Animated.timing(lift, { toValue: 1, duration: 240, easing: Easing.out(Easing.cubic), useNativeDriver: true }).start();
  }, [lift, still]);
  const place = spot ? captionPlacement(spot, area, height) : { place: "top" as const, top: area.bottom - height };
  // At the end they can carry on from here and do it for real.
  const stay = shown.last && !shown.ended;
  return (
    <Animated.View
      accessibilityViewIsModal
      onLayout={(e) => { const h = Math.round(e.nativeEvent.layout.height); if (Math.abs(h - height) > 2) onHeight(h); }}
      style={{
        position: "absolute", left: 16, right: 16, top: place.top, borderRadius: 22, padding: 16, gap: 12,
        backgroundColor: colors.surface, borderWidth: 1, borderColor: colors.border,
        opacity: lift, transform: [{ translateY: lift.interpolate({ inputRange: [0, 1], outputRange: [place.place === "above" ? -10 : 10, 0] }) }],
      }}
    >
      <View style={{ flexDirection: "row", alignItems: "center", gap: 10 }}>
        <View style={{ flexDirection: "row", gap: 4 }} accessibilityElementsHidden importantForAccessibility="no-hide-descendants">
          {Array.from({ length: Math.min(shown.of, 8) }, (_, i) => (
            <View key={i} style={{ width: i + 1 === shown.at ? 18 : 6, height: 6, borderRadius: 3, backgroundColor: i + 1 <= shown.at ? BRAND : colors.border }} />
          ))}
        </View>
        <Text style={{ color: colors["text-muted"], fontFamily: FONT.strong, fontSize: 12 }}>{shown.at} of {shown.of}</Text>
      </View>
      <Text accessibilityLiveRegion="polite" style={{ color: colors.text, fontFamily: FONT.strong, fontSize: 17, lineHeight: 24 }}>{shown.text}</Text>
      <View style={{ flexDirection: "row", alignItems: "center", justifyContent: "space-between" }}>
        <Press accessibilityRole="button" accessibilityLabel={stay ? "Do it now" : "Skip the tour"} onPress={stay ? onStay : onSkip} hitSlop={6} style={{ minHeight: 44, minWidth: 64, justifyContent: "center" }}>
          <Text style={{ color: colors["text-secondary"], fontFamily: FONT.strong, fontSize: 15 }}>{stay ? "Do it now" : shown.ended ? "" : "Skip"}</Text>
        </Press>
        <View style={{ flexDirection: "row", gap: 8 }}>
          {!shown.first ? (
            <Press accessibilityRole="button" accessibilityLabel="Back" onPress={onBack} style={{ minHeight: 44, minWidth: 76, borderRadius: 22, alignItems: "center", justifyContent: "center", borderWidth: 1, borderColor: colors.border }}>
              <Text style={{ color: colors.text, fontFamily: FONT.strong, fontSize: 15 }}>Back</Text>
            </Press>
          ) : null}
          <Press accessibilityRole="button" accessibilityLabel={shown.last ? "Done" : "Next"} onPress={onNext} style={{ minHeight: 44, minWidth: 92, borderRadius: 22, alignItems: "center", justifyContent: "center", backgroundColor: BRAND }}>
            <Text style={{ color: INK, fontFamily: FONT.bold, fontSize: 15 }}>{shown.last ? "Done" : "Next"}</Text>
          </Press>
        </View>
      </View>
    </Animated.View>
  );
}
