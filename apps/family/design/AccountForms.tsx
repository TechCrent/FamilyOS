/**
 * Adding an account and its places, and handing one over.
 */
import { useEffect, useState } from "react";
import { View } from "react-native";
import { Body, Card, CheckRow, Chips, Dropdown, Meta, PrimaryButton, SecondaryButton, Sheet, TextField, useToast } from "./ui";
import { MoneyField } from "./MoneyField";
import { errorText } from "@/lib/api";
import { ACCOUNT_KINDS, PLACE_KINDS, countCheck, draftBody, draftProblem, placeBody, type AccountDraft, type PlaceDraft } from "@/lib/accounts";
import { CURRENCIES, withCurrent } from "@/lib/choices";
import { isAmount, money, type Account, type Handover, type Who } from "@/lib/finance";
import { NEW_PROVIDER, providerFields, providerKind } from "@/lib/charges";
import { ProviderPick, useProviders, type ProviderChoice } from "./ProviderPick";
import type { Provider } from "@/lib/charges";
import { useSession } from "@/lib/session";

const PLACE: PlaceDraft = { type: "cash", name: "", opening: "" };
/** The book's id, from `/finance/entities/<id>`. */
const entityOf = (base: string): string | null => base.split("/").filter(Boolean).pop() || null;

/** A change of kind drops the bank or network chosen for the old one (the typed name of an "Other" place stays). */
function kindChange<T extends { type: string; institution?: string; provider?: string }>(x: T, type: string): T {
  const had = providerKind(x.type) !== null;
  return { ...x, type, provider: "", institution: had || providerKind(type) !== null ? "" : x.institution };
}

/** What is sent for each place, with its bank or network. */
const placesWith = (drafts: PlaceDraft[], rows: Record<string, unknown>[]) =>
  drafts.map((p, i) => ({ ...rows[i], ...(providerKind(p.type) ? providerFields(p.provider || "", p.institution || "") : {}) }));

/** Who can keep money: the family's adults. Loaded when a sheet that needs them opens. */
function useCandidates(base: string, wanted: boolean) {
  const { call } = useSession();
  const [people, setPeople] = useState<Who[]>([]);
  const [holders, setHolders] = useState<Who[]>([]);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    if (!wanted) return;
    setError(null);
    call<{ candidates: Who[]; holder_candidates?: Who[] }>(`${base}/roles/`).then((r) => { setPeople(r.candidates); setHolders(r.holder_candidates || []); }, (e) => setError(errorText(e)));
  }, [base, call, wanted]);
  return { people, holders, error };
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

function PlaceFields({ value, currency, providers, onChange }: { value: PlaceDraft; currency: string; providers: Provider[]; onChange: (p: PlaceDraft) => void }) {
  const pk = providerKind(value.type);
  return (
    <>
      <Meta style={{ marginBottom: 2 }}>Kind</Meta>
      <Chips label="Kind of place" value={value.type} onChange={(type) => onChange(kindChange(value, type))} options={PLACE_KINDS} />
      <View style={{ height: 12 }} />
      {pk ? <ProviderPick kind={pk} providers={providers} value={{ id: value.provider || "", name: value.institution || "" }} onChange={(c: ProviderChoice) => onChange({ ...value, provider: c.id, institution: c.name })} /> : null}
      <TextField label={value.type === "other" ? "Where it's kept" : "Name (optional)"} value={value.name} onChangeText={(name) => onChange({ ...value, name })}
        placeholder={value.type === "other" ? "e.g. the app's name" : undefined} />
      <MoneyField label={`Money in it today (${currency}, optional)`} value={value.opening} onChangeText={(opening) => onChange({ ...value, opening })} placeholder="0.00" />
    </>
  );
}

export function AddAccountSheet({ open, base, personal, currency, onClose, onDone }: {
  open: boolean; base: string; personal: boolean; currency: string; onClose: () => void; onDone: () => void;
}) {
  const { call } = useSession();
  const [d, setD] = useState<AccountDraft>({ name: "", type: "bank", currency, institution: "", opening: "", keeper: "", how: "app", heldBy: "", recorders: [], places: [PLACE] });
  const { people, holders, error: peopleError } = useCandidates(base, open && !personal);
  const { busy, error, setError, save } = useSaving(open, onClose, onDone);
  const entityId = entityOf(base);
  const pk = providerKind(d.type);
  const needsList = pk !== null || (d.type === "multi" && d.places.some((p) => providerKind(p.type) !== null));
  const { providers } = useProviders(entityId, open && needsList);
  useEffect(() => {
    if (open) setD({ name: "", type: "bank", currency, institution: "", opening: "", keeper: "", how: "app", heldBy: "", recorders: [], places: [PLACE] });
  }, [open, currency]);
  const set = (part: Partial<AccountDraft>) => setD((x) => ({ ...x, ...part }));
  const multi = d.type === "multi";
  return (
    <Sheet open={open} title="Add an account" onClose={onClose}>
      <TextField label="Name" value={d.name} onChangeText={(name) => set({ name })} placeholder={multi ? "e.g. Ama's account" : "e.g. Current account"} />
      {!personal ? (
        <>
          <Meta style={{ marginBottom: 6 }}>Who has this money</Meta>
          <Chips label="Who has this money" value={d.how || "app"} onChange={(how) => set({ how: how as "app" | "relative" })}
            options={[{ id: "app", label: "Someone who uses the app" }, { id: "relative", label: "Someone who doesn't" }]} />
          <View style={{ height: 12 }} />
          {d.how === "relative" ? (
            <>
              <Meta style={{ marginBottom: 6 }}>Who holds it</Meta>
              <Dropdown label="Who holds it" value={d.heldBy || ""} onChange={(heldBy) => set({ heldBy })} options={holders.map((p) => ({ id: p.id, label: p.name || p.id }))} />
              <Meta style={{ marginTop: 16, marginBottom: 6 }}>Who records it</Meta>
              {people.map((p) => {
                const on = (d.recorders || []).includes(p.id);
                return <CheckRow key={p.id} label={p.name || p.id} checked={on}
                  onToggle={() => set({ recorders: on ? (d.recorders || []).filter((x) => x !== p.id) : [...(d.recorders || []), p.id] })} />;
              })}
              <Meta style={{ marginTop: 6 }}>Any one of them can record its money. The others are told when money goes out.</Meta>
            </>
          ) : (
            <>
              <Meta style={{ marginBottom: 6 }}>Who keeps it</Meta>
              <Dropdown label="Who keeps it" value={d.keeper} onChange={(keeper) => set({ keeper })} options={people.map((p) => ({ id: p.id, label: p.name || p.id }))} />
            </>
          )}
          <View style={{ height: 16 }} />
        </>
      ) : null}
      <Meta style={{ marginBottom: 2 }}>Kind</Meta>
      <Chips label="Kind" value={d.type} onChange={(type) => setD((x) => kindChange(x, type))} options={ACCOUNT_KINDS} />
      {multi ? <Meta style={{ marginTop: 6 }}>For money kept in more than one place.</Meta> : null}
      <View style={{ height: 12 }} />
      <Meta style={{ marginBottom: 6 }}>Currency</Meta>
      <Dropdown label="Currency" value={d.currency} onChange={(c) => set({ currency: c })} options={withCurrent(CURRENCIES, currency).map((c) => ({ id: c.value, label: c.label }))} />
      <View style={{ height: 16 }} />
      {multi ? (
        <>
          {d.places.map((p, i) => (
            <Card key={i} style={{ marginBottom: 12 }}>
              <View style={{ padding: 14 }}>
                <PlaceFields value={p} currency={d.currency} providers={providers} onChange={(next) => set({ places: d.places.map((x, at) => (at === i ? next : x)) })} />
                {d.places.length > 1 ? <SecondaryButton label="Remove this place" onPress={() => set({ places: d.places.filter((_, at) => at !== i) })} /> : null}
              </View>
            </Card>
          ))}
          <SecondaryButton label="Add another place" onPress={() => set({ places: [...d.places, PLACE] })} />
          <View style={{ height: 14 }} />
        </>
      ) : (
        <>
          {pk ? (
            <ProviderPick kind={pk} providers={providers} value={{ id: d.provider || "", name: d.institution }} onChange={(c) => set({ provider: c.id, institution: c.name })} />
          ) : (
            <TextField label={d.type === "other" ? "Where it's kept" : "Bank or provider (optional)"} value={d.institution} onChangeText={(institution) => set({ institution })}
              placeholder={d.type === "other" ? "e.g. the app's name" : undefined} />
          )}
          <MoneyField label="Money in it today (optional)" value={d.opening} onChangeText={(opening) => set({ opening })} placeholder="0.00" />
        </>
      )}
      {error || peopleError ? <Body tone="danger" style={{ marginBottom: 12 }}>{error || peopleError}</Body> : null}
      <PrimaryButton label="Add the account" busy={busy} onPress={() => {
        const problem = draftProblem(d, personal, isAmount);
        if (problem) return setError(problem);
        void save(async () => {
          const body = draftBody(d, currency);
          if (d.type === "multi") body.places = placesWith(d.places, body.places as Record<string, unknown>[]);
          else if (pk) Object.assign(body, providerFields(d.provider || "", d.institution));
          await call(`${base}/accounts/`, { method: "POST", body: JSON.stringify(body) });
        }, "Account added");
      }} />
    </Sheet>
  );
}

export function AddPlaceSheet({ account, base, onClose, onDone }: { account: Account | null; /** The book, `/finance/entities/<id>`, for the banks added in it. */ base?: string; onClose: () => void; onDone: () => void }) {
  const { call } = useSession();
  const [p, setP] = useState(PLACE);
  const { busy, error, setError, save } = useSaving(Boolean(account), onClose, onDone);
  const entityId = base ? entityOf(base) : null;
  const { providers } = useProviders(entityId, Boolean(account) && providerKind(p.type) !== null);
  useEffect(() => {
    if (account) setP(PLACE);
  }, [account]);
  return (
    <Sheet open={Boolean(account)} title={`Add a place to ${account?.name || ""}`} onClose={onClose}>
      <PlaceFields value={p} currency={account?.currency || ""} providers={providers} onChange={setP} />
      {error ? <Body tone="danger" style={{ marginBottom: 12 }}>{error}</Body> : null}
      <PrimaryButton label="Add the place" busy={busy} onPress={() => {
        if (!account) return;
        if (p.type === "other" && !p.name.trim()) return setError("Name where the money is kept.");
        if (p.opening.trim() && Number(p.opening) !== 0 && !isAmount(p.opening)) return setError("Write the amount, e.g. 120 or 120.50.");
        void save(async () => {
          const [row] = placesWith([p], [placeBody(p)]);
          await call(`/finance/accounts/${account.id}/places/`, { method: "POST", body: JSON.stringify(row) });
        }, "Place added");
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

/** The new keeper counts the money in each place. A different amount needs a note; the books aren't changed. */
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
        <MoneyField key={b.account_id} label={rows.length > 1 ? `${b.name} (${b.currency})` : `Amount (${b.currency})`} hint={`Recorded: ${money(b.recorded, b.currency)}`}
          value={counted[b.account_id] ?? ""} onChangeText={(v) => setCounted((x) => ({ ...x, [b.account_id]: v }))} />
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
