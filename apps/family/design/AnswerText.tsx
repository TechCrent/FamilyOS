import { PixelRatio, ScrollView, Text, View } from "react-native";
import { blocksOf, columnsOf, runsOf, type Block } from "@/lib/answerFormat";
import { FONT } from "./fonts";
import { useTheme } from "./theme";

/** An answer's words, laid out: headings, lists, bold and tables. */
export function AnswerText({ text, muted }: { text: string; muted?: boolean }) {
  const { colors } = useTheme();
  const base = { color: muted ? colors["text-secondary"] : colors.text, fontFamily: FONT.body, fontSize: 15, lineHeight: 22 };
  const words = (line: string) => runsOf(line).map((r, i) => (
    r.bold ? <Text key={i} style={{ fontFamily: FONT.bold, color: colors.text }}>{r.text}</Text> : r.text));

  const grid = (b: Extract<Block, { kind: "table" }>) => {
    const wide = columnsOf(b);
    const em = 8 * PixelRatio.getFontScale();
    const scrolls = wide.reduce((n, w) => n + w, 0) > 48;
    const row = (cells: string[], k: number, kind: "head" | "body" | "total") => (
      <View key={k} style={{ flexDirection: "row", gap: 12, paddingHorizontal: 14, paddingVertical: kind === "head" ? 8 : 10,
        backgroundColor: kind === "body" ? undefined : colors["surface-2"],
        borderTopWidth: kind === "head" ? 0 : 1, borderTopColor: kind === "total" ? colors.accent : colors.border }}>
        {cells.map((c, j) => (
          <Text key={j} style={[base, {
            // a short cell ("GHS 14") keeps to one line; the longer columns share what's left
            ...(scrolls ? { width: wide[j] * em + 8 } : wide[j] <= 11 ? { flexGrow: 1, flexShrink: 0, flexBasis: wide[j] * em + 2 } : { flexGrow: wide[j], flexShrink: 1, flexBasis: 0 }),
            textAlign: b.numeric[j] ? "right" : "left", fontVariant: ["tabular-nums"],
            color: kind === "head" ? colors["text-muted"] : colors.text,
            ...(kind === "body" ? {} : { fontFamily: FONT.bold }), ...(kind === "head" ? { fontSize: 12.5, lineHeight: 17 } : {}),
          }]}>{words(c)}</Text>
        ))}
      </View>
    );
    const rows = [row(b.head, -1, "head"), ...b.rows.map((r, k) => row(r, k, b.total && k === b.rows.length - 1 ? "total" : "body"))];
    return (
      <View style={{ borderRadius: 14, borderWidth: 1, borderColor: colors.border, backgroundColor: colors.surface, overflow: "hidden" }}>
        {scrolls ? <ScrollView horizontal><View>{rows}</View></ScrollView> : rows}
      </View>
    );
  };

  const blocks = blocksOf(text);
  return (
    <View>
      {blocks.map((b, i) => {
        const before = blocks[i - 1];
        if (b.kind === "table") return <View key={i} style={{ marginTop: before ? 10 : 0 }}>{grid(b)}</View>;
        if (b.kind === "heading") {
          return <Text key={i} accessibilityRole="header" style={[base, { marginTop: before ? 18 : 0, color: colors.text, fontFamily: FONT.bold, fontSize: 16.5 }]}>{b.text}</Text>;
        }
        if (b.kind === "item") {
          return (
            <View key={i} style={{ flexDirection: "row", gap: 8, paddingLeft: b.deep ? 20 : 0, marginTop: !before ? 0 : before.kind === "item" ? 5 : 8 }}>
              <Text style={[base, { color: colors.accent, fontFamily: FONT.bold, minWidth: 16 }]}>{b.mark}</Text>
              <Text style={[base, { flex: 1 }]}>{words(b.text)}</Text>
            </View>
          );
        }
        return <Text key={i} style={[base, { marginTop: !before ? 0 : before.kind === "heading" ? 4 : 10 }]}>{words(b.text)}</Text>;
      })}
    </View>
  );
}
