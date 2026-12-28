/**
 * Investments in a list: name, where the money went,
 * amount, expected return and the next date, with a late flag. Amounts follow the eye.
 */
import { View } from "react-native";
import { router } from "expo-router";
import { Bitcoin, Briefcase, Building2, CandlestickChart, Landmark, PiggyBank, Sprout } from "lucide-react-native";
import { Row, Rows, type Icon } from "./ui";
import { ProgressLine } from "./InvestmentProgress";
import { money } from "@/lib/finance";
import { dueWords, type InvestmentRow } from "@/lib/investments";

const ICONS: Record<string, Icon> = {
  tbill: Landmark, bond: Landmark, fixed_deposit: PiggyBank, digital_asset: Bitcoin, business_stake: Briefcase, shares: CandlestickChart, real_estate: Building2, other: Sprout,
};

export function InvestmentRows({ rows, mask }: { rows: InvestmentRow[]; mask: (text: string) => string }) {
  return (
    <Rows>
      {rows.map((r) => {
        const amount = r.capital !== null ? mask(money(r.capital, r.currency)) : null;
        const status = r.late
          ? { label: `${r.late} late`, tone: "danger" as const }
          : r.confirmation === "unconfirmed"
            ? { label: "Confirm", tone: "warning" as const }
            : r.confirmation === "disputed"
              ? { label: "Disputed", tone: "warning" as const }
              : r.status !== "active"
                ? { label: r.status_label, tone: "neutral" as const }
                : null;
        return (
          <View key={r.id}>
          <Row
            icon={ICONS[r.kind] || Sprout}
            tour="investment.first" title={r.name}
            meta={[r.platform, r.return_label !== "Not agreed" ? r.return_label : null, r.status === "active" && r.next !== null && !r.progress ? dueWords(r.next) : null].filter(Boolean).join(" · ")}
            aside={amount}
            status={status}
            onPress={() => router.push({ pathname: "/investment/[id]", params: { id: r.id } })}
          />
          {r.progress && r.status === "active" && r.amount_invested !== null ? <ProgressLine progress={r.progress} /> : null}
          </View>
        );
      })}
    </Rows>
  );
}
