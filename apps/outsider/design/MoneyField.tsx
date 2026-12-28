import { useState, type ComponentProps } from "react";
import { TextField } from "./ui";
import { displayMoney, editMoney, inferCaret, MONEY_DECIMALS } from "@/lib/moneyInput";

type Props = Omit<ComponentProps<typeof TextField>, "value" | "onChangeText" | "keyboardType"> & {
  /** The plain amount, "1234.50". Never has commas. */
  value: string;
  onChangeText: (plain: string) => void;
  /** Decimals allowed. 2 for money; more for a unit price. */
  decimals?: number;
};

/** An amount box. Shows "1,234.50" while the value kept and handed back is the plain "1234.50". Same props as TextField. */
export function MoneyField({ value, onChangeText, decimals = MONEY_DECIMALS, ...rest }: Props) {
  const shown = displayMoney(value, decimals);
  const [selection, setSelection] = useState<{ start: number; end: number } | undefined>(undefined);
  return (
    <TextField
      placeholder="0.00"
      {...rest}
      keyboardType="decimal-pad"
      value={shown}
      selection={selection}
      onSelectionChange={(e) => {
        // Once the person moves the cursor themselves, stop forcing it.
        const now = e.nativeEvent.selection;
        if (selection && (now.start !== selection.start || now.end !== selection.end)) setSelection(undefined);
        rest.onSelectionChange?.(e);
      }}
      onChangeText={(text) => {
        const result = editMoney(shown, text, inferCaret(shown, text), decimals);
        setSelection({ start: result.caret, end: result.caret });
        onChangeText(result.plain);
      }}
    />
  );
}
