/** The line at the very top that says where you are, and a Back that goes one step at a time (lib/trail.ts). */
import { createContext, Fragment, useCallback, useContext, useEffect, useId, useMemo, useRef, useState, type ReactNode, type RefObject } from "react";
import { BackHandler, ScrollView, Text, View } from "react-native";
import { router, useFocusEffect, usePathname, type Href } from "expo-router";
import { ChevronRight } from "lucide-react-native";
import { FONT } from "./fonts";
import { Tap } from "./Motion";
import { useInPane } from "./pane";
import { useTheme } from "./theme";
import { ON_WEB } from "@/lib/onWeb";
import { stepHistory } from "@/lib/stepHistory";
import { closable, closeTo, crumbs, inOrder, parentsOf, type Crumb, type Parent, type Step as Open } from "@/lib/trail";

type Store = { put: (s: Open) => void; drop: (key: string) => void };
const StoreContext = createContext<Store | null>(null);
const DeepContext = createContext(false);
const ITEM = 3;

const browser = ON_WEB && typeof window !== "undefined" ? stepHistory(window as unknown as Parameters<typeof stepHistory>[0]) : null;

/**
 * Something open inside the page, for as long as this is on screen. Levels only set the order: 1 a page of the record,
 * 2 a page inside it, 3 one thing opened there, 4 and up what is inside that. Without `close` it only names the page.
 */
export function Step({ level, label, close, home }: { level: number; label: string; close?: () => void; home?: () => void }) {
  const store = useContext(StoreContext);
  const key = useId();
  const latest = useRef({ close, home });
  latest.current = { close, home };
  const closes = Boolean(close);
  useEffect(() => {
    store?.put({ key, level, label, close: closes ? () => latest.current.close?.() : undefined, home: () => latest.current.home?.() });
  }, [store, key, level, label, closes]);
  useEffect(() => () => store?.drop(key), [store, key]);
  return null;
}

/** The top of a record (its name, status and what waits for you): out of the way while one thing inside it is open. */
export function RecordTop({ children }: { children: ReactNode }) {
  return useContext(DeepContext) ? null : <>{children}</>;
}

/** What a page needs to keep its trail: the open steps, going back one, and the line. */
export function useTrail({ name, parents, scroller, offset }: { name?: string | null; parents?: Parent[]; scroller: RefObject<ScrollView | null>; offset: RefObject<number> }) {
  const [steps, setSteps] = useState<Open[]>([]);
  const now = useRef<Open[]>([]);
  const places = useRef(new Map<string, number>());
  const pathname = usePathname();
  const inPane = useInPane();

  const store = useMemo<Store>(() => {
    const set = (next: Open[]) => { now.current = next; setSteps(next); };
    return {
      put(s) {
        const known = now.current.some((x) => x.key === s.key);
        set(known ? now.current.map((x) => (x.key === s.key ? s : x)) : [...now.current, s]);
        if (!s.close || known) return;
        // Open at the top, and come back to where the list was.
        places.current.set(s.key, offset.current || 0);
        scroller.current?.scrollTo({ y: 0, animated: false });
        browser?.sync();
      },
      drop(key) {
        set(now.current.filter((x) => x.key !== key));
        const y = places.current.get(key);
        places.current.delete(key);
        if (y !== undefined) setTimeout(() => scroller.current?.scrollTo({ y, animated: false }), 60);
      },
    };
  }, [offset, scroller]);

  const back = useCallback((keep: number, after?: () => void) => {
    if (browser) return browser.back(keep, after);
    closeTo(now.current, keep);
    after?.();
  }, []);

  useFocusEffect(useCallback(() => {
    const leave = browser?.add({ count: () => closable(now.current).length, closeTo: (keep) => closeTo(now.current, keep) });
    const pressed = BackHandler.addEventListener("hardwareBackPress", () => {
      const n = closable(now.current).length;
      if (n) closeTo(now.current, n - 1);
      return n > 0;
    });
    return () => { leave?.(); pressed.remove(); };
  }, []));

  const from = inPane ? [] : parents || parentsOf(pathname);
  const line = crumbs(from, name, steps);
  const count = closable(steps).length;
  const press = (c: Crumb) => {
    if (c.path) back(0, () => router.dismissTo(c.path as Href));
    else if (c.to !== null) back(c.to, c.key === "name" ? () => now.current.find((x) => x.level === 1 && !x.close)?.home?.() : undefined);
  };
  /** The arrow: closes the last thing opened, or leaves the page. */
  const goBack = () => (count ? back(count - 1) : back(0, () => (router.canGoBack() ? router.back() : router.replace((from[from.length - 1]?.path || "/home") as Href))));
  return { store, line, press, goBack, open: count > 0, deep: inOrder(steps).some((s) => s.close && s.level >= ITEM) };
}

export function TrailProvider({ store, deep, children }: { store: Store; deep: boolean; children: ReactNode }) {
  return <StoreContext.Provider value={store}><DeepContext.Provider value={deep}>{children}</DeepContext.Provider></StoreContext.Provider>;
}

/** The line. On a narrow phone it slides sideways and starts at its end, where you are. */
export function TrailLine({ line, onPress }: { line: Crumb[]; onPress: (c: Crumb) => void }) {
  const { colors } = useTheme();
  const scroller = useRef<ScrollView>(null);
  if (!line.length) return null;
  return (
    <ScrollView ref={scroller} horizontal showsHorizontalScrollIndicator={false} accessibilityLabel="Where you are"
      style={{ flexGrow: 0 }} contentContainerStyle={{ alignItems: "center", paddingHorizontal: 16, minHeight: 34 }}
      onContentSizeChange={() => scroller.current?.scrollToEnd({ animated: false })}>
      {line.map((c, i) => (
        <Fragment key={c.key}>
          {i ? <ChevronRight size={14} color={colors["text-muted"]} style={{ marginHorizontal: 4 }} accessibilityElementsHidden importantForAccessibility="no" /> : null}
          {c.to === null ? (
            <Text numberOfLines={1} accessibilityLabel={`${c.label}, you are here`} style={{ maxWidth: 220, color: colors.text, fontFamily: FONT.strong, fontSize: 13 }}>{c.label}</Text>
          ) : (
            <Tap accessibilityRole="link" accessibilityLabel={`Back to ${c.label}`} onPress={() => onPress(c)} hitSlop={{ top: 8, bottom: 8 }} style={{ minHeight: 34, justifyContent: "center" }}>
              <Text numberOfLines={1} style={{ maxWidth: 180, color: colors["text-muted"], fontFamily: FONT.body, fontSize: 13 }}>{c.label}</Text>
            </Tap>
          )}
        </Fragment>
      ))}
    </ScrollView>
  );
}
