/** "Mark as paid" on a payment: one short sheet that also shows the bank or mobile money charge, so the whole cost is recorded together. */
import { useEffect, useState } from "react";
import { Body, Meta, PrimaryButton, Sheet } from "./ui";
import { ChargeLine, useCharge } from "./ChargeLine";
import { errorText } from "@/lib/api";
import { money, type Payment } from "@/lib/finance";

export function SettleSheet({ payment, accountId, onClose, onSettle }: { payment: Payment | null; accountId: string; onClose: () => void; onSettle: (charge: { charge?: string; charge_movement?: string }) => Promise<void> }) {
  const charge = useCharge({ accountId, amount: payment?.amount || "", currency: payment?.currency, open: Boolean(payment), itemKey: payment?.id });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // One payment's problem is never shown on the next.
  useEffect(() => { setError(null); }, [payment?.id]);
  if (!payment) return null;
  async function save() {
    setBusy(true);
    setError(null);
    try {
      await onSettle(await charge.ready());
      onClose();
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <Sheet open title={`${money(payment.amount, payment.currency)} to ${payment.payee} has been paid?`} onClose={onClose}>
      <Meta style={{ marginBottom: 12 }}>It is taken out of the account&apos;s money now.</Meta>
      <ChargeLine c={charge} />
      {error ? <Body tone="danger" style={{ marginBottom: 8 }}>{error}</Body> : null}
      <PrimaryButton label="Paid" onPress={() => void save()} busy={busy} />
    </Sheet>
  );
}
