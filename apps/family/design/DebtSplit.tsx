import { useEffect, useRef, useState } from "react";
import { View } from "react-native";
import { errorText } from "@/lib/api";
import { CURRENCIES, HOME_CURRENCY } from "@/lib/choices";
import { isAmount, money } from "@/lib/finance";
import { equalSplit, exactGap, fromCents, newKey } from "@/lib/debts";
import { toDateParam } from "@/lib/format";
import { ISO_DATE } from "@/lib/dates";
import { DateField } from "./DateField";
import { MoneyField } from "./MoneyField";
import { Body, CheckRow, Chips, Dropdown, ErrorNote, Meta, PrimaryButton, SecondaryButton, Sheet, TextField } from "./ui";

type Person = { person_id: string; name: string };
const OUT = "out:";

/** Split a cost: you paid, these people share it. Equal parts, or exact amounts that add up. */
export function DebtSplit({ open, me, people, onClose, onSplit }: {
  open: boolean;
  me: string | null;
  people: Person[];
  onClose: () => void;
  onSplit: (body: Record<string, unknown>) => Promise<void>;
}) {
  const today = toDateParam(new Date());
  const key = useRef(newKey());
  const [total, setTotal] = useState("");
  const [currency, setCurrency] = useState(HOME_CURRENCY);
  const [reason, setReason] = useState("");
  const [date, setDate] = useState(today);
  const [method, setMethod] = useState<"equal" | "exact">("equal");
  const [iShare, setIShare] = useState(true);
  const [chosen, setChosen] = useState<string[]>([]);
  const [outsiders, setOutsiders] = useState<string[]>([]);
  const [typed, setTyped] = useState("");
  const [parts, setParts] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    if (!open) return;
    setTotal(""); setReason(""); setDate(today); setMethod("equal"); setIShare(true); setChosen([]); setOutsiders([]); setTyped(""); setParts({}); setError(null);
  }, [open, today]);

  const sharers = [...(iShare && me ? [me] : []), ...chosen, ...outsiders.map((n) => OUT + n)];
  const nameOf = (k: string) => (k === me ? "You" : k.startsWith(OUT) ? k.slice(OUT.length) : people.find((p) => p.person_id === k)?.name || "");
  const equal = equalSplit(total, sharers.length, Boolean(iShare && me));
  const gap = exactGap(total, sharers.map((k) => parts[k] || ""));

  function toggle(id: string) {
    setChosen((cur) => (cur.includes(id) ? cur.filter((x) => x !== id) : [...cur, id]));
  }
  function addOutsider() {
    const name = typed.trim();
    if (name && !outsiders.includes(name)) setOutsiders((cur) => [...cur, name]);
    setTyped("");
  }
  function problem(): string | null {
    if (!isAmount(total)) return "Enter the total, more than zero.";
    if (!reason.trim()) return "Say what it was for.";
    if (!ISO_DATE.test(date) || date > today) return "That date can't be in the future.";
    if (sharers.length < 2) return "Choose at least one other person.";
    if (method === "equal" && !equal) return "That is too little to share between so many.";
    if (method === "exact" && gap !== 0) return gap > 0 ? `${fromCents(gap)} is still to share out.` : `The parts are ${fromCents(-gap)} too much.`;
    return null;
  }
  async function submit() {
    const found = problem();
    if (found) return setError(found);
    setBusy(true);
    setError(null);
    try {
      await onSplit({
        total, currency, reason: reason.trim(), happened_on: date, method, client_key: key.current,
        sharers: sharers.map((k) => ({ ...(k.startsWith(OUT) ? { outside_name: k.slice(OUT.length) } : { person_id: k }), ...(method === "exact" ? { amount: parts[k] } : {}) })),
      });
      key.current = newKey();
      onClose();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Sheet open={open} title="Split a cost" onClose={onClose} footer={(
      <>
        {error ? <ErrorNote message={error} /> : null}
        <PrimaryButton label="Split it" onPress={() => void submit()} busy={busy} />
      </>
    )}>
      <Body tone="secondary" style={{ marginBottom: 12 }}>You paid. Each person is asked to agree to their part. They see the total, their part and who paid.</Body>
      <MoneyField label="Total you paid" value={total} onChangeText={setTotal} />
      <View style={{ marginBottom: 14 }}>
        <Dropdown label="Currency" value={currency} onChange={setCurrency} options={CURRENCIES.map((c) => ({ id: c.value, label: c.label }))} />
      </View>
      <TextField label="What was it for?" value={reason} onChangeText={setReason} />
      <DateField label="When" value={date} onChange={setDate} max={today} />
      <Chips label="Parts" value={method} onChange={setMethod} options={[{ id: "equal", label: "Equal parts" }, { id: "exact", label: "Exact amounts" }]} />
      <Body tone="secondary" style={{ marginTop: 8, marginBottom: 6 }}>Who shares it</Body>
      {me ? <CheckRow label="Me" checked={iShare} onToggle={() => setIShare((v) => !v)} /> : null}
      {people.map((p) => <CheckRow key={p.person_id} label={p.name} checked={chosen.includes(p.person_id)} onToggle={() => toggle(p.person_id)} />)}
      {outsiders.map((n) => <CheckRow key={n} label={n} meta="Outside the family. Private to you." checked onToggle={() => setOutsiders((cur) => cur.filter((x) => x !== n))} />)}
      <View style={{ marginTop: 8 }}>
        <TextField label="Someone outside the family" value={typed} onChangeText={setTyped} placeholder="Their name" onSubmitEditing={addOutsider} />
        <SecondaryButton label="Add them" onPress={addOutsider} disabled={!typed.trim()} />
      </View>
      {method === "exact" ? sharers.map((k) => (
        <MoneyField key={k} label={`${nameOf(k)} pays`} value={parts[k] || ""} onChangeText={(v) => setParts((cur) => ({ ...cur, [k]: v }))} />
      )) : null}
      {method === "equal" && equal ? (
        <Meta>{`Each person pays ${money(equal.each, currency)}${iShare && me ? ` and you cover ${money(equal.payer, currency)}` : Number(equal.payer) > 0 ? `. You cover the ${money(equal.payer, currency)} left over` : ""}.`}</Meta>
      ) : null}
      {method === "exact" && total ? <Meta>{gap === 0 ? "The parts add up." : gap > 0 ? `${money(fromCents(gap), currency)} still to share out.` : `${money(fromCents(-gap), currency)} too much.`}</Meta> : null}
    </Sheet>
  );
}
