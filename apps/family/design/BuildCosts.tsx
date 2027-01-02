/** The costs of one stage: agree one, pay it or ask for it to be paid, and what was paid. */
import { useEffect, useState } from "react";
import { View } from "react-native";
import { Banknote, Receipt } from "lucide-react-native";
import { ActionSheet, Body, Dropdown, Empty, Meta, PrimaryButton, Row, Rows, SectionHead, Sheet, TextField, useToast, type SheetAction } from "./ui";
import { DateField } from "./DateField";
import type { useHiddenAmounts } from "./HiddenAmounts";
import { MoneyField } from "./MoneyField";
import { ChargeLine, useCharge } from "./ChargeLine";
import { PlaceRequestPanel } from "./PlaceParts";
import { ReasonSheet } from "./forms";
import { errorText } from "@/lib/api";
import { costOf, costSaid, paymentProblem, paymentSaid, paymentTone, type BuildCost, type BuildPayment, type BuildProject, type BuildStage } from "@/lib/building";
import { amountText, toned } from "@/lib/deals";
import { formatDate, toDateParam } from "@/lib/format";
import { useApi } from "@/lib/useApi";

type Eye = ReturnType<typeof useHiddenAmounts>;
type Answer = BuildProject & { this?: { cost_id?: string; payment_id?: string } };
type Send = (path: string, method: string, body: object) => Promise<Answer>;
type Why = { title: string; intro?: string; prompt?: string; submitLabel: string; path: string; done: string };

export function BuildCosts({ propertyId, project, stage, eye, send, reload }: { propertyId: string; project: BuildProject; stage: BuildStage; eye: Eye; send: Send; reload: () => Promise<void> }) {
  const toast = useToast();
  const [openId, setOpenId] = useState<string | null>(null);
  const [adding, setAdding] = useState(false);
  const [paying, setPaying] = useState<{ cost: BuildCost; payment?: BuildPayment } | null>(null);
  const [picked, setPicked] = useState<BuildPayment | null>(null);
  const [why, setWhy] = useState<Why | null>(null);
  const cost = costOf(project, openId) || null;
  const cur = project.currency;
  const act = (path: string, done: string) => void send(path, "POST", {}).then(() => toast(done)).catch((e) => toast(errorText(e)));

  const costActions = (c: BuildCost): SheetAction[] => [
    ...(c.can.pay ? [{ label: "Pay", onPress: () => setPaying({ cost: c }) }] : []),
    ...(c.can.ask ? [{ label: "Ask for it to be paid", onPress: () => setPaying({ cost: c }) }] : []),
    ...(c.can.close ? [{ label: "Nothing more to pay", onPress: () => setWhy({ title: `Close ${c.what}?`, intro: "Nothing more can be paid on it.", submitLabel: "Close it", path: `costs/${c.id}/close/`, done: "Closed." }) }] : []),
    ...(c.can.withdraw ? [{ label: "Take it back", destructive: true, onPress: () => act(`costs/${c.id}/withdraw/`, "Taken back.") }] : []),
  ];
  const paymentActions = (p: BuildPayment): SheetAction[] => [
    ...(p.can.pay && cost ? [{ label: "Pay it", onPress: () => setPaying({ cost, payment: p }) }] : []),
    ...(p.can.decline ? [{ label: "Don't pay it", destructive: true, onPress: () => setWhy({ title: "Don't pay it", prompt: "Why?", submitLabel: "Send", path: `payments/${p.id}/decline/`, done: "They've been told." }) }] : []),
    ...(p.can.withdraw ? [{ label: "Take it back", destructive: true, onPress: () => act(`payments/${p.id}/withdraw/`, "Taken back.") }] : []),
    ...(p.can.undo ? [{ label: "Undo it", destructive: true, onPress: () => setWhy({ title: "Undo this payment?", intro: "Nothing is deleted. A new record cancels it, and both stay in the history.", prompt: "Why?", submitLabel: "Undo it", path: `payments/${p.id}/undo/`, done: "Undone." }) }] : []),
  ];
  const actions = cost ? costActions(cost) : [];

  return (
    <>
      <SectionHead title="Costs" aside={stage.costs.length || undefined} action={stage.can.add_cost ? { label: "Add", onPress: () => setAdding(true) } : undefined} />
      {stage.costs.length ? (
        <Rows>
          {stage.costs.map((c) => (
            <Row key={c.id} icon={Receipt} title={c.what} meta={c.contractor.name || null} aside={eye.mask(amountText(c.amount, cur))} asideTone="move"
              status={{ label: c.status_label, tone: c.status === "waiting" ? "warning" : c.status === "agreed" ? "success" : "neutral" }} onPress={() => setOpenId(c.id)} />
          ))}
        </Rows>
      ) : <Empty icon={Receipt}>No costs agreed yet.</Empty>}

      <Sheet open={Boolean(cost) && !paying && !picked && !why} title={cost?.what || ""} onClose={() => setOpenId(null)}>
        {cost ? (
          <View style={{ gap: 12, paddingBottom: 8 }}>
            <Meta>{[cost.contractor.name || "No contractor named", cost.proposed_by ? `added by ${cost.proposed_by}` : null, cost.agreed_by ? `agreed by ${cost.agreed_by}` : null].filter(Boolean).join(" · ")}</Meta>
            <Rows>
              <Row title={cost.status_label} arrow={false} aside={eye.mask(amountText(cost.amount, cur))} asideTone="move" />
              {cost.paid !== null ? <Row title="Paid" arrow={false} aside={eye.mask(Number(cost.paid) > 0 ? toned(cost.paid, cur, "out") : amountText(cost.paid, cur))} asideTone={eye.shown && Number(cost.paid) > 0 ? "out" : "move"} /> : null}
              {cost.left !== null && cost.status === "agreed" ? <Row title="Left to pay" arrow={false} aside={eye.mask(amountText(cost.left, cur))} asideTone="move" /> : null}
            </Rows>
            {cost.reason ? <Body>{cost.reason}</Body> : null}
            {cost.request && cost.status === "waiting" ? <PlaceRequestPanel x={{ request: cost.request }} reload={reload} /> : null}
            {cost.payments.length ? (
              <Rows>
                {cost.payments.map((p) => {
                  const tone = paymentTone(p);
                  return <Row key={p.id} icon={Banknote} strong={false} title={p.state_label} meta={[formatDate(p.date), p.asked_by, p.waiting_for ? `waiting for ${p.waiting_for}` : null, p.note, p.reason].filter(Boolean).join(" · ")}
                    aside={eye.mask(toned(p.amount, cur, tone))} asideTone={eye.shown ? tone : "move"} arrow={paymentActions(p).length > 0} onPress={paymentActions(p).length ? () => setPicked(p) : undefined} />;
                })}
              </Rows>
            ) : null}
            {actions.map((a, i) => (i === 0 && !a.destructive ? <PrimaryButton key={a.label} label={a.label} onPress={a.onPress} /> : <Row key={a.label} title={a.label} onPress={a.onPress} arrow={false} />))}
          </View>
        ) : null}
      </Sheet>
      <ActionSheet open={Boolean(picked) && !why && !paying} title={picked?.state_label || ""} actions={picked ? paymentActions(picked) : []} onClose={() => setPicked(null)} />
      <ReasonSheet open={Boolean(why)} title={why?.title || ""} intro={why?.intro} prompt={why?.prompt} submitLabel={why?.submitLabel || ""} destructive onClose={() => { setWhy(null); setPicked(null); }}
        onSubmit={async (reason) => { if (why) { await send(why.path, "POST", { reason }); toast(why.done); } }} />
      <CostSheet open={adding} propertyId={propertyId} project={project} stage={stage} onClose={() => setAdding(false)}
        onSend={async (body) => { const next = await send(`stages/${stage.id}/costs/`, "POST", body); toast(costSaid(costOf(next, next.this?.cost_id || null))); }} />
      <PaySheet what={paying} project={project} onClose={() => { setPaying(null); setPicked(null); }}
        onSend={async (body) => {
          const { cost: c, payment } = paying!;
          const next = await send(payment ? `payments/${payment.id}/pay/` : `costs/${c.id}/pay/`, "POST", body);
          toast(paymentSaid(costOf(next, c.id)?.payments.find((p) => p.id === (payment?.id || next.this?.payment_id))));
        }} />
    </>
  );
}

function useSaver(onClose: () => void) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const run = async (fn: () => Promise<void>) => {
    setBusy(true);
    setError(null);
    try {
      await fn();
      onClose();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  };
  return { busy, error, setError, run };
}

const TYPED = "typed";

function CostSheet({ open, propertyId, project, stage, onClose, onSend }: { open: boolean; propertyId: string; project: BuildProject; stage: BuildStage; onClose: () => void; onSend: (body: object) => Promise<void> }) {
  const { busy, error, setError, run } = useSaver(onClose);
  const list = useApi<{ id: string; name: string; status: string }[]>(open ? "/properties/contractors/" : null);
  const papers = useApi<{ documents: { document: { id: string; title: string } }[] }>(open ? `/documents/records/Property/${propertyId}/` : null);
  const own = useApi<{ documents: { document: { id: string; title: string } }[] }>(open ? `/documents/records/BuildProject/${project.id}/` : null);
  const [what, setWhat] = useState("");
  const [amount, setAmount] = useState("");
  const [who, setWho] = useState("");
  const [name, setName] = useState("");
  const [paper, setPaper] = useState("");
  useEffect(() => {
    if (open) { setWhat(""); setAmount(""); setWho(stage.contractor?.id || ""); setName(""); setPaper(""); setError(null); }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);
  const known = (Array.isArray(list.data) ? list.data : []).filter((c) => c.status === "active");
  // The project's own papers first, then the property's; one attached to both shows once.
  const all = [...(own.data?.documents || []), ...(papers.data?.documents || [])].map((d) => d.document);
  const docs = all.filter((d, i) => all.findIndex((x) => x.id === d.id) === i);
  const save = () => {
    if (!what.trim()) return setError("Say what it is for.");
    const problem = paymentProblem(amount, null, project.currency);
    if (problem) return setError(problem);
    void run(() => onSend({ what: what.trim(), amount: amount.trim(), ...(known.some((c) => c.id === who) ? { contractor_id: who } : { contractor_name: name.trim() }), ...(paper ? { document_id: paper } : {}) }));
  };
  return (
    <Sheet open={open} title="Add a cost" onClose={onClose}>
      <TextField label="What is it for?" value={what} onChangeText={setWhat} />
      <MoneyField label={`Agreed price (${project.currency})`} value={amount} onChangeText={setAmount} />
      {known.length ? (
        <>
          <Meta style={{ marginBottom: 6 }}>Contractor</Meta>
          <Dropdown label="Contractor" value={who} placeholder="Nobody named" options={[{ id: "", label: "Nobody named" }, ...known.map((c) => ({ id: c.id, label: c.name })), { id: TYPED, label: "Someone else" }]} onChange={setWho} />
          <View style={{ height: 12 }} />
        </>
      ) : null}
      {!known.length || who === TYPED ? <TextField label="Contractor's name" hint="Optional." value={name} onChangeText={setName} /> : null}
      {docs.length ? (
        <>
          <Meta style={{ marginBottom: 6 }}>Quote or contract</Meta>
          <Dropdown label="Quote or contract" value={paper} placeholder="None" options={[{ id: "", label: "None" }, ...docs.map((d) => ({ id: d.id, label: d.title }))]} onChange={setPaper} />
          <View style={{ height: 12 }} />
        </>
      ) : null}
      {error ? <Body tone="danger" style={{ marginBottom: 8 }}>{error}</Body> : null}
      <PrimaryButton label="Add" busy={busy} onPress={save} />
    </Sheet>
  );
}

function PaySheet({ what, project, onClose, onSend }: { what: { cost: BuildCost; payment?: BuildPayment } | null; project: BuildProject; onClose: () => void; onSend: (body: object) => Promise<void> }) {
  const { busy, error, setError, run } = useSaver(onClose);
  const [amount, setAmount] = useState("");
  const [day, setDay] = useState("");
  const [account, setAccount] = useState("");
  const [note, setNote] = useState("");
  const accounts = project.pay_accounts;
  const asked = what?.payment;
  const pays = Boolean(asked || what?.cost.can.pay);
  useEffect(() => {
    if (!what) return;
    setAmount(asked?.amount || ""); setDay(toDateParam(new Date())); setAccount(accounts.length === 1 ? accounts[0].id : ""); setNote(""); setError(null);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [what]);
  const waits = accounts.find((a) => a.id === account)?.waiting_for;
  const charge = useCharge({ accountId: pays ? account : "", amount: asked?.amount || amount, currency: project.currency, open: Boolean(what), itemKey: what?.payment?.id || what?.cost.id });
  const save = () => {
    const problem = asked ? null : paymentProblem(amount, what?.cost.left ?? null, project.currency);
    if (problem) return setError(problem);
    if (pays && !account) return setError("Choose the account.");
    void run(async () => onSend({ ...(asked ? {} : { amount: amount.trim(), note: note.trim() }), date: day, ...(pays ? { account_id: account, ...(await charge.ready()) } : {}) }));
  };
  return (
    <Sheet open={Boolean(what)} title={pays ? "Pay" : "Ask for it to be paid"} onClose={onClose}>
      {asked ? <Body style={{ marginBottom: 12 }}>{`${amountText(asked.amount, project.currency)} for ${what?.cost.what}`}</Body> : <MoneyField label={`Amount (${project.currency})`} value={amount} onChangeText={setAmount} />}
      {pays ? <DateField label="Paid on" value={day} onChange={setDay} max={toDateParam(new Date())} /> : null}
      {pays ? (
        accounts.length ? (
          <>
            <Meta style={{ marginBottom: 6 }}>From which account?</Meta>
            <Dropdown label="From which account?" value={account} placeholder="Choose an account" options={accounts.map((a) => ({ id: a.id, label: a.name }))} onChange={setAccount} />
            <View style={{ height: 12 }} />
            {waits ? <Meta style={{ marginBottom: 8 }}>{`${waits} confirms it first.`}</Meta> : null}
          </>
        ) : <Body style={{ marginBottom: 12 }}>There is no account to pay from yet. Set up its book on the Money page.</Body>
      ) : null}
      {pays ? <ChargeLine c={charge} /> : null}
      {asked ? null : <TextField label="Note" hint="Optional." value={note} onChangeText={setNote} />}
      {error ? <Body tone="danger" style={{ marginBottom: 8 }}>{error}</Body> : null}
      <PrimaryButton label={pays ? "Record the payment" : "Ask"} busy={busy} onPress={save} />
    </Sheet>
  );
}
