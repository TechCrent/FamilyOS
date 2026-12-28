/**
 * Adding an account, and handing one over.
 */
import { useEffect, useState } from "react";
import { View } from "react-native";
import { Body, Chips, Dropdown, Meta, PrimaryButton, Sheet, TextField, useToast } from "./ui";
import { errorText } from "@/lib/api";
import { ACCOUNT_KINDS, countCheck, draftBody, draftProblem, type AccountDraft } from "@/lib/accounts";
import { CURRENCIES, withCurrent } from "@/lib/choices";
import { isAmount, money, type Account, type Handover, type Who } from "@/lib/finance";
import { useSession } from "@/lib/session";

/** Who can keep money: the family's adults. Loaded when a sheet that needs them opens. */
function useCandidates(base: string, wanted: boolean) {
  const { call } = useSession();
  const [people, setPeople] = useState<Who[]>([]);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    if (!wanted) return;
    setError(null);
    call<{ candidates: Who[] }>(`${base}/roles/`).then((r) => setPeople(r.candidates), (e) => setError(errorText(e)));
  }, [base, call, wanted]);
  return { people, error };
}

/** One sheet's saving: busy, the problem to show, and closing once it worked. */
function useSaving(open: boolean, onClose: () => void, onDone: () => void) {
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    if (open) setError(null);
  }, [open]);
  async function save(work: () => Promise<unknown>, done: string) {
    setBusy(true);
    setError(null);
    try {
      await work();
      onClose();
      toast(done);
      onDone();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }
  return { busy, error, setError, save };
}

export function AddAccountSheet({ open, base, personal, currency, onClose, onDone }: {
  open: boolean; base: string; personal: boolean; currency: string; onClose: () => void; onDone: () => void;
}) {
  const { call } = useSession();
  const [d, setD] = useState<AccountDraft>({ name: "", type: "bank", currency, institution: "", opening: "", keeper: "" });
  const { people, error: peopleError } = useCandidates(base, open && !personal);
  const { busy, error, setError, save } = useSaving(open, onClose, onDone);
  useEffect(() => {
    if (open) setD({ name: "", type: "bank", currency, institution: "", opening: "", keeper: "" });
  }, [open, currency]);
  const set = (part: Partial<AccountDraft>) => setD((x) => ({ ...x, ...part }));
  return (
    <Sheet open={open} title="Add an account" onClose={onClose}>
      <TextField label="Name" value={d.name} onChangeText={(name) => set({ name })} placeholder="e.g. Current account" />
      {!personal ? (
        <>
          <Meta style={{ marginBottom: 6 }}>Who keeps this money</Meta>
          <Dropdown label="Who keeps this money" value={d.keeper} onChange={(keeper) => set({ keeper })} options={people.map((p) => ({ id: p.id, label: p.name || p.id }))} />
          <View style={{ height: 16 }} />
        </>
      ) : null}
      <Meta style={{ marginBottom: 2 }}>Kind</Meta>
      <Chips label="Kind" value={d.type} onChange={(type) => set({ type })} options={ACCOUNT_KINDS} />
      <View style={{ height: 12 }} />
      <Meta style={{ marginBottom: 6 }}>Currency</Meta>
      <Dropdown label="Currency" value={d.currency} onChange={(c) => set({ currency: c })} options={withCurrent(CURRENCIES, currency).map((c) => ({ id: c.value, label: c.label }))} />
      <View style={{ height: 16 }} />
      <TextField label={d.type === "other" ? "Where it's kept" : "Bank or provider (optional)"} value={d.institution} onChangeText={(institution) => set({ institution })}
        placeholder={d.type === "other" ? "e.g. the app's name" : undefined} />
      <TextField label="Money in it today (optional)" value={d.opening} onChangeText={(opening) => set({ opening })} keyboardType="decimal-pad" placeholder="0.00" />
      {error || peopleError ? <Body tone="danger" style={{ marginBottom: 12 }}>{error || peopleError}</Body> : null}
      <PrimaryButton label="Add the account" busy={busy} onPress={() => {
        const problem = draftProblem(d, personal, isAmount);
        if (problem) return setError(problem);
        void save(() => call(`${base}/accounts/`, { method: "POST", body: JSON.stringify(draftBody(d, currency)) }), "Account added");
      }} />
    </Sheet>
  );
}

export function HandOverSheet({ account, base, onClose, onDone }: { account: Account | null; base: string; onClose: () => void; onDone: () => void }) {
  const { call } = useSession();
  const [to, setTo] = useState("");
  const [why, setWhy] = useState("");
  const { people, error: peopleError } = useCandidates(base, Boolean(account));
  const { busy, error, setError, save } = useSaving(Boolean(account), onClose, onDone);
  useEffect(() => {
    if (account) {
      setTo("");
      setWhy("");
    }
  }, [account]);
  return (
    <Sheet open={Boolean(account)} title={`Hand over ${account?.name || ""}`} onClose={onClose}>
      <Meta style={{ marginBottom: 12 }}>You keep it until they confirm the money.</Meta>
      <Meta style={{ marginBottom: 6 }}>Who takes it over</Meta>
      <Dropdown label="Who takes it over" value={to} onChange={setTo} options={people.filter((p) => p.id !== account?.keeper?.id).map((p) => ({ id: p.id, label: p.name || p.id }))} />
      <View style={{ height: 16 }} />
      <TextField label="Why" value={why} onChangeText={setWhy} error={error || peopleError} />
      <PrimaryButton label="Hand it over" busy={busy} onPress={() => {
        if (!account) return;
        if (!to) return setError("Choose who takes it over.");
        if (!why.trim()) return setError("Say why you're handing it over.");
        void save(() => call(`/finance/accounts/${account.id}/hand-over/`, { method: "POST", body: JSON.stringify({ to_id: to, reason: why.trim() }) }), "They've been asked to confirm");
      }} />
    </Sheet>
  );
}

/** The new keeper counts the money. A different amount needs a note; the books aren't changed. */
export function CountSheet({ handover, onClose, onDone }: { handover: Handover | null; onClose: () => void; onDone: () => void }) {
  const { call } = useSession();
  const [counted, setCounted] = useState<Record<string, string>>({});
  const [note, setNote] = useState("");
  const { busy, error, setError, save } = useSaving(Boolean(handover), onClose, onDone);
  useEffect(() => {
    if (handover) {
      setCounted(Object.fromEntries(handover.balances.map((b) => [b.account_id, b.recorded])));
      setNote("");
    }
  }, [handover]);
  const rows = handover?.balances || [];
  const { differs, problem } = countCheck(rows, counted);
  return (
    <Sheet open={Boolean(handover)} title={`How much is in ${handover?.account || ""}?`} onClose={onClose}>
      {rows.map((b) => (
        <TextField key={b.account_id} label={`Amount (${b.currency})`} hint={`Recorded: ${money(b.recorded, b.currency)}`}
          value={counted[b.account_id] ?? ""} onChangeText={(v) => setCounted((x) => ({ ...x, [b.account_id]: v }))} keyboardType="decimal-pad" />
      ))}
      {differs ? <TextField label="What's different" value={note} onChangeText={setNote} /> : null}
      {error ? <Body tone="danger" style={{ marginBottom: 12 }}>{error}</Body> : null}
      <PrimaryButton label="Confirm" busy={busy} onPress={() => {
        if (!handover) return;
        if (problem) return setError(problem);
        if (differs && !note.trim()) return setError("Say what's different.");
        void save(() => call(`/finance/handovers/${handover.id}/`, { method: "POST", body: JSON.stringify({ action: "confirm", counted, note: note.trim() }) }), "Confirmed");
      }} />
    </Sheet>
  );
}
