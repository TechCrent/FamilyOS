/**
 * Family debt on the phone: money the family has borrowed.
 * The total still owed per currency, each debt with how far it is repaid, and the paid-off ones apart.
 * The server decides who sees a debt and what they may do (`actions`); nothing here widens that.
 */
import { Text, View } from "react-native";
import { Landmark } from "lucide-react-native";
import { FONT } from "./fonts";
import { useTheme } from "./theme";
import { Card, Meta, Row, Rows, greenText } from "./ui";
import { money } from "@/lib/finance";
import { formatDate } from "@/lib/format";
import type { DebtOverview, DebtRow } from "@/lib/familyDebt";

/** A bar from nothing repaid to all of it. Solid colours only; red once a payment is late. */
export function DebtBar({ percent, late, label }: { percent: number; late?: boolean; label: string }) {
  const { colors } = useTheme();
  const shown = Math.min(100, Math.max(0, percent));
  return (
    <View accessible accessibilityRole="progressbar" accessibilityLabel={label} accessibilityValue={{ min: 0, max: 100, now: shown }}
      style={{ height: 6, borderRadius: 3, backgroundColor: colors.border, overflow: "hidden" }}>
      <View style={{ width: `${shown === 0 ? 0 : Math.max(2, shown)}%`, height: 6, backgroundColor: late ? colors.danger : colors.accent }} />
    </View>
  );
}

/** What is owed, per currency, never added across currencies. */
export function DebtTotals({ totals, mask }: { totals: DebtOverview["totals"]; mask: (text: string) => string }) {
  const { colors } = useTheme();
  return (
    <Card style={{ marginTop: 12 }}>
      <View style={{ padding: 16, gap: 4 }}>
        <Meta>Still owed</Meta>
        {totals.length ? totals.map((t) => (
          <Text key={t.currency} accessibilityLabel={`Still owed, ${mask(money(t.owed, t.currency))}`}
            style={{ color: greenText(colors), fontFamily: FONT.serif, fontSize: 26 }}>{mask(money(t.owed, t.currency))}</Text>
        )) : <Text style={{ color: colors["text-secondary"], fontFamily: FONT.serif, fontSize: 22 }}>Nothing</Text>}
        <Meta>Money the family has borrowed, with interest due today.</Meta>
      </View>
    </Card>
  );
}

function meta(d: DebtRow, mask: (text: string) => string): string {
  const next = d.next && d.overdue ? `was due ${formatDate(d.next.on)}` : null;
  return [d.fund.name, d.settled ? `${mask(money(d.borrowed, d.currency))} borrowed` : `${mask(money(d.repaid, d.currency))} repaid of ${mask(money(d.borrowed, d.currency))}`, next].filter(Boolean).join(" · ");
}

/** The debts, each with its bar. Opening one is the screen's business. */
export function DebtRows({ rows, mask, onOpen }: { rows: DebtRow[]; mask: (text: string) => string; onOpen: (d: DebtRow) => void }) {
  return (
    <Rows>
      {rows.map((d) => (
        <View key={d.id}>
          <Row
            icon={Landmark}
            title={d.lender}
            meta={meta(d, mask)}
            metaDanger={d.overdue}
            aside={d.settled ? "Paid off" : mask(money(d.left, d.currency))}
            status={d.settled ? { label: d.forgiven !== "0.00" ? "Let go" : "Paid off", tone: "success" } : d.overdue ? { label: "Overdue", tone: "danger" } : d.waiting ? { label: `${d.waiting.what} asked`, tone: "warning" } : null}
            onPress={() => onOpen(d)}
            accessibilityLabel={`${d.lender}, ${d.settled ? "paid off" : `${mask(money(d.left, d.currency))} left`}${d.overdue ? ", overdue" : ""}. Tap for more.`}
          />
          {!d.settled ? (
            <View style={{ paddingHorizontal: 16, paddingBottom: 12, gap: 6 }}>
              <DebtBar percent={Number(d.progress)} late={d.overdue} label={`${d.progress} percent repaid`} />
              {d.next ? <Meta>{`Next payment ${mask(money(d.next.amount, d.currency))} on ${formatDate(d.next.on)}`}</Meta> : <Meta>No date set</Meta>}
            </View>
          ) : null}
        </View>
      ))}
    </Rows>
  );
}
