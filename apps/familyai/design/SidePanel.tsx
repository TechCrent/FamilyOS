import { useCallback, useEffect, useRef, useState } from "react";
import { Animated, BackHandler, Easing, Keyboard, PanResponder, Pressable, ScrollView, StyleSheet, Text, TextInput, useWindowDimensions, View } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import { router } from "expo-router";
import { Brain, Hourglass, Search, Settings, SquarePen, Sunrise, Trash2, X } from "lucide-react-native";
import { errorText } from "@/lib/api";
import { byDate, matching, type HistoryItem } from "@/lib/history";
import { useSession } from "@/lib/session";
import { openLayer } from "@/lib/tour";
import { useApi } from "@/lib/useApi";
import { Press, tick } from "./anim";
import { FONT } from "./fonts";
import { useReducedMotion } from "./motion";
import { TourTarget } from "./Tour";
import { useTheme } from "./theme";
import { ActionSheet, ErrorNote, IconButton, Meta, Segmented, useToast, type Icon } from "./ui";

/** How far the side panel is open, 0 to 1, and the swipe that opens it from anywhere on the screen behind it. */
export function useSidePanel() {
  const { width } = useWindowDimensions();
  const wide = Math.min(Math.round(width * 0.86), 380);
  const still = useReducedMotion();
  const x = useRef(new Animated.Value(0)).current;
  const [open, setOpen] = useState(false);
  const go = useCallback((to: boolean, flung = false) => {
    Keyboard.dismiss(); // the question's going in, the search's coming out
    setOpen(to);
    Animated.timing(x, { toValue: to ? 1 : 0, duration: still ? 0 : flung ? 180 : 300, easing: Easing.bezier(0.2, 0.9, 0.25, 1), useNativeDriver: true }).start();
  }, [still, x]);
  // Kept current without making the responder again on every draw.
  const now = useRef({ go, wide, open });
  now.current = { go, wide, open };
  const swipe = useRef(PanResponder.create({
    onMoveShouldSetPanResponderCapture: (_, g) => (now.current.open ? -g.dx : g.dx) > 18 && Math.abs(g.dx) > 2.2 * Math.abs(g.dy),
    onPanResponderMove: (_, g) => x.setValue(Math.min(1, Math.max(0, (now.current.open ? 1 : 0) + g.dx / now.current.wide))),
    onPanResponderRelease: (_, g) => {
      const at = (now.current.open ? 1 : 0) + g.dx / now.current.wide;
      const flung = Math.abs(g.vx) > 0.4;
      now.current.go(flung ? g.vx > 0 : at > 0.5, flung);
    },
    onPanResponderTerminate: () => now.current.go(now.current.open),
  })).current;
  useEffect(() => {
    if (!open) return;
    const sub = BackHandler.addEventListener("hardwareBackPress", () => {
      go(false);
      return true;
    });
    return () => sub.remove();
  }, [go, open]);
  // A guide closes what it opened, and Back undoes it. The panel belongs to the screen itself, so its layer is 0.
  useEffect(() => (open ? openLayer({ id: 0, close: () => go(false) }) : undefined), [go, open]);
  return { x, open, wide, show: () => go(true), hide: () => go(false), swipe: swipe.panHandlers };
}

/**
 * The side panel, like Gemini's: search, New chat and the few places FamilyAI has, then the
 * history (Chats and Actions), with the person and Settings at the bottom.
 */
export function SidePanel({ panel, name, waiting, current, onNew, onOpen, onDeleted }: {
  panel: ReturnType<typeof useSidePanel>; name: string; waiting: number;
  /** The conversation on screen, marked in the list. */
  current?: string; onNew: () => void; onOpen: (id: string) => Promise<boolean>; onDeleted: (id: string) => void;
}) {
  const { colors } = useTheme();
  const insets = useSafeAreaInsets();
  const { call } = useSession();
  const toast = useToast();
  const past = useApi<HistoryItem[]>("/assistant/conversations/");
  const [kind, setKind] = useState<"chat" | "action">("chat");
  const [find, setFind] = useState("");
  const [chosen, setChosen] = useState<HistoryItem | null>(null);
  const [opening, setOpening] = useState<string | null>(null);
  const { open, hide, wide, x } = panel;
  const { reload } = past;
  useEffect(() => {
    if (open) void reload();
    else setFind("");
  }, [open, reload]);

  const searching = Boolean(find.trim());
  const list = searching ? matching(past.data || [], find) : (past.data || []).filter((i) => i.kind === kind);
  const leave = (go: () => void) => () => {
    tick();
    hide();
    go();
  };
  async function openItem(i: HistoryItem) {
    if (opening) return;
    tick();
    setOpening(i.id);
    if (await onOpen(i.id)) hide();
    setOpening(null);
  }
  async function remove(i: HistoryItem) {
    try {
      await call(`/assistant/conversations/${i.id}/`, { method: "DELETE" });
      onDeleted(i.id);
      void reload();
    } catch (err) {
      toast(errorText(err, "That didn't work. Try again."));
    }
  }

  return (
    <View style={StyleSheet.absoluteFill} pointerEvents={open ? "auto" : "none"} {...panel.swipe}
      accessibilityViewIsModal={open} importantForAccessibility={open ? "yes" : "no-hide-descendants"}>
      <Animated.View style={[StyleSheet.absoluteFill, { backgroundColor: "#000", opacity: x.interpolate({ inputRange: [0, 1], outputRange: [0, 0.6] }) }]}>
        <Pressable style={{ flex: 1 }} accessibilityRole="button" accessibilityLabel="Close menu" onPress={hide} />
      </Animated.View>
      <Animated.View style={{ position: "absolute", left: 0, top: 0, bottom: 0, width: wide, backgroundColor: colors.surface, overflow: "hidden",
        borderTopRightRadius: 28, borderBottomRightRadius: 28,
        transform: [{ translateX: x.interpolate({ inputRange: [0, 1], outputRange: [-wide - 2, 0] }) }] }}>
        <View style={{ paddingTop: insets.top + 12, paddingHorizontal: 14, paddingBottom: 6 }}>
          <TourTarget id="chat.search" style={{ flexDirection: "row", alignItems: "center", height: 50, borderRadius: 25, paddingLeft: 16, backgroundColor: colors["surface-2"] }}>
            <Search size={20} color={colors["text-muted"]} strokeWidth={1.8} />
            <TextInput accessibilityLabel="Search your history" placeholder="Search" placeholderTextColor={colors["text-muted"]} value={find} onChangeText={setFind}
              maxLength={60} selectionColor={colors.accent} cursorColor={colors.accent}
              style={{ flex: 1, height: 50, paddingHorizontal: 12, paddingVertical: 0, color: colors.text, fontFamily: FONT.body, fontSize: 16.5 }} />
            {find ? <IconButton icon={X} label="Clear" onPress={() => setFind("")} /> : null}
          </TourTarget>
        </View>
        <ScrollView keyboardShouldPersistTaps="handled" showsVerticalScrollIndicator={false} contentContainerStyle={{ paddingHorizontal: 14, paddingBottom: 20, flexGrow: 1 }}>
          {searching ? null : (
            <>
              <Place icon={SquarePen} label="New chat" onPress={leave(onNew)} />
              {waiting ? <Place icon={Hourglass} label="Waiting for you" count={waiting} onPress={leave(() => router.push("/waiting"))} /> : null}
              <Place icon={Sunrise} label="Daily briefing" onPress={leave(() => router.push("/briefing"))} />
              <Place icon={Brain} label="Memory" onPress={leave(() => router.push("/memory"))} />
              <Text accessibilityRole="header" style={{ color: colors.text, fontFamily: FONT.strong, fontSize: 16, marginTop: 22, marginBottom: 12, paddingHorizontal: 12 }}>History</Text>
              <Segmented label="History" value={kind} onChange={setKind} options={[{ id: "chat", label: "Chats" }, { id: "action", label: "Actions" }]} />
            </>
          )}
          {past.error ? <View style={{ marginTop: 14 }}><ErrorNote message={past.error} onRetry={reload} /></View> : !list.length ? (
            <Meta style={{ paddingHorizontal: 12, marginTop: 20 }}>
              {!past.data ? "Loading\u2026" : searching ? "Nothing found." : kind === "chat" ? "Your chats show here." : "What you ask FamilyAI to do shows here."}
            </Meta>
          ) : (
            <>
              {byDate(list).map((g) => (
                <View key={g.title}>
                  <Meta style={{ paddingHorizontal: 12, marginTop: 18, marginBottom: 4, fontSize: 13 }}>{g.title}</Meta>
                  {g.items.map((i) => (
                    <Press key={i.id} scale={0.98} accessibilityRole="button" accessibilityLabel={[i.title, i.outcome].filter(Boolean).join(", ")}
                      accessibilityHint="Press and hold to delete" accessibilityState={{ selected: i.id === current, busy: opening === i.id }}
                      onPress={() => void openItem(i)} onLongPress={() => { Keyboard.dismiss(); tick(); setChosen(i); }} delayLongPress={350}
                      style={({ pressed }) => ({ minHeight: 48, justifyContent: "center", paddingHorizontal: 12, paddingVertical: 9, borderRadius: 24,
                        opacity: opening && opening !== i.id ? 0.5 : 1,
                        backgroundColor: pressed || opening === i.id ? colors["surface-2"] : i.id === current ? `${colors.accent}26` : "transparent" })}>
                      <Text numberOfLines={1} style={{ color: colors.text, fontFamily: FONT.body, fontSize: 16, lineHeight: 22 }}>{i.title}</Text>
                      {i.outcome ? (
                        <Text numberOfLines={1} style={{ color: i.outcome.startsWith("Waiting for you") ? colors.accent : colors["text-muted"], fontFamily: FONT.body, fontSize: 13, lineHeight: 18 }}>{i.outcome}</Text>
                      ) : null}
                    </Press>
                  ))}
                </View>
              ))}
              <Meta style={{ paddingHorizontal: 12, marginTop: 20, fontSize: 13 }}>Kept 30 days after the last question.</Meta>
            </>
          )}
        </ScrollView>
        <Press scale={0.98} accessibilityRole="button" accessibilityLabel="Settings" onPress={leave(() => router.push("/settings"))}
          style={({ pressed }) => ({ flexDirection: "row", alignItems: "center", gap: 12, paddingLeft: 20, paddingRight: 22, paddingTop: 12, paddingBottom: 12 + insets.bottom,
            borderTopWidth: StyleSheet.hairlineWidth, borderTopColor: colors.border, backgroundColor: pressed ? colors["surface-2"] : colors.surface })}>
          <View style={{ width: 38, height: 38, borderRadius: 19, backgroundColor: colors.accent, alignItems: "center", justifyContent: "center" }}>
            <Text allowFontScaling={false} style={{ color: colors["accent-text"], fontFamily: FONT.bold, fontSize: 17 }}>{(name[0] || "C").toUpperCase()}</Text>
          </View>
          <Text numberOfLines={1} style={{ flex: 1, color: colors.text, fontFamily: FONT.strong, fontSize: 16.5 }}>{name || "Settings"}</Text>
          <Settings size={23} color={colors.text} strokeWidth={1.7} />
        </Press>
      </Animated.View>
      <ActionSheet open={Boolean(chosen)} title={chosen?.title || ""} onClose={() => setChosen(null)}
        actions={chosen ? [{ label: chosen.kind === "action" ? "Remove from history" : "Delete chat", icon: Trash2, destructive: true, onPress: () => void remove(chosen) }] : []} />
    </View>
  );
}

/** One of the places at the top of the panel. */
function Place({ icon: I, label, count, onPress }: { icon: Icon; label: string; count?: number; onPress: () => void }) {
  const { colors } = useTheme();
  return (
    <Press scale={0.98} accessibilityRole="button" accessibilityLabel={count ? `${label}, ${count}` : label} onPress={onPress}
      style={({ pressed }) => ({ flexDirection: "row", alignItems: "center", gap: 16, minHeight: 50, paddingHorizontal: 12, borderRadius: 25, backgroundColor: pressed ? colors["surface-2"] : "transparent" })}>
      <I size={22} color={colors.text} strokeWidth={1.7} />
      <Text style={{ flex: 1, color: colors.text, fontFamily: FONT.strong, fontSize: 16.5 }}>{label}</Text>
      {count ? (
        <View style={{ minWidth: 24, height: 24, paddingHorizontal: 7, borderRadius: 12, backgroundColor: colors.accent, alignItems: "center", justifyContent: "center" }}>
          <Text allowFontScaling={false} style={{ color: colors["accent-text"], fontFamily: FONT.bold, fontSize: 12 }}>{count}</Text>
        </View>
      ) : null}
    </Press>
  );
}
