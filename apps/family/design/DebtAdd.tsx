import { useRef } from "react";
import { ChoiceSheet } from "./ChoiceSheet";
import { CURRENCIES, HOME_CURRENCY } from "@/lib/choices";
import { isAmount } from "@/lib/finance";
import { newKey } from "@/lib/debts";
import { toDateParam } from "@/lib/format";
import { ISO_DATE } from "@/lib/dates";

const OUTSIDE = "outside";

/** Add a debt: lent or owed, with whom (a family member or someone outside), the amount, what for, when, and an optional pay-back date. */
export function DebtAdd({ open, people, onClose, onAdd }: {
  open: boolean;
  people: { person_id: string; name: string }[];
  onClose: () => void;
  onAdd: (body: Record<string, string>) => Promise<void>;
}) {
  // One key per try: a second tap, or a retry after a bad connection, adds it once.
  const key = useRef(newKey());
  const today = toDateParam(new Date());
  return (
    <ChoiceSheet
      open={open}
      title="Add a debt"
      intro="They are asked to agree, and it counts once they do. Someone outside the family is private to you."
      submitLabel="Add"
      fields={[
        { name: "direction", label: "I", kind: "choice", initial: "lent", options: [{ id: "lent", label: "lent money" }, { id: "borrowed", label: "owe money" }] },
        { name: "who", label: "With", kind: "choice", required: true, options: [...people.map((p) => ({ id: p.person_id, label: p.name })), { id: OUTSIDE, label: "Someone outside the family" }] },
        { name: "outside_name", label: "Their name", required: true, when: (v) => v.who === OUTSIDE },
        { name: "amount", label: "Amount", money: true, required: true, check: (v) => (isAmount(v) ? null : "Enter an amount more than zero.") },
        { name: "currency", label: "Currency", kind: "choice", initial: HOME_CURRENCY, options: CURRENCIES.map((c) => ({ id: c.value, label: c.label })) },
        { name: "reason", label: "What was it for?", required: true },
        { name: "happened_on", label: "When", kind: "date", initial: today, required: true, check: (v) => (ISO_DATE.test(v) && v <= today ? null : "That can't be in the future.") },
        { name: "pay_back_by", label: "Pay back by (optional)", kind: "date", hint: "You are reminded 3 days before, on the day, and each week after." },
      ]}
      onClose={onClose}
      onSubmit={async (v) => {
        const outside = v.who === OUTSIDE;
        await onAdd({ ...v, person_id: outside ? "" : v.who, outside_name: outside ? v.outside_name : "", client_key: key.current });
        key.current = newKey();
      }}
    />
  );
}
