/**
 * Your money history: money paid to you (requests,
 * loans, claims) and money you paid (contributions, repayments), across every fund.
 */
import { ArrowDownLeft, ArrowLeftRight, ArrowUpRight, Handshake, Sprout } from "lucide-react-native";
import { router } from "expo-router";
import { Row, Rows } from "./ui";
import { formatDate, labelFor, statusTone } from "@/lib/format";
import { maskFigures, money } from "@/lib/finance";
import { chargeNote } from "@/lib/charges";

export type MyMoney = {
  id: string;
  reference: string;
  date: string;
  /** From your side: in = paid to you, out = you paid. */
  direction: "in" | "out";
  amount: string | null;
  currency: string;
  fund: string;
  fund_id: string;
  kind_label: string;
  status: string;
  description: string;
};

export function MoneyHistoryRows({ rows }: { rows: MyMoney[] }) {
  return (
    <Rows>
      {rows.map((r) => (
        <Row
          key={r.id}
          icon={r.direction === "in" ? ArrowDownLeft : ArrowUpRight}
          strong={false}
          title={r.description || r.kind_label}
          meta={[r.direction === "in" ? `From ${r.fund}` : `To ${r.fund}`, formatDate(r.date)].join(" · ")}
          aside={r.amount === null ? undefined : `${r.direction === "in" ? "+" : "−"}${money(r.amount, r.currency)}`}
          asideTone={r.status === "reversed" || r.status === "cancelled" ? "move" : r.direction}
          status={r.status === "settled" || r.status === "reconciled" ? null : { label: labelFor(r.status), tone: statusTone(r.status) }}
        />
      ))}
    </Rows>
  );
}


/** A movement in a book (the History across books you may read): seen from the book's side. */
export type BookMoney = {
  id: string;
  reference: string;
  date: string;
  /** in = into the book, out = paid out of it, move = between its own accounts. */
  direction: "in" | "out" | "move";
  amount: string | null;
  currency: string;
  fund: string;
  fund_id: string;
  account: string;
  to_account: string | null;
  kind_label: string;
  status: string;
  description: string;
  category: string | null;
  /** Set when the record is about an investment: tapping opens it. */
  investment_id?: string | null;
  /** Its bank or mobile money charge, when the server says so. */
  charge?: { amount: string } | null;
  /** Set on a charge itself: the record it belongs to. */
  charge_of?: { id: string; reference: string } | null;
  /** Set when the record is about a deal you may open. */
  deal_id?: string | null;
  /** An investment paid from outside the books: it moved no money in or out of an account. */
  outside_books?: boolean;
};

export function BookMoneyRows({ rows, mask = (t: string) => t }: { rows: BookMoney[]; mask?: (text: string) => string }) {
  return (
    <Rows>
      {rows.map((r) => (
        <Row
          key={r.id}
          icon={r.investment_id ? Sprout : r.deal_id ? Handshake : r.direction === "in" ? ArrowDownLeft : r.direction === "out" ? ArrowUpRight : ArrowLeftRight}
          strong={false}
          title={r.description || r.kind_label}
          meta={[r.fund, r.investment_id ? [r.kind_label, r.account].filter(Boolean).join(" \u00b7 ") : r.direction === "move" ? `${r.account} → ${r.to_account || ""}` : r.account, r.category, formatDate(r.date),
            // The charge's figure follows the eye like every other amount.
            r.charge ? maskFigures(chargeNote(r.charge.amount, r.currency), mask) : null]
            .filter(Boolean).join(" \u00b7 ")}
          onPress={r.investment_id ? () => router.push({ pathname: "/investment/[id]", params: { id: r.investment_id as string } }) : r.deal_id ? () => router.push({ pathname: "/deal/[id]", params: { id: r.deal_id as string } }) : undefined}
          aside={r.amount === null ? undefined : mask(`${r.direction === "in" ? "+" : r.direction === "out" ? "\u2212" : ""}${money(r.amount, r.currency)}`)}
          asideTone={r.status === "reversed" || r.status === "cancelled" || r.direction === "move" ? "move" : r.direction}
          status={r.status === "settled" || r.status === "reconciled" ? null : { label: labelFor(r.status), tone: statusTone(r.status) }}
        />
      ))}
    </Rows>
  );
}
