/** "Your position" on the Finance overview: what this person owes, what is left on their loans, and what they are waiting to be paid. */
import { Text, View } from "react-native";
import { CircleCheck, HandCoins, Landmark, Receipt } from "lucide-react-native";
import { EyeButton } from "./HiddenAmounts";
import { FONT } from "./fonts";
import { BRIGHT, CAME_IN, CHIP, FigureLine, MoneyCard, QUIET, SOFT } from "./MoneyCard";
import { hideAmount } from "@/lib/finance";

const some = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`;
/** One text for each currency; null when there is nothing. */
type Amounts = string[] | null;

export function PositionCard({ owed, owedCount, overdue, loans, loanCount, claims, claimCount, shown, onToggle, onClaims }: {
  owed: Amounts; owedCount: number; overdue: boolean; loans: Amounts; loanCount: number; claims: Amounts; claimCount: number;
  shown: boolean; onToggle: () => void; onClaims: () => void;
}) {
  // Everything settled: one calm line instead of three empty figures.
  if (!owed && !loans && !claims) {
    return (
      <MoneyCard>
        <View style={{ flexDirection: "row", alignItems: "center", gap: 14, padding: 20 }}>
          <View style={{ width: 40, height: 40, borderRadius: 13, backgroundColor: CHIP, alignItems: "center", justifyContent: "center" }}>
            <CircleCheck size={20} color={CAME_IN} strokeWidth={1.75} />
          </View>
          <View style={{ flex: 1, minWidth: 0 }}>
            <Text style={{ color: SOFT, fontFamily: FONT.strong, fontSize: 13 }}>Your position</Text>
            <Text style={{ color: BRIGHT, fontFamily: FONT.serif, fontSize: 23, marginTop: 2 }}>All settled</Text>
            <Text style={{ color: QUIET, fontFamily: FONT.body, fontSize: 13, marginTop: 2 }}>No contributions owed, no loans from funds, no claims waiting.</Text>
          </View>
        </View>
      </MoneyCard>
    );
  }
  const say = (value: string) => (shown || value === "None" ? value : hideAmount(value));
  const text = (a: Amounts) => (a ? a.join(" · ") : "None");
  return (
    <MoneyCard>
      <View style={{ paddingLeft: 20, paddingRight: 10, paddingVertical: 6, flexDirection: "row", alignItems: "center", justifyContent: "space-between" }}>
        <Text style={{ color: SOFT, fontFamily: FONT.strong, fontSize: 13 }}>Your position</Text>
        <EyeButton shown={shown} onToggle={onToggle} color={SOFT} />
      </View>
      <FigureLine icon={HandCoins} label="You owe in contributions" owed value={text(owed)} say={say}
        note={owedCount ? `${some(owedCount, "contribution", "contributions")}${overdue ? ", some overdue" : ""}` : "All settled"} />
      <FigureLine icon={Landmark} label="Left on your family loans" owed value={text(loans)} say={say} note={loanCount ? some(loanCount, "loan", "loans") : "No loans"} />
      <FigureLine icon={Receipt} label="Claims in progress" value={text(claims)} say={say} note={claimCount ? `${claimCount} not yet paid` : "Nothing waiting"}
        onPress={claimCount ? onClaims : undefined} hint="Opens Requests, where your claims are" />
    </MoneyCard>
  );
}
