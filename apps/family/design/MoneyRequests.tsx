/**
 * Money requests on the phone.
 *
 * - AskForMoney: a member, keeper or approver asks a fund they're linked to.
 * - RequestList: rows that open the actions this person may take. The server says which
 *   (`actions`), and enforces the same rules.
 */
import { useEffect, useState } from "react";
import { DocumentsSheet } from "./DocumentsSheet";
import { ChargeLine, useCharge } from "./ChargeLine";
import { useDispute } from "./Disputes";
import { openLabel, outcome, type DecisionDispute } from "@/lib/disputes";
import { View } from "react-native";
import { HandCoins } from "lucide-react-native";
import { ActionSheet, Body as BodyText, Chips, ErrorNote, Meta, PrimaryButton, Row, Rows, Sheet, TextField, ToggleRow, useToast, type SheetAction } from "./ui";
import { MoneyField } from "./MoneyField";
import { ReasonSheet } from "./forms";
import { errorText } from "@/lib/api";
import { formatDate, toDateParam } from "@/lib/format";
import { isAmount, money, type Access, type Account } from "@/lib/finance";
import { places } from "@/lib/accounts";
import { useSession } from "@/lib/session";
import { DateField } from "./DateField";
import { ISO_DATE } from "@/lib/dates";

export type MoneyRequest = {
  id: string;
  reference: string;
  entity_id: string;
  entity: string;
  status: string;
  status_label: string;
  amount: string | null;
  currency: string;
  description: string;
  needed_by: string | null;
  requester: { id: string; name: string | null } | null;
  /** A Family Circle person's basic details, when they're the one asking. */
  requester_card?: { name: string; types: string[]; connected_through: string[]; phone: string; email: string } | null;
  mine: boolean;
  from_account: { id: string; name: string } | null;
  account_change_reason: string;
  released_early: boolean;
  self_requested: boolean;
  /** "I'll pay it back" (phase 4). */
  is_loan?: boolean;
  repay_by?: string | null;
  waiting_acknowledgement: boolean;
  released_by: string | null;
  released_on: string | null;
  acknowledged_by: string | null;
  reason: string;
  concern: string;
  decisions: { by: string | null; decision: string; reason: string; at: string }[];
  actions: Record<"approve" | "reject" | "release" | "decline" | "change_account" | "cancel" | "acknowledge" | "concern", boolean>;
  /** What was decided, and a dispute over it. Older servers don't send it. */
  dispute?: DecisionDispute | null;
};

type Tone = "success" | "warning" | "danger" | "neutral" | "info";
const TONE: Record<string, Tone> = {
  requested: "warning", approved: "info", released: "success", acknowledged: "success",
  not_released: "neutral", rejected: "danger", cancelled: "neutral", disputed: "danger",
};

function statusOf(r: MoneyRequest) {
  if (r.waiting_acknowledgement) return { label: "Released, waiting for approval", tone: "warning" as Tone };
  const disputed = openLabel(r.dispute);
  if (disputed) return disputed;
  return { label: r.status_label, tone: TONE[r.status] || ("neutral" as Tone) };
}

/** Who a wider-family person is: Family Circle, their member type, who they're connected through, how to reach them. */
function circleLine(c: NonNullable<MoneyRequest["requester_card"]>) {
  const who = [c.types.join(", "), c.connected_through.length ? `connected through ${c.connected_through.join(", ")}` : null].filter(Boolean).join(", ");
  return [`Family Circle${who ? `: ${who}` : ""}`, c.phone || c.email || null].filter(Boolean).join(" · ");
}

function metaOf(r: MoneyRequest, showFund: boolean) {
  const bits = [
    showFund ? r.entity : null,
    r.is_loan ? `loan${r.repay_by ? `, pay back by ${formatDate(r.repay_by)}` : ""}` : null,
    r.mine ? "You asked" : r.requester?.name ? `${r.requester.name} asked` : null,
    r.requester_card ? circleLine(r.requester_card) : null,
    r.needed_by ? `needed by ${formatDate(r.needed_by)}` : null,
    r.from_account ? `from ${r.from_account.name}` : null,
    r.self_requested ? "self-requested" : null,
    ...(r.dispute ? outcome(r.dispute) : [r.reason || null]),
    r.concern ? `Concern: ${r.concern}` : null,
  ];
  return bits.filter(Boolean).join(" · ");
}

/** Rows of requests; tapping one offers what you may do with it. */
export function RequestList({ rows, showFund, onChanged }: { rows: MoneyRequest[]; showFund?: boolean; onChanged: () => void }) {
  const { call } = useSession();
  const toast = useToast();
  const [menu, setMenu] = useState<MoneyRequest | null>(null);
  const [reasonFor, setReasonFor] = useState<{ r: MoneyRequest; action: string; title: string; prompt: string; submit: string; done: string; destructive?: boolean } | null>(null);
  const [releasing, setReleasing] = useState<MoneyRequest | null>(null);
  const [moving, setMoving] = useState<{ r: MoneyRequest; accounts: { id: string; name: string; currency: string }[] } | null>(null);
  const [docsOf, setDocsOf] = useState<MoneyRequest | null>(null);
  const dispute = useDispute(onChanged);

  async function act(r: MoneyRequest, body: Record<string, unknown>, done: string) {
    await call(`/finance/requests/${r.id}/`, { method: "POST", body: JSON.stringify(body) });
    toast(done);
    onChanged();
  }

  function actionsFor(r: MoneyRequest): SheetAction[] {
    const a = r.actions;
    const out: SheetAction[] = [];
    if (a.release) out.push({ label: r.status === "requested" ? "Release it now (before approval)" : "Release it", hint: r.from_account ? `From ${r.from_account.name}` : undefined, onPress: () => setReleasing(r) });
    if (a.change_account) out.push({ label: "Pay it from another account", onPress: () => void openMove(r) });
    if (a.decline) out.push({ label: "It wasn't released", onPress: () => setReasonFor({ r, action: "decline", title: "Not released", prompt: "Why wasn't it released?", submit: "Save", done: "Marked not released" }) });
    if (a.approve) out.push({ label: "Approve", onPress: () => void act(r, { action: "approve" }, "Approved").catch((e) => toast(errorText(e))) });
    if (a.reject) out.push({ label: "Reject", destructive: true, onPress: () => setReasonFor({ r, action: "reject", title: "Reject the request", prompt: "Why is it rejected?", submit: "Reject", done: "Rejected", destructive: true }) });
    if (a.acknowledge) out.push({ label: "Acknowledge the release", hint: "It was released before approval.", onPress: () => void act(r, { action: "acknowledge" }, "Acknowledged").catch((e) => toast(errorText(e))) });
    if (a.concern) out.push({ label: "Raise a concern", destructive: true, onPress: () => setReasonFor({ r, action: "concern", title: "Raise a concern", prompt: "What's the concern? It goes to the family log.", submit: "Raise it", done: "Concern raised", destructive: true }) });
    if (a.cancel) out.push({ label: "Cancel my request", destructive: true, onPress: () => setReasonFor({ r, action: "cancel", title: "Cancel the request", prompt: "Why are you cancelling it?", submit: "Cancel it", done: "Cancelled", destructive: true }) });
    out.push(...dispute.actions({ type: "payment", id: r.id, dispute: r.dispute }));
    // Invoices, quotes, receipts.
    out.push({ label: "Documents", hint: "Invoices, quotes and receipts", onPress: () => setDocsOf(r) });
    return out;
  }

  async function openMove(r: MoneyRequest) {
    try {
      const book = await call<{ accounts: Account[]; access: Access }>(`/finance/entities/${r.entity_id}/`);
      setMoving({ r, accounts: book.accounts.filter((x) => x.status === "active" && x.currency === r.currency && x.id !== r.from_account?.id && (book.access.manage || x.may_move))
        .map((x) => ({ ...x, name: x.keeper ? `${x.name} (${x.keeper.name})` : x.name })) });
    } catch (e) {
      toast(errorText(e));
    }
  }

  return (
    <>
      <Rows>
        {rows.map((r) => {
          const can = true; // every request has its Documents
          return (
            <Row
              key={r.id}
              icon={HandCoins}
              title={`${r.amount === null ? "" : `${money(r.amount, r.currency)} · `}${r.description}`}
              meta={metaOf(r, Boolean(showFund))}
              status={statusOf(r)}
              onPress={can ? () => setMenu(r) : undefined}
              accessibilityLabel={`${r.description}, ${statusOf(r).label}${can ? ". Tap for actions." : ""}`}
            />
          );
        })}
      </Rows>
      <ActionSheet open={Boolean(menu)} title={menu ? `${menu.amount === null ? "" : `${money(menu.amount, menu.currency)}: `}${menu.description}` : ""} note={outcome(menu?.dispute)} onClose={() => setMenu(null)} actions={menu ? actionsFor(menu) : []} />
      {dispute.sheet}
      <DocumentsSheet record={docsOf ? { type: "PaymentRequest", id: docsOf.id, title: docsOf.description } : null} onClose={() => setDocsOf(null)} />
      <ReasonSheet
        open={Boolean(reasonFor)}
        title={reasonFor?.title || ""}
        prompt={reasonFor?.prompt || ""}
        submitLabel={reasonFor?.submit || "Save"}
        destructive={reasonFor?.destructive}
        onClose={() => setReasonFor(null)}
        onSubmit={async (reason) => {
          if (reasonFor) await act(reasonFor.r, { action: reasonFor.action, reason }, reasonFor.done);
        }}
      />
      <ReleaseSheet request={releasing} onClose={() => setReleasing(null)} onDone={onChanged} />
      <MoveSheet value={moving} onClose={() => setMoving(null)} onDone={onChanged} />
    </>
  );
}

function ReleaseSheet({ request, onClose, onDone }: { request: MoneyRequest | null; onClose: () => void; onDone: () => void }) {
  const { call } = useSession();
  const toast = useToast();
  const [date, setDate] = useState(toDateParam(new Date()));
  const [ref, setRef] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // A multi-account pays from one of its places.
  const [inside, setInside] = useState<Account[]>([]);
  const [place, setPlace] = useState("");
  const [noPlace, setNoPlace] = useState(false);
  // Each request starts clean: nothing is kept from the last one opened.
  useEffect(() => {
    setNoPlace(false);
    setInside([]);
    setPlace("");
    setDate(toDateParam(new Date()));
    setRef("");
    setError(null);
    if (!request) return;
    let still = true;
    call<{ accounts: Account[] }>(`/finance/entities/${request.entity_id}/`).then((b) => {
      const from = b.accounts.find((a) => a.id === request.from_account?.id);
      if (!still || from?.account_type !== "multi") return;
      const found = places([from]);
      setInside(found);
      if (found.length === 1) setPlace(found[0].id);
    }, () => undefined);  // the server asks for the place if this list didn't load
    return () => {
      still = false;
    };
  }, [call, request]);
  const fromId = request?.from_account?.id || "";
  const payFrom = place || (inside.length ? "" : fromId);
  const charge = useCharge({ accountId: payFrom, amount: request?.amount || "", currency: request?.currency, open: Boolean(request), itemKey: request?.id });
  if (!request) return null;
  return (
    <Sheet open title="Release the money" onClose={onClose}>
      <Meta style={{ marginBottom: 12 }}>
        {money(request.amount, request.currency)} from {request.from_account?.name}. It&apos;s recorded as money out
        {request.status === "requested" ? ". It hasn't been approved yet, so the approvers are asked to acknowledge it." : "."}
      </Meta>
      {inside.length ? (
        <>
          <Meta style={{ marginBottom: 2 }}>Taken from</Meta>
          <Chips label="Taken from" value={place} onChange={(id) => { setPlace(id); setNoPlace(false); }} options={inside.map((a) => ({ id: a.id, label: a.name }))} />
          {noPlace ? <ErrorNote message="Choose where it's taken from." /> : null}
          <View style={{ height: 12 }} />
        </>
      ) : null}
      <DateField label="Date released" value={date} onChange={setDate} max={toDateParam(new Date())} error={error} />
      <ChargeLine c={charge} />
      <TextField label="Reference (optional)" value={ref} onChangeText={setRef} placeholder="e.g. transaction ID" />
      <PrimaryButton
        label="Release"
        busy={busy}
        onPress={async () => {
          if (!ISO_DATE.test(date)) return setError("Write the date as day/month/year.");
          if (inside.length && !place) return setNoPlace(true);
          setBusy(true);
          setError(null);
          try {
            const fee = await charge.ready();
            await call(`/finance/requests/${request.id}/`, { method: "POST", body: JSON.stringify({ action: "release", date: date.trim(), reference: ref.trim(), account_id: place || (fee.charge ? fromId : undefined), ...fee }) });
            toast("Released");
            onClose();
            onDone();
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

function MoveSheet({ value, onClose, onDone }: { value: { r: MoneyRequest; accounts: { id: string; name: string }[] } | null; onClose: () => void; onDone: () => void }) {
  const { call } = useSession();
  const toast = useToast();
  const [to, setTo] = useState("");
  const [why, setWhy] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // Each request starts clean: nothing is kept from the last one opened.
  useEffect(() => {
    setTo("");
    setWhy("");
    setError(null);
  }, [value?.r.id]);
  if (!value) return null;
  return (
    <Sheet open title="Pay it from another account" onClose={onClose}>
      {value.accounts.length ? (
        <>
          <Meta style={{ marginBottom: 2 }}>Account</Meta>
          <Chips label="Account" value={to} onChange={setTo} options={value.accounts.map((a) => ({ id: a.id, label: a.name }))} />
          <View style={{ height: 12 }} />
          <TextField label="Why" value={why} onChangeText={setWhy} error={error} />
          <PrimaryButton
            label="Save"
            busy={busy}
            onPress={async () => {
              if (!to) return setError("Choose the account.");
              if (!why.trim()) return setError("Say why it comes from a different account.");
              setBusy(true);
              setError(null);
              try {
                await call(`/finance/requests/${value.r.id}/`, { method: "POST", body: JSON.stringify({ action: "change_account", account_id: to, reason: why.trim() }) });
                toast("Account changed");
                onClose();
                onDone();
              } catch (e) {
                setError(errorText(e));
              } finally {
                setBusy(false);
              }
            }}
          />
        </>
      ) : (
        <Meta>This fund has no other account in {value.r.currency}.</Meta>
      )}
    </Sheet>
  );
}

/** Ask a fund for money. `funds` are the ones you're linked to. */
export function AskForMoney({ open, funds, fixedFund, onClose, onDone }: {
  open: boolean;
  funds: { id: string; name: string; currency: string }[];
  fixedFund?: string;
  onClose: () => void;
  onDone: () => void;
}) {
  const { call } = useSession();
  const toast = useToast();
  const [fund, setFund] = useState(fixedFund || "");
  const [amount, setAmount] = useState("");
  const [what, setWhat] = useState("");
  const [needed, setNeeded] = useState("");
  const [loan, setLoan] = useState(false);
  const [repayBy, setRepayBy] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const chosen = fixedFund || fund || funds[0]?.id || "";
  const cur = funds.find((f) => f.id === chosen)?.currency || "";
  return (
    <Sheet open={open} title="Ask for money" onClose={onClose}>
      <Meta style={{ marginBottom: 12 }}>Nothing is paid until the fund&apos;s approvers agree and release it.</Meta>
      {!fixedFund && funds.length > 1 ? (
        <>
          <Meta style={{ marginBottom: 2 }}>Fund</Meta>
          <Chips label="Fund" value={chosen} onChange={setFund} options={funds.map((f) => ({ id: f.id, label: f.name }))} />
          <View style={{ height: 12 }} />
        </>
      ) : funds.length === 1 || fixedFund ? (
        // One fund: it's named, so it's clear where the request goes.
        <BodyText style={{ marginBottom: 12 }}>{`From ${funds.find((f) => f.id === chosen)?.name || "this fund"}`}</BodyText>
      ) : null}
      <MoneyField label={`Amount${cur ? ` (${cur})` : ""}`} value={amount} onChangeText={setAmount} placeholder="0.00" error={error} />
      <TextField label="What it's for" value={what} onChangeText={setWhat} />
      <DateField label="Needed by (optional)" value={needed} onChange={setNeeded} min={toDateParam(new Date())} />
      <ToggleRow label="I'll pay it back" value={loan} onChange={setLoan} style={{ marginBottom: 8 }} />
      {loan ? (
        <>
          <Meta style={{ marginBottom: 8 }}>It&apos;s recorded as a loan to you once it&apos;s released.</Meta>
          <DateField label="Pay back by (optional)" value={repayBy} onChange={setRepayBy} min={toDateParam(new Date())} />
        </>
      ) : null}
      <PrimaryButton
        label="Send request"
        busy={busy}
        onPress={async () => {
          if (!chosen) return setError("Choose the fund.");
          if (!isAmount(amount)) return setError("Write the amount, e.g. 120 or 120.50.");
          if (!what.trim()) return setError("Say what it's for.");
          if (needed && !ISO_DATE.test(needed)) return setError("Write the needed-by date as day/month/year.");
          if (loan && repayBy && !ISO_DATE.test(repayBy)) return setError("Write the pay-back date as day/month/year.");
          setBusy(true);
          setError(null);
          try {
            await call(`/finance/entities/${chosen}/requests/`, {
              method: "POST",
              body: JSON.stringify({ amount: amount.trim(), description: what.trim(), needed_by: needed.trim() || null, is_loan: loan, repay_by: loan ? repayBy.trim() || null : null }),
            });
            toast("Request sent");
            setAmount("");
            setWhat("");
            setNeeded("");
            setLoan(false);
            setRepayBy("");
            onClose();
            onDone();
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
