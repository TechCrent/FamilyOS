/** "Funds and investments" on the Finance overview: what the funds hold and how it is split, then invested, owed and in deals, a line each. */
import { Text, View } from "react-native";
import { Handshake, HandCoins, HardHat, Landmark, Sprout } from "lucide-react-native";
import { EyeButton } from "./HiddenAmounts";
import { BRIGHT, FigureLine, LINE, MoneyCard, QUIET, SOFT } from "./MoneyCard";
import { FONT } from "./fonts";
import { BRAND } from "./ui";
import { fundShares, hideAmount, perCurrency } from "@/lib/finance";
import type { BookGroup } from "@/lib/bookGroups";
import { dealTotalRows, type DealTotals } from "@/lib/deals";

export type Totals = {
  funds: {
    books: number; currencies: { currency: string; held: string; owed: string; net: string }[];
    /** A subtotal for each kind of book. Missing from an older server. */
    groups?: { group: BookGroup; label: string; books: number; currencies: { currency: string; held: string }[] }[];
  };
  /** What the family still owes on money it borrowed. Missing from an older server. */
  debts?: { count: number; currencies: { currency: string; owed: string }[] };
  invested: { count: number; hidden_count: number; currencies: { currency: string; principal: string }[] };
} & DealTotals;

const SHADE: Record<BookGroup, string> = { funds: BRAND, businesses: "#E6CF9C", properties: "#8F6F36", personal: "#6E6E6E" };
const DEAL_LINE = {
  in_deals: { icon: Handshake, note: "Partners' money included", owed: false, path: "/deals", hint: "Opens Deals" },
  held_for_partners: { icon: HandCoins, note: "What we owe partners from deals", owed: true, path: "/deals", hint: "Opens Deals" },
  building: { icon: HardHat, note: "Paid for building work", owed: false, path: "/properties", hint: "Opens Property" },
} as const;

const some = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`;

export function FundsCard({ totals, shown, onToggle, onInvestments, onOpen }: {
  totals: Totals; shown: boolean; onToggle: () => void; onInvestments: () => void; onOpen: (path: "/family-debt" | "/deals" | "/properties") => void;
}) {
  const { funds, invested, debts } = totals;
  const say = (value: string) => (shown || value === "None" ? value : hideAmount(value));
  const held = perCurrency(funds.currencies.map((c) => ({ currency: c.currency, amount: c.held })));
  const onCards = perCurrency(funds.currencies.map((c) => ({ currency: c.currency, amount: c.owed })));
  const groups = (funds.groups || []).length > 1 ? funds.groups || [] : [];
  const shares = fundShares(groups);
  return (
    <MoneyCard>
      <View style={{ paddingLeft: 20, paddingRight: 10, paddingTop: 10, flexDirection: "row", alignItems: "center", justifyContent: "space-between" }}>
        <Text style={{ color: SOFT, fontFamily: FONT.strong, fontSize: 13 }}>Total in funds</Text>
        <EyeButton shown={shown} onToggle={onToggle} color={SOFT} />
      </View>
      <View style={{ paddingHorizontal: 20, paddingBottom: 18 }}>
        <Text accessibilityLabel={shown || held === "None" ? `Total in funds: ${held}` : "Total in funds: hidden"}
          style={{ color: held === "None" ? QUIET : BRAND, fontFamily: FONT.serif, fontSize: 32, lineHeight: 40 }}>{say(held)}</Text>
        <Text style={{ color: QUIET, fontFamily: FONT.body, fontSize: 13, marginTop: 2 }}>
          {[`Held now in ${some(funds.books, "book", "books")}`, onCards === "None" ? null : `owed on cards and loans: ${say(onCards)}`].filter(Boolean).join(" · ")}
        </Text>
        {shares.length ? (
          // While amounts are hidden the split is too: the bar is plain.
          <View accessible={false} style={{ flexDirection: "row", gap: 3, height: 8, marginTop: 16 }}>
            {shown ? shares.map((s) => <View key={s.group} style={{ flexGrow: s.share, flexBasis: 0, minWidth: 6, borderRadius: 4, backgroundColor: SHADE[s.group] }} />)
              : <View style={{ flex: 1, borderRadius: 4, backgroundColor: LINE }} />}
          </View>
        ) : null}
        {groups.length ? (
          <View style={{ marginTop: 12, gap: 8 }}>
            {groups.map((g) => (
              <View key={g.group} style={{ flexDirection: "row", alignItems: "center", gap: 10 }}>
                <View style={{ width: 8, height: 8, borderRadius: 4, backgroundColor: SHADE[g.group] || QUIET }} />
                <Text style={{ flex: 1, color: SOFT, fontFamily: FONT.body, fontSize: 14 }}>{g.label}</Text>
                <Text style={{ color: BRIGHT, fontFamily: FONT.strong, fontSize: 14, flexShrink: 1, textAlign: "right" }}>
                  {say(perCurrency(g.currencies.map((c) => ({ currency: c.currency, amount: c.held }))))}
                </Text>
              </View>
            ))}
          </View>
        ) : null}
      </View>
      <FigureLine icon={Sprout} label="Invested" value={perCurrency(invested.currencies.map((c) => ({ currency: c.currency, amount: c.principal })))} say={say}
        note={invested.count ? `In ${some(invested.count, "investment", "investments")}, not counted in the funds` : "Nothing invested right now"}
        onPress={onInvestments} hint="Opens Investments" />
      {debts ? (
        <FigureLine icon={Landmark} label="Family debt" owed value={perCurrency(debts.currencies.map((c) => ({ currency: c.currency, amount: c.owed })))} say={say}
          note={debts.count ? `Still owed on ${some(debts.count, "debt", "debts")}` : "Nothing borrowed right now"}
          onPress={() => onOpen("/family-debt")} hint="Opens Family debt" />
      ) : null}
      {dealTotalRows(totals).map((t) => {
        const about = DEAL_LINE[t.key];
        return <FigureLine key={t.key} icon={about.icon} label={t.label} owed={about.owed} value={perCurrency(t.rows)} say={say} note={about.note} onPress={() => onOpen(about.path)} hint={about.hint} />;
      })}
    </MoneyCard>
  );
}
