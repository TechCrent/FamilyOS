import { useEffect, useState } from "react";
import { PixelRatio, ScrollView, Text, View } from "react-native";
import { FONT } from "@/design/fonts";
import { useReducedMotion } from "@/design/motion";
import { useTheme } from "@/design/theme";
import { blocksOf, columnsOf, runsOf, type Block } from "@/lib/answerFormat";

const countWords = (text: string) => text.split(/\s+/).filter(Boolean).length;
/** How long an answer takes to write itself out, in ms. Long answers go faster, so nobody waits for one. */
export const revealMs = (text: string) => Math.min(1800, 200 + countWords(text) * 30);
/** The newest words fade in over this many. */
const TRAIL = 7;

/**
 * An answer, set like Gemini's: large type, headings, **bold**, hanging lists and tables.
 * With `reveal` (ms to wait) the words write themselves out; the whole answer is laid out from the start, so nothing
 * moves as they appear.
 */
export function Answer({ text, muted, reveal }: { text: string; muted?: boolean; reveal?: number }) {
  const { colors } = useTheme();
  const still = useReducedMotion();
  const color = muted ? colors["text-secondary"] : colors.text;
  const total = countWords(text);
  const [upTo, setUpTo] = useState(reveal === undefined ? Infinity : 0);
  useEffect(() => {
    if (upTo === Infinity) return;
    if (still) {
      setUpTo(Infinity);
      return;
    }
    const from = Date.now() + (reveal || 0);
    const took = revealMs(text);
    const t = setInterval(() => {
      const part = (Date.now() - from) / took;
      if (part >= 1) clearInterval(t);
      setUpTo(part >= 1 ? Infinity : Math.max(0, Math.floor(part * (total + TRAIL))));
    }, 33);
    return () => clearInterval(t);
    // Once, as the answer arrives.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [still]);

  let at = 0; // the number of the next word
  const strong = colors.text; // what matters stands out, in a quieter part too
  const words = (line: string, ink = color) => runsOf(line).map(({ text: plain, bold }, i) => {
    const first = at;
    at += countWords(plain);
    const style = bold ? { fontFamily: FONT.bold } : undefined;
    const tint = bold ? strong : ink;
    if (upTo >= at + TRAIL) return <Text key={i} style={[style, { color: tint }]}>{plain}</Text>;
    let n = first - 1;
    let shown = "";
    let hidden = "";
    const fading: { text: string; alpha: number }[] = [];
    for (const piece of plain.split(/(\s+)/)) {
      if (piece.trim()) n += 1;
      const age = upTo - n;
      if (age >= TRAIL) shown += piece;
      else if (age <= 0) hidden += piece;
      else fading.push({ text: piece, alpha: age / TRAIL });
    }
    return (
      <Text key={i} style={style}>
        {shown ? <Text style={{ color: tint }}>{shown}</Text> : null}
        {fading.map((f, j) => <Text key={j} style={{ color: tint + Math.round(f.alpha * 255).toString(16).padStart(2, "0") }}>{f.text}</Text>)}
        {hidden ? <Text style={{ color: "transparent" }}>{hidden}</Text> : null}
      </Text>
    );
  });

  const draw = (b: Block, i: number, before?: Block) => {
    const on = upTo > at;
    if (b.kind === "heading") {
      return (
        <Text key={i} accessibilityRole="header" style={{ marginTop: before ? 22 : 0, color: strong, fontFamily: FONT.serif, fontSize: 20, lineHeight: 27 }}>
          {words(b.text, strong)}
        </Text>
      );
    }
    if (b.kind === "item") {
      return (
        <View key={i} style={{ flexDirection: "row", gap: 10, paddingLeft: b.deep ? 24 : 2, marginTop: !before ? 0 : before.kind === "item" ? 7 : 10 }}>
          <Text style={{ color: on ? colors.accent : "transparent", fontFamily: FONT.strong, fontSize: 18, lineHeight: 27, minWidth: 18 }}>{b.mark}</Text>
          <Text style={{ flex: 1, color, fontFamily: FONT.body, fontSize: 18, lineHeight: 27 }}>{words(b.text)}</Text>
        </View>
      );
    }
    if (b.kind === "table") {
      return <View key={i} style={{ marginTop: before ? 12 : 0, opacity: on ? 1 : 0 }}>{grid(b)}</View>;
    }
    return <Text key={i} style={{ marginTop: !before ? 0 : before.kind === "heading" ? 6 : 12, color, fontFamily: FONT.body, fontSize: 18, lineHeight: 27 }}>{words(b.text)}</Text>;
  };

  const grid = (b: Extract<Block, { kind: "table" }>) => {
    const wide = columnsOf(b);
    const em = 8.6 * PixelRatio.getFontScale();
    const scrolls = wide.reduce((n, w) => n + w, 0) > 44; // more than fits across a phone: it slides sideways
    const row = (cells: string[], k: number, kind: "head" | "body" | "total") => (
      <View key={k} style={{ flexDirection: "row", gap: 14, paddingHorizontal: 16, paddingVertical: kind === "head" ? 9 : 11,
        backgroundColor: kind === "body" ? undefined : colors["surface-2"],
        borderTopWidth: kind === "head" ? 0 : 1, borderTopColor: kind === "total" ? colors.accent : colors.border }}>
        {cells.map((c, j) => (
          <Text key={j} style={{
            // a short cell ("GHS 14") keeps to one line; the longer columns share what's left
            ...(scrolls ? { width: wide[j] * em + 8 } : wide[j] <= 11 ? { flexGrow: 1, flexShrink: 0, flexBasis: wide[j] * em + 2 } : { flexGrow: wide[j], flexShrink: 1, flexBasis: 0 }),
            textAlign: b.numeric[j] ? "right" : "left", fontVariant: ["tabular-nums"],
            color: kind === "head" ? colors["text-muted"] : colors.text,
            fontFamily: kind === "body" ? FONT.body : FONT.strong, fontSize: kind === "head" ? 13.5 : 16, lineHeight: kind === "head" ? 18 : 22,
          }}>{words(c, kind === "head" ? colors["text-muted"] : colors.text)}</Text>
        ))}
      </View>
    );
    const rows = [row(b.head, -1, "head"), ...b.rows.map((r, k) => row(r, k, b.total && k === b.rows.length - 1 ? "total" : "body"))];
    const box = { borderRadius: 16, borderWidth: 1, borderColor: colors.border, backgroundColor: colors.surface, overflow: "hidden" } as const;
    return scrolls
      ? <View style={box}><ScrollView horizontal showsHorizontalScrollIndicator><View>{rows}</View></ScrollView></View>
      : <View style={box}>{rows}</View>;
  };

  const blocks = blocksOf(text);
  return <View>{blocks.map((b, i) => draw(b, i, blocks[i - 1]))}</View>;
}
