/** "Mark as paid" on a payment, or "Release it" on an approved claim (from one of the keeper's own accounts): one short sheet that also shows
 * the bank or mobile money charge, so the whole cost is recorded together. */
import { useEffect, useState } from "react";
import { Body, Meta, PrimaryButton, Sheet } from "./ui";
import { ChargeLine, useCharge } from "./ChargeLine";
import { DateField } from "./DateField";
import { SearchSelect } from "./SearchSelect";
import { errorText } from "@/lib/api";
import { ISO_DATE } from "@/lib/dates";
import { toDateParam } from "@/lib/format";
import { money, type Payment } from "@/lib/finance";

type Extra = { charge?: string; charge_movement?: string; account_id?: string; date?: string };

export function SettleSheet({ payment, accountId, onClose, onSettle }: { payment: Payment | null; accountId: string; onClose: () => void; onSettle: (extra: Extra) => Promise<void> }) {
  const release = Boolean(payment?.waits_for_keeper);
  const mine = payment?.release_from || [];
  const [picked, setPicked] = useState("");
  const [date, setDate] = useState(toDateParam(new Date()));
  // Only one account to choose from is chosen already.
  const from = release ? picked || (mine.length === 1 ? mine[0].id : "") : accountId;
  const charge = useCharge({ accountId: from, amount: payment?.amount || "", currency: payment?.currency, open: Boolean(payment), itemKey: payment?.id });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // One payment's problem, account or date is never carried to the next.
  useEffect(() => { setError(null); setPicked(""); setDate(toDateParam(new Date())); }, [payment?.id]);
  if (!payment) return null;
  async function save() {
    if (release && !from) return setError("Choose which of your accounts it comes from.");
    if (release && !ISO_DATE.test(date)) return setError("Write the date as day/month/year.");
    setBusy(true);
    setError(null);
    try {
      await onSettle({ ...(await charge.ready()), ...(release ? { account_id: from, date } : {}) });
      onClose();
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  }
  const what = `${money(payment.amount, payment.currency)} to ${payment.payee}`;
  return (
    <Sheet open title={release ? `Release ${what}` : `${what} has been paid?`} onClose={onClose}>
      <Meta style={{ marginBottom: 12 }}>{release ? [payment.description, payment.to_you ? "This one is yours, so it's recorded as paid to yourself." : null].filter(Boolean).join("\n") : "It is taken out of the account's money now."}</Meta>
      {release ? (
        <>
          {mine.length > 1
            ? <SearchSelect label="From which of your accounts" value={from} anyLabel="Choose one" placeholder="Type an account name" onChange={setPicked} options={mine.map((a) => ({ id: a.id, label: a.name }))} />
            : <Meta style={{ marginBottom: 12 }}>{`From ${mine[0]?.name || "your account"}`}</Meta>}
          <DateField label="Date" value={date} onChange={setDate} max={toDateParam(new Date())} />
        </>
      ) : null}
      <ChargeLine c={charge} />
      {error ? <Body tone="danger" style={{ marginBottom: 8 }}>{error}</Body> : null}
      <PrimaryButton label={release ? "Release" : "Paid"} onPress={() => void save()} busy={busy} />
    </Sheet>
  );
}
