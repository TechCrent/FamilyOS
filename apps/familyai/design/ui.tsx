import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ComponentType, type ReactNode } from "react";
import {
  Animated,
  Easing,
  Image,
  KeyboardAvoidingView,
  Modal,
  PanResponder,
  Platform,
  Pressable,
  RefreshControl,
  ScrollView,
  StyleSheet,
  Switch,
  Text,
  TextInput,
  View,
  type StyleProp,
  type TextInputProps,
  type TextStyle,
  type ViewStyle,
} from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import { router } from "expo-router";
import { ArrowLeft, Bell, Check, ChevronDown, ChevronRight, CircleAlert, Eye, EyeOff, Lock, X, type LucideProps } from "lucide-react-native";
import { NO_ACCESS } from "@/lib/api";
import { useTheme } from "./theme";
import { FONT } from "./fonts";
import type { ThemeTokens } from "./tokens";
import type { StatusTone } from "@/lib/format";
import { useUnread } from "@/lib/unread";
import { Glow, Pop, Press, tick } from "./anim";
import { useReducedMotion } from "./motion";
import { useInPane } from "./pane";
import { isTourRunning, TourPress, TourScroll, TourSheet, TourTarget, useTourPart, useTourScroller } from "./Tour";

/**
 * The family app's kit, matching the console's identity (black, white, grey, green):
 * a serif for titles only, lists in quiet rounded cards on a slightly tinted page,
 * one green primary action. Colours come only from theme tokens.
 */
export const SERIF = FONT.serif;
export type Icon = ComponentType<LucideProps>;

/** Minimum touch target, in dp (Material: 48dp, 8dp apart). */
const TOUCH = 48;
/** Side margin for every screen. */
export const GUTTER = 20;
const RADIUS = 24; // Gemini-like rounded groups
/** The brand's black, used for the mark and the at-a-glance card on every theme. */
export const INK = "#141414";
export const BRAND = "#52B788";

/** FamilyAI's logo: the open green ring with the spark. assets/brand holds the original and the icons. */
const LOGO = require("../assets/brand/logo-mark.png");
const LOGO_RATIO = 255 / 301; // width / height of logo-mark.png

export function Mark({ size = 28 }: { size?: number }) {
  return (
    <Image source={LOGO} accessibilityIgnoresInvertColors accessibilityElementsHidden importantForAccessibility="no"
      style={{ height: size, width: size * LOGO_RATIO }} resizeMode="contain" />
  );
}

/** The logo beside the name. */
export function Wordmark({ size = 23 }: { size?: number }) {
  const { colors } = useTheme();
  return (
    <View accessible accessibilityRole="header" accessibilityLabel="FamilyAI" style={{ flexDirection: "row", alignItems: "center" }}>
      <Mark size={size * 1.12} />
      <Text allowFontScaling={false} style={{ color: colors.text, fontFamily: FONT.serif, fontSize: size, lineHeight: size * 1.3, letterSpacing: -0.4, marginLeft: size * 0.3 }}>FamilyAI</Text>
    </View>
  );
}

// ---------------------------------------------------------------- text

export function Title({ children, size = 30, color }: { children: ReactNode; size?: number; color?: string }) {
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
  return <Text numberOfLines={lines} style={[{ color, fontFamily: FONT.body, fontSize: 16, lineHeight: 23 }, style]}>{children}</Text>;
}

export function Meta({ children, style }: { children: ReactNode; style?: StyleProp<TextStyle> }) {
  const { colors } = useTheme();
  return <Text style={[{ color: colors["text-muted"], fontFamily: FONT.body, fontSize: 14, lineHeight: 19 }, style]}>{children}</Text>;
}

/** A section's heading above its card, with an optional count and link. */
export function SectionHead({ title, aside, action }: { title: string; aside?: ReactNode; action?: { label: string; onPress: () => void } }) {
  const { colors } = useTheme();
  return (
    <View style={{ flexDirection: "row", justifyContent: "space-between", alignItems: "center", marginTop: 24, marginBottom: 6, minHeight: 32, paddingHorizontal: 16 }}>
      <View style={{ flexDirection: "row", alignItems: "center", gap: 8, flexShrink: 1 }}>
        <Text accessibilityRole="header" style={{ color: colors["text-muted"], fontFamily: FONT.strong, fontSize: 15 }}>{title}</Text>
        {typeof aside === "string" || typeof aside === "number" ? <Count value={aside} /> : aside}
      </View>
      {action ? <LinkButton label={action.label} onPress={action.onPress} /> : null}
    </View>
  );
}

/** A small count pill beside a heading. */
function Count({ value }: { value: string | number }) {
  const { colors } = useTheme();
  return (
    <View style={{ minWidth: 22, paddingHorizontal: 7, height: 22, borderRadius: 11, backgroundColor: colors["surface-2"], alignItems: "center", justifyContent: "center" }}>
      <Text style={{ color: colors["text-secondary"], fontFamily: FONT.bold, fontSize: 12 }}>{value}</Text>
    </View>
  );
}

// ---------------------------------------------------------------- screens

/**
 * A tab or record screen. Tab screens put the serif title and the bell on one compact row;
 * record screens (back) put the back arrow and bell above the title. Pulls to refresh
 * when given onRefresh. `header` replaces the title row entirely (Home's greeting).
 */
export function Screen({
  title,
  lead,
  back,
  bell = false, // FamilyAI has no notifications screen
  header,
  action,
  pin,
  onRefresh,
  refreshing = false,
  children,
  footer,
  onEndReached,
  anchor,
  actions,
  glow,
  menu,
}: {
  /** The icon left of the title that opens the side panel, with a count of what's waiting. */
  menu?: { icon: Icon; label: string; onPress: () => void; badge?: number };
  /** Home's green light from the bottom: how bright (0 to 1), and whether it breathes. */
  glow?: { level: number; alive: boolean; touch?: number };
  /** A chat: scrolls so this point is at the top (the newest question), again whenever `key` changes. */
  anchor?: { y: number; key: string } | null;
  /** Icons in the top bar of a tab screen, when there are several. */
  actions?: { icon: Icon; label: string; onPress: () => void; badge?: number; spin?: boolean }[];
  title?: string;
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
  const anchorY = anchor?.y;
  const anchorKey = anchor?.key;
  useEffect(() => {
    if (anchorY === undefined) return;
    const t = setTimeout(() => scroller.current?.scrollTo({ y: Math.max(0, anchorY - 8), animated: true }), 80);
    return () => clearTimeout(t);
  }, [anchorY, anchorKey]);
  const goBack = () => (router.canGoBack() ? router.back() : router.replace("/"));
  return (
    <ScrollTopContext.Provider value={toTop}>
    <View style={{ flex: 1, backgroundColor: colors.bg }}>
      {glow ? <Glow level={glow.level} alive={glow.alive} touch={glow.touch} /> : null}
      <View style={{ paddingTop: insets.top + 4, backgroundColor: colors.bg }}>
        {back ? (
          <View style={{ flexDirection: "row", alignItems: "center", paddingHorizontal: 8, minHeight: 60 }}>
            {inPane ? <View style={{ width: TOUCH }} /> : <IconButton icon={ArrowLeft} label="Back" onPress={goBack} />}
            <Text accessibilityRole="header" numberOfLines={1}
              style={{ flex: 1, textAlign: "center", color: colors.text, fontFamily: FONT.strong, fontSize: 20, marginHorizontal: 4 }}>
              {title}
            </Text>
            <View style={{ flexDirection: "row", minWidth: TOUCH, justifyContent: "flex-end" }}>
              {pin ? <IconButton icon={pin.icon} label={pin.label} onPress={pin.onPress} /> : null}
              {action ? <IconButton icon={action.icon} label={action.label} onPress={action.onPress} /> : null}
              {bell ? <NotificationBell /> : null}
            </View>
          </View>
        ) : header ? null : (
          <View style={{ flexDirection: "row", alignItems: "center", justifyContent: "space-between", paddingLeft: menu ? 8 : GUTTER, paddingRight: 8, minHeight: 60 }}>
            {menu ? <TourTarget id="chat.menu" press={menu.onPress}><IconButton icon={menu.icon} label={menu.label} badge={menu.badge} onPress={menu.onPress} /></TourTarget> : null}
            <View style={{ flex: 1, marginLeft: menu ? 6 : 0 }}>{title === "FamilyAI" ? <Wordmark /> : title ? <Title size={actions ? 23 : 30}>{title}</Title> : null}</View>
            <View style={{ flexDirection: "row" }}>
              {actions?.map((a) => <Pop key={a.label.replace(/ \(\d+\)$/, "")}><IconButton icon={a.icon} label={a.label} onPress={a.onPress} badge={a.badge} spin={a.spin} /></Pop>)}
              {action ? <IconButton icon={action.icon} label={action.label} onPress={action.onPress} /> : null}
              {bell ? <NotificationBell /> : null}
            </View>
          </View>
        )}
      </View>
      <ScrollView
        ref={scroller}
        keyboardShouldPersistTaps="handled"
        showsVerticalScrollIndicator={false}
        scrollEventThrottle={onEndReached ? 250 : undefined}
        onScroll={onEndReached ? ({ nativeEvent: n }) => {
          if (n.layoutMeasurement.height + n.contentOffset.y >= n.contentSize.height - 480) onEndReached();
        } : undefined}
        contentContainerStyle={{ paddingHorizontal: back ? 16 : GUTTER, paddingBottom: 32 + (footer ? 0 : insets.bottom), flexGrow: 1 }}
        refreshControl={
          onRefresh ? (
            <RefreshControl refreshing={refreshing} onRefresh={onRefresh} colors={[BRAND]} tintColor={BRAND} progressBackgroundColor={colors.elevated} />
          ) : undefined
        }
      >
        {header}
        {lead ? <View style={{ marginTop: 4, marginBottom: 14, paddingHorizontal: back ? 14 : 0 }}>{typeof lead === "string" ? <Body tone="muted" style={{ fontSize: 15, lineHeight: 21 }}>{lead}</Body> : lead}</View> : null}
        {children}
      </ScrollView>
      {footer}
    </View>
    </ScrollTopContext.Provider>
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

export function IconButton({ icon: I, label, onPress, badge, spin }: { icon: Icon; label: string; onPress: () => void; badge?: number; spin?: boolean }) {
  const { colors } = useTheme();
  const still = useReducedMotion();
  const turn = useRef(new Animated.Value(0)).current;
  const turnTo = (v: number) => { if (spin && !still) Animated.spring(turn, { toValue: v, speed: 10, bounciness: 8, useNativeDriver: true }).start(); };
  return (
    <Press scale={0.84}
      accessibilityRole="button"
      accessibilityLabel={label}
      onPress={onPress}
      onPressIn={() => turnTo(1)}
      onPressOut={() => turnTo(0)}
      hitSlop={4}
      style={({ pressed }) => ({ width: TOUCH, height: TOUCH, alignItems: "center", justifyContent: "center", borderRadius: TOUCH / 2, backgroundColor: pressed ? colors["surface-2"] : "transparent" })}
    >
      <Animated.View style={{ transform: [{ rotate: turn.interpolate({ inputRange: [0, 1], outputRange: ["0deg", "75deg"] }) }] }}>
        <I size={23} color={colors.text} strokeWidth={1.75} />
      </Animated.View>
      {badge ? (
        <View style={{ position: "absolute", top: 7, right: 6, minWidth: 18, height: 18, paddingHorizontal: 4, borderRadius: 9, backgroundColor: BRAND, borderWidth: 2, borderColor: colors.bg, alignItems: "center", justifyContent: "center" }}>
          <Text allowFontScaling={false} style={{ color: INK, fontFamily: FONT.bold, fontSize: 10, lineHeight: 12 }}>{badge > 9 ? "9+" : badge}</Text>
        </View>
      ) : null}
    </Press>
  );
}

// ---------------------------------------------------------------- cards and rows

/** A quiet rounded card on the tinted page. */
export function Card({ children, style }: { children: ReactNode; style?: StyleProp<ViewStyle> }) {
  const { colors } = useTheme();
  return (
    <View style={[{ backgroundColor: colors.surface, borderRadius: RADIUS, overflow: "hidden" }, style]}>
      {children}
    </View>
  );
}

const GroupContext = createContext(false);

/** Gemini's settings card: rounded, filled, with a thin line between the things in it. Text in it gets padding. */
export function Group({ children, style }: { children: ReactNode; style?: StyleProp<ViewStyle> }) {
  const { colors } = useTheme();
  const items = (Array.isArray(children) ? children.flat(3) : [children]).filter((c) => c !== null && c !== undefined && c !== false && c !== "");
  return (
    <GroupContext.Provider value>
      <Card style={style}>
        {items.map((c, i) => (
          <View key={i} style={i ? { borderTopWidth: StyleSheet.hairlineWidth, borderTopColor: colors.border, marginHorizontal: 0 } : null}>{c}</View>
        ))}
      </Card>
    </GroupContext.Provider>
  );
}

/** A paragraph or control inside a Group, with the group's padding. */
export function GroupItem({ children, style }: { children: ReactNode; style?: StyleProp<ViewStyle> }) {
  return <View style={[{ paddingHorizontal: 18, paddingVertical: 14, gap: 10 }, style]}>{children}</View>;
}

/** A list of rows in one card. The last row's divider is tucked under the card's edge. */
export function Rows({ children }: { children: ReactNode }) {
  return (
    <Card>
      <View style={{ marginBottom: -StyleSheet.hairlineWidth }}>{children}</View>
    </Card>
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
  danger,
}: {
  /** A destructive choice in a settings group: the title in red. */
  danger?: boolean;
  title: string;
  meta?: string | null;
  aside?: string | null;
  /** A status word with its colour dot, e.g. { label: "Blocked", tone: "warning" }. */
  status?: { label: string; tone: StatusTone } | null;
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
  /** A small faded mark under the aside, e.g. a pinned chat's pin. */
  asideIcon?: Icon;
}) {
  const { colors } = useTheme();
  const node = useTourPart(`tap:${title}\nrow`, onPress);
  const body = (
    <>
      {leading ? <View style={{ alignSelf: "flex-start" }}>{leading}</View> : null}
      {I && !leading ? (
        <View style={{ width: 28, alignItems: "center", justifyContent: "center" }}>
          <I size={22} color={danger ? colors.danger : colors.text} strokeWidth={1.6} />
        </View>
      ) : null}
      <View style={{ flex: 1, minWidth: 0 }}>
        <Text style={{ color: danger ? colors.danger : colors.text, fontFamily: strong === false ? FONT.body : FONT.strong, fontSize: 16.5, lineHeight: 22 }} numberOfLines={2}>{title}</Text>
        {meta || status ? (
          // The status sits on the meta line, so rows stay compact.
          <View style={{ flexDirection: "row", flexWrap: "wrap", alignItems: "center", columnGap: 10, rowGap: 2, marginTop: 3 }}>
            {meta ? <Text style={{ color: metaDanger ? colors.danger : colors["text-muted"], fontFamily: metaDanger ? FONT.strong : FONT.body, fontSize: 14, lineHeight: 19, flexShrink: 1 }} numberOfLines={2}>{meta}</Text> : null}
            {status ? <StatusDot label={status.label} tone={status.tone} /> : null}
          </View>
        ) : null}
      </View>
      {badge ? (
        <View style={{ minWidth: 24, height: 24, paddingHorizontal: 7, borderRadius: 12, backgroundColor: BRAND, alignItems: "center", justifyContent: "center" }}>
          <Text allowFontScaling={false} style={{ color: INK, fontFamily: FONT.bold, fontSize: 12 }}>{badge}</Text>
        </View>
      ) : null}
      {aside ? (
        asideTone && asideTone !== "move" ? (
          <View style={{ alignItems: "flex-end" }}>
            <Text style={{ color: moneyColor(colors, asideTone), fontFamily: FONT.strong, fontSize: 14 }}>{aside}</Text>
            {asideTone === "expected" ? <Text style={{ color: colors["text-muted"], fontFamily: FONT.body, fontSize: 12 }}>Expected</Text> : null}
          </View>
        ) : (
          <View style={{ alignItems: "flex-end", gap: 4 }}>
            <Text style={{ color: colors["text-muted"], fontFamily: FONT.body, fontSize: 13 }}>{aside}</Text>
            {AsideIcon ? <AsideIcon size={15} color={colors["text-muted"]} strokeWidth={1.75} style={{ opacity: 0.6, transform: [{ rotate: "45deg" }] }} /> : null}
          </View>
        )
      ) : null}
      {onPress ? <ChevronRight size={18} color={colors["text-muted"]} strokeWidth={1.75} /> : null}
    </>
  );
  const style: ViewStyle = {
    flexDirection: "row",
    alignItems: "center",
    gap: 16,
    paddingVertical: 15,
    paddingHorizontal: 18,
    minHeight: TOUCH + 14,
    borderBottomWidth: StyleSheet.hairlineWidth,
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
export function ToggleRow({ label, value, onChange, disabled, style, meta, leading, trailing }: {
  /** A picture before the name, e.g. an app's icon. */
  leading?: ReactNode;
  /** In place of the switch, e.g. a lock on one that can't be turned on. */
  trailing?: ReactNode;
  /** The explanation under the name, inside the row (Gemini). */
  meta?: ReactNode;
  label: string;
  value: boolean;
  onChange: (v: boolean) => void;
  disabled?: boolean;
  style?: StyleProp<ViewStyle>;
}) {
  const { colors } = useTheme();
  const node = useTourPart(`field:${label}`);
  const grouped = useContext(GroupContext);
  const flip = (v: boolean) => {
    tick();
    onChange(v);
  };
  return (
    <Pressable
      ref={node}
      onPress={() => !disabled && flip(!value)}
      accessibilityRole="switch"
      accessibilityState={{ checked: value, disabled }}
      accessibilityLabel={label}
      style={[{ flexDirection: "row", alignItems: "center", gap: 14, minHeight: 48 }, grouped ? { paddingHorizontal: 18, paddingVertical: 14 } : null, disabled ? { opacity: 0.45 } : null, style]}
    >
      {leading}
      <View style={{ flex: 1 }}>
        <Text style={{ color: colors.text, fontFamily: FONT.strong, fontSize: 16.5, lineHeight: 22 }}>{label}</Text>
        {meta ? <Text style={{ color: colors["text-muted"], fontFamily: FONT.body, fontSize: 14, lineHeight: 19, marginTop: 3 }}>{meta}</Text> : null}
      </View>
      {trailing ?? <Switch
        value={value}
        onValueChange={flip}
        disabled={disabled}
        importantForAccessibility="no"
        trackColor={{ true: colors.accent, false: colors.border }}
        thumbColor={value ? "#FFFFFF" : colors["text-muted"]}
      />}
    </Pressable>
  );
}

/** A status word with a colour dot. Colour always sits next to the word. */
export function StatusDot({ label, tone }: { label: string; tone: StatusTone }) {
  const { colors } = useTheme();
  return (
    <View style={{ flexDirection: "row", alignItems: "center", gap: 6 }}>
      <View style={{ width: 8, height: 8, borderRadius: 4, backgroundColor: toneColor(colors, tone) }} />
      <Text style={{ color: colors["text-secondary"], fontFamily: FONT.strong, fontSize: 13 }}>{label}</Text>
    </View>
  );
}

export function Tag({ label }: { label: string }) {
  const { colors } = useTheme();
  return (
    <View style={{ alignSelf: "flex-start", borderWidth: 1, borderColor: colors.border, borderRadius: 4, paddingHorizontal: 8, paddingVertical: 2 }}>
      <Text style={{ color: colors["text-secondary"], fontFamily: FONT.strong, fontSize: 13 }}>{label}</Text>
    </View>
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
        <Text style={{ color: colors["text-muted"], fontFamily: FONT.body, fontSize: 15, lineHeight: 21, flexShrink: 1 }}>{children}</Text>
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
          <Body tone="danger" style={{ fontSize: 15 }}>{message}</Body>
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
        <Body style={{ fontSize: 15, flex: 1 }}>{NO_ACCESS}</Body>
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
    <Card>
      <Animated.View accessibilityLabel="Loading" accessible style={{ opacity: pulse }}>
        {Array.from({ length: rows }, (_, i) => (
          <View key={i} style={{ flexDirection: "row", gap: 12, alignItems: "center", paddingVertical: 14, paddingHorizontal: 16, borderBottomWidth: i < rows - 1 ? StyleSheet.hairlineWidth : 0, borderBottomColor: colors.border }}>
            <View style={{ width: 36, height: 36, borderRadius: 10, backgroundColor: colors["surface-2"] }} />
            <View style={{ flex: 1, gap: 8 }}>
              <View style={{ height: 13, width: `${78 - i * 14}%`, borderRadius: 3, backgroundColor: colors["surface-2"] }} />
              <View style={{ height: 10, width: "40%", borderRadius: 3, backgroundColor: colors["surface-2"] }} />
            </View>
          </View>
        ))}
      </Animated.View>
    </Card>
  );
}

// ---------------------------------------------------------------- buttons and fields

export function PrimaryButton({ label, onPress, disabled, busy }: { label: string; onPress: () => void; disabled?: boolean; busy?: boolean }) {
  const { colors } = useTheme();
  const off = Boolean(disabled || busy);
  return (
    <Press scale={0.97}
      accessibilityRole="button"
      accessibilityLabel={label}
      accessibilityState={{ disabled: off, busy: Boolean(busy) }}
      onPress={onPress}
      disabled={off}
      style={({ pressed }) => ({
        backgroundColor: disabled ? colors["surface-2"] : colors.accent,
        opacity: pressed || busy ? 0.85 : 1,
        borderRadius: 26,
        minHeight: 52,
        paddingHorizontal: 18,
        alignItems: "center",
        justifyContent: "center",
        borderWidth: disabled ? 1 : 0,
        borderColor: colors.border,
      })}
    >
      <Text style={{ color: disabled ? colors["text-muted"] : colors["accent-text"], fontFamily: FONT.bold, fontSize: 16 }}>{busy ? "Working…" : label}</Text>
    </Press>
  );
}

/** Outlined, for the second choice beside a primary action. */
export function SecondaryButton({ label, onPress, disabled, danger }: { label: string; onPress: () => void; disabled?: boolean; danger?: boolean }) {
  const { colors } = useTheme();
  return (
    <Press scale={0.97}
      part={label}
      accessibilityRole="button"
      accessibilityState={{ disabled: Boolean(disabled) }}
      onPress={onPress}
      disabled={disabled}
      style={({ pressed }) => ({
        borderRadius: 26,
        minHeight: 52,
        paddingHorizontal: 18,
        alignItems: "center",
        justifyContent: "center",
        borderWidth: danger ? 1 : 0,
        borderColor: danger ? `${colors.danger}88` : "transparent",
        backgroundColor: pressed ? colors.border : colors["surface-2"],
        opacity: disabled ? 0.5 : 1,
      })}
    >
      <Text style={{ color: danger ? colors.danger : colors.text, fontFamily: FONT.strong, fontSize: 16 }}>{label}</Text>
    </Press>
  );
}

/** A small outlined button for a lesser action. */
export function LinkButton({ label, onPress, danger }: { label: string; onPress: () => void; danger?: boolean }) {
  const { colors } = useTheme();
  return (
    <Press scale={0.95}
      part={label}
      accessibilityRole="button"
      onPress={onPress}
      hitSlop={4}
      style={({ pressed }) => ({
        alignSelf: "flex-start",
        marginVertical: 6,
        minHeight: 44,
        paddingHorizontal: 18,
        borderRadius: 22,
        backgroundColor: pressed ? colors.border : danger ? "transparent" : colors["surface-2"],
        justifyContent: "center",
        alignItems: "center",
      })}
    >
      <Text style={{ color: danger ? colors.danger : colors.text, fontFamily: FONT.strong, fontSize: 15 }}>{label}</Text>
    </Press>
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
    <View ref={node} collapsable={false} style={{ marginBottom: 16 }}>
      <Text style={{ color: colors["text-secondary"], fontFamily: FONT.strong, fontSize: 14, marginBottom: 6 }}>{label}</Text>
      <View style={{ justifyContent: "center" }}>
        <TextInput
          ref={ref}
          accessibilityLabel={label}
          placeholderTextColor={colors["text-muted"]}
          selectionColor={colors.accent}
          cursorColor={colors.text}
          {...(secret ? { autoCapitalize: "none" as const, autoCorrect: false } : {})}
          {...input}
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
              borderWidth: focused || error ? 2 : 0,
              borderColor: error ? colors.danger : focused ? colors.accent : "transparent",
              borderRadius: 18,
              minHeight: 52,
              paddingHorizontal: focused || error ? 14 : 16,
              paddingVertical: 12,
              fontSize: 16,
              fontFamily: FONT.body,
              color: colors.text,
              backgroundColor: colors["surface-2"],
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
      {error ? <Text style={{ color: colors.danger, fontFamily: FONT.body, fontSize: 14, marginTop: 4 }}>{error}</Text> : hint ? <Meta style={{ marginTop: 4 }}>{hint}</Meta> : null}
    </View>
  );
}

/** A small set of choices as one segmented control. */
export function Segmented<T extends string>({ value, options, onChange, label }: { value: T; options: { id: T; label: string }[]; onChange: (v: T) => void; label: string }) {
  const { colors } = useTheme();
  const node = useTourPart(`field:${label}`);
  const still = useReducedMotion();
  const [width, setWidth] = useState(0);
  const at = Math.max(0, options.findIndex((o) => o.id === value));
  const slot = width ? (width - 8 - 4 * (options.length - 1)) / options.length : 0;
  const x = useRef(new Animated.Value(0)).current;
  const placed = useRef(false);
  // The green pill slides to the choice; the first time it's simply there.
  useEffect(() => {
    if (!slot) return;
    const to = at * (slot + 4);
    if (!placed.current || still) x.setValue(to);
    else Animated.spring(x, { toValue: to, speed: 18, bounciness: 7, useNativeDriver: true }).start();
    placed.current = true;
  }, [at, slot, still, x]);
  return (
    <View ref={node} collapsable={false} accessibilityRole="radiogroup" accessibilityLabel={label} onLayout={(e) => setWidth(e.nativeEvent.layout.width)} style={{ flexDirection: "row", padding: 4, gap: 4, borderRadius: 26, backgroundColor: colors["surface-2"] }}>
      {slot ? (
        <Animated.View pointerEvents="none" style={{ position: "absolute", left: 4, top: 4, bottom: 4, width: slot, borderRadius: 22,
          backgroundColor: `${colors.accent}40`, borderWidth: 1, borderColor: `${colors.accent}80`, transform: [{ translateX: x }] }} />
      ) : null}
      {options.map((o) => {
        const on = o.id === value;
        return (
          <TourPress
            part={o.label}
            key={o.id}
            accessibilityRole="radio"
            accessibilityState={{ checked: on }}
            accessibilityLabel={o.label}
            onPress={() => { if (!on) tick(); onChange(o.id); }}
            style={{ flex: 1, minHeight: 44, alignItems: "center", justifyContent: "center", borderRadius: 22 }}
          >
            <Text style={{ color: on ? colors.text : colors["text-secondary"], fontFamily: on ? FONT.bold : FONT.strong, fontSize: 15 }}>{o.label}</Text>
          </TourPress>
        );
      })}
    </View>
  );
}

// ---------------------------------------------------------------- sheet

/** A bottom sheet for short forms: a reason, a reply, a new task. */
export function Sheet({ open, title, onClose, children }: { open: boolean; title: string; onClose: () => void; children: ReactNode }) {
  const still = useReducedMotion();
  const { colors } = useTheme();
  const insets = useSafeAreaInsets();
  // The backdrop fades while the sheet springs up; pulling the handle down closes it (as in Gemini).
  const [mounted, setMounted] = useState(open);
  const a = useRef(new Animated.Value(0)).current;
  const drag = useRef(new Animated.Value(0)).current;
  const close = useRef(onClose);
  close.current = onClose;
  // What it showed stays on it while it leaves, though the caller may already have cleared it.
  const kept = useRef({ title, children });
  if (open) kept.current = { title, children };
  const opened = () => {
    drag.setValue(0);
    if (still) a.setValue(1);
    else Animated.spring(a, { toValue: 1, speed: 16, bounciness: 4, useNativeDriver: true }).start();
  };
  useEffect(() => {
    if (open) {
      if (mounted) opened(); // reopened while it was leaving; otherwise it starts once the window shows
      else setMounted(true);
      return;
    }
    if (!mounted) return;
    Animated.timing(a, { toValue: 0, duration: still ? 0 : 170, useNativeDriver: true }).start(({ finished }) => { if (finished) setMounted(false); });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);
  const pull = useRef(PanResponder.create({
    onStartShouldSetPanResponder: () => true,
    onPanResponderMove: (_, g) => drag.setValue(Math.max(0, g.dy)),
    onPanResponderRelease: (_, g) => {
      if (g.dy > 90 || g.vy > 0.8) close.current();
      else Animated.spring(drag, { toValue: 0, speed: 20, bounciness: 6, useNativeDriver: true }).start();
    },
    onPanResponderTerminate: () => drag.setValue(0),
  })).current;
  return (
    <Modal visible={mounted} transparent animationType="none" onShow={opened} onRequestClose={onClose} statusBarTranslucent>
      <TourSheet onClose={onClose}>
      <KeyboardAvoidingView behavior={Platform.OS === "ios" ? "padding" : undefined} style={{ flex: 1, justifyContent: "flex-end" }}>
        <Animated.View style={[StyleSheet.absoluteFill, { backgroundColor: colors.overlay, opacity: a.interpolate({ inputRange: [0, 1], outputRange: [0, 1], extrapolate: "clamp" }) }]}>
          <Pressable accessibilityLabel="Close" onPress={onClose} style={{ flex: 1 }} />
        </Animated.View>
        <Animated.View
          accessibilityViewIsModal
          style={{ backgroundColor: colors.elevated, borderTopLeftRadius: 28, borderTopRightRadius: 28, paddingHorizontal: GUTTER, paddingTop: 0, paddingBottom: 60 + insets.bottom, marginBottom: -40, maxHeight: "92%",
            transform: [{ translateY: Animated.add(drag, a.interpolate({ inputRange: [0, 1], outputRange: [700, 0] })) }] }}
        >
          <View {...pull.panHandlers} style={{ alignItems: "center", paddingTop: 10, paddingBottom: 10 }}>
            <View style={{ width: 36, height: 4, borderRadius: 2, backgroundColor: colors.border }} />
          </View>
          <View style={{ flexDirection: "row", alignItems: "center", justifyContent: "space-between" }}>
            <Title size={22}>{kept.current.title}</Title>
            <IconButton icon={X} label="Close" onPress={onClose} />
          </View>
          <TourScroll keyboardShouldPersistTaps="handled" style={{ marginTop: 8 }}><TourTarget id="sheet">{kept.current.children}</TourTarget></TourScroll>
        </Animated.View>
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
      setMessage(next);
      setAction(act ?? null);
      if (timer.current) clearTimeout(timer.current);
      Animated.timing(opacity, { toValue: 1, duration: 260, easing: Easing.out(Easing.back(1.4)), useNativeDriver: true }).start();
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
        style={{ position: "absolute", left: 16, right: 16, bottom: insets.bottom + 84, opacity, alignItems: "center",
          transform: [{ translateY: opacity.interpolate({ inputRange: [0, 1], outputRange: [18, 0] }) }, { scale: opacity.interpolate({ inputRange: [0, 1], outputRange: [0.94, 1] }) }] }}
      >
        {message ? (
          <View style={{ backgroundColor: INK, borderRadius: 24, paddingLeft: 18, paddingRight: action ? 6 : 18, paddingVertical: action ? 4 : 13, maxWidth: 480, borderWidth: 1, borderColor: "#3A3A3A", flexDirection: "row", alignItems: "center", gap: 8 }}>
            <Text style={{ color: "#F5F5F5", fontFamily: FONT.strong, fontSize: 15, flexShrink: 1 }}>{message}</Text>
            {action ? (
              <Pressable accessibilityRole="button" onPress={() => {
                if (timer.current) clearTimeout(timer.current);
                setMessage(null);
                setAction(null);
                opacity.setValue(0);
                action.onPress();
              }} style={{ minHeight: 48, minWidth: 64, paddingHorizontal: 12, alignItems: "center", justifyContent: "center" }}>
                <Text style={{ color: BRAND, fontFamily: FONT.bold, fontSize: 15 }}>{action.label}</Text>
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
      <TourPress
        part={o.label}
        key={o.id}
        accessibilityRole="radio"
        accessibilityState={{ checked: on }}
        onPress={() => onChange(o.id)}
        style={({ pressed }) => ({
          minHeight: 40,
          paddingHorizontal: 16,
          borderRadius: 20,
          justifyContent: "center",
          backgroundColor: on ? colors.text : pressed ? colors["surface-2"] : colors.surface,
          borderWidth: 1,
          borderColor: on ? colors.text : colors.border,
        })}
      >
        <Text style={{ color: on ? colors.surface : colors.text, fontFamily: FONT.strong, fontSize: 14 }}>{o.label}</Text>
      </TourPress>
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
          minHeight: 52,
          flexDirection: "row",
          alignItems: "center",
          gap: 10,
          paddingHorizontal: 16,
          borderRadius: 18,
          backgroundColor: pressed ? colors.border : colors["surface-2"],
        })}
      >
        <Text numberOfLines={1} style={{ flex: 1, fontSize: 16, fontFamily: chosen ? FONT.strong : FONT.body, color: chosen ? colors.text : colors["text-muted"] }}>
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
                  minHeight: 52,
                  flexDirection: "row",
                  alignItems: "center",
                  gap: 12,
                  paddingHorizontal: 4,
                  borderBottomWidth: StyleSheet.hairlineWidth,
                  borderBottomColor: colors.border,
                  backgroundColor: pressed ? colors["surface-2"] : "transparent",
                })}
              >
                <Text style={{ flex: 1, fontSize: 16, fontFamily: on ? FONT.bold : FONT.body, color: colors.text }}>{o.label}</Text>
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
  const grouped = useContext(GroupContext);
  return (
    <Pressable
      ref={node}
      accessibilityRole="checkbox"
      accessibilityState={{ checked, disabled: Boolean(disabled) }}
      accessibilityLabel={label}
      onPress={onToggle}
      disabled={disabled}
      style={{ flexDirection: "row", alignItems: "center", gap: 12, paddingVertical: 12, paddingHorizontal: 16, minHeight: TOUCH + 4, borderBottomWidth: grouped ? 0 : StyleSheet.hairlineWidth, borderBottomColor: colors.border }}
    >
      <View style={{ width: 24, height: 24, borderRadius: 6, borderWidth: 2, borderColor: checked ? colors.accent : colors["text-muted"], backgroundColor: checked ? colors.accent : "transparent", alignItems: "center", justifyContent: "center", opacity: disabled ? 0.5 : 1 }}>
        {checked ? <Check size={16} color={colors["accent-text"]} strokeWidth={3} /> : null}
      </View>
      <View style={{ flex: 1 }}>
        <Text style={{ color: checked && done ? colors["text-muted"] : colors.text, fontFamily: FONT.body, fontSize: 16, lineHeight: 22, textDecorationLine: checked && done ? "line-through" : "none" }}>{label}</Text>
        {meta ? <Meta>{meta}</Meta> : null}
      </View>
    </Pressable>
  );
}

/** Label and value pairs in a card. Empty values are left out. */
export function Facts({ items }: { items: [string, ReactNode | null | undefined][] }) {
  const { colors } = useTheme();
  const shown = items.filter(([, v]) => v !== null && v !== undefined && v !== "");
  if (!shown.length) return null;
  return (
    <Card>
      {shown.map(([k, v], i) => (
        <View key={k} style={{ flexDirection: "row", gap: 12, paddingVertical: 12, paddingHorizontal: 16, borderBottomWidth: i < shown.length - 1 ? StyleSheet.hairlineWidth : 0, borderBottomColor: colors.border }}>
          <Text style={{ width: 112, color: colors["text-muted"], fontFamily: FONT.body, fontSize: 15 }}>{k}</Text>
          {typeof v === "string" ? <Text style={{ flex: 1, color: colors.text, fontFamily: FONT.strong, fontSize: 15 }}>{v}</Text> : <View style={{ flex: 1 }}>{v}</View>}
        </View>
      ))}
    </Card>
  );
}

/** `key` tells apart two actions that read the same; the label is used when there's none. */
export type SheetAction = { label: string; onPress: () => void; destructive?: boolean; hint?: string; icon?: ComponentType<LucideProps>; key?: string };

/** How long a sheet takes to slide away (Modal's "slide" animation), with a little margin. */
const SHEET_CLOSE_MS = 320;

/**
 * A short list of actions in a bottom sheet: a thin line between each option, no box around them. Anything destructive comes last, after a little space.
 */
export function ActionSheet({ open, title, actions, onClose }: { open: boolean; title: string; actions: SheetAction[]; onClose: () => void }) {
  const { colors } = useTheme();
  const groups = [actions.filter((a) => !a.destructive), actions.filter((a) => a.destructive)].filter((g) => g.length);
  return (
    <Sheet open={open} title={title} onClose={onClose}>
      <View style={{ gap: 12, paddingBottom: 4 }}>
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
                    <Text style={{ color: tint, fontFamily: FONT.strong, fontSize: 16 }}>{a.label}</Text>
                    {a.hint ? <Meta style={{ fontSize: 13, lineHeight: 17 }}>{a.hint}</Meta> : null}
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
      <Body style={{ fontSize: 14 }}>{`Offline · updated ${time}`}</Body>
      <Meta>Showing what this phone last saw. Messages you send wait until you're back online; other changes need a connection.</Meta>
    </View>
  );
}
