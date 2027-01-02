/** The bank or mobile money charge on one record: add it, change it or remove it, from the record's sheet. The charge stays joined to its record. */
import { useEffect, useState } from "react";
import { View } from "react-native";
import { Body, LinkButton, PrimaryButton, Sheet, useToast } from "./ui";
import { ChargeLine, useCharge } from "./ChargeLine";
import { MoneyField } from "./MoneyField";
import { errorText } from "@/lib/api";
import { editedChargeAmount } from "@/lib/charges";
import { type Tx } from "@/lib/finance";
import { useSession } from "@/lib/session";

export function RecordCharge({ tx, base, onChanged }: { tx: Tx; base: string; onChanged: () => void }) {
  const { call } = useSession();
  const toast = useToast();
  const [editing, setEditing] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const has = tx.charge || null;
  const c = useCharge({ accountId: tx.account_id || "", amount: tx.amount || "", currency: tx.currency, open: editing, itemKey: tx.id });
  useEffect(() => {
    if (!editing) return;
    setError(null);
    if (has) c.setEdit({ mode: "typed", typed: has.amount, movement: has.movement || "" });
    // Seeded once, when the sheet opens.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [editing]);
  useEffect(() => { setError(null); }, [tx.id]);
  if (!tx.actions?.charge) return null;

  async function send(amount: string, movement: string, said: string) {
    if (busy) return;
    setBusy(true);
    setError(null);
    try {
      await call(`${base}/transactions/${tx.id}/charge/`, { method: "POST", body: JSON.stringify({ amount, ...(movement ? { movement } : {}) }) });
      toast(said);
      setEditing(false);
      onChanged();
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  }

  async function save() {
    if (busy) return;
    setBusy(true);
    setError(null);
    try {
      const worked = await c.ready();
      const out = editedChargeAmount({ shown: c.shows, edit: c.edit, worked: worked.charge || "", hasCharge: Boolean(has) });
      if (out.problem) return setError(out.problem);
      if (out.amount === null) return setEditing(false);
      await call(`${base}/transactions/${tx.id}/charge/`, { method: "POST", body: JSON.stringify({ amount: out.amount, ...((worked.charge_movement || c.movement) && c.shows ? { movement: worked.charge_movement || c.movement } : {}) }) });
      toast(out.amount ? "Charge saved" : "Charge removed");
      setEditing(false);
      onChanged();
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  }

  const typed = c.edit.mode === "typed" ? c.edit.typed : has?.amount || "";
  return (
    <View style={{ marginTop: 6 }}>
      <View style={{ flexDirection: "row", flexWrap: "wrap", gap: 8 }}>
        {has ? (
          <>
            <LinkButton label="Change the charge" onPress={() => setEditing(true)} />
            <LinkButton label="Remove the charge" danger onPress={() => void send("", "", "Charge removed")} />
          </>
        ) : <LinkButton label="Add a charge" onPress={() => setEditing(true)} />}
      </View>
      {error && !editing ? <Body tone="danger" style={{ marginBottom: 8 }}>{error}</Body> : null}
      <Sheet open={editing} title={has ? "Change the charge" : "Add a charge"} onClose={() => setEditing(false)}>
        {c.shows ? <ChargeLine c={c} /> : <MoneyField label={`Charge${tx.currency ? ` (${tx.currency})` : ""}`} value={typed} onChangeText={(v) => c.setEdit({ ...c.edit, mode: "typed", typed: v })} />}
        {error ? <Body tone="danger" style={{ marginBottom: 8 }}>{error}</Body> : null}
        <PrimaryButton label="Save" busy={busy} onPress={() => void save()} />
      </Sheet>
    </View>
  );
}
