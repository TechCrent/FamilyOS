/** The figures at the top of the Investments page: what is still invested and how it is split, then worth, back, gained and what is next. */
import { Text, View } from "react-native";
import { CalendarClock, ChartNoAxesCombined, TrendingUp, Undo2 } from "lucide-react-native";
import { EyeButton } from "./HiddenAmounts";
import { FONT } from "./fonts";
import { BRIGHT, FigureLine, LINE, MoneyCard, QUIET, SOFT } from "./MoneyCard";
import { BRAND } from "./ui";
import { fundShares, hideAmount, money, perCurrency } from "@/lib/finance";
import { dueWords, summaryNote, type InvestmentSummary } from "@/lib/investments";

const SHADES = [BRAND, "#E6CF9C", "#8F6F36", "#B9B9B9", "#6E6E6E"];

export function InvestmentSummaryCard({ summary: s, shown, onToggle, onOpen }: { summary: InvestmentSummary; shown: boolean; onToggle: () => void; onOpen: (id: string) => void }) {
  const say = (value: string) => (shown || value === "None" ? value : hideAmount(value));
  const of = (key: "invested" | "worth" | "money_back" | "gained") => perCurrency(s.currencies.map((c) => ({ currency: c.currency, amount: c[key] })));
  const invested = of("invested");
  const groups = s.kinds.length > 1 ? s.kinds.map((k) => ({ ...k, group: k.kind })) : [];
  const shares = fundShares(groups);
  const shade = (kind: string) => SHADES[Math.min(groups.findIndex((g) => g.kind === kind), SHADES.length - 1)];
  const valued = s.currencies.some((c) => Number(c.worth) !== Number(c.invested));
  const next = s.next;
  return (
    <MoneyCard>
      <View style={{ paddingLeft: 20, paddingRight: 10, paddingTop: 10, flexDirection: "row", alignItems: "center", justifyContent: "space-between" }}>
        <Text style={{ color: SOFT, fontFamily: FONT.strong, fontSize: 13 }}>Total invested</Text>
        <EyeButton shown={shown} onToggle={onToggle} color={SOFT} />
      </View>
      <View style={{ paddingHorizontal: 20, paddingBottom: 18 }}>
        <Text accessibilityLabel={shown || invested === "None" ? `Total invested: ${invested}` : "Total invested: hidden"}
          style={{ color: invested === "None" ? QUIET : BRAND, fontFamily: FONT.serif, fontSize: 32, lineHeight: 40 }}>{say(invested)}</Text>
        <Text style={{ color: QUIET, fontFamily: FONT.body, fontSize: 13, marginTop: 2 }}>{summaryNote(s)}</Text>
        {shares.length ? (
          <View accessible={false} style={{ flexDirection: "row", gap: 3, height: 8, marginTop: 16 }}>
            {shown ? shares.map((x) => <View key={x.group} style={{ flexGrow: x.share, flexBasis: 0, minWidth: 6, borderRadius: 4, backgroundColor: shade(x.group) }} />)
              : <View style={{ flex: 1, borderRadius: 4, backgroundColor: LINE }} />}
          </View>
        ) : null}
        {groups.length ? (
          <View style={{ marginTop: 12, gap: 8 }}>
            {groups.map((g) => (
              <View key={g.kind} style={{ flexDirection: "row", alignItems: "center", gap: 10 }}>
                <View style={{ width: 8, height: 8, borderRadius: 4, backgroundColor: shade(g.kind) }} />
                <Text style={{ flex: 1, color: SOFT, fontFamily: FONT.body, fontSize: 14 }}>{g.count > 1 ? `${g.label} (${g.count})` : g.label}</Text>
                <Text style={{ color: BRIGHT, fontFamily: FONT.strong, fontSize: 14, flexShrink: 1, textAlign: "right" }}>
                  {say(perCurrency(g.currencies.map((c) => ({ currency: c.currency, amount: c.held }))))}
                </Text>
              </View>
            ))}
          </View>
        ) : null}
      </View>
      {valued ? <FigureLine icon={ChartNoAxesCombined} label="Worth now" value={of("worth")} say={say} note="By the last value recorded" /> : null}
      {of("money_back") !== "None" || of("gained") !== "None" ? (
        <>
          <FigureLine icon={Undo2} label="Back so far" value={of("money_back")} say={say} signed="in" note="Payouts and money taken out" />
          <FigureLine icon={TrendingUp} label="Gained so far" value={of("gained")} say={say} signed="each" note="Interest and profit already received" />
        </>
      ) : null}
      {next ? (
        <FigureLine icon={CalendarClock} label={dueWords(next)} value={next.amount ? money(next.amount, next.currency) : "None"} blank={!next.amount} say={say} note={next.name}
          onPress={() => onOpen(next.investment_id)} hint="Opens the investment" />
      ) : null}
    </MoneyCard>
  );
}
