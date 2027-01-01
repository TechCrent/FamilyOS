/** The dark money card of the Finance overview, and one figure on it. */
import type { ReactNode } from "react";
import { Pressable, Text, View } from "react-native";
import { ChevronRight, type LucideIcon } from "lucide-react-native";
import { FONT } from "./fonts";
import { BRAND, INK } from "./ui";

// The card is dark in both themes, so its colours are its own.
export const LINE = "#2A2A2A", CHIP = "#222222", BRIGHT = "#F5F5F5", SOFT = "#C8C8C8", QUIET = "#A3A3A3", OWED = "#F0B4B4", CAME_IN = "#8FCBAB";

export function MoneyCard({ children }: { children: ReactNode }) {
  return <View style={{ marginTop: 16, backgroundColor: INK, borderRadius: 24, borderWidth: 1, borderColor: LINE, overflow: "hidden" }}>{children}</View>;
}

/** One figure: what it is on the left, how much on the right; it opens something only when `onPress` is given. Money we owe is red with a minus, as everywhere in Finance.
 * `signed`: money that came in is green with a plus; "each" goes by each amount's own sign. `blank` shows no amount at all. */
export function FigureLine({ icon: Icon, label, value, note, owed, signed, blank, say, onPress, hint }: {
  icon: LucideIcon; label: string; value: string; note: string; owed?: boolean; signed?: "in" | "each"; blank?: boolean; say: (v: string) => string; onPress?: () => void; hint?: string;
}) {
  const none = value === "None";
  const text = say(value);
  const hidden = !none && text !== value;
  const lost = (part: string) => Boolean(owed) || (signed === "each" && /[-−]\d/.test(part));
  const plain = none || hidden || !(owed || signed);
  return (
    <Pressable onPress={onPress} disabled={!onPress} accessible accessibilityRole={onPress ? "button" : undefined} accessibilityHint={hint}
      accessibilityLabel={`${label}: ${blank ? "" : hidden ? "hidden" : `${value}${owed && !none ? " owed" : ""}`}. ${note}`}
      style={({ pressed }) => ({ flexDirection: "row", alignItems: "center", gap: 12, minHeight: 64, paddingVertical: 12, paddingLeft: 20, paddingRight: 14, borderTopWidth: 1, borderTopColor: LINE, backgroundColor: pressed ? CHIP : "transparent" })}>
      <View style={{ width: 36, height: 36, borderRadius: 12, backgroundColor: CHIP, alignItems: "center", justifyContent: "center" }}>
        <Icon size={18} color={none && !blank ? QUIET : BRAND} strokeWidth={1.75} />
      </View>
      <View style={{ flex: 1, minWidth: 0 }}>
        <Text style={{ color: BRIGHT, fontFamily: FONT.strong, fontSize: 15 }}>{label}</Text>
        <Text style={{ color: QUIET, fontFamily: FONT.body, fontSize: 12, marginTop: 1 }}>{note}</Text>
      </View>
      <View style={{ alignItems: "flex-end", flexShrink: 1, maxWidth: "50%" }}>
        {blank ? null : text.split(" · ").map((part) => (
          <Text key={part} style={{ color: none ? QUIET : plain ? BRIGHT : lost(part) ? OWED : CAME_IN, fontFamily: none ? FONT.body : FONT.bold, fontSize: 15, textAlign: "right" }}>
            {plain ? part : `${lost(part) ? "−" : "+"}${part.replace(/[-−](?=\d)/, "")}`}
          </Text>
        ))}
      </View>
      {onPress ? <ChevronRight size={16} color="#6E6E6E" /> : null}
    </Pressable>
  );
}
