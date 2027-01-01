/**
 * A place's book: "Set up its book" for a business, property or deal that has none, and "Send to be recorded" for
 * someone who may send money for it but doesn't record in its book. Shown only when the server's list of places says so
 * (GET finance/submissions/places/). Errors stay inside the sheet.
 */
import { useEffect, useState } from "react";
import { View } from "react-native";
import { Body, Chips, Dropdown, Meta, PrimaryButton, SecondaryButton, Sheet, TextField, useToast } from "./ui";
import { DateField } from "./DateField";
import { MoneyField } from "./MoneyField";
import { MoreOptions } from "./MoreOptions";
import { errorText } from "@/lib/api";
import { toDateParam } from "@/lib/format";
import { ACCOUNT_TYPES, emptySetUp, peopleToPick, setUpFields, setUpPayload, setUpProblem, type AccountType, type SetUpForm, type SetUpKind } from "@/lib/placeBooks";
import { mayOfferSend, mayOfferSetUp, placeValue, sendablePlaces, sendPayload, sendProblem, type SendForm, type SendPlace } from "@/lib/submissions";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";
import { providerKind } from "@/lib/charges";
import { ProviderPick, useProviders } from "./ProviderPick";

/** The places this person may send for. Nothing (so nothing is offered) when the server doesn't know the question. */
export function usePlacesToSend(wanted = true) {
  const load = useApi<SendPlace[]>(wanted ? "/finance/submissions/places/" : null);
  return { places: Array.isArray(load.data) ? load.data : [], reload: load.reload, loaded: !load.loading };
}

/** Adults who may keep an account or approve. */
function useKeeperChoices(kind: SetUpKind, id: string, wanted: boolean) {
  const load = useApi<{ people?: { id: string; name: string | null }[] }>(wanted ? `/finance/places/${kind}/${id}/set-up/` : null);
  return peopleToPick(load.data?.people);
}

/** One short sheet: the account's name and kind. Who keeps the money and who approves are under More options (never for a private place). */
export function SetUpBookSheet({ open, kind, id, name, currency, isPrivate, onClose, onDone }: {
  open: boolean; kind: SetUpKind; id: string; name: string; currency: string; isPrivate: boolean; onClose: () => void; onDone: () => Promise<void> | void;
}) {
  const { call } = useSession();
  const toast = useToast();
  const shows = setUpFields(kind, isPrivate);
  const people = useKeeperChoices(kind, id, open && (shows.keeper || shows.approver));
  const [f, setF] = useState<SetUpForm>(emptySetUp(name, currency));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const pk = providerKind(f.account_type);
  const { providers } = useProviders(null, open && pk !== null);
  useEffect(() => {
    if (open) { setF(emptySetUp(name, currency)); setError(null); }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);
  const set = (part: Partial<SetUpForm>) => { setError(null); setF((x) => ({ ...x, ...part })); };

  async function save() {
    const problem = setUpProblem(f);
    if (problem) return setError(problem);
    setBusy(true);
    setError(null);
    try {
      await call(`/finance/places/${kind}/${id}/set-up/`, { method: "POST", body: JSON.stringify(setUpPayload(f, kind, isPrivate)) });
      toast("Its book is ready.");
      onClose();
      await onDone();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }
  return (
    <Sheet open={open} title="Set up its book" onClose={onClose}>
      <View style={{ paddingBottom: 8 }}>
        <TextField label="Name of the account" value={f.account_name} onChangeText={(account_name) => set({ account_name })} placeholder="e.g. Farm bank account" autoFocus />
        <Meta style={{ marginBottom: 6 }}>Kind of account</Meta>
        <Chips label="Kind of account" value={f.account_type} onChange={(account_type) => set({ account_type: account_type as AccountType, provider_id: "", provider_name: "" })} options={ACCOUNT_TYPES} />
        <View style={{ height: 12 }} />
        {pk ? <ProviderPick kind={pk} providers={providers} allowNew={false} value={{ id: f.provider_id || "", name: f.provider_name || "" }} onChange={(c) => set({ provider_id: c.id, provider_name: c.name })} /> : null}
        {f.account_type === "other" ? <TextField label="Where it is kept" value={f.institution_name} onChangeText={(institution_name) => set({ institution_name })} /> : null}
        <MoreOptions>
          <View style={{ marginTop: 8 }}>
            <TextField label="Name of the book" value={f.name} onChangeText={(n) => set({ name: n })} />
            {shows.currency ? <TextField label="Currency" value={f.currency} onChangeText={(c) => set({ currency: c })} autoCapitalize="characters" maxLength={3} /> : null}
            {shows.keeper && people.length ? (
              <>
                <Meta style={{ marginBottom: 6 }}>Who keeps the money</Meta>
                <Dropdown label="Who keeps the money" value={f.keeper_id} placeholder="Me" onChange={(keeper_id) => set({ keeper_id })} options={[{ id: "", label: "Me" }, ...people]} />
                <View style={{ height: 12 }} />
              </>
            ) : null}
            {shows.approver && people.length ? (
              <>
                <Meta style={{ marginBottom: 6 }}>Who approves</Meta>
                <Dropdown label="Who approves" value={f.approver_id} placeholder="Nobody yet" onChange={(approver_id) => set({ approver_id })} options={[{ id: "", label: "Nobody yet" }, ...people]} />
                <View style={{ height: 12 }} />
              </>
            ) : null}
          </View>
        </MoreOptions>
        {error ? <Body tone="danger" style={{ marginVertical: 8 }}>{error}</Body> : null}
        <View style={{ height: 8 }} />
        <PrimaryButton label="Set it up" onPress={() => void save()} busy={busy} />
      </View>
    </Sheet>
  );
}

/** Money in or out, to be recorded by whoever keeps the account. The place is fixed when it is sent from a place's page. */
export function SendToRecordSheet({ open, places, fixed, onClose, onDone }: {
  open: boolean; places: SendPlace[]; fixed?: { kind: SendPlace["kind"]; id: string }; onClose: () => void; onDone: () => Promise<void> | void;
}) {
  const { call } = useSession();
  const toast = useToast();
  const choices = sendablePlaces(places);
  const only = fixed ? placeValue(fixed) : choices.length === 1 ? placeValue(choices[0]) : "";
  const [f, setF] = useState<SendForm>({ place: only, direction: "", amount: "", date: toDateParam(new Date()), description: "" });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    if (open) { setF({ place: only, direction: "", amount: "", date: toDateParam(new Date()), description: "" }); setError(null); }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);
  const set = (part: Partial<SendForm>) => { setError(null); setF((x) => ({ ...x, ...part })); };

  async function send() {
    const problem = sendProblem(f);
    if (problem) return setError(problem);
    setBusy(true);
    setError(null);
    try {
      await call("/finance/submissions/", { method: "POST", body: JSON.stringify(sendPayload(f)) });
      toast("Sent.");
      onClose();
      await onDone();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }
  return (
    <Sheet open={open} title="Send to be recorded" onClose={onClose}>
      <View style={{ paddingBottom: 8 }}>
        {!only ? (
          <>
            <Meta style={{ marginBottom: 6 }}>Which place</Meta>
            <Dropdown label="Which place" value={f.place} onChange={(place) => set({ place })} options={choices.map((p) => ({ id: placeValue(p), label: p.name }))} />
            <View style={{ height: 12 }} />
          </>
        ) : null}
        <Meta style={{ marginBottom: 6 }}>What happened</Meta>
        <Chips label="What happened" value={f.direction} onChange={(direction) => set({ direction })} options={[{ id: "in", label: "Money in" }, { id: "out", label: "Money out" }]} />
        <View style={{ height: 12 }} />
        <MoneyField label="Amount" value={f.amount} onChangeText={(amount) => set({ amount })} />
        <DateField label="Date" value={f.date} onChange={(date) => set({ date })} max={toDateParam(new Date())} />
        <TextField label="What was it for?" value={f.description} onChangeText={(description) => set({ description })} />
        {error ? <Body tone="danger" style={{ marginBottom: 8 }}>{error}</Body> : null}
        <PrimaryButton label="Send" onPress={() => void send()} busy={busy} />
      </View>
    </Sheet>
  );
}

/** The buttons of a place's Money section: its book to set up, or money to send to be recorded. Nothing at all when neither is offered. */
export function PlaceBookActions({ kind, id, name, currency, isPrivate, canRecord, hasBook, onDone, top = 0, from }: {
  kind: SetUpKind; id: string; name: string; currency: string; isPrivate: boolean; canRecord: boolean; hasBook: boolean; onDone: () => Promise<void> | void; top?: number;
  /** The list, when the page has asked for it already. */
  from?: ReturnType<typeof usePlacesToSend>;
}) {
  const asked = usePlacesToSend(!from);
  const { places, reload } = from || asked;
  const [setUp, setSetUp] = useState(false);
  const [sending, setSending] = useState(false);
  const offerSetUp = !hasBook && mayOfferSetUp(places, kind, id);
  const offerSend = hasBook && mayOfferSend(places, kind, id, canRecord);
  if (!offerSetUp && !offerSend) return null;
  const done = async () => { await reload(); await onDone(); };
  return (
    <View style={{ gap: 8, marginTop: top, marginBottom: 10 }}>
      {offerSetUp ? <PrimaryButton label="Set up its book" onPress={() => setSetUp(true)} /> : null}
      {offerSend ? <SecondaryButton label="Send to be recorded" onPress={() => setSending(true)} /> : null}
      <SetUpBookSheet open={setUp} kind={kind} id={id} name={name} currency={currency} isPrivate={isPrivate} onClose={() => setSetUp(false)} onDone={done} />
      <SendToRecordSheet open={sending} places={places} fixed={{ kind, id }} onClose={() => setSending(false)} onDone={done} />
    </View>
  );
}
