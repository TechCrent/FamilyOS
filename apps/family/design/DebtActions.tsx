import { View } from "react-native";
import { PrimaryButton, QuietButton, SecondaryButton } from "./ui";
import type { DebtDetail } from "@/lib/debts";

/** Which sheet the debt screen has open. */
export type DebtSheet =
  | { kind: "repay" | "forgive" | "decline" | "dispute" }
  | { kind: "change"; change?: string; mine?: boolean }
  | { kind: "refuse"; repayment: string }
  | { kind: "refuse_change"; change: string }
  | { kind: "book"; repayment?: string };

/** What this person can do with the debt next. The server says which (`actions`); nothing is guessed here. */
export function DebtActionsBar({ debt, onSheet, onQuick }: {
  debt: DebtDetail;
  onSheet: (s: DebtSheet) => void;
  onQuick: (body: Record<string, unknown>, done?: string) => void;
}) {
  const a = debt.actions;
  return (
    <View style={{ gap: 10, marginTop: 16 }}>
      {a.answer ? (
        <>
          <PrimaryButton label="Yes, that's right" onPress={() => onQuick({ action: "answer", accept: true }, "Agreed")} />
          <SecondaryButton label="No" onPress={() => onSheet({ kind: "decline" })} />
        </>
      ) : null}
      {a.edit ? <SecondaryButton label="Change it and ask again" onPress={() => onSheet({ kind: "change" })} /> : null}
      {a.repay ? <PrimaryButton label={debt.side === "lender" ? "Record a payment they made" : "I paid some back"} onPress={() => onSheet({ kind: "repay" })} /> : null}
      {a.forgive ? <SecondaryButton label="Forgive some or all" onPress={() => onSheet({ kind: "forgive" })} /> : null}
      {a.add_to_book ? <SecondaryButton label="Add to my book" onPress={() => onSheet({ kind: "book" })} /> : null}
      {a.change && !a.edit ? <SecondaryButton label="Change it" onPress={() => onSheet({ kind: "change" })} /> : null}
      {a.remind ? <SecondaryButton label="Send a reminder" onPress={() => onQuick({ action: "remind" }, "Reminder sent")} /> : null}
      {a.dispute ? <QuietButton label="Something is wrong" onPress={() => onSheet({ kind: "dispute" })} /> : null}
      {a.close_dispute ? <SecondaryButton label="Close the dispute" onPress={() => onQuick({ action: "close_dispute" }, "Closed on your side")} /> : null}
      {a.withdraw ? <QuietButton danger label={debt.outside ? "Remove it" : "Take it back"} onPress={() => onQuick({ action: "withdraw" }, "Taken back")} /> : null}
    </View>
  );
}
