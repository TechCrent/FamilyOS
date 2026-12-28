import { Text, View } from "react-native";
import { Check, Sparkles } from "lucide-react-native";
import { Linked } from "@/design/Linked";
import type { ActionCard } from "@/lib/assistant";
import { ActionCardView } from "./ActionCardView";
import { FONT } from "./fonts";
import { Appear } from "./Motion";
import { useTheme } from "./theme";
import { Body, Card, greenText, Meta } from "./ui";

/** What FamilyAI's chat message carries (messaging `_message`, key `ai`). Others see a card's label and state only. */
export type OtherCard = { id: string; label: string; status: string; status_label: string };
export type AiInfo = { asked_by: string | null; mine: boolean; cards: (ActionCard | OtherCard)[] };

const isFull = (c: ActionCard | OtherCard): c is ActionCard => "rows" in c;

/** FamilyAI's reply in a chat: its words, then any card it made (in full for the person who asked). */
export function AiMessage({ body, ai, askedBy, time, onChange }: {
  body: string; ai: AiInfo | undefined; askedBy: string; time: string; onChange: () => void;
}) {
  const { colors } = useTheme();
  // A card needs the room: as narrow as a short reply, its buttons would break in two.
  const wide = Boolean(ai?.cards?.length);
  return (
    <Appear style={{ alignSelf: "flex-start", maxWidth: "92%", gap: 8, ...(wide ? { width: "92%" } : null) }}>
      <View
        accessible accessibilityLabel={`FamilyAI, ${time}. ${body}`}
        style={{ backgroundColor: colors.surface, borderRadius: 18, borderTopLeftRadius: 6, padding: 12, borderWidth: 1, borderColor: colors.border }}
      >
        <View style={{ flexDirection: "row", alignItems: "center", gap: 6, marginBottom: 4 }}>
          <Sparkles size={15} color={greenText(colors)} />
          <Text style={{ color: greenText(colors), fontFamily: FONT.strong, fontSize: 13 }}>FamilyAI</Text>
          {askedBy ? <Meta>for {askedBy}</Meta> : null}
        </View>
        <Body><Linked text={body} /></Body>
      </View>
      {(ai?.cards || []).map((c) => (isFull(c)
        ? <ActionCardView key={c.id} card={c} onChange={onChange} />
        : <OtherCardRow key={c.id} card={c} />))}
    </Appear>
  );
}

function OtherCardRow({ card }: { card: OtherCard }) {
  const { colors } = useTheme();
  const done = card.status === "done";
  return (
    <Card style={{ padding: 12, flexDirection: "row", alignItems: "center", gap: 10 }}>
      <View style={{ width: 28, height: 28, borderRadius: 14, alignItems: "center", justifyContent: "center", backgroundColor: done ? colors.accent : colors["surface-2"] }}>
        {done ? <Check size={16} color={colors.bg} strokeWidth={3} /> : <Sparkles size={15} color={colors["text-muted"]} />}
      </View>
      <View style={{ flex: 1 }}>
        <Body style={{ fontWeight: "600" }}>{card.label}</Body>
        <Meta>{card.status_label}</Meta>
      </View>
    </Card>
  );
}
