"use client";

import { useLayoutEffect, useRef, type InputHTMLAttributes } from "react";
import { displayMoney, editMoney, MONEY_DECIMALS } from "@/lib/moneyInput";

type Props = Omit<InputHTMLAttributes<HTMLInputElement>, "value" | "onChange" | "type"> & {
  /** The plain amount, "1234.50". Never has commas. */
  value: string;
  onChange: (plain: string) => void;
  /** Decimals allowed. 2 for money; more for a unit price. */
  decimals?: number;
};

/** An amount box: shows "1,234.50", keeps and hands back the plain "1234.50". The cursor stays where it was. */
export function MoneyInput({ value, onChange, decimals = MONEY_DECIMALS, ...props }: Props) {
  const ref = useRef<HTMLInputElement>(null);
  const pending = useRef<number | null>(null);
  const shown = displayMoney(value, decimals);
  useLayoutEffect(() => {
    const node = ref.current;
    if (node && pending.current !== null && document.activeElement === node) node.setSelectionRange(pending.current, pending.current);
    pending.current = null;
  });
  return (
    <input
      placeholder="0.00"
      {...props}
      ref={ref}
      type="text"
      inputMode="decimal"
      autoComplete="off"
      value={shown}
      onChange={(e) => {
        const result = editMoney(shown, e.target.value, e.target.selectionStart, decimals);
        pending.current = result.caret;
        onChange(result.plain);
        // When the plain value does not change (a refused key), React keeps the old text: put the cursor back anyway.
        if (result.plain === value) requestAnimationFrame(() => ref.current?.setSelectionRange(result.caret, result.caret));
      }}
    />
  );
}
