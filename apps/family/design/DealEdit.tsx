import { useEffect, useState } from "react";
import { View } from "react-native";
import { Body, Chips, Dropdown, Meta, PrimaryButton, Sheet, TextField, useToast } from "./ui";
import { DateField } from "./DateField";
import { MoneyField } from "./MoneyField";
import { InfoButton } from "./PlaceParts";
import { errorText } from "@/lib/api";
import { HOLDER_CHOICES, SPLIT_CHOICES, type DealDetail, type Split } from "@/lib/deals";
import type { Member } from "@/lib/people";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";

/** Change what a deal says. The currency and who holds the money can change only while no money is in it. */
export function EditDealSheet({ open, d, onClose, onDone }: { open: boolean; d: DealDetail; onClose: () => void; onDone: () => Promise<void> | void }) {
  const { call } = useSession();
  const toast = useToast();
  const [name, setName] = useState("");
  const [what, setWhat] = useState("");
  const [startsOn, setStartsOn] = useState("");
  const [endsOn, setEndsOn] = useState("");
  const [expected, setExpected] = useState("");
  const [notes, setNotes] = useState("");
  const [profit, setProfit] = useState<Split>("money");
  const [loss, setLoss] = useState<Split>("money");
  const [holder, setHolder] = useState<"us" | "partner">("us");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    if (!open) return;
    setName(d.name); setWhat(d.what || ""); setStartsOn(d.starts_on || ""); setEndsOn(d.ends_on || ""); setExpected(d.expected_return || ""); setNotes(d.notes || "");
    setProfit(d.profit_split); setLoss(d.loss_split); setHolder(d.holder); setError(null);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);
  const noMoney = d.moves.length === 0;
  async function save() {
    if (!name.trim()) return setError("Give the deal a name.");
    setBusy(true);
    setError(null);
    try {
      await call(`/deals/${d.id}/`, {
        method: "PATCH",
        body: JSON.stringify({ name: name.trim(), what: what.trim(), starts_on: startsOn || null, ends_on: endsOn || null, expected_return: expected.trim() || null, notes: notes.trim(),
          profit_split: profit, loss_split: loss, ...(noMoney ? { holder } : {}) }),
      });
      toast("Saved.");
      onClose();
      await onDone();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }
  return (
    <Sheet open={open} title="Edit the deal" onClose={onClose}>
      <View style={{ paddingBottom: 8 }}>
        <TextField label="Deal name" value={name} onChangeText={setName} />
        <TextField label="What is it?" value={what} onChangeText={setWhat} multiline style={{ minHeight: 70, textAlignVertical: "top" }} />
        <DateField label="Starts on" value={startsOn} onChange={setStartsOn} />
        <DateField label="Ends on" value={endsOn} onChange={setEndsOn} />
        {!d.amounts_hidden ? <MoneyField label="Expected return" value={expected} onChangeText={setExpected} hint="Optional." /> : null}
        <View style={{ flexDirection: "row", alignItems: "center", justifyContent: "space-between" }}><Meta>How is the profit shared?</Meta><InfoButton infoKey="deal_split" /></View>
        <Chips label="How is the profit shared?" value={profit} onChange={setProfit} options={SPLIT_CHOICES} />
        <View style={{ height: 12 }} />
        <Meta style={{ marginBottom: 6 }}>And a loss?</Meta>
        <Chips label="And a loss?" value={loss} onChange={setLoss} options={SPLIT_CHOICES} />
        <View style={{ height: 12 }} />
        {noMoney ? <><Meta style={{ marginBottom: 6 }}>Who holds the money?</Meta><Chips label="Who holds the money?" value={holder} onChange={setHolder} options={HOLDER_CHOICES} /><View style={{ height: 12 }} /></> : null}
        <TextField label="Notes" value={notes} onChangeText={setNotes} multiline style={{ minHeight: 70, textAlignVertical: "top" }} />
        {error ? <Body tone="danger">{error}</Body> : null}
        <PrimaryButton label="Save" onPress={() => void save()} busy={busy} />
      </View>
    </Sheet>
  );
}

/** Who runs a family deal: any family member who uses the app. */
export function RunnerSheet({ open, d, onClose, onDone }: { open: boolean; d: DealDetail; onClose: () => void; onDone: () => Promise<void> | void }) {
  const { call } = useSession();
  const toast = useToast();
  const members = useApi<Member[]>(open ? "/families/members/?with_generation=false" : null);
  const [person, setPerson] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { if (open) { setPerson(""); setError(null); } }, [open]);
  async function save() {
    if (!person) return setError("Choose who runs it.");
    setBusy(true);
    setError(null);
    try {
      await call(`/deals/${d.id}/`, { method: "PATCH", body: JSON.stringify({ run_by_person_id: person }) });
      toast("Saved.");
      onClose();
      await onDone();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }
  return (
    <Sheet open={open} title="Who runs it?" onClose={onClose}>
      <View style={{ paddingBottom: 8, gap: 10 }}>
        <Body tone="secondary">{d.run_by_name ? `${d.run_by_name} runs it now.` : "Choose a family member."}</Body>
        <Dropdown label="Who runs it?" value={person} onChange={setPerson} placeholder="Choose a family member" options={(members.data || []).filter((m) => !m.is_deceased && m.has_account).map((m) => ({ id: m.person_id, label: m.display_name }))} />
        {error ? <Body tone="danger">{error}</Body> : null}
        <PrimaryButton label="Save" onPress={() => void save()} busy={busy} />
      </View>
    </Sheet>
  );
}
