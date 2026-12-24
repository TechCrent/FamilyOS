import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { Animated, AppState, Easing, Linking, Pressable, Text, View } from "react-native";
import { useFocusEffect } from "expo-router";
import { ChevronDown, ShieldAlert } from "lucide-react-native";
import { FONT } from "./fonts";
import { Pop, Rise } from "./anim";
import { useReducedMotion } from "./motion";
import { useTheme } from "./theme";
import { Group, PrimaryButton, ToggleRow } from "./ui";

/**
 * The shared pieces of FamilyAI's settings pages: a switch with one short line, the rest behind "Learn more"; and one layout for the pages that need
 * Android's permission (texts, calls, notifications, other apps).
 */

/** "Learn more": folds open with a gentle slide and a turning arrow; still when the phone's reduce motion is on. */
export function Learn({ children, label = "Learn more" }: { children: ReactNode; label?: string }) {
  const { colors } = useTheme();
  const still = useReducedMotion();
  const [open, setOpen] = useState(false);
  const [height, setHeight] = useState(0);
  const a = useRef(new Animated.Value(0)).current;
  useEffect(() => {
    const run = Animated.timing(a, { toValue: open ? 1 : 0, duration: still ? 0 : 240, easing: Easing.out(Easing.cubic), useNativeDriver: false });
    run.start();
    return () => run.stop();
  }, [a, open, still]);
  return (
    <View>
      <Pressable onPress={() => setOpen((o) => !o)} accessibilityRole="button" accessibilityState={{ expanded: open }}
        accessibilityLabel={open ? "Show less" : label} hitSlop={8}
        style={({ pressed }) => ({ flexDirection: "row", alignItems: "center", gap: 4, minHeight: 44, opacity: pressed ? 0.6 : 1 })}>
        <Text style={{ color: colors.accent, fontFamily: FONT.strong, fontSize: 14.5 }}>{open ? "Show less" : label}</Text>
        <Animated.View style={{ transform: [{ rotate: a.interpolate({ inputRange: [0, 1], outputRange: ["0deg", "180deg"] }) }] }}>
          <ChevronDown size={16} color={colors.accent} />
        </Animated.View>
      </Pressable>
      <Animated.View style={{ height: a.interpolate({ inputRange: [0, 1], outputRange: [0, height] }), opacity: a, overflow: "hidden" }}
        importantForAccessibility={open ? "auto" : "no-hide-descendants"}>
        <View style={{ position: "absolute", left: 0, right: 0, top: 0, paddingBottom: 8 }}
          onLayout={(e) => setHeight(e.nativeEvent.layout.height)}>
          {children}
        </View>
      </Animated.View>
    </View>
  );
}

/** Text that sits inside a "Learn more". */
export function Fact({ children }: { children: ReactNode }) {
  const { colors } = useTheme();
  return <Text style={{ color: colors["text-muted"], fontFamily: FONT.body, fontSize: 14, lineHeight: 20, marginBottom: 6 }}>{children}</Text>;
}

/** A switch with at most one short line, and the rest behind "Learn more". */
export function Setting({ label, short, more, value, onChange, disabled }: {
  label: string; short?: string; more?: ReactNode; value: boolean; onChange: (v: boolean) => void; disabled?: boolean;
}) {
  return (
    <View>
      <ToggleRow label={label} meta={short} value={value} onChange={onChange} disabled={disabled} />
      {more ? <View style={{ paddingHorizontal: 18, marginTop: -6, paddingBottom: 4 }}><Learn>{more}</Learn></View> : null}
    </View>
  );
}

/** "Android hasn't allowed this" with the button that fixes it. */
export function Blocked({ label = "Allow it", text = "Android hasn't allowed this", onFix }: { label?: string; text?: string; onFix: () => void }) {
  const { colors } = useTheme();
  return (
    <Pop>
      <View accessibilityRole="alert" accessibilityLabel={text}
        style={{ backgroundColor: colors.surface, borderRadius: 24, padding: 18, gap: 12 }}>
        <View style={{ flexDirection: "row", alignItems: "center", gap: 12 }}>
          <View style={{ width: 40, height: 40, borderRadius: 20, backgroundColor: colors["surface-2"], alignItems: "center", justifyContent: "center" }}>
            <ShieldAlert size={22} color={colors.warning} />
          </View>
          <Text style={{ flex: 1, color: colors.text, fontFamily: FONT.strong, fontSize: 16, lineHeight: 22 }}>{text}</Text>
        </View>
        <PrimaryButton label={label} onPress={onFix} />
      </View>
    </Pop>
  );
}

/**
 * The layout for Texts, Calls, Notifications and Other apps: the switch, the banner when Android hasn't allowed it,
 * and (once it's on) the page's own controls.
 */
export function AccessPage({ label, short, more, on, onChange, blocked, fixLabel, onFix, children, busy }: {
  label: string; short: string; more: ReactNode; on: boolean; onChange: (v: boolean) => void;
  /** Android hasn't allowed it (only shown while it's switched on). */
  blocked?: boolean; fixLabel?: string; onFix?: () => void; children?: ReactNode; busy?: boolean;
}) {
  return (
    <View style={{ gap: 14 }}>
      <Group><Setting label={label} short={short} more={more} value={on} onChange={onChange} disabled={busy} /></Group>
      {on && blocked && onFix ? <Blocked label={fixLabel} onFix={onFix} /> : null}
      {on && children ? <Rise from={10}><View style={{ gap: 10 }}>{children}</View></Rise> : null}
    </View>
  );
}

/** Whether Android has given a permission, checked again when the screen or the app comes back. */
export function usePermission(check: () => Promise<boolean>) {
  const [granted, setGranted] = useState(true);
  const look = useCallback(() => { void check().then(setGranted).catch(() => setGranted(false)); }, [check]);
  useFocusEffect(useCallback(() => {
    look();
    const sub = AppState.addEventListener("change", (s) => s === "active" && look());
    return () => sub.remove();
  }, [look]));
  return { granted, look };
}

/** Asks for a permission; when Android won't ask again, opens FamilyAI's page in Android's settings. */
export async function fixPermission(ask: () => Promise<boolean>, look: () => void) {
  if (!(await ask())) await Linking.openSettings().catch(() => undefined);
  look();
}
