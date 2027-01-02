/** Who runs a property (on the property's page), or what a business runs (on the business's page): offers, answers, terms and rent. */
import { useEffect, useState } from "react";
import { View } from "react-native";
import { Building2, KeyRound, Store } from "lucide-react-native";
import { ActionSheet, Body, Chips, Dropdown, Empty, ErrorNote, Meta, PrimaryButton, Row, Rows, SecondaryButton, SectionHead, Sheet, Skeleton, StatusDot, TextField, useToast } from "./ui";
import { DateField } from "./DateField";
import { EyeButton, useHiddenAmounts } from "./HiddenAmounts";
import { MoneyField } from "./MoneyField";
import { ChargeLine, useCharge } from "./ChargeLine";
import { LocalPages } from "./PagedList";
import { InfoButton } from "./PlaceParts";
import { FormSheet, ReasonSheet, type FormField } from "./forms";
import { Step } from "./Trail";
import { errorText } from "@/lib/api";
import { amountProblem, amountText, toned } from "@/lib/deals";
import { formatDate, labelFor, toDateParam } from "@/lib/format";
import { KIND_LINES, kindsFor, offerPayload, offerProblem, openCharges, operatorMeta, rentState, rentTone, sortOperators, type OfferForm, type Operator, type OperatorKind, type OperatorList, type RentAccounts, type RentPaid } from "@/lib/operators";
import { partNames, type Part } from "@/lib/propertyParts";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";

type Where = { propertyId: string; parts: Part[] } | { businessId: string };
const TONES = { offered: "warning", active: "success", ended: "neutral", declined: "neutral", withdrawn: "neutral" } as const;
const today = () => toDateParam(new Date());

export function Operators(props: Where) {
  const { call } = useSession();
  const toast = useToast();
  const forBusiness = "businessId" in props;
  const load = useApi<OperatorList>(forBusiness ? `/properties/operated/?business_id=${props.businessId}` : `/properties/${props.propertyId}/operators/`);
  const [openId, setOpenId] = useState<string | null>(null);
  const [offering, setOffering] = useState(false);
  if (load.error && !load.data) return <ErrorNote message={load.error} onRetry={() => void load.reload()} />;
  if (!load.data) return <Skeleton rows={2} />;
  const rows = sortOperators(load.data.agreements);
  const one = rows.find((a) => a.id === openId);
  if (one) return <OneOperator key={one.id} first={one} forBusiness={forBusiness} onBack={() => setOpenId(null)} onChanged={() => load.reload()} />;
  return (
    <>
      <SectionHead title={forBusiness ? "Places it runs" : "Run by a business"} aside={rows.length || undefined} action={load.data.can?.offer && rows.length ? { label: "Offer", onPress: () => setOffering(true) } : undefined} />
      {rows.length ? (
        <LocalPages rows={rows}>{(shown) => (
          <Rows>
            {shown.map((a) => <Row key={a.id} icon={forBusiness ? Building2 : Store} title={forBusiness ? a.property.name : a.business.name} meta={operatorMeta(a, formatDate, forBusiness)} status={{ label: a.status_label, tone: TONES[a.status] }} onPress={() => setOpenId(a.id)} />)}
          </Rows>
        )}</LocalPages>
      ) : (
        <>
          {forBusiness ? null : <View style={{ alignItems: "flex-end" }}><InfoButton infoKey="operated_by" /></View>}
          <Empty icon={Store}>{forBusiness ? "It doesn't run any property." : "A business can run this property, or part of it, for its owner."}</Empty>
          {load.data.can?.offer ? <PrimaryButton label="Offer it to a business" onPress={() => setOffering(true)} /> : null}
        </>
      )}
      {forBusiness ? null : (
        <OfferSheet open={offering} list={load.data} parts={props.parts} onClose={() => setOffering(false)}
          onSend={async (f) => {
            const made = await call<Operator>(`/properties/${props.propertyId}/operators/`, { method: "POST", body: JSON.stringify(offerPayload(f)) });
            toast(made.status === "active" ? "It runs from now." : "Offered. The business has to accept.");
            await load.reload();
          }} />
      )}
    </>
  );
}

type Form = { title: string; intro?: string; submitLabel: string; fields: FormField[]; path: string; body: (v: Record<string, string>) => object; done: string };

function OneOperator({ first, forBusiness, onBack, onChanged }: { first: Operator; forBusiness: boolean; onBack: () => void; onChanged: () => Promise<void> }) {
  const { call } = useSession();
  const toast = useToast();
  const eye = useHiddenAmounts();
  const base = `/properties/${first.property.id}/operators/`;
  // The business's list has no rent in it; the property's list, which its people may open once it runs, does.
  const [a, setA] = useState(first);
  const [form, setForm] = useState<Form | null>(null);
  const [saying, setSaying] = useState<"decline" | "end" | null>(null);
  const [paying, setPaying] = useState(false);
  const [undo, setUndo] = useState<RentPaid | null>(null);
  const [picked, setPicked] = useState<RentPaid | null>(null);
  const [busy, setBusy] = useState(false);
  const full = useApi<OperatorList>(a.rent === undefined && a.status !== "offered" ? base : null);
  const rent = a.rent ?? full.data?.agreements.find((x) => x.id === a.id)?.rent ?? null;
  const send = async (path: string, body: object, done: string) => {
    const out = await call<Operator | { agreement: Operator }>(`${base}${a.id}/${path}`, { method: "POST", body: JSON.stringify(body) });
    setA("agreement" in out ? out.agreement : out);
    toast(done);
    await onChanged();
  };
  const tap = async (path: string, done: string) => {
    if (busy) return;
    setBusy(true);
    try {
      await send(path, {}, done);
    } catch (err) {
      toast(errorText(err));
    } finally {
      setBusy(false);
    }
  };
  const change = () => setForm({
    title: "Change the terms", submitLabel: "Save", path: "change/", done: "Saved.",
    fields: [
      { name: "limit", label: `Repairs it can approve alone (${a.currency})`, required: true, money: true, initial: a.repair_limit },
      { name: "ends", label: "Ends on", hint: "Optional.", date: true, initial: a.ends_on || "" },
      { name: "notes", label: "Notes", hint: "Optional.", multiline: true, initial: a.notes },
    ],
    body: (v) => ({ repair_limit: v.limit, ends_on: v.ends || null, notes: v.notes }),
  });
  const side = a.side === "both" ? (forBusiness ? "operator" : "owner") : a.side;
  return (
    <>
      <Step level={3} label={forBusiness ? a.property.name : a.business.name} close={onBack} />
      <SectionHead title={forBusiness ? a.property.name : a.business.name} />
      <View style={{ gap: 6, marginBottom: 12 }}>
        <View style={{ flexDirection: "row", alignItems: "center", justifyContent: "space-between" }}>
          <StatusDot label={a.status_label} tone={TONES[a.status]} />
          <EyeButton shown={eye.shown} onToggle={eye.toggle} />
        </View>
        <Meta>{operatorMeta(a, formatDate, false)}</Meta>
        {a.notes ? <Body>{a.notes}</Body> : null}
        {a.end_reason ? <Body>{a.end_reason}</Body> : null}
      </View>
      <Rows>
        <Row title="Repairs it can approve alone" arrow={false} aside={eye.mask(amountText(a.repair_limit, a.currency))} asideTone="move" />
        {a.rent_amount ? <Row title={`Rent, ${labelFor(a.rent_frequency).toLowerCase()}`} arrow={false} aside={eye.mask(amountText(a.rent_amount, a.currency))} asideTone="move" /> : null}
        {rent ? <Row title="Rent due so far" arrow={false} aside={eye.mask(amountText(rent.statement.due_to_date, rent.currency))} asideTone="move" /> : null}
        {rent ? <Row title="Still owed" arrow={false} aside={eye.mask(amountText(rent.statement.arrears, rent.currency))} asideTone="move" /> : null}
      </Rows>
      <View style={{ gap: 8, marginTop: 12 }}>
        {a.can.accept ? <PrimaryButton label="Accept" busy={busy} onPress={() => void tap("accept/", "Accepted.")} /> : null}
        {a.can.decline ? <SecondaryButton label="Turn it down" onPress={() => setSaying("decline")} /> : null}
        {a.can.pay_rent ? <PrimaryButton label="Pay rent" onPress={() => setPaying(true)} /> : null}
        {a.can.change ? <SecondaryButton label="Change the terms" onPress={change} /> : null}
        {a.can.withdraw ? <SecondaryButton danger label="Take the offer back" onPress={() => void tap("withdraw/", "Taken back.")} /> : null}
        {a.can.end ? <SecondaryButton danger label="End it" onPress={() => setSaying("end")} /> : null}
      </View>
      {rent?.payments.length ? (
        <>
          <SectionHead title="Rent paid" aside={rent.payments.length} />
          <LocalPages rows={[...rent.payments].reverse()} keepScroll>{(shown) => (
            <Rows>
              {shown.map((p) => {
                const tone = rentTone(p, side);
                return <Row key={p.id} icon={KeyRound} strong={false} title={formatDate(p.paid_on)} meta={[rentState(p, side), p.note].filter(Boolean).join(" · ")} aside={eye.mask(toned(p.amount, rent.currency, tone))} asideTone={eye.shown ? tone : "move"} arrow={Boolean(p.can_undo)} onPress={p.can_undo ? () => setPicked(p) : undefined} />;
              })}
            </Rows>
          )}</LocalPages>
        </>
      ) : null}
      <ActionSheet open={Boolean(picked)} title={picked ? formatDate(picked.paid_on) : ""} onClose={() => setPicked(null)} actions={picked ? [{ label: "Take this payment back", destructive: true, onPress: () => setUndo(picked) }] : []} />
      <ReasonSheet open={saying !== null} title={saying === "end" ? "End it?" : "Turn it down?"} intro={saying === "end" ? "The business stops looking after it today." : undefined} prompt="Why?" submitLabel={saying === "end" ? "End it" : "Turn it down"} destructive
        onSubmit={(reason) => send(`${saying}/`, { reason }, saying === "end" ? "Ended." : "Turned down.")} onClose={() => setSaying(null)} />
      <ReasonSheet open={Boolean(undo)} title="Take this payment back?" intro="Nothing is deleted. A new record cancels it, and both stay in the history." prompt="Why?" submitLabel="Take it back" destructive
        onSubmit={async (reason) => { if (undo) await send(`rent/${undo.id}/undo/`, { reason }, "Taken back."); }} onClose={() => setUndo(null)} />
      <FormSheet open={Boolean(form)} title={form?.title || ""} fields={form?.fields || []} submitLabel={form?.submitLabel || ""} onSubmit={async (v) => { if (form) await send(form.path, form.body(v), form.done); }} onClose={() => setForm(null)} />
      <RentSheet open={paying} path={`${base}${a.id}/rent/`} a={a} onClose={() => setPaying(false)} onSend={(body) => send("rent/", body, "Recorded. The owner's side confirms it.")} />
    </>
  );
}

function RentSheet({ open, path, a, onClose, onSend }: { open: boolean; path: string; a: Operator; onClose: () => void; onSend: (body: object) => Promise<void> }) {
  const load = useApi<RentAccounts>(open ? path : null);
  const accounts = load.data?.accounts || [];
  const charges = openCharges({ charges: load.data?.charges || [] });
  const [charge, setCharge] = useState("");
  const [amount, setAmount] = useState("");
  const [day, setDay] = useState(today());
  const [account, setAccount] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    if (open) { setCharge(""); setAmount(a.rent_amount || ""); setDay(today()); setAccount(""); setError(null); }
  }, [open, a.rent_amount]);
  const from = account || (accounts.length === 1 ? accounts[0].id : "");
  const fee = useCharge({ accountId: from, amount, currency: a.currency, open, itemKey: a.id });
  async function save() {
    const problem = amountProblem(amount) || (from ? null : "Choose the account.");
    if (problem) return setError(problem);
    setBusy(true);
    setError(null);
    try {
      await onSend({ amount: amount.trim(), paid_on: day, account_id: from, ...(charge ? { charge_id: charge } : {}), ...(await fee.ready()) });
      onClose();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }
  return (
    <Sheet open={open} title="Pay rent" onClose={onClose}>
      {load.error && !load.data ? <ErrorNote message={load.error} onRetry={() => void load.reload()} /> : null}
      {charges.length ? (
        <>
          <Meta style={{ marginBottom: 6 }}>Which rent?</Meta>
          <Dropdown label="Which rent?" value={charge} placeholder="No particular one" options={[{ id: "", label: "No particular one" }, ...charges.map((c) => ({ id: c.id, label: `Due ${formatDate(c.due_on)}` }))]}
            onChange={(v) => { setCharge(v); const c = charges.find((x) => x.id === v); if (c) setAmount(c.amount); }} />
          <View style={{ height: 12 }} />
        </>
      ) : null}
      <MoneyField label={`Amount (${a.currency})`} value={amount} onChangeText={setAmount} />
      <DateField label="Paid on" value={day} onChange={setDay} max={today()} />
      <Meta style={{ marginBottom: 6 }}>From which account?</Meta>
      <Dropdown label="From which account?" value={from} placeholder="Choose an account" options={accounts.map((x) => ({ id: x.id, label: x.name }))} onChange={setAccount} />
      <View style={{ height: 12 }} />
      <ChargeLine c={fee} />
      {error ? <Body tone="danger" style={{ marginBottom: 8 }}>{error}</Body> : null}
      <PrimaryButton label="Record the payment" busy={busy} onPress={() => void save()} />
    </Sheet>
  );
}

function OfferSheet({ open, list, parts, onClose, onSend }: { open: boolean; list: OperatorList; parts: Part[]; onClose: () => void; onSend: (f: OfferForm) => Promise<void> }) {
  const EMPTY: OfferForm = { business: "", part: "", kind: "management", starts: today(), ends: "", limit: "", rent: "", frequency: "monthly", notes: "" };
  const [f, setF] = useState<OfferForm>(EMPTY);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    if (open) { setF(EMPTY); setError(null); }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);
  const set = (change: Partial<OfferForm>) => { setF((x) => ({ ...x, ...change })); setError(null); };
  const kinds = kindsFor(list, f.business);
  async function save() {
    const problem = offerProblem(f);
    if (problem) return setError(problem);
    setBusy(true);
    setError(null);
    try {
      await onSend(f);
      onClose();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }
  if (open && !list.businesses?.length) return <Sheet open title="Offer it to a business" onClose={onClose}><Body>There is no approved business yet. Register one first.</Body></Sheet>;
  return (
    <Sheet open={open} title="Offer it to a business" onClose={onClose}>
      <Meta style={{ marginBottom: 6 }}>Business</Meta>
      <Dropdown label="Business" value={f.business} placeholder="Choose a business" options={(list.businesses || []).map((b) => ({ id: b.id, label: b.name }))}
        onChange={(business) => set({ business, kind: list.businesses?.find((b) => b.id === business)?.same_owner ? "owned" : f.kind === "owned" ? "management" : f.kind })} />
      <View style={{ height: 12 }} />
      {parts.length ? (
        <>
          <Meta style={{ marginBottom: 6 }}>What it runs</Meta>
          <Dropdown label="What it runs" value={f.part} placeholder="The whole property" options={[{ id: "", label: "The whole property" }, ...partNames(parts).map((p) => ({ id: p.value, label: p.label }))]} onChange={(part) => set({ part })} />
          <View style={{ height: 12 }} />
        </>
      ) : null}
      <Chips label="How?" value={f.kind} options={kinds.map((k) => ({ id: k.value, label: k.label }))} onChange={(kind: OperatorKind) => set({ kind })} />
      <Meta style={{ marginVertical: 8 }}>{KIND_LINES[f.kind]}</Meta>
      {f.kind === "lease" ? (
        <>
          <MoneyField label="Rent" hint="Optional." value={f.rent} onChangeText={(rent) => set({ rent })} />
          {f.rent.trim() ? <><Chips label="How often?" value={f.frequency} options={(list.frequencies || []).map((x) => ({ id: x.value, label: x.label }))} onChange={(frequency) => set({ frequency })} /><View style={{ height: 12 }} /></> : null}
        </>
      ) : null}
      <DateField label="Starts" value={f.starts} onChange={(starts) => set({ starts })} />
      <DateField label="Ends" hint="Optional." value={f.ends} onChange={(ends) => set({ ends })} />
      <MoneyField label="Repairs it can approve alone, up to" hint="Leave empty if you approve every repair." value={f.limit} onChangeText={(limit) => set({ limit })} />
      <TextField label="Notes" hint="Optional." value={f.notes} onChangeText={(notes) => set({ notes })} multiline />
      {error ? <Body tone="danger" style={{ marginBottom: 8 }}>{error}</Body> : null}
      <PrimaryButton label="Offer it" busy={busy} onPress={() => void save()} />
    </Sheet>
  );
}
