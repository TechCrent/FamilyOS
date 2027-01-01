"use client";

/**
 * Money on a property page (rent, deposits, repair estimates and limits, valuations, encumbrances) follows the one eye
 * for every money page: stars until it is pressed. These figures carry no colour or sign, so nothing else gives them away.
 */
import { Eye, EyeOff } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { useAmountsShown } from "@/lib/amountsShown";
import { hideAmount } from "@/lib/moneyPages";
import { formatMoney } from "@/lib/format";

/** `show(value, currency)` for the figures; `eye` is the button, or nothing when the section has no money to hide. */
export function useMoneyEye(hasMoney: boolean) {
  const [shown, setShown] = useAmountsShown();
  const show = (value: string | number | null | undefined, currency: string | null | undefined) => {
    const text = formatMoney(value, currency || "");
    return shown || !text ? text : hideAmount(text);
  };
  const eye = hasMoney ? (
    <Button type="button" variant="quiet" size="small" aria-pressed={shown} onClick={() => setShown((v) => !v)}>
      {shown ? <Eye size={16} aria-hidden /> : <EyeOff size={16} aria-hidden />} {shown ? "Hide amounts" : "Show amounts"}
    </Button>
  ) : null;
  return { show, eye, shown };
}
