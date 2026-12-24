/**
 * Previous, page numbers and Next under a long list:
 * `‹ 1 … 4 5 6 … 9 ›` and "41–50 of 84". Hidden when everything fits on one page.
 * Changing page scrolls the screen back to the top, so the new rows are what you see.
 */
import { Pressable, Text, View } from "react-native";
import { ChevronLeft, ChevronRight } from "lucide-react-native";
import { FONT } from "./fonts";
import { useTheme } from "./theme";
import { useScrollToTop } from "./ui";
import { pageNumbers, rangeText, type Page } from "@/lib/paging";

export function Pager({ page, onChange, keepScroll }: { page: Pick<Page<unknown>, "count" | "page" | "pages" | "page_size"> | undefined; onChange: (page: number) => void; keepScroll?: boolean }) {
  const { colors } = useTheme();
  const toTop = useScrollToTop();
  if (!page || page.pages <= 1) return null;
  const go = (n: number) => {
    if (n < 1 || n > page.pages || n === page.page) return;
    onChange(n);
    if (!keepScroll) toTop();
  };
  const arrow = (dir: "previous" | "next") => {
    const target = dir === "previous" ? page.page - 1 : page.page + 1;
    const off = target < 1 || target > page.pages;
    const I = dir === "previous" ? ChevronLeft : ChevronRight;
    return (
      <Pressable
        accessibilityRole="button"
        accessibilityLabel={dir === "previous" ? "Previous page" : "Next page"}
        accessibilityState={{ disabled: off }}
        disabled={off}
        onPress={() => go(target)}
        hitSlop={4}
        style={({ pressed }) => ({ width: 40, height: 40, borderRadius: 20, alignItems: "center", justifyContent: "center", backgroundColor: pressed ? colors["surface-2"] : "transparent", opacity: off ? 0.3 : 1 })}
      >
        <I size={22} color={colors.text} strokeWidth={1.9} />
      </Pressable>
    );
  };
  return (
    <View style={{ marginTop: 14, alignItems: "center", gap: 6 }} accessibilityLabel={`Page ${page.page} of ${page.pages}`}>
      <View style={{ flexDirection: "row", alignItems: "center", gap: 2 }}>
        {arrow("previous")}
        {pageNumbers(page.page, page.pages).map((n, i) =>
          n === "gap" ? (
            <Text key={`gap${i}`} style={{ width: 18, textAlign: "center", color: colors["text-muted"], fontFamily: FONT.body, fontSize: 14 }}>…</Text>
          ) : (
            <Pressable
              key={n}
              accessibilityRole="button"
              accessibilityLabel={`Page ${n}`}
              accessibilityState={{ selected: n === page.page }}
              onPress={() => go(n)}
              hitSlop={2}
              style={({ pressed }) => ({
                minWidth: 38,
                height: 38,
                paddingHorizontal: 6,
                borderRadius: 19,
                alignItems: "center",
                justifyContent: "center",
                backgroundColor: n === page.page ? colors.text : pressed ? colors["surface-2"] : "transparent",
              })}
            >
              <Text style={{ color: n === page.page ? colors.bg : colors.text, fontFamily: n === page.page ? FONT.bold : FONT.body, fontSize: 14 }}>{n}</Text>
            </Pressable>
          ),
        )}
        {arrow("next")}
      </View>
      <Text style={{ color: colors["text-muted"], fontFamily: FONT.body, fontSize: 12 }}>{rangeText(page)}</Text>
    </View>
  );
}
