import { Children, createContext, Fragment, isValidElement, useCallback, useContext, useEffect, useMemo, useRef, useState, type ComponentType, type ReactNode } from "react";
import {
  Animated,
  AppState,
  Easing,
  KeyboardAvoidingView,
  Image,
  Modal,
  Platform,
  Pressable,
  RefreshControl,
  ScrollView,
  StyleSheet,
  Text,
  TextInput,
  View,
  useWindowDimensions,
  type StyleProp,
  type TextInputProps,
  type TextStyle,
  type ViewStyle,
} from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import { router, useFocusEffect } from "expo-router";
import { ArrowLeft, Bell, Check, ChevronDown, ChevronRight, CircleAlert, Eye, EyeOff, Lock, X, type LucideProps, RefreshCw } from "lucide-react-native";
import { noteTouch } from "@/lib/touchActivity";
import { ON_WEB } from "@/lib/onWeb";
import { NO_ACCESS } from "@/lib/api";
import { useTheme } from "./theme";
import { FONT } from "./fonts";
import type { ThemeTokens } from "./tokens";
import type { StatusTone } from "@/lib/format";
import { useUnread } from "@/lib/unread";
import { useReducedMotion } from "./motionSetting";
import { isTourRunning, TourPress, TourScroll, TourSheet, TourTarget, useTourPart, useTourScroller } from "./Tour";
import { isPaused } from "@/lib/paused";
import { useInPane } from "./pane";
import { TrailLine, TrailProvider, useTrail } from "./Trail";
import type { Parent } from "@/lib/trail";
import { Appear, Pop, Ring, Rise, RowCard, Tap, Toggle, useCardPress } from "./Motion";

/**
 * The family app's kit, matching the console's identity (black, white, grey, green):
 * a serif for titles only, each thing in its own rounded card, green line icons and one green
 * primary action. Colours come only from theme tokens.
 */
export const SERIF = FONT.serif;
export type Icon = ComponentType<LucideProps>;

/** Minimum touch target, in dp (Material: 48dp, 8dp apart). */
const TOUCH = 48;
/** Side margin for every screen. */
export const GUTTER = 16;
export const RADIUS = 18;
/** The space between cards in a list. */
export const GAP = 10;
/** The brand's black, used for the mark and the at-a-glance card on every theme. */
export const INK = "#141414";
export const BRAND = "#52B788";

/** Green for words and line icons: the brand's green on dark, a deeper one on light pages so it stays readable. */
export function greenText(colors: ThemeTokens) {
  return colors.bg === "#090909" ? colors.accent : colors.success;
}

const LOGO = require("../assets/brand/logo-mark.png");

/** FamilyOS's logo, see-through, for light and dark. */
export function Mark({ size = 28 }: { size?: number }) {
  return (
    <Image source={LOGO} style={{ width: size, height: size }} resizeMode="contain" fadeDuration={0}
      accessibilityElementsHidden importantForAccessibility="no" />
  );
}

// ---------------------------------------------------------------- text

export function Title({ children, size = 26, color }: { children: ReactNode; size?: number; color?: string }) {
  const { colors } = useTheme();
  return (
    <Text accessibilityRole="header" style={{ color: color || colors.text, fontFamily: FONT.serif, fontSize: size, lineHeight: size * 1.18, letterSpacing: -0.4 }}>
      {children}
    </Text>
  );
}

type Tone = "default" | "secondary" | "muted" | "danger";
export function Body({ children, tone = "default", style, lines }: { children: ReactNode; tone?: Tone; style?: StyleProp<TextStyle>; lines?: number }) {
  const { colors } = useTheme();
  const color = tone === "danger" ? colors.danger : tone === "muted" ? colors["text-muted"] : tone === "secondary" ? colors["text-secondary"] : colors.text;
  return <Text numberOfLines={lines} style={[{ color, fontFamily: FONT.body, fontSize: 15, lineHeight: 22 }, style]}>{children}</Text>;
}

export function Meta({ children, style }: { children: ReactNode; style?: StyleProp<TextStyle> }) {
  const { colors } = useTheme();
  return <Text style={[{ color: colors["text-muted"], fontFamily: FONT.body, fontSize: 13, lineHeight: 18 }, style]}>{children}</Text>;
}

/** A section's heading above its card, with an optional count and link. */
export function SectionHead({ title, aside, action }: { title: string; aside?: ReactNode; action?: { label: string; onPress: () => void } }) {
  const { colors } = useTheme();
  return (
    <View style={{ flexDirection: "row", justifyContent: "space-between", alignItems: "center", marginTop: 18, marginBottom: 4, minHeight: 34, paddingHorizontal: 2 }}>
      <View style={{ flexDirection: "row", alignItems: "center", gap: 8, flexShrink: 1 }}>
        <Text accessibilityRole="header" style={{ color: colors.text, fontFamily: FONT.bold, fontSize: 16 }}>{title}</Text>
        {typeof aside === "string" || typeof aside === "number" ? <Count value={aside} /> : aside}
      </View>
      {action ? <View style={{ marginRight: -2 }}><LinkButton label={action.label} onPress={action.onPress} /></View> : null}
    </View>
  );
}

/** A quiet count beside a heading. */
function Count({ value }: { value: string | number }) {
  const { colors } = useTheme();
  return <Text style={{ color: colors["text-muted"], fontFamily: FONT.strong, fontSize: 13 }}>{value}</Text>;
}

// ---------------------------------------------------------------- screens

/**
 * A tab or record screen. Tab screens put the serif title and the bell on one compact row;
 * record screens (back) put the back arrow and bell above the title. Pulls to refresh
 * when given onRefresh. `header` replaces the title row entirely (Home's greeting).
 */
export function Screen({
  title,
  name,
  parents,
  lead,
  back,
  bell = true,
  header,
  action,
  pin,
  onRefresh,
  refreshing = false,
  children,
  footer,
  onEndReached,
}: {
  title?: string;
  /** What the open record is called, for the line at the very top ("Business › Corner Hardware"). A plain title does it too. */
  name?: string | null;
  /** The pages this one belongs to, when its address doesn't say (lib/trail.ts). */
  parents?: Parent[];
  lead?: ReactNode;
  back?: boolean;
  bell?: boolean;
  header?: ReactNode;
  /** One icon action in the top bar, e.g. "New task". */
  action?: { icon: Icon; label: string; onPress: () => void };
  /** Pin to Home or unpin (Batch 10.2), beside the screen's own action. */
  pin?: { icon: Icon; label: string; onPress: () => void };
  onRefresh?: () => void;
  refreshing?: boolean;
  children: ReactNode;
  footer?: ReactNode;
  /** Called when the list scrolls near its end: load the next page. */
  onEndReached?: () => void;
}) {
  const { colors } = useTheme();
  const insets = useSafeAreaInsets();
  const scroller = useRef<ScrollView>(null);
  useTourScroller(scroller);
  // Beside a list on a tablet, a record screen has no back arrow or second bell (Batch 13.3).
  const inPane = useInPane();
  if (inPane) bell = false;
  const toTop = useCallback(() => scroller.current?.scrollTo({ y: 0, animated: false }), []);
  const offset = useRef(0);
  const trail = useTrail({ name: name ?? title, parents, scroller, offset });
  return (
    <ScrollTopContext.Provider value={toTop}>
    <TrailProvider store={trail.store} deep={trail.deep}>
    <View style={{ flex: 1, backgroundColor: colors.bg }}>
      <View style={{ paddingTop: insets.top + 4, backgroundColor: colors.bg }}>
        {back ? (
          <View style={{ flexDirection: "row", alignItems: "center", justifyContent: "space-between", paddingHorizontal: 8, minHeight: TOUCH }}>
            {inPane && !trail.open ? <View /> : <IconButton icon={ArrowLeft} label="Back" onPress={trail.goBack} />}
            <View style={{ flexDirection: "row" }}>
              {pin ? <IconButton icon={pin.icon} label={pin.label} onPress={pin.onPress} /> : null}
              {ON_WEB && onRefresh ? <IconButton icon={RefreshCw} label="Refresh" onPress={onRefresh} /> : null}
              {action ? <TourTarget id="screen.action"><IconButton icon={action.icon} label={action.label} onPress={action.onPress} /></TourTarget> : null}
              {bell ? <TourTarget id="screen.bell"><NotificationBell /></TourTarget> : null}
            </View>
          </View>
        ) : header ? null : (
          <View style={{ flexDirection: "row", alignItems: "center", justifyContent: "space-between", paddingLeft: GUTTER, paddingRight: 8, minHeight: 54 }}>
            <TourTarget id="screen.title" style={{ flexShrink: 1 }}>{title ? <Title size={27}>{title}</Title> : null}</TourTarget>
            <View style={{ flexDirection: "row" }}>
              {ON_WEB && onRefresh ? <IconButton icon={RefreshCw} label="Refresh" onPress={onRefresh} /> : null}
              {action ? <TourTarget id="screen.action"><IconButton icon={action.icon} label={action.label} onPress={action.onPress} /></TourTarget> : null}
              {bell ? <TourTarget id="screen.bell"><NotificationBell /></TourTarget> : null}
            </View>
          </View>
        )}
        {back ? <TrailLine line={trail.line} onPress={trail.press} /> : null}
      </View>
      <ScrollView
        ref={scroller}
        keyboardShouldPersistTaps="handled"
        showsVerticalScrollIndicator={false}
        scrollEventThrottle={250}
        onScroll={({ nativeEvent: n }) => {
          offset.current = n.contentOffset.y;
          if (onEndReached && n.layoutMeasurement.height + n.contentOffset.y >= n.contentSize.height - 480) onEndReached();
        }}
        contentContainerStyle={{ paddingHorizontal: GUTTER, paddingBottom: 32 + (footer ? 0 : insets.bottom) }}
        refreshControl={
          onRefresh ? (
            <RefreshControl refreshing={refreshing} onRefresh={onRefresh} colors={[BRAND]} tintColor={BRAND} progressBackgroundColor={colors.elevated} />
          ) : undefined
        }
      >
        {header}
        {back && title ? <TourTarget id="screen.title" style={{ marginTop: 2, marginBottom: 12 }}><Title size={27}>{title}</Title></TourTarget> : null}
        {lead ? <View style={{ marginTop: back ? -4 : 4, marginBottom: 8 }}>{typeof lead === "string" ? <Body tone="secondary" style={{ fontSize: 15 }}>{lead}</Body> : lead}</View> : null}
        {children}
      </ScrollView>
      {footer}
    </View>
    </TrailProvider>
    </ScrollTopContext.Provider>
  );
}

/** A screen's one main button, held at the foot: in from the edges and clear of the phone's own bar (PH-011). */
export function FooterButton(props: { label: string; onPress: () => void; disabled?: boolean; busy?: boolean }) {
  const { colors } = useTheme();
  const insets = useSafeAreaInsets();
  return (
    <View style={{ paddingHorizontal: GUTTER, paddingTop: 12, paddingBottom: 12 + insets.bottom, backgroundColor: colors.bg }}>
      <PrimaryButton {...props} />
    </View>
  );
}

const ScrollTopContext = createContext<() => void>(() => undefined);
/** Scrolls the screen back to the top, e.g. after choosing another page of a list. */
export function useScrollToTop() {
  return useContext(ScrollTopContext);
}

/** The bell: opens Notifications, with a green count badge while anything is unread. */
export function NotificationBell() {
  const { count } = useUnread();
  const label = count > 0 ? `Notifications, ${count} unread` : "Notifications";
  return <IconButton icon={Bell} label={label} onPress={() => router.push("/notifications")} badge={count} />;
}

export function IconButton({ icon: I, label, onPress, badge }: { icon: Icon; label: string; onPress: () => void; badge?: number }) {
  const { colors } = useTheme();
  return (
    <Tap
      accessibilityRole="button"
      accessibilityLabel={label}
      onPress={onPress}
      hitSlop={4}
      to={0.88}
      style={{ width: TOUCH, height: TOUCH, alignItems: "center", justifyContent: "center", borderRadius: TOUCH / 2 }}
      pressedStyle={{ backgroundColor: colors["surface-2"] }}
    >
      <Ring count={badge || 0}><I size={23} color={colors.text} strokeWidth={1.75} /></Ring>
      {badge ? (
        <View style={{ position: "absolute", top: 7, right: 6, minWidth: 18, height: 18, paddingHorizontal: 4, borderRadius: 9, backgroundColor: BRAND, borderWidth: 2, borderColor: colors.bg, alignItems: "center", justifyContent: "center" }}>
          <Text allowFontScaling={false} style={{ color: INK, fontFamily: FONT.bold, fontSize: 10, lineHeight: 13 }}>{badge > 9 ? "9+" : badge}</Text>
        </View>
      ) : null}
    </Tap>
  );
}

// ---------------------------------------------------------------- cards and rows

/** Dark cards stand out by their own shade; light ones keep a hairline edge. */
function cardEdge(colors: ThemeTokens) {
  return colors.bg === "#090909" ? colors.surface : colors.border;
}

/** A quiet rounded card on the tinted page. */
export function Card({ children, style }: { children: ReactNode; style?: StyleProp<ViewStyle> }) {
  const { colors } = useTheme();
  return (
    <View style={[{ backgroundColor: colors.surface, borderRadius: RADIUS, borderWidth: StyleSheet.hairlineWidth, borderColor: cardEdge(colors), overflow: "hidden" }, style]}>
      {children}
    </View>
  );
}

/** Every row in a list, with fragments opened up, so each can have its own card. */
function eachRow(children: ReactNode): ReactNode[] {
  return Children.toArray(children).flatMap((child) =>
    isValidElement<{ children?: ReactNode }>(child) && child.type === Fragment ? eachRow(child.props.children) : [child]);
}

/** A list: each row in its own card, arriving one after another. `plain` leaves the cards out (chats). */
export function Rows({ children, plain }: { children: ReactNode; plain?: boolean }) {
  const { colors } = useTheme();
  return (
    <View style={{ gap: plain ? 0 : GAP }}>
      {eachRow(children).map((child, i) => (
        <RowCard
          key={isValidElement(child) && child.key != null ? child.key : i}
          index={i}
          style={plain ? undefined : { backgroundColor: colors.surface, borderRadius: RADIUS, borderWidth: StyleSheet.hairlineWidth, borderColor: cardEdge(colors), overflow: "hidden" }}
        >
          {/* A row with a divider of its own has it tucked under the card's edge. */}
          <View style={{ marginBottom: -StyleSheet.hairlineWidth }}>{i === 0 ? <TourTarget id="screen.first">{child}</TourTarget> : child}</View>
        </RowCard>
      ))}
    </View>
  );
}

export function Row({
  title,
  meta,
  aside,
  status,
  icon: I,
  onPress,
  accessibilityLabel,
  strong,
  badge,
  metaDanger,
  muted,
  leading,
  asideTone,
  onLongPress,
  asideIcon: AsideIcon,
  tour,
  arrow = true,
}: {
  title: string;
  /** Off for a row that can be pressed but opens nothing. */
  arrow?: boolean;
  meta?: string | null;
  aside?: string | null;
  /** A status word with its colour dot, e.g. { label: "Blocked", tone: "warning" }. */
  status?: { label: string; tone: StatusTone; dot?: string } | null;
  icon?: Icon;
  onPress?: () => void;
  accessibilityLabel?: string;
  /** false: title in the regular weight (calm lists such as activity). */
  strong?: boolean;
  /** A green count pill, e.g. unread messages. */
  badge?: number | null;
  /** Show the meta line as a warning (an overdue date). */
  metaDanger?: boolean;
  /** Not available yet: drawn faded. */
  muted?: boolean;
  /** Something to show instead of the icon tile, e.g. an avatar. */
  leading?: ReactNode;
  /** Money in (green), out (red) or expected (lighter); moves stay neutral (phase 5). */
  asideTone?: MoneyTone;
  /** A second action on press-and-hold, e.g. a chat's pin, archive and mute. */
  onLongPress?: () => void;
  /** What the tutorial calls this row, when its title is someone's own words. */
  tour?: string;
  /** A small faded mark under the aside, e.g. a pinned chat's pin. */
  asideIcon?: Icon;
}) {
  const { colors } = useTheme();
  const node = useTourPart([`tap:${title}`, "row", tour].filter(Boolean).join("\n"), onPress);
  const cardPress = useCardPress();
  // A long side label, or any at large text sizes, goes under the title rather than squeezing it.
  const { fontScale } = useWindowDimensions();
  const below = Boolean(aside) && (fontScale >= 1.25 || (!asideTone && String(aside).length > 10));
  // Money rows carry their direction in the icon too: green in, red out.
  const iconColor = asideTone === "in" || asideTone === "out" ? moneyColor(colors, asideTone) : greenText(colors);
  const body = (
    <>
      {leading ? <View style={{ alignSelf: "flex-start" }}>{leading}</View> : null}
      {I && !leading ? (
        <View style={{ width: 36, height: 36, borderRadius: 11, backgroundColor: colors["surface-2"], alignItems: "center", justifyContent: "center", alignSelf: "flex-start" }}>
          <I size={19} color={iconColor} strokeWidth={1.75} />
        </View>
      ) : null}
      <View style={{ flex: 1, minWidth: 0 }}>
        <Text style={{ color: colors.text, fontFamily: strong === false ? FONT.body : FONT.strong, fontSize: 15, lineHeight: 21 }} numberOfLines={2}>{title}</Text>
        {meta || status ? (
          <View style={{ gap: 6, marginTop: 1 }}>
            {meta ? <Text style={{ color: metaDanger ? colors.danger : colors["text-muted"], fontFamily: metaDanger ? FONT.strong : FONT.body, fontSize: 13, lineHeight: 18 }} numberOfLines={2}>{meta}</Text> : null}
            {status ? <StatusDot label={status.label} tone={status.tone} dot={status.dot} /> : null}
          </View>
        ) : null}
        {below ? (
          <Text style={{ marginTop: 3, color: asideTone && asideTone !== "move" ? moneyColor(colors, asideTone) : colors["text-muted"], fontFamily: asideTone ? FONT.bold : FONT.body, fontSize: asideTone ? 14 : 12 }}>
            {aside}{asideTone === "expected" ? " · Expected" : ""}
          </Text>
        ) : null}
      </View>
      {badge ? (
        <View style={{ minWidth: 24, height: 24, paddingHorizontal: 7, borderRadius: 12, backgroundColor: BRAND, alignItems: "center", justifyContent: "center" }}>
          <Text allowFontScaling={false} style={{ color: INK, fontFamily: FONT.bold, fontSize: 12 }}>{badge}</Text>
        </View>
      ) : null}
      {aside && !below ? (
        asideTone && asideTone !== "move" ? (
          <View style={{ alignItems: "flex-end" }}>
            <Text style={{ color: moneyColor(colors, asideTone), fontFamily: FONT.bold, fontSize: 14 }}>{aside}</Text>
            {asideTone === "expected" ? <Text style={{ color: colors["text-muted"], fontFamily: FONT.body, fontSize: 12 }}>Expected</Text> : null}
          </View>
        ) : (
          <View style={{ alignItems: "flex-end", gap: 4 }}>
            <Text style={{ color: colors["text-muted"], fontFamily: FONT.body, fontSize: 12 }}>{aside}</Text>
            {AsideIcon ? <AsideIcon size={15} color={colors["text-muted"]} strokeWidth={1.75} style={{ opacity: 0.6, transform: [{ rotate: "45deg" }] }} /> : null}
          </View>
        )
      ) : null}
      {onPress && arrow ? <ChevronRight size={18} color={colors["text-muted"]} strokeWidth={1.75} /> : null}
    </>
  );
  const style: ViewStyle = {
    flexDirection: "row",
    alignItems: "center",
    gap: 12,
    paddingVertical: 11,
    paddingHorizontal: 14,
    minHeight: TOUCH + 10,
    borderBottomWidth: cardPress ? 0 : StyleSheet.hairlineWidth,
    borderBottomColor: colors.border,
  };
  if (!onPress) return <View ref={node} collapsable={false} style={[style, muted ? { opacity: 0.5 } : null]} accessible accessibilityLabel={accessibilityLabel || [title, meta].filter(Boolean).join(", ")}>{body}</View>;
  return (
    <Pressable
      ref={node}
      accessibilityRole="button"
      accessibilityLabel={accessibilityLabel || [title, meta, status?.label, aside].filter(Boolean).join(", ")}
      onPress={onPress}
      onLongPress={onLongPress}
      delayLongPress={350}
      onPressIn={() => cardPress?.(true)}
      onPressOut={() => cardPress?.(false)}
      android_ripple={{ color: colors["surface-2"] }}
      style={({ pressed }) => [style, pressed && Platform.OS !== "android" ? { backgroundColor: colors["surface-2"] } : null]}
    >
      {body}
    </Pressable>
  );
}

export type MoneyTone = "in" | "out" | "move" | "expected";

/** Green for money in, red for money out, a quieter grey for expected; the sign goes with it. */
export function moneyColor(colors: ThemeTokens, tone: MoneyTone) {
  if (tone === "in") return colors.success;
  if (tone === "out") return colors.danger;
  return colors["text-muted"];
}

function toneColor(colors: ThemeTokens, tone: StatusTone) {
  if (tone === "neutral") return colors["text-muted"];
  return colors[tone];
}

/**
 * A labelled on/off switch. The whole row toggles, the switch sits on the right, and the off
 * state stays visible in every theme (a muted knob, not one the colour of the card).
 */
export function ToggleRow({ label, value, onChange, disabled, style }: {
  label: string;
  value: boolean;
  onChange: (v: boolean) => void;
  disabled?: boolean;
  style?: StyleProp<ViewStyle>;
}) {
  const { colors } = useTheme();
  const node = useTourPart(`field:${label}`);
  return (
    <Pressable
      ref={node}
      onPress={() => !disabled && onChange(!value)}
      accessibilityRole="switch"
      accessibilityState={{ checked: value, disabled }}
      accessibilityLabel={label}
      style={[{ flexDirection: "row", alignItems: "center", gap: 12, minHeight: 48 }, style]}
    >
      <Text style={{ flex: 1, color: colors.text, fontFamily: FONT.body, fontSize: 14, lineHeight: 20 }}>{label}</Text>
      <Toggle value={value} disabled={disabled} />
    </Pressable>
  );
}

/** A status word with a colour dot. Colour always sits next to the word. */
/** `dot` replaces the tone's colour: Home's task dots share one set of colours. */
export function StatusDot({ label, tone, dot }: { label: string; tone: StatusTone; dot?: string }) {
  const { colors } = useTheme();
  return (
    <View style={{ alignSelf: "flex-start", flexDirection: "row", alignItems: "center", gap: 6, backgroundColor: colors["surface-2"], borderRadius: 8, paddingHorizontal: 9, paddingVertical: 3 }}>
      <View style={{ width: 8, height: 8, borderRadius: 4, backgroundColor: dot || toneColor(colors, tone) }} />
      <Text style={{ color: colors["text-secondary"], fontFamily: FONT.strong, fontSize: 12 }}>{label}</Text>
    </View>
  );
}

export function Tag({ label }: { label: string }) {
  const { colors } = useTheme();
  return (
    <View style={{ alignSelf: "flex-start", backgroundColor: colors["surface-2"], borderRadius: 8, paddingHorizontal: 9, paddingVertical: 3 }}>
      <Text style={{ color: colors["text-secondary"], fontFamily: FONT.strong, fontSize: 12 }}>{label}</Text>
    </View>
  );
}

const SHINE_EVERY_MS = 6000;
const SHINE_SWEEP_MS = 1400;
// Nested bars of the same faint white: where they overlap it is brighter, so the middle glows without a gradient
// (Android draws faint alpha gradients badly).
const SHINE_BARS = [{ width: 70, alpha: 0.07 }, { width: 44, alpha: 0.07 }, { width: 20, alpha: 0.07 }];

/** A soft diagonal shine that sweeps across its card about every 6 seconds. Still when "reduce motion" is on, when the
 * screen isn't in front, and while the app is in the background. It takes no touches and a screen reader skips it. The
 * card clips it to its rounded corners. */
function Shine() {
  const still = useReducedMotion();
  const [width, setWidth] = useState(0);
  const [focused, setFocused] = useState(true);
  const [active, setActive] = useState(AppState.currentState === "active");
  const sweep = useRef(new Animated.Value(0)).current;
  useFocusEffect(useCallback(() => { setFocused(true); return () => setFocused(false); }, []));
  useEffect(() => {
    const sub = AppState.addEventListener("change", (state) => setActive(state === "active"));
    return () => sub.remove();
  }, []);
  const on = !still && focused && active && width > 0;
  useEffect(() => {
    if (!on) return;
    sweep.setValue(0);
    const loop = Animated.loop(Animated.sequence([
      Animated.timing(sweep, { toValue: 1, duration: SHINE_SWEEP_MS, easing: Easing.inOut(Easing.quad), useNativeDriver: true }),
      Animated.delay(SHINE_EVERY_MS - SHINE_SWEEP_MS),
      Animated.timing(sweep, { toValue: 0, duration: 0, useNativeDriver: true }),
    ]));
    loop.start();
    return () => loop.stop();
  }, [on, sweep]);
  const reach = width + 160;
  return (
    <View
      pointerEvents="none"
      accessible={false}
      accessibilityElementsHidden
      importantForAccessibility="no-hide-descendants"
      onLayout={(e) => setWidth(e.nativeEvent.layout.width)}
      style={StyleSheet.absoluteFill}
    >
      {on ? (
        <Animated.View style={{ position: "absolute", top: -60, bottom: -60, left: -80, width: 70, alignItems: "center", justifyContent: "center", transform: [{ translateX: sweep.interpolate({ inputRange: [0, 1], outputRange: [0, reach] }) }, { rotate: "20deg" }] }}>
          {SHINE_BARS.map((bar, i) => (
            <View key={i} style={{ position: "absolute", top: 0, bottom: 0, width: bar.width, backgroundColor: `rgba(255,255,255,${bar.alpha})` }} />
          ))}
        </Animated.View>
      ) : null}
    </View>
  );
}

/** The one green card on a home screen: what to do next. Used only for "Next up", so the shine lives here. */
export function Hero({ overline, title, detail, button, onPress }: { overline: string; title: string; detail?: string | null; button: string; onPress: () => void }) {
  return (
    <Appear>
      <Tap
        accessibilityRole="button"
        accessibilityLabel={[title, detail, button].filter(Boolean).join(". ")}
        onPress={onPress}
        to={0.98}
        style={{ backgroundColor: BRAND, borderRadius: 22, padding: 18, overflow: "hidden" }}
      >
        <Shine />
        <Text style={{ color: INK, fontFamily: FONT.bold, fontSize: 11, letterSpacing: 1.2 }}>{overline.toUpperCase()}</Text>
        <Text style={{ color: INK, fontFamily: FONT.serif, fontSize: 23, lineHeight: 27, marginTop: 8 }}>{title}</Text>
        {detail ? <Text numberOfLines={2} style={{ color: INK, fontFamily: FONT.body, fontSize: 14, lineHeight: 20, marginTop: 6 }}>{detail}</Text> : null}
        <View style={{ alignSelf: "flex-start", marginTop: 16, minHeight: 44, paddingHorizontal: 20, borderRadius: 22, backgroundColor: INK, justifyContent: "center" }}>
          <Text style={{ color: "#F5F5F5", fontFamily: FONT.bold, fontSize: 14 }}>{button}</Text>
        </View>
      </Tap>
    </Appear>
  );
}

// ---------------------------------------------------------------- states

/** Nothing here: one calm line in a card. */
export function Empty({ children, icon: I }: { children: ReactNode; icon?: Icon }) {
  const { colors } = useTheme();
  return (
    <Card>
      <View style={{ flexDirection: "row", alignItems: "center", gap: 12, paddingVertical: 16, paddingHorizontal: 16 }}>
        {I ? <I size={18} color={colors["text-muted"]} strokeWidth={1.75} /> : null}
        <Text style={{ color: colors["text-muted"], fontFamily: FONT.body, fontSize: 14, lineHeight: 20, flexShrink: 1 }}>{children}</Text>
      </View>
    </Card>
  );
}

/** Something failed to load: say so plainly, with a way to try again. */
export function ErrorNote({ message, onRetry }: { message: string; onRetry?: () => void }) {
  const { colors } = useTheme();
  if (message === NO_ACCESS) return <NoAccess />;
  return (
    <Card>
      <View accessibilityRole="alert" style={{ flexDirection: "row", alignItems: "flex-start", gap: 12, padding: 14 }}>
        <View style={{ width: 28, height: 28, borderRadius: 14, alignItems: "center", justifyContent: "center", backgroundColor: `${colors.danger}1F` }}>
          <CircleAlert size={16} color={colors.danger} strokeWidth={2} />
        </View>
        <View style={{ flex: 1, gap: 2, paddingTop: 3 }}>
          <Body tone="danger" style={{ fontSize: 14 }}>{message}</Body>
          {onRetry ? <View style={{ alignItems: "flex-start" }}><LinkButton label="Try again" onPress={onRetry} /></View> : null}
        </View>
      </View>
    </Card>
  );
}

/** Something this person may not open. It never says whether the thing exists (Batch 12.2). */
export function NoAccess() {
  const { colors } = useTheme();
  return (
    <Card>
      <View accessibilityRole="alert" style={{ flexDirection: "row", alignItems: "center", gap: 12, paddingVertical: 14, paddingHorizontal: 14 }}>
        <Lock size={20} color={colors["text-muted"]} />
        <Body style={{ fontSize: 14, flex: 1 }}>{NO_ACCESS}</Body>
      </View>
    </Card>
  );
}

/** Grey placeholder rows while a list loads. */
export function Skeleton({ rows = 3 }: { rows?: number }) {
  const { colors } = useTheme();
  const pulse = useRef(new Animated.Value(0.5)).current;
  const still = useReducedMotion();
  useEffect(() => {
    if (still) return;
    const loop = Animated.loop(
      Animated.sequence([
        Animated.timing(pulse, { toValue: 1, duration: 700, useNativeDriver: true }),
        Animated.timing(pulse, { toValue: 0.5, duration: 700, useNativeDriver: true }),
      ]),
    );
    loop.start();
    return () => loop.stop();
  }, [pulse, still]);
  return (
    <View>
      <Animated.View accessibilityLabel="Loading" accessible style={{ opacity: pulse, gap: GAP }}>
        {Array.from({ length: rows }, (_, i) => (
          <View key={i} style={{ flexDirection: "row", gap: 12, alignItems: "center", padding: 14, borderRadius: RADIUS, backgroundColor: colors.surface }}>
            <View style={{ width: 36, height: 36, borderRadius: 11, backgroundColor: colors["surface-2"] }} />
            <View style={{ flex: 1, gap: 8 }}>
              <View style={{ height: 13, width: `${78 - i * 14}%`, borderRadius: 3, backgroundColor: colors["surface-2"] }} />
              <View style={{ height: 10, width: "40%", borderRadius: 3, backgroundColor: colors["surface-2"] }} />
            </View>
          </View>
        ))}
      </Animated.View>
    </View>
  );
}

// ---------------------------------------------------------------- buttons and fields

export function PrimaryButton({ label, onPress, disabled, busy }: { label: string; onPress: () => void; disabled?: boolean; busy?: boolean }) {
  const { colors } = useTheme();
  const off = Boolean(disabled || busy);
  return (
    <Tap
      accessibilityRole="button"
      accessibilityLabel={label}
      accessibilityState={{ disabled: off, busy: Boolean(busy) }}
      onPress={onPress}
      disabled={off}
      style={{
        backgroundColor: disabled ? colors["surface-2"] : colors.accent,
        opacity: busy ? 0.85 : 1,
        borderRadius: 24,
        minHeight: 48,
        paddingHorizontal: 14,
        alignItems: "center",
        justifyContent: "center",
        borderWidth: disabled ? 1 : 0,
        borderColor: colors.border,
      }}
      pressedStyle={{ opacity: 0.9 }}
    >
      <Text style={{ textAlign: "center", color: disabled ? colors["text-muted"] : colors["accent-text"], fontFamily: FONT.bold, fontSize: 15 }}>{busy ? "Working…" : label}</Text>
    </Tap>
  );
}

/** Outlined, for the second choice beside a primary action. */
export function SecondaryButton({ label, onPress, disabled, danger }: { label: string; onPress: () => void; disabled?: boolean; danger?: boolean }) {
  const { colors } = useTheme();
  return (
    <Tap
      part={label}
      accessibilityRole="button"
      accessibilityState={{ disabled: Boolean(disabled) }}
      onPress={onPress}
      disabled={disabled}
      style={{
        borderRadius: 24,
        minHeight: 48,
        paddingHorizontal: 14,
        alignItems: "center",
        justifyContent: "center",
        borderWidth: 1,
        borderColor: danger ? colors.danger : colors.border,
        opacity: disabled ? 0.5 : 1,
      }}
      pressedStyle={{ backgroundColor: colors["surface-2"] }}
    >
      <Text style={{ textAlign: "center", color: danger ? colors.danger : colors.text, fontFamily: FONT.strong, fontSize: 15 }}>{label}</Text>
    </Tap>
  );
}

/** A lesser action in green words, never underlined. */
export function LinkButton({ label, onPress, danger }: { label: string; onPress: () => void; danger?: boolean }) {
  const { colors } = useTheme();
  return (
    <Tap
      part={label}
      accessibilityRole="button"
      onPress={onPress}
      hitSlop={4}
      style={{ alignSelf: "flex-start", marginVertical: 2, minHeight: 44, paddingHorizontal: 4, borderRadius: 12, justifyContent: "center", alignItems: "center" }}
      pressedStyle={{ backgroundColor: colors["surface-2"] }}
    >
      <Text style={{ color: danger ? colors.danger : greenText(colors), fontFamily: FONT.bold, fontSize: 14 }}>{label}</Text>
    </Tap>
  );
}

/** Kept for screens written before the kit; same as LinkButton. */
export const QuietButton = LinkButton;

export function TextField({ label, error, hint, style, autoFocus, ...input }: TextInputProps & { label: string; error?: string | null; hint?: string }) {
  const { colors } = useTheme();
  const node = useTourPart(`field:${label}`);
  const [focused, setFocused] = useState(false);
  // Every password box has an eye to show what was typed.
  const secret = Boolean(input.secureTextEntry);
  const [shown, setShown] = useState(false);
  // Focus a moment after mounting rather than with autoFocus: inside a sheet that is still
  // sliding in, Android focuses the field but doesn't raise the keyboard.
  const ref = useRef<TextInput>(null);
  useEffect(() => {
    if (!autoFocus || isTourRunning()) return;
    const t = setTimeout(() => ref.current?.focus(), 350);
    return () => clearTimeout(t);
  }, [autoFocus]);
  return (
    <View ref={node} collapsable={false} style={{ marginBottom: 14 }}>
      <Text style={{ color: colors["text-secondary"], fontFamily: FONT.strong, fontSize: 13, marginBottom: 6 }}>{label}</Text>
      <View style={{ justifyContent: "center" }}>
        <TextInput
          ref={ref}
          accessibilityLabel={label}
          placeholderTextColor={colors["text-muted"]}
          selectionColor={colors.accent}
          cursorColor={colors.text}
          {...(secret ? { autoCapitalize: "none" as const, autoCorrect: false } : {})}
          {...input}
          onChangeText={(t) => {
            noteTouch(); // typing is use too: the keyboard's own touches never reach the app
            input.onChangeText?.(t);
          }}
          secureTextEntry={secret && !shown}
          onFocus={(e) => {
            setFocused(true);
            input.onFocus?.(e);
          }}
          onBlur={(e) => {
            setFocused(false);
            input.onBlur?.(e);
          }}
          style={[
            {
              borderWidth: focused ? 2 : 1,
              borderColor: error ? colors.danger : focused ? greenText(colors) : colors.border,
              borderRadius: 16,
              minHeight: 48,
              paddingHorizontal: focused ? 15 : 16,
              paddingVertical: 12,
              fontSize: 15,
              fontFamily: FONT.body,
              color: colors.text,
              backgroundColor: colors.surface,
            },
            secret ? { paddingRight: 52 } : null,
            style,
          ]}
        />
        {secret ? (
          <Pressable accessibilityRole="button" accessibilityLabel={shown ? "Hide password" : "Show password"} onPress={() => setShown((v) => !v)}
            style={{ position: "absolute", right: 2, width: 48, height: 48, alignItems: "center", justifyContent: "center" }}>
            {shown ? <EyeOff size={20} color={colors["text-muted"]} strokeWidth={1.75} /> : <Eye size={20} color={colors["text-muted"]} strokeWidth={1.75} />}
          </Pressable>
        ) : null}
      </View>
      {error ? <Text style={{ color: colors.danger, fontFamily: FONT.body, fontSize: 13, marginTop: 4 }}>{error}</Text> : hint ? <Meta style={{ marginTop: 4 }}>{hint}</Meta> : null}
    </View>
  );
}

type SegmentedProps<T extends string> = { value: T; options: { id: T; label: string }[]; onChange: (v: T) => void; label: string };

/** A small set of choices as one control. When the words wouldn't fit side by side (many choices, or large text) they
 * become a row of chips that scrolls, so no word is broken in half. */
export function Segmented<T extends string>(props: SegmentedProps<T>) {
  const { width, fontScale } = useWindowDimensions();
  const room = (Math.min(width, 640) - GUTTER * 2 - 8) / props.options.length - 8;
  const longest = Math.max(...props.options.flatMap((o) => o.label.split(" ")).map((word) => word.length));
  if (longest * 8.4 * fontScale > room) return <ChipRow {...props} scroll />;
  return <Slider {...props} />;
}

/** The light pill slides to the one you pick. */
function Slider<T extends string>({ value, options, onChange, label }: SegmentedProps<T>) {
  const { colors } = useTheme();
  const node = useTourPart(`field:${label}`);
  const still = useReducedMotion();
  const [width, setWidth] = useState(0);
  const slot = width ? (width - 8) / options.length : 0;
  const at = options.findIndex((o) => o.id === value);
  const x = useRef(new Animated.Value(0)).current;
  const placed = useRef(0);
  useEffect(() => {
    if (!slot || at < 0) return;
    // The first time, and after the control changes width, the pill is simply in place.
    if (still || placed.current !== slot) x.setValue(at * slot);
    else Animated.spring(x, { toValue: at * slot, speed: 22, bounciness: 4, useNativeDriver: true }).start();
    placed.current = slot;
  }, [at, slot, x, still]);
  return (
    <View ref={node} collapsable={false} accessibilityRole="radiogroup" accessibilityLabel={label} onLayout={(e) => setWidth(e.nativeEvent.layout.width)} style={{ flexDirection: "row", padding: 4, borderRadius: 24, backgroundColor: colors["surface-2"] }}>
      {slot && at >= 0 ? <Animated.View style={{ position: "absolute", top: 4, bottom: 4, left: 4, width: slot, borderRadius: 22, backgroundColor: colors.text, transform: [{ translateX: x }] }} /> : null}
      {options.map((o) => {
        const on = o.id === value;
        return (
          <TourPress
            part={o.label}
            key={o.id}
            accessibilityRole="radio"
            accessibilityState={{ checked: on }}
            accessibilityLabel={o.label}
            onPress={() => onChange(o.id)}
            style={{ flex: 1, minHeight: 44, paddingHorizontal: 4, alignItems: "center", justifyContent: "center", borderRadius: 22 }}
          >
            <Text style={{ textAlign: "center", color: on && slot ? colors.bg : colors["text-secondary"], fontFamily: on ? FONT.bold : FONT.strong, fontSize: 14 }}>{o.label}</Text>
          </TourPress>
        );
      })}
    </View>
  );
}

// ---------------------------------------------------------------- sheet

/** A bottom sheet for short forms: a reason, a reply, a new task. `footer` stays in view under a long list. */
export function Sheet({ open, title, onClose, children, footer }: { open: boolean; title: string; onClose: () => void; children: ReactNode; footer?: ReactNode }) {
  const still = useReducedMotion();
  const { colors } = useTheme();
  const insets = useSafeAreaInsets();
  return (
    <Modal visible={open} transparent animationType={still ? "none" : "fade"} onRequestClose={onClose} statusBarTranslucent>
      <TourSheet onClose={onClose}>
      <KeyboardAvoidingView behavior={Platform.OS === "ios" ? "padding" : undefined} style={{ flex: 1, justifyContent: "flex-end" }}>
        <Pressable accessibilityLabel="Close" onPress={onClose} style={[StyleSheet.absoluteFill, { backgroundColor: colors.overlay }]} />
        <Rise
          open={open}
          style={{ backgroundColor: colors.elevated, borderTopLeftRadius: 28, borderTopRightRadius: 28, paddingHorizontal: GUTTER, paddingTop: 8, paddingBottom: 20 + insets.bottom, maxHeight: "88%", ...(ON_WEB ? { width: "100%", maxWidth: 640, alignSelf: "center" as const } : {}) }}
        >
          <View style={{ alignSelf: "center", width: 36, height: 4, borderRadius: 2, backgroundColor: colors.border, marginBottom: 4 }} />
          <View style={{ flexDirection: "row", alignItems: "center", justifyContent: "space-between" }}>
            <View style={{ flexShrink: 1 }}><Title size={21}>{title}</Title></View>
            <IconButton icon={X} label="Close" onPress={onClose} />
          </View>
          <TourScroll keyboardShouldPersistTaps="handled" style={{ marginTop: 8, flexShrink: 1 }}><TourTarget id="sheet">{children}</TourTarget></TourScroll>
          {footer ? <View style={{ paddingTop: 12 }}>{footer}</View> : null}
        </Rise>
      </KeyboardAvoidingView>
      </TourSheet>
    </Modal>
  );
}

// ---------------------------------------------------------------- toasts

/** A toast may carry one action, e.g. "Undo" for 10 seconds after creating something (Batch 8.3). */
export type ToastAction = { label: string; onPress: () => void };
const ToastContext = createContext<(message: string, action?: ToastAction) => void>(() => undefined);

/** Brief confirmations ("Task completed") above the tab bar. */
export function ToastProvider({ children }: { children: ReactNode }) {
  const insets = useSafeAreaInsets();
  const [message, setMessage] = useState<string | null>(null);
  const [action, setAction] = useState<ToastAction | null>(null);
  const opacity = useRef(new Animated.Value(0)).current;
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);

  const show = useCallback(
    (next: string, act?: ToastAction) => {
      if (isPaused()) return; // the Paused screen already says it
      setMessage(next);
      setAction(act ?? null);
      if (timer.current) clearTimeout(timer.current);
      Animated.timing(opacity, { toValue: 1, duration: 160, useNativeDriver: true }).start();
      timer.current = setTimeout(() => {
        Animated.timing(opacity, { toValue: 0, duration: 200, useNativeDriver: true }).start(() => {
          setMessage(null);
          setAction(null);
        });
      }, act ? 10_000 : 3200);
    },
    [opacity],
  );
  useEffect(() => () => {
    if (timer.current) clearTimeout(timer.current);
  }, []);

  return (
    <ToastContext.Provider value={show}>
      {children}
      {/* Always mounted: the fade is driven natively, and starting it before its view exists
          crashed the app ("Animated node ... does not exist") when a toast came during navigation. */}
      <Animated.View
        pointerEvents={action ? "box-none" : "none"}
        accessibilityLiveRegion="polite"
        style={{ position: "absolute", left: 16, right: 16, bottom: insets.bottom + 84, opacity, transform: [{ translateY: opacity.interpolate({ inputRange: [0, 1], outputRange: [16, 0] }) }], alignItems: "center" }}
      >
        {message ? (
          <View style={{ backgroundColor: INK, borderRadius: 24, paddingLeft: 18, paddingRight: action ? 6 : 18, paddingVertical: action ? 4 : 13, maxWidth: 480, borderWidth: 1, borderColor: "#3A3A3A", flexDirection: "row", alignItems: "center", gap: 8 }}>
            <Text style={{ color: "#F5F5F5", fontFamily: FONT.strong, fontSize: 14, flexShrink: 1 }}>{message}</Text>
            {action ? (
              <Pressable accessibilityRole="button" onPress={() => {
                if (timer.current) clearTimeout(timer.current);
                setMessage(null);
                setAction(null);
                opacity.setValue(0);
                action.onPress();
              }} style={{ minHeight: 48, minWidth: 64, paddingHorizontal: 12, alignItems: "center", justifyContent: "center" }}>
                <Text style={{ color: BRAND, fontFamily: FONT.bold, fontSize: 14 }}>{action.label}</Text>
              </Pressable>
            ) : null}
          </View>
        ) : null}
      </Animated.View>
    </ToastContext.Provider>
  );
}

export function useToast() {
  return useContext(ToastContext);
}

/** Memoised styles from the current theme. */
export function useThemedStyles<T extends StyleSheet.NamedStyles<T>>(make: (colors: ThemeTokens) => T) {
  const { colors } = useTheme();
  return useMemo(() => StyleSheet.create(make(colors)), [colors, make]);
}

// ---------------------------------------------------------------- choices, facts and actions

/** Up to this many choices show as buttons; more become a dropdown with search. */
export const MAX_CHIPS = 4;

type ChipOption<T extends string> = { id: T; label: string };

/**
 * One choice from a list. Four or fewer: buttons that wrap onto a second line. Five or more: a
 * dropdown that opens a list with a search box. `sections` keeps a row that switches between
 * sections of a page as buttons in one row that scrolls sideways, however many there are.
 */
export function Chips<T extends string>({ value, options, onChange, label, sections, inlineLabel }: { value: T; options: ChipOption<T>[]; onChange: (v: T) => void; label: string; sections?: boolean; inlineLabel?: boolean }) {
  if (sections) return <ChipRow value={value} options={options} onChange={onChange} label={label} scroll />;
  if (options.length > MAX_CHIPS) return <Dropdown value={value} options={options} onChange={onChange} label={label} inlineLabel={inlineLabel} />;
  return <ChipRow value={value} options={options} onChange={onChange} label={label} />;
}

function ChipRow<T extends string>({ value, options, onChange, label, scroll }: { value: T; options: ChipOption<T>[]; onChange: (v: T) => void; label: string; scroll?: boolean }) {
  const { colors } = useTheme();
  const node = useTourPart(`field:${label}`);
  const chips = options.map((o) => {
    const on = o.id === value;
    return (
      <Tap
        key={o.id}
        part={o.label}
        accessibilityRole="radio"
        accessibilityState={{ checked: on }}
        onPress={() => onChange(o.id)}
        style={{ minHeight: 38, paddingHorizontal: 14, borderRadius: 19, justifyContent: "center", backgroundColor: on ? colors.text : colors["surface-2"] }}
      >
        <Text style={{ color: on ? colors.bg : colors.text, fontFamily: FONT.strong, fontSize: 13 }}>{o.label}</Text>
      </Tap>
    );
  });
  if (!scroll) {
    return (
      <View ref={node} collapsable={false} accessibilityRole="radiogroup" accessibilityLabel={label} style={{ flexDirection: "row", flexWrap: "wrap", gap: 8, paddingVertical: 4 }}>
        {chips}
      </View>
    );
  }
  return (
    <View ref={node} collapsable={false}>
    <ScrollView horizontal showsHorizontalScrollIndicator={false} accessibilityRole="radiogroup" accessibilityLabel={label} contentContainerStyle={{ gap: 8, paddingVertical: 4 }} style={{ marginHorizontal: -GUTTER }}>
      <View style={{ width: GUTTER - 8 }} />
      {chips}
      <View style={{ width: GUTTER - 8 }} />
    </ScrollView>
    </View>
  );
}

/** A long list of choices: a field showing the current one, opening a searchable list. */
export function Dropdown<T extends string>({ value, options, onChange, label, placeholder = "Choose…", inlineLabel }: { value: T; options: ChipOption<T>[]; onChange: (v: T) => void; label: string; placeholder?: string; inlineLabel?: boolean }) {
  const { colors } = useTheme();
  const node = useTourPart(`field:${label}`);
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const chosen = options.find((o) => o.id === value);
  const q = query.trim().toLowerCase();
  const shown = q ? options.filter((o) => o.label.toLowerCase().includes(q)) : options;
  const close = () => {
    setOpen(false);
    setQuery("");
  };
  return (
    <>
      <Pressable
        ref={node}
        accessibilityRole="button"
        accessibilityLabel={`${label}: ${chosen ? chosen.label : "none chosen"}`}
        accessibilityHint="Opens the list to choose from"
        onPress={() => setOpen(true)}
        style={({ pressed }) => ({
          minHeight: 48,
          flexDirection: "row",
          alignItems: "center",
          gap: 10,
          paddingHorizontal: 16,
          borderRadius: 16,
          borderWidth: 1,
          borderColor: colors.border,
          backgroundColor: pressed ? colors["surface-2"] : colors.surface,
        })}
      >
        <Text numberOfLines={1} style={{ flex: 1, fontSize: 15, fontFamily: chosen ? FONT.strong : FONT.body, color: chosen ? colors.text : colors["text-muted"] }}>
          {inlineLabel ? `${label}: ` : ""}
          {chosen ? chosen.label : placeholder}
        </Text>
        <ChevronDown size={20} color={colors["text-secondary"]} />
      </Pressable>
      <Sheet open={open} title={label} onClose={close}>
        <TextField label={`Search ${options.length} options`} value={query} onChangeText={setQuery} placeholder="Type to narrow the list" autoCorrect={false} autoCapitalize="none" />
        <View accessibilityRole="radiogroup" accessibilityLabel={label}>
          {shown.map((o) => {
            const on = o.id === value;
            return (
              <Pressable
                key={o.id}
                accessibilityRole="radio"
                accessibilityState={{ checked: on }}
                onPress={() => {
                  onChange(o.id);
                  close();
                }}
                style={({ pressed }) => ({
                  minHeight: 48,
                  flexDirection: "row",
                  alignItems: "center",
                  gap: 12,
                  paddingHorizontal: 4,
                  borderBottomWidth: StyleSheet.hairlineWidth,
                  borderBottomColor: colors.border,
                  backgroundColor: pressed ? colors["surface-2"] : "transparent",
                })}
              >
                <Text style={{ flex: 1, fontSize: 15, fontFamily: on ? FONT.bold : FONT.body, color: colors.text }}>{o.label}</Text>
                {on ? <Check size={20} color={colors.accent} /> : null}
              </Pressable>
            );
          })}
          {!shown.length ? <Meta style={{ paddingVertical: 16 }}>{`Nothing matches "${query.trim()}".`}</Meta> : null}
        </View>
      </Sheet>
    </>
  );
}

/** A tickable line, e.g. a checklist step. */
/** `done` strikes a ticked line through, for checklist steps only; a chosen person or option stays plain. */
export function CheckRow({ label, checked, onToggle, disabled, meta, done = false }: { label: string; checked: boolean; onToggle: () => void; disabled?: boolean; meta?: string | null; done?: boolean }) {
  const { colors } = useTheme();
  const node = useTourPart(`field:${label}`, disabled ? null : onToggle);
  return (
    <Pressable
      ref={node}
      accessibilityRole="checkbox"
      accessibilityState={{ checked, disabled: Boolean(disabled) }}
      accessibilityLabel={label}
      onPress={onToggle}
      disabled={disabled}
      style={{ flexDirection: "row", alignItems: "center", gap: 12, paddingVertical: 12, paddingHorizontal: 16, minHeight: TOUCH + 4, borderBottomWidth: StyleSheet.hairlineWidth, borderBottomColor: colors.border, opacity: disabled ? 0.55 : 1 }}
    >
      <Pop on={checked} style={{ width: 24, height: 24, borderRadius: 8, borderWidth: 2, borderColor: checked ? colors.accent : colors["text-muted"], backgroundColor: checked ? colors.accent : "transparent", alignItems: "center", justifyContent: "center", opacity: disabled ? 0.5 : 1 }}>
        {checked ? <Check size={16} color={colors["accent-text"]} strokeWidth={3} /> : null}
      </Pop>
      <View style={{ flex: 1 }}>
        <Text style={{ color: checked && done ? colors["text-muted"] : colors.text, fontFamily: FONT.body, fontSize: 15, lineHeight: 21, textDecorationLine: checked && done ? "line-through" : "none" }}>{label}</Text>
        {meta ? <Meta>{meta}</Meta> : null}
      </View>
    </Pressable>
  );
}

/** Label and value pairs in a card. Empty values are left out. */
export function Facts({ items }: { items: [string, ReactNode | null | undefined][] }) {
  const { colors } = useTheme();
  const stacked = useWindowDimensions().fontScale >= 1.25;
  const shown = items.filter(([, v]) => v !== null && v !== undefined && v !== "");
  if (!shown.length) return null;
  return (
    <Card>
      {shown.map(([k, v], i) => (
        <View key={k} style={{ flexDirection: stacked ? "column" : "row", gap: stacked ? 2 : 12, paddingTop: i ? 8 : 14, paddingBottom: i < shown.length - 1 ? 8 : 14, paddingHorizontal: 16 }}>
          <Text style={{ width: stacked ? undefined : 104, color: colors["text-muted"], fontFamily: FONT.body, fontSize: 14 }}>{k}</Text>
          {typeof v === "string" ? <Text style={{ flex: stacked ? undefined : 1, textAlign: stacked ? "left" : "right", color: colors.text, fontFamily: FONT.bold, fontSize: 14 }}>{v}</Text> : <View style={{ flex: stacked ? undefined : 1 }}>{v}</View>}
        </View>
      ))}
    </Card>
  );
}

/** `key` tells apart two actions that read the same; the label is used when there's none. */
export type SheetAction = { label: string; onPress: () => void; destructive?: boolean; hint?: string; icon?: ComponentType<LucideProps>; key?: string };

/** How long a sheet takes to fade away, with a little margin. */
const SHEET_CLOSE_MS = 320;

/**
 * A short list of actions in a bottom sheet: a thin line between each option, no box around them. Anything destructive comes last, after a little space.
 */
/** `note`: what to know before choosing, in full, where the row had to cut it short. */
export function ActionSheet({ open, title, note, actions, onClose }: { open: boolean; title: string; note?: string[]; actions: SheetAction[]; onClose: () => void }) {
  const { colors } = useTheme();
  const groups = [actions.filter((a) => !a.destructive), actions.filter((a) => a.destructive)].filter((g) => g.length);
  return (
    <Sheet open={open} title={title} onClose={onClose}>
      <View style={{ gap: 12, paddingBottom: 4 }}>
        {note?.length ? <View style={{ gap: 4 }}>{note.map((line) => <Meta key={line}>{line}</Meta>)}</View> : null}
        {groups.map((group, gi) => (
          <View key={gi} style={{ borderTopWidth: gi ? 1 : 0, borderTopColor: colors.border }}>
            {group.map((a, i) => {
              const Icon = a.icon;
              const tint = a.destructive ? colors.danger : colors.text;
              return (
                <TourPress
                  part={a.label}
                  key={a.key || a.label}
                  accessibilityRole="button"
                  accessibilityHint={a.hint}
                  onPress={() => {
                    onClose();
                    // Run the action once this sheet has slid away. An action that opens another
                    // sheet straight away gets no keyboard on Android while this one is closing.
                    setTimeout(a.onPress, SHEET_CLOSE_MS);
                  }}
                  style={({ pressed }) => ({
                    minHeight: 56, flexDirection: "row", alignItems: "center", gap: 14, paddingHorizontal: 4, paddingVertical: 10,
                    backgroundColor: pressed ? colors["surface-2"] : "transparent",
                    borderTopWidth: i ? 1 : 0, borderTopColor: colors.border,
                  })}
                >
                  {Icon ? (
                    <View style={{ width: 34, height: 34, borderRadius: 10, alignItems: "center", justifyContent: "center",
                      backgroundColor: a.destructive ? `${colors.danger}14` : colors["surface-2"] }}>
                      <Icon size={18} color={tint} />
                    </View>
                  ) : null}
                  <View style={{ flex: 1 }}>
                    <Text style={{ color: tint, fontFamily: FONT.strong, fontSize: 15 }}>{a.label}</Text>
                    {a.hint ? <Meta style={{ fontSize: 12, lineHeight: 16 }}>{a.hint}</Meta> : null}
                  </View>
                </TourPress>
              );
            })}
          </View>
        ))}
      </View>
    </Sheet>
  );
}

/** Shown above anything coming from the phone's offline copy (Batch 13.4). Nothing can be changed offline. */
export function OfflineNote({ at }: { at: string | null | undefined }) {
  const { colors } = useTheme();
  if (!at) return null;
  const time = new Date(at).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" });
  return (
    <View accessibilityRole="alert" style={{ marginTop: 12, paddingVertical: 10, paddingHorizontal: 14, borderRadius: 10, backgroundColor: colors["surface-2"] }}>
      <Body style={{ fontSize: 13 }}>{`Offline · updated ${time}`}</Body>
      <Meta>Messages you send wait until you're back online.</Meta>
    </View>
  );
}
