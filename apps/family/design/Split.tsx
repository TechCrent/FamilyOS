import { createContext, useCallback, useContext, useEffect, useState, type ComponentType, type ReactNode } from "react";
import { useWindowDimensions, View } from "react-native";
import { router, useLocalSearchParams, type Href } from "expo-router";
import { MousePointerClick } from "lucide-react-native";
import { Empty } from "./ui";
import { useTheme } from "./theme";
import { PaneContext } from "./pane";

export { useInPane } from "./pane";

/**
 * Tablets (Batch 13.3): on wide screens a list and the item opened from it sit side by side.
 * Phones keep one screen at a time. The same record screens serve both: inside the right-hand pane they
 * read their id from here instead of the route, and drop their back arrow.
 *
 * 720 dp, not 600: below it the pane would be too narrow for a chat or a book.
 */
export const WIDE_DP = 720;

export function useWide() {
  return useWindowDimensions().width >= WIDE_DP;
}

type Params = Record<string, string>;
const OpenContext = createContext<{ route: string; open: (params: Params) => void; close: () => void; selected: string | null } | null>(null);

/** Screens elsewhere (chat info after leaving a group) can empty a list's pane by its route. */
const closers = new Map<string, Set<() => void>>();
export function closePane(route: string) {
  closers.get(route)?.forEach((close) => close());
}

/** In a record screen: its route params, or the pane's when it's shown beside a list. */
export function useDetailParams<T extends Params>(): T {
  const pane = useContext(PaneContext);
  const route = useLocalSearchParams<T>();
  return (pane as T | null) ?? route;
}

/** In a list: open an item beside the list on a tablet, or as its own screen on a phone. */
export function useOpenDetail(route: string) {
  const split = useContext(OpenContext);
  const wide = useWide();
  return useCallback(
    (params: Params) => {
      if (split && wide && split.route === route) split.open(params);
      else router.push({ pathname: route, params } as unknown as Href);
    },
    [route, split, wide],
  );
}

/** In a record screen: done with it (cancelled, left). Empties the pane on a tablet, goes back on a phone. */
export function useCloseDetail() {
  const split = useContext(OpenContext);
  const inPane = useContext(PaneContext) !== null;
  return useCallback(() => {
    if (inPane && split) split.close();
    else if (router.canGoBack()) router.back();
  }, [inPane, split]);
}

/** The id open beside the list, to mark its row. */
export function useSelectedId() {
  return useContext(OpenContext)?.selected ?? null;
}

/**
 * Wrap a list screen: on a tablet it gets a right-hand pane showing `Detail` for the item opened.
 * `prompt` fills the pane before anything is chosen. The list keeps the same place in the tree whether
 * or not the pane shows, so turning the device never loses what was typed or chosen in it.
 */
export function withSplit(List: ComponentType, Detail: ComponentType, route: string, prompt: string) {
  function SplitScreen() {
    const wide = useWide();
    const { colors } = useTheme();
    const [params, setParams] = useState<Params | null>(null);
    const close = useCallback(() => setParams(null), []);
    useEffect(() => {
      const set = closers.get(route) ?? new Set();
      set.add(close);
      closers.set(route, set);
      return () => void set.delete(close);
    }, [close]);
    return (
      <OpenContext.Provider value={{ route, open: setParams, close, selected: wide ? params?.id ?? null : null }}>
        <View style={{ flex: 1, flexDirection: "row", backgroundColor: colors.bg }}>
          <View style={wide ? { width: "40%", minWidth: 320, maxWidth: 460, borderRightWidth: 1, borderRightColor: colors.border } : { flex: 1 }}>
            <List />
          </View>
          {wide ? (
            <View style={{ flex: 1 }} accessibilityLiveRegion="polite">
              {params ? (
                <PaneContext.Provider value={params}>
                  {/* Keyed by everything that was asked for, so a search hit in the open chat still scrolls to it. */}
                  <Detail key={JSON.stringify(params)} />
                </PaneContext.Provider>
              ) : (
                <Pane>{prompt}</Pane>
              )}
            </View>
          ) : null}
        </View>
      </OpenContext.Provider>
    );
  }
  return SplitScreen;
}

function Pane({ children }: { children: ReactNode }) {
  return (
    <View style={{ flex: 1, justifyContent: "center", padding: 32 }}>
      <Empty icon={MousePointerClick}>{children}</Empty>
    </View>
  );
}
