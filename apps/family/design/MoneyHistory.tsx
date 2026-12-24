/**
 * Your money history: money paid to you (requests,
 * loans, claims) and money you paid (contributions, repayments), across every fund.
 */
import { ArrowDownLeft, ArrowLeftRight, ArrowUpRight } from "lucide-react-native";
import { Row, Rows } from "./ui";
import { formatDate, labelFor, statusTone } from "@/lib/format";
import { money } from "@/lib/finance";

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
};

export function BookMoneyRows({ rows, mask = (t: string) => t }: { rows: BookMoney[]; mask?: (text: string) => string }) {
  return (
    <Rows>
      {rows.map((r) => (
        <Row
          key={r.id}
          icon={r.direction === "in" ? ArrowDownLeft : r.direction === "out" ? ArrowUpRight : ArrowLeftRight}
          strong={false}
          title={r.description || r.kind_label}
          meta={[r.fund, r.direction === "move" ? `${r.account} → ${r.to_account || ""}` : r.account, r.category, formatDate(r.date)]
            .filter(Boolean).join(" \u00b7 ")}
          aside={r.amount === null ? undefined : mask(`${r.direction === "in" ? "+" : r.direction === "out" ? "\u2212" : ""}${money(r.amount, r.currency)}`)}
          asideTone={r.status === "reversed" || r.status === "cancelled" || r.direction === "move" ? "move" : r.direction}
          status={r.status === "settled" || r.status === "reconciled" ? null : { label: labelFor(r.status), tone: statusTone(r.status) }}
        />
      ))}
    </Rows>
  );
}
