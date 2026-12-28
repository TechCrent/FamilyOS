import { ArrowDownLeft, ArrowUpRight } from "lucide-react-native";
import { Row } from "./ui";
import { formatDate } from "@/lib/format";
import { money } from "@/lib/finance";
import type { Debt } from "@/lib/debts";

/** One line for a debt. Green is money owed to me; the warning colour only shows when it is overdue. */
export function DebtRow({ debt, mask, onPress }: { debt: Debt; mask: (text: string) => string; onPress: () => void }) {
  const lent = debt.side === "lender";
  const open = debt.status === "agreed";
  const shown = open ? debt.left : debt.amount;
  const meta = [
    debt.reason,
    open && Number(debt.waiting) > 0 ? "a payment is waiting" : null,
    open && debt.pay_back_by ? `${debt.overdue ? "was due" : "pay back by"} ${formatDate(debt.pay_back_by)}` : null,
    debt.dispute ? "in dispute" : null,
    !open && debt.status !== "waiting" ? debt.status_label.toLowerCase() : null,
  ].filter(Boolean).join(" · ");
  const status = debt.needs_me ? { label: "Needs your answer", tone: "warning" as const }
    : debt.status === "waiting" ? { label: "Waiting for a yes", tone: "neutral" as const }
    : debt.overdue ? { label: "Overdue", tone: "danger" as const } : null;
  return (
    <Row
      icon={lent ? ArrowUpRight : ArrowDownLeft}
      title={debt.other}
      meta={meta}
      metaDanger={debt.overdue}
      aside={mask(money(shown, debt.currency))}
      asideTone={lent && open ? "in" : undefined}
      status={status}
      onPress={onPress}
      accessibilityLabel={`${lent ? "You lent" : "You owe"} ${debt.other}, ${mask(money(shown, debt.currency))}. ${debt.reason}.`}
    />
  );
}
