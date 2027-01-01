/**
 * An area's own bottom bar: the area's pages and
 * its main action as a raised button, in the centre when the pages split evenly and at the far
 * right when they don't. It replaces the main bar
 * inside an area; the back arrow at the top leaves the area.
 *
 * Only the pages a person can use are passed in, so nothing is ever greyed out. A page with
 * something waiting shows a count. The page you had open is remembered while the app runs.
 */
import { useCallback, useState } from "react";
import { Pressable, Text, View } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import { FONT } from "./fonts";
import { Step } from "./Trail";
import { TourTarget } from "./Tour";
import { useTheme } from "./theme";
import { TabPill, Tap } from "./Motion";
import { BRAND, INK, useScrollToTop, type Icon } from "./ui";

export type AreaPage<K extends string = string> = { id: K; label: string; icon: Icon; badge?: number };
export type AreaAction = { label: string; icon: Icon; onPress: () => void; danger?: boolean };

const remembered = new Map<string, string>();

/** The open page of an area: the last one used while the app runs, if it's still allowed. */
export function useAreaPage<K extends string>(area: string, pages: readonly K[]): [K, (page: K) => void] {
  const [, bump] = useState(0);
  const saved = remembered.get(area) as K | undefined;
  const page = saved && pages.includes(saved) ? saved : pages[0];
  const set = useCallback(
    (next: K) => {
      remembered.set(area, next);
      bump((n) => n + 1);
    },
    [area],
  );
  return [page, set];
}

export function AreaBar<K extends string>({ pages, value, onChange, action }: { pages: AreaPage<K>[]; value: K; onChange: (page: K) => void; action?: AreaAction }) {
  const { colors } = useTheme();
  const insets = useSafeAreaInsets();
  const toTop = useScrollToTop();
  // An even number of pages splits evenly around the raised button in the centre. With an odd
  // number the halves can't match, so the button goes to the far right and every slot is the
  // same width: the bar stays even, with no gap.
  const centred = !!action && pages.length % 2 === 0;
  const split = pages.length / 2;
  const left = centred ? pages.slice(0, split) : pages;
  const right = centred ? pages.slice(split) : [];

  const item = (p: AreaPage<K>) => {
    const on = p.id === value;
    const color = on ? colors.text : colors["text-muted"];
    const I = p.icon;
    return (
      <TourTarget key={p.id} id={`page:${p.label}`} style={{ flex: 1 }} press={() => { if (!on) { onChange(p.id); toTop(); } }}>
      <Pressable
        accessibilityRole="tab"
        accessibilityLabel={p.badge ? `${p.label}, ${p.badge} waiting` : p.label}
        accessibilityState={{ selected: on }}
        onPress={() => {
          if (!on) {
            onChange(p.id);
            toTop();
          }
        }}
        style={{ alignItems: "center", justifyContent: "center", minHeight: 52 }}  // no flex here: without a centre button the bar would lose its height
      >
        <TabPill on={on}>
          <I size={22} color={on ? colors["accent-text"] : color} strokeWidth={on ? 2.1 : 1.75} />
          {p.badge ? (
            <View style={{ position: "absolute", top: -3, right: 6, minWidth: 18, height: 18, paddingHorizontal: 4, borderRadius: 9, backgroundColor: colors.danger, borderWidth: 2, borderColor: colors.surface, alignItems: "center", justifyContent: "center" }}>
              <Text allowFontScaling={false} style={{ color: "#FFFFFF", fontFamily: FONT.bold, fontSize: 10, lineHeight: 13 }}>{p.badge > 9 ? "9+" : p.badge}</Text>
            </View>
          ) : null}
        </TabPill>
        <Text maxFontSizeMultiplier={1.15} numberOfLines={1} adjustsFontSizeToFit minimumFontScale={0.8} style={{ color, fontFamily: FONT.strong, fontSize: 12, marginTop: 2 }}>{p.label}</Text>
      </Pressable>
      </TourTarget>
    );
  };

  return (
    <View
      accessibilityRole="tablist"
      style={{ flexDirection: "row", alignItems: "flex-end", backgroundColor: colors.surface, borderWidth: 1, borderColor: colors.border, borderRadius: 28, marginHorizontal: 12, marginBottom: 8 + insets.bottom, paddingVertical: 8, paddingHorizontal: 4 }}
    >
      <Step level={1} label={pages.find((p) => p.id === value)?.label || ""} home={() => { if (value !== pages[0]?.id) onChange(pages[0].id); }} />
      {left.map(item)}
      {action ? (
        // The raised circle and its label are one button: tapping either works.
        <Tap
          accessibilityRole="button"
          accessibilityLabel={action.label}
          onPress={action.onPress}
          hitSlop={6}
          to={0.92}
          partGrow={{ top: 30 }}
          style={{ flex: 1, alignItems: "center" }}
        >
          <View
            style={{
              width: 56,
              height: 56,
              marginTop: -30,
              borderRadius: 28,
              alignItems: "center",
              justifyContent: "center",
              backgroundColor: action.danger ? colors.danger : BRAND,
              borderWidth: 4,
              borderColor: colors.surface,
              elevation: 3,
            }}
          >
            <action.icon size={24} color={action.danger ? colors.surface : INK} strokeWidth={2.2} />
          </View>
          <Text maxFontSizeMultiplier={1.15} numberOfLines={1} adjustsFontSizeToFit minimumFontScale={0.8} style={{ color: action.danger ? colors.danger : colors.text, fontFamily: FONT.bold, fontSize: 12, marginTop: 2 }}>{action.label}</Text>
        </Tap>
      ) : null}
      {right.map(item)}
    </View>
  );
}
