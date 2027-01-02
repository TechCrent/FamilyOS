import { HOME_CURRENCY } from "@/lib/choices";
import { useEffect, useState } from "react";
import { Pressable, Text, View } from "react-native";
import { router } from "expo-router";
import { Briefcase, Handshake, Sprout, X } from "lucide-react-native";
import { Body, Card, Chips, Dropdown, Meta, PrimaryButton, SecondaryButton, Sheet, TextField, useToast } from "./ui";
import { DateField } from "./DateField";
import { MoneyField } from "./MoneyField";
import { MoreOptions } from "./MoreOptions";
import { BookPicker } from "./DealBook";
import { PartnerSheet } from "./DealPartners";
import { InfoButton, PlaceChoice } from "./PlaceParts";
import { FONT } from "./fonts";
import { TourTarget } from "./Tour";
import { useTheme } from "./theme";
import { errorText } from "@/lib/api";
import { createPayload, HOLDER_CHOICES, percentProblem, SPLIT_CHOICES, type DealDetail, type PartnerDraft, type Split } from "@/lib/deals";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";

/** Starting a deal: Private or Family first, then the short form. The rest is under More. */
export function NewDeal({ open, onClose, onMade }: { open: boolean; onClose: () => void; onMade: (d: DealDetail) => void }) {
  const [choice, setChoice] = useState<"private" | "family" | null>(null);
  useEffect(() => { if (!open) setChoice(null); }, [open]);
  return (
    <>
      <PlaceChoice open={open && choice === null} noun="deal" title="Start a deal" onClose={onClose} onPick={setChoice} />
      {choice ? <DealForm ownership={choice} onClose={onClose} onMade={onMade} /> : null}
    </>
  );
}

function DealForm({ ownership, onClose, onMade }: { ownership: "private" | "family"; onClose: () => void; onMade: (d: DealDetail) => void }) {
  const { call } = useSession();
  const toast = useToast();
  const wards = useApi<{ child: { id: string; name: string } }[]>(ownership === "private" ? "/finance/children/" : null);
  const [name, setName] = useState("");
  const [what, setWhat] = useState("");
  const [currency, setCurrency] = useState(HOME_CURRENCY);
  const [holder, setHolder] = useState<"us" | "partner">("us");
  const [profit, setProfit] = useState<Split>("money");
  const [loss, setLoss] = useState<Split>("money");
  const [startsOn, setStartsOn] = useState("");
  const [endsOn, setEndsOn] = useState("");
  const [expected, setExpected] = useState("");
  const [ours, setOurs] = useState("");
  const [notes, setNotes] = useState("");
  const [entity, setEntity] = useState("");
  const [account, setAccount] = useState("");
  const [forWhom, setForWhom] = useState("");
  const [partners, setPartners] = useState<PartnerDraft[]>([]);
  const [addingPartner, setAddingPartner] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const agreed = profit === "agreed" || loss === "agreed";

  async function submit() {
    if (!name.trim()) return setError("Give the deal a name.");
    const problem = agreed ? percentProblem([ours, ...partners.map((p) => p.percent)]) : null;
    if (problem) return setError(problem);
    setBusy(true);
    setError(null);
    try {
      const body = createPayload({ ownership, name, what, currency, holder, profit_split: profit, loss_split: loss, starts_on: startsOn, ends_on: endsOn, expected_return: expected,
        our_percent: agreed ? ours : "", notes, entity_id: entity, account_id: account, owner_person_id: forWhom, run_by_person_id: "", partners });
      const made = await call<DealDetail>("/deals/", { method: "POST", body: JSON.stringify(body) });
      toast(partners.some((p) => p.person_id) ? "Deal made. Your family partners are asked to say yes." : "Deal made.");
      onClose();
      onMade(made);
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Sheet open title={ownership === "private" ? "Start a private deal" : "Start a family deal"} onClose={onClose}>
      <View style={{ paddingBottom: 8 }}>
        <TextField label="Deal name" value={name} onChangeText={setName} placeholder="For example, Land by the river" />
        {ownership === "private" && (wards.data || []).length ? (
          <>
            <Meta style={{ marginBottom: 6 }}>Who is it for?</Meta>
            <Dropdown label="Who is it for?" value={forWhom} onChange={setForWhom} options={[{ id: "", label: "Me" }, ...(wards.data || []).map((w) => ({ id: w.child.id, label: w.child.name }))]} />
            <View style={{ height: 16 }} />
          </>
        ) : null}
        <View style={{ flexDirection: "row", alignItems: "center", justifyContent: "space-between" }}>
          <Meta>Who holds the money?</Meta>
          <InfoButton infoKey="deal_money" />
        </View>
        <Chips label="Who holds the money?" value={holder} onChange={setHolder} options={HOLDER_CHOICES} />
        <View style={{ height: 12 }} />
        <Meta style={{ marginBottom: 6 }}>Partners</Meta>
        {partners.map((p) => (
          <View key={p.key} style={{ flexDirection: "row", alignItems: "center", justifyContent: "space-between", paddingVertical: 4 }}>
            <Body style={{ flex: 1 }}>{`${p.person_id ? "Family: " : ""}${p.name || "Family member"}${p.percent ? ` (${p.percent}%)` : ""}`}</Body>
            <Pressable accessibilityRole="button" accessibilityLabel="Remove this partner" hitSlop={8} onPress={() => setPartners(partners.filter((x) => x.key !== p.key))}><X size={18} color="#888" /></Pressable>
          </View>
        ))}
        <SecondaryButton label="Add a partner" onPress={() => setAddingPartner(true)} />
        <View style={{ height: 12 }} />
        <MoreOptions label="More">
          <TextField label="What is it?" value={what} onChangeText={setWhat} multiline style={{ minHeight: 70, textAlignVertical: "top" }} />
          <TextField label="Currency" value={currency} onChangeText={setCurrency} autoCapitalize="characters" hint="One currency for the whole deal." />
          <DateField label="Starts on" value={startsOn} onChange={setStartsOn} />
          <DateField label="Ends on" value={endsOn} onChange={setEndsOn} />
          <MoneyField label="Expected return" value={expected} onChangeText={setExpected} hint="Optional." />
          <View style={{ flexDirection: "row", alignItems: "center", justifyContent: "space-between" }}>
            <Meta>How is the profit shared?</Meta>
            <InfoButton infoKey="deal_split" />
          </View>
          <Chips label="How is the profit shared?" value={profit} onChange={setProfit} options={SPLIT_CHOICES} />
          <View style={{ height: 12 }} />
          <Meta style={{ marginBottom: 6 }}>And a loss?</Meta>
          <Chips label="And a loss?" value={loss} onChange={setLoss} options={SPLIT_CHOICES} />
          {agreed ? <TextField label="Our share (%)" hint="The family's percentage." value={ours} onChangeText={setOurs} keyboardType="decimal-pad" /> : null}
          <View style={{ height: 12 }} />
          <Meta style={{ marginBottom: 6 }}>Book and account for the money (you can choose later)</Meta>
          <BookPicker ownership={ownership} entityId={entity} accountId={account} currency={currency.trim().toUpperCase()} onChange={(e, a) => { setEntity(e); setAccount(a); }} />
          <View style={{ height: 12 }} />
          <TextField label="Notes" value={notes} onChangeText={setNotes} multiline style={{ minHeight: 70, textAlignVertical: "top" }} />
        </MoreOptions>
        {error ? <Body tone="danger" style={{ marginTop: 8 }}>{error}</Body> : null}
        <View style={{ height: 12 }} />
        <PrimaryButton label="Make the deal" busy={busy} onPress={() => void submit()} />
      </View>
      <PartnerSheet open={addingPartner} title="Add a partner" needPercent={agreed} taken={partners.map((p) => p.person_id)} onClose={() => setAddingPartner(false)}
        onSave={(p) => setPartners([...partners, p])} />
    </Sheet>
  );
}
