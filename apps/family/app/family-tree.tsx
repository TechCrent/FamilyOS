/**
 * The whole family tree, laid out like the console's
 * and turned sideways so it has room. Pinch to zoom and drag to move, or use + and −.
 * You are outlined in green and your line from the eldest ancestor is lit. Tapping a person
 * goes back to the focus view centred on them.
 */
import { useCallback, useMemo, useRef, useState } from "react";
import { PanResponder, Pressable, Text, useWindowDimensions, View, type GestureResponderEvent } from "react-native";
import { router, useFocusEffect } from "expo-router";
import { StatusBar } from "expo-status-bar";
import Svg, { Path } from "react-native-svg";
import { Maximize, Minus, Plus, X } from "lucide-react-native";
import { ON_WEB, WEB_WIDTH } from "@/lib/onWeb";
import { FONT } from "@/design/fonts";
import { useTheme } from "@/design/theme";
import { ErrorNote, BRAND, Skeleton } from "@/design/ui";
import { WaitingDot } from "@/design/WaitingDot";
import { eldestAncestor, lineDown, type TreeData } from "@/lib/familyTree";
import { layoutFamilyTree, type Connector } from "@/lib/treeLayout";
import { setTreeFocus } from "@/lib/treeFocus";
import { useApi } from "@/lib/useApi";
import type { FamilyOverview } from "@/lib/people";

const MIN = 0.15;
const MAX = 2.5;
const clamp = (v: number) => Math.min(MAX, Math.max(MIN, v));
const DASH = { solid: undefined, dashed: "6 5", dotted: "2 4" } as const;

type View3 = { s: number; x: number; y: number };

export default function WholeTreeScreen() {
  const { colors } = useTheme();
  const { width, height: H } = useWindowDimensions();
  const W = ON_WEB ? Math.min(width, WEB_WIDTH) : width;
  // Hide the phone's status bar only while this screen is the one showing.
  const [focused, setFocused] = useState(true);
  useFocusEffect(useCallback(() => { setFocused(true); return () => setFocused(false); }, []));
  const tree = useApi<TreeData>("/families/tree/");
  const overview = useApi<FamilyOverview>("/families/overview/");
  const me = overview.data?.me.person_id || null;

  // The sideways frame: as wide as the phone is tall.
  // A computer or a tablet on its side already has the room: upright there.
  const upright = ON_WEB && W > H;
  const fw = upright ? W : H;
  const fh = upright ? H : W;

  const layout = useMemo(() => {
    if (!tree.data) return null;
    const names = tree.data.people.map((p) => ({ id: p.id, name: p.deceased ? `${p.name} †` : p.name }));
    return layoutFamilyTree(names, tree.data.relationships);
  }, [tree.data]);

  // Your line from the eldest ancestor, to light it.
  const line = useMemo(() => {
    if (!tree.data || !me) return new Set<string>();
    const root = eldestAncestor(tree.data, me);
    return new Set(root ? lineDown(tree.data, root.id, me) || [] : []);
  }, [tree.data, me]);
  const lit = (c: Connector) => c.kind === "descent" && c.parents.some((p) => line.has(p)) && c.people.some((p) => !c.parents.includes(p) && line.has(p));

  const fit = (): View3 => {
    if (!layout || !layout.width) return { s: 1, x: 0, y: 0 };
    const s = clamp(Math.min((fw - 24) / layout.width, (fh - 72) / layout.height));
    return { s, x: (fw - layout.width * s) / 2, y: 56 + Math.max(0, (fh - 72 - layout.height * s) / 2) };
  };
  const [view, setView] = useState<View3 | null>(null);
  const v = view || fit();
  const current = useRef(v);
  current.current = v;

  // Screen points to the sideways frame: its x runs down the screen, its y runs right to left.
  const toFrame = (px: number, py: number) => (upright ? { x: px, y: py } : { x: py, y: W - px });
  const start = useRef<{ v: View3; mid: { x: number; y: number }; dist: number; touches: number } | null>(null);
  const measure = (e: GestureResponderEvent) => {
    const t = e.nativeEvent.touches;
    const a = toFrame(t[0].pageX, t[0].pageY);
    if (t.length < 2) return { mid: a, dist: 0, touches: 1 };
    const b = toFrame(t[1].pageX, t[1].pageY);
    return { mid: { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 }, dist: Math.hypot(a.x - b.x, a.y - b.y), touches: 2 };
  };
  const responder = useMemo(
    () =>
      PanResponder.create({
        onStartShouldSetPanResponder: (e) => e.nativeEvent.touches.length > 1,
        onMoveShouldSetPanResponder: (e, g) => e.nativeEvent.touches.length > 1 || Math.abs(g.dx) + Math.abs(g.dy) > 6,
        onPanResponderGrant: (e) => {
          start.current = { v: current.current, ...measure(e) };
        },
        onPanResponderMove: (e) => {
          const now = measure(e);
          let s0 = start.current;
          // A second finger joined, or one lifted: start again from here.
          if (!s0 || s0.touches !== now.touches) s0 = start.current = { v: current.current, ...now };
          const s = now.touches === 2 && s0.dist > 0 ? clamp((s0.v.s * now.dist) / s0.dist) : s0.v.s;
          // Keep the point under the fingers where it was.
          const cx = (s0.mid.x - s0.v.x) / s0.v.s;
          const cy = (s0.mid.y - s0.v.y) / s0.v.s;
          setView({ s, x: now.mid.x - cx * s, y: now.mid.y - cy * s });
        },
        onPanResponderRelease: () => {
          start.current = null;
        },
        onPanResponderTerminationRequest: () => false,
      }),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [W, upright],
  );

  const zoom = (by: number) => {
    const c = current.current;
    const s = clamp(c.s * by);
    const mx = fw / 2;
    const my = fh / 2;
    setView({ s, x: mx - ((mx - c.x) / c.s) * s, y: my - ((my - c.y) / c.s) * s });
  };

  const people = new Map((tree.data?.people || []).map((p) => [p.id, p]));
  const open = (id: string) => {
    setTreeFocus(id);
    router.back();
  };

  return (
    <View style={{ flex: 1, backgroundColor: colors.bg }}>
      {focused ? <StatusBar hidden /> : null}
      <View
        {...responder.panHandlers}
        style={{ position: "absolute", width: fw, height: fh, left: (W - fw) / 2, top: (H - fh) / 2, transform: upright ? [] : [{ rotate: "90deg" }], overflow: "hidden", backgroundColor: colors.bg }}
      >
        {!layout ? (
          <View style={{ padding: 72 }}>{tree.error ? <ErrorNote message={tree.error} onRetry={tree.reload} /> : <Skeleton rows={3} />}</View>
        ) : (
          <View style={{ position: "absolute", left: 0, top: 0, width: layout.width, height: layout.height, transformOrigin: "0 0", transform: [{ translateX: v.x }, { translateY: v.y }, { scale: v.s }] }}>
            <Svg width={layout.width} height={layout.height} style={{ position: "absolute" }}>
              {layout.connectors.map((c) => (
                <Path key={c.key} d={c.d} fill="none" stroke={lit(c) ? BRAND : colors["text-muted"]} strokeWidth={lit(c) ? 3 : 1.5} strokeDasharray={DASH[c.line]} />
              ))}
            </Svg>
            {layout.nodes.map((n) => {
              const p = people.get(n.id);
              const mine = n.id === me;
              return (
                <Pressable
                  key={n.id}
                  accessibilityRole="button"
                  accessibilityLabel={`${p?.name || "Person"}${mine ? ", you" : ""}${p?.unconfirmed ? ", waiting to be confirmed" : ""}. Show in the tree`}
                  onPress={() => open(n.id)}
                  style={{
                    position: "absolute",
                    left: n.x,
                    top: n.y,
                    width: n.width,
                    height: n.height,
                    borderRadius: 10,
                    paddingHorizontal: 8,
                    justifyContent: "center",
                    backgroundColor: mine ? `${BRAND}30` : colors.surface,
                    borderWidth: mine ? 3 : line.has(n.id) ? 2 : 1,
                    borderColor: mine || line.has(n.id) ? BRAND : colors.border,
                  }}
                >
                  <Text numberOfLines={1} style={{ color: p?.deceased ? colors["text-secondary"] : colors.text, fontFamily: FONT.strong, fontSize: 13 }}>
                    {p?.name}{p?.deceased ? " †" : ""}
                  </Text>
                  {p?.born || p?.died ? (
                    <Text numberOfLines={1} style={{ color: colors["text-muted"], fontFamily: FONT.body, fontSize: 11 }}>
                      {[p.born, p.died].filter(Boolean).join(" – ")}
                    </Text>
                  ) : null}
                  {p?.unconfirmed ? <WaitingDot /> : null}
                </Pressable>
              );
            })}
          </View>
        )}

        <View style={{ position: "absolute", top: 8, left: 8, right: 8, flexDirection: "row", alignItems: "center", gap: 8 }}>
          <Tool icon={X} label="Close the whole tree" onPress={() => router.back()} />
          <Text style={{ flex: 1, color: colors.text, fontFamily: FONT.bold, fontSize: 16 }}>Whole tree</Text>
          <Tool icon={Minus} label="Zoom out" onPress={() => zoom(1 / 1.3)} />
          <Tool icon={Plus} label="Zoom in" onPress={() => zoom(1.3)} />
          <Tool icon={Maximize} label="Fit the whole tree" onPress={() => setView(null)} />
        </View>
        {layout && layout.unlinked.length && layout.nodes.length > 1 ? (
          <Text style={{ position: "absolute", bottom: 8, left: 8, paddingHorizontal: 8, paddingVertical: 4, borderRadius: 8, overflow: "hidden", backgroundColor: colors.surface, color: colors["text-muted"], fontFamily: FONT.body, fontSize: 12 }}>
            {layout.unlinked.length} {layout.unlinked.length === 1 ? "person isn't" : "people aren't"} linked to anyone yet.
          </Text>
        ) : null}
      </View>
    </View>
  );
}

function Tool({ icon: I, label, onPress }: { icon: typeof X; label: string; onPress: () => void }) {
  const { colors } = useTheme();
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={label}
      onPress={onPress}
      hitSlop={4}
      style={({ pressed }) => ({ width: 44, height: 44, borderRadius: 22, alignItems: "center", justifyContent: "center", backgroundColor: colors.elevated, borderWidth: 1, borderColor: colors.border, opacity: pressed ? 0.8 : 1 })}
    >
      <I size={20} color={colors.text} />
    </Pressable>
  );
}
