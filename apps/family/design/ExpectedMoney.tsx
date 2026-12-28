/**
 * Expected money on the phone.
 * Expected = money due in to an account. The account's keeper marks it arrived (all of it, or part,
 * keeping or closing the rest); keepers, managers and approvers change or cancel it, always
 * with a reason. The server says which of these this person may do (`actions`).
 */
import { useState } from "react";
import { View } from "react-native";
import { ActionSheet, Chips, Meta, PrimaryButton, Segmented, Sheet, TextField, useToast, type SheetAction } from "./ui";
import { ReasonSheet } from "./forms";
import { errorText } from "@/lib/api";
import { toDateParam } from "@/lib/format";
import { isAmount, money, type Account, type Tx } from "@/lib/finance";
import { openOnes } from "@/lib/accounts";
import { useSession } from "@/lib/session";
import { DateField } from "./DateField";
import { ISO_DATE } from "@/lib/dates";

type Step = "arrive" | "edit" | "cancel" | "decline";

export function ExpectedActions({ tx, base, accounts, onClose, onDone }: {
  tx: Tx | null;
  base: string;
  accounts: Account[];
  onClose: () => void;
  onDone: () => void;
}) {
  const { call } = useSession();
  const toast = useToast();
  const [sheet, setSheet] = useState<Step | null>(null);
  const [target, setTarget] = useState<Tx | null>(null);

  const open = (which: Step) => {
    setTarget(tx);
    setSheet(which);
  };
  const incoming = tx?.direction !== "out";
  const actions: SheetAction[] = tx ? [
    ...(tx.actions?.arrive ? [{ label: incoming ? "It arrived" : "It happened", hint: incoming ? "All of it, or part" : undefined, onPress: () => open("arrive") }] : []),
    ...(tx.actions?.edit ? [{ label: "Change it", hint: "Amount, date, account or who it's from", onPress: () => open("edit") }] : []),
    ...(tx.actions?.cancel ? [{ label: "Cancel it", destructive: true, onPress: () => open("cancel") }] : []),
    // Recorded in, or moved to, an account someone keeps: it counts once its keeper says yes.
    ...(tx.actions?.confirm ? [{ label: "Confirm it", onPress: () => void send(tx, { action: "confirm" }, "Confirmed").catch((e) => toast(errorText(e))) }] : []),
    ...(tx.actions?.decline ? [{ label: "It isn't right", destructive: true, onPress: () => open("decline") }] : []),
    ...(tx.actions?.withdraw ? [{ label: "Cancel it", destructive: true, hint: "Nothing has been counted yet",
      onPress: () => void send(tx, { action: "cancel" }, "Cancelled").catch((e) => toast(errorText(e))) }] : []),
  ] : [];

  async function send(row: Tx, body: Record<string, unknown>, done: string) {
    await call(`${base}/transactions/${row.id}/`, { method: "POST", body: JSON.stringify(body) });
    toast(done);
    setSheet(null);
    onDone();
  }

  async function post(body: Record<string, unknown>, done: string) {
    if (target) await send(target, body, done);
  }

  return (
    <>
      <ActionSheet open={Boolean(tx) && !sheet} title={tx ? `${money(tx.amount, tx.currency)}: ${tx.description}` : ""} actions={actions} onClose={onClose} />
      {sheet === "arrive" && target ? <ArriveSheet tx={target} onClose={() => { setSheet(null); onClose(); }} post={post} /> : null}
      {sheet === "edit" && target ? <EditSheet tx={target} accounts={openOnes(accounts)} onClose={() => { setSheet(null); onClose(); }} post={post} /> : null}
      <ReasonSheet
        open={sheet === "cancel"}
        title="Cancel the expected money"
        prompt="Why won't it come?"
        submitLabel="Cancel it"
        destructive
        onClose={() => { setSheet(null); onClose(); }}
        onSubmit={async (reason) => post({ action: "cancel", reason }, "Cancelled")}
      />
      <ReasonSheet
        open={sheet === "decline"}
        title="Not confirmed"
        prompt="What should they know?"
        submitLabel="Send"
        destructive
        onClose={() => { setSheet(null); onClose(); }}
        onSubmit={async (reason) => post({ action: "decline", reason }, "They've been told")}
      />
    </>
  );
}

type Post = (body: Record<string, unknown>, done: string) => Promise<void>;

function ArriveSheet({ tx, onClose, post }: { tx: Tx; onClose: () => void; post: Post }) {
  const incoming = tx.direction !== "out";
  const [date, setDate] = useState(toDateParam(new Date()));
  const [amount, setAmount] = useState(tx.amount || "");
  const [rest, setRest] = useState<"keep" | "close">("keep");
  const [why, setWhy] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const less = incoming && isAmount(amount) && Number(amount) < Number(tx.amount);
  return (
    <Sheet open title={incoming ? "It arrived" : "It happened"} onClose={onClose}>
      <Meta style={{ marginBottom: 12 }}>
        {money(tx.amount, tx.currency)} was expected{tx.counterparty ? ` from ${tx.counterparty}` : ""}. Once it&apos;s marked, it counts as {incoming ? "money received" : "money spent"}.
      </Meta>
      <DateField label="Date it arrived" value={date} onChange={setDate} max={toDateParam(new Date())} error={error} />
      {incoming ? <TextField label={`How much arrived (${tx.currency})`} value={amount} onChangeText={setAmount} keyboardType="decimal-pad" /> : null}
      {less ? (
        <>
          <Segmented label="The rest" value={rest} onChange={setRest} options={[{ id: "keep", label: "Still expected" }, { id: "close", label: "Won't come" }]} />
          <Meta style={{ marginTop: 6, marginBottom: 8 }}>
            {money(String(Number(tx.amount) - Number(amount)), tx.currency)} {rest === "keep" ? "stays expected." : "is closed."}
          </Meta>
          <TextField label={rest === "close" ? "Why won't the rest come" : "Note (optional)"} value={why} onChangeText={setWhy} />
        </>
      ) : null}
      <PrimaryButton
        label="Save"
        busy={busy}
        onPress={async () => {
          if (!ISO_DATE.test(date)) return setError("Write the date as day/month/year.");
          if (incoming && !isAmount(amount)) return setError("Write the amount, e.g. 120 or 120.50.");
          if (less && rest === "close" && !why.trim()) return setError("Say why the rest won't come.");
          setBusy(true);
          setError(null);
          try {
            await post({ action: "arrive", date: date.trim(), amount: incoming ? amount.trim() : undefined, rest, reason: why.trim() }, incoming ? "Marked as arrived" : "Marked as happened");
          } catch (e) {
            setError(errorText(e));
          } finally {
            setBusy(false);
          }
        }}
      />
    </Sheet>
  );
}

function EditSheet({ tx, accounts, onClose, post }: { tx: Tx; accounts: Account[]; onClose: () => void; post: Post }) {
  const [amount, setAmount] = useState(tx.amount || "");
  const [date, setDate] = useState(tx.date);
  const [account, setAccount] = useState(tx.account_id || "");
  const [from, setFrom] = useState(tx.counterparty || "");
  const [what, setWhat] = useState(tx.description);
  const [why, setWhy] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  return (
    <Sheet open title="Change the expected money" onClose={onClose}>
      <Meta style={{ marginBottom: 12 }}>Every change is kept with your reason.</Meta>
      <TextField label={`Amount (${tx.currency})`} value={amount} onChangeText={setAmount} keyboardType="decimal-pad" error={error} />
      <DateField label="Expected on" value={date} onChange={setDate} />
      {accounts.length > 1 ? (
        <>
          <Meta style={{ marginBottom: 2 }}>Into which account</Meta>
          <Chips label="Account" value={account} onChange={setAccount} options={accounts.map((a) => ({ id: a.id, label: a.name }))} />
          <View style={{ height: 12 }} />
        </>
      ) : null}
      <TextField label="From whom" value={from} onChangeText={setFrom} />
      <TextField label="What for" value={what} onChangeText={setWhat} />
      <TextField label="Why it's changing" value={why} onChangeText={setWhy} />
      <PrimaryButton
        label="Save"
        busy={busy}
        onPress={async () => {
          if (!isAmount(amount)) return setError("Write the amount, e.g. 120 or 120.50.");
          if (!ISO_DATE.test(date)) return setError("Write the date as day/month/year.");
          if (!why.trim()) return setError("Say why it's changing.");
          setBusy(true);
          setError(null);
          try {
            await post({ action: "edit", amount: amount.trim(), date: date.trim(), account_id: account || undefined, counterparty: from.trim(),
              description: what.trim(), reason: why.trim() }, "Changed");
          } catch (e) {
            setError(errorText(e));
          } finally {
            setBusy(false);
          }
        }}
      />
    </Sheet>
  );
}
