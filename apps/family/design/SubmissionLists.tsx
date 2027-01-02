/**
 * Money sent to be recorded, on Finance > Requests. "Sent for you to record" is for whoever keeps the account or manages the
 * book: Confirm (account and category) or "Don't record it" (a reason). "What I sent" is the sender's list, with Take it back while it
 * waits. Amounts stay hidden until the eye is tapped, green with + for money in and red with − for money out once recorded.
 */
import { useEffect, useState } from "react";
import { View } from "react-native";
import { ArrowDownLeft, ArrowUpRight, Send } from "lucide-react-native";
import { ActionSheet, Body, Chips, Dropdown, Meta, PrimaryButton, Row, Rows, SecondaryButton, SectionHead, Sheet, useToast } from "./ui";
import { ReasonSheet } from "./forms";
import { ChargeLine, useCharge } from "./ChargeLine";
import { errorText } from "@/lib/api";
import { formatDate } from "@/lib/format";
import {
  confirmDefaults, confirmPayload, confirmProblem, declineProblem, isDuplicate, recordedWords, sentOrder, subCan, submissionAmount, submissionMeta, submissionTitle, submissionTone,
  type Submission,
} from "@/lib/submissions";
import { useSession } from "@/lib/session";

type Mask = (text: string) => string;
const toneOf = (s: Submission) => submissionTone(s);
/** A row's amount: hidden until the eye is tapped, then with its sign and colour. Never in the words a screen reader reads while hidden. */
const amountOf = (s: Submission, mask: Mask) => mask(submissionAmount(s));

/** Say yes to money sent to be recorded: choose the account and category (chosen already when there is only one). */
function ConfirmSheet({ sub, onClose, onDone }: { sub: Submission | null; onClose: () => void; onDone: () => void }) {
  const { call } = useSession();
  const toast = useToast();
  const [v, setV] = useState({ account_id: "", category_id: "" });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [duplicate, setDuplicate] = useState<string | null>(null);
  useEffect(() => {
    if (sub) { setV(confirmDefaults(sub)); setError(null); setDuplicate(null); }
  }, [sub]);
  // A charge goes only with money going out, and only once an account is chosen.
  const charge = useCharge({ accountId: v.account_id, amount: sub?.amount || "", currency: sub?.currency, open: Boolean(sub) && sub?.direction === "out", itemKey: sub?.id });
  if (!sub) return null;
  const accounts = sub.accounts || [];
  const categories = sub.categories || [];
  const waitsFor = accounts.find((a) => a.id === v.account_id)?.waiting_for || null;

  async function confirm(allowDuplicate: boolean) {
    if (!sub) return;
    const problem = confirmProblem(v, sub);
    if (problem) return setError(problem);
    setBusy(true);
    setError(null);
    try {
      const fee = sub.direction === "out" ? await charge.ready() : {};
      const out = await call<Submission>(`/finance/submissions/${sub.id}/confirm/`, { method: "POST", body: JSON.stringify({ ...confirmPayload(v, allowDuplicate), ...fee }) });
      toast(recordedWords(out || sub, waitsFor));
      onClose();
      onDone();
    } catch (err) {
      if (isDuplicate(err)) setDuplicate(errorText(err));
      else setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }
  return (
    <Sheet open title="Record it" onClose={onClose}>
      <View style={{ paddingBottom: 8 }}>
        {/* Someone deciding on an amount sees it. */}
        <Body style={{ marginBottom: 4 }}>{`${submissionAmount(sub)}: ${submissionTitle(sub)}`}</Body>
        <Meta style={{ marginBottom: 12 }}>{submissionMeta(sub, formatDate)}</Meta>
        {accounts.length ? (
          <>
            <Meta style={{ marginBottom: 6 }}>Which account</Meta>
            <Dropdown label="Which account" value={v.account_id} placeholder="Choose an account" onChange={(account_id) => setV((x) => ({ ...x, account_id }))}
              options={accounts.map((a) => ({ id: a.id, label: `${a.name} (${a.currency})` }))} />
            <View style={{ height: 12 }} />
          </>
        ) : null}
        {categories.length ? (
          <>
            <Meta style={{ marginBottom: 6 }}>Category</Meta>
            <Chips label="Category" value={v.category_id} onChange={(category_id) => setV((x) => ({ ...x, category_id }))} options={categories.map((c) => ({ id: c.id, label: c.name }))} />
            <View style={{ height: 12 }} />
          </>
        ) : null}
        {sub.direction === "out" ? <ChargeLine c={charge} /> : null}
        {waitsFor ? <Meta style={{ marginBottom: 8 }}>{`It counts once ${waitsFor} confirms it.`}</Meta> : null}
        {duplicate ? (
          <View style={{ marginBottom: 12, gap: 10 }}>
            <Body tone="secondary">{duplicate}</Body>
            <SecondaryButton label="Record it anyway" onPress={() => void confirm(true)} />
          </View>
        ) : null}
        {error ? <Body tone="danger" style={{ marginBottom: 8 }}>{error}</Body> : null}
        <PrimaryButton label="Record it" onPress={() => void confirm(false)} busy={busy} />
      </View>
    </Sheet>
  );
}

/** Money sent for me to record. */
export function SubmissionsToConfirm({ rows, mask, onChanged }: { rows: Submission[]; mask: Mask; onChanged: () => void }) {
  const { call } = useSession();
  const toast = useToast();
  const [menu, setMenu] = useState<Submission | null>(null);
  const [confirming, setConfirming] = useState<Submission | null>(null);
  const [declining, setDeclining] = useState<Submission | null>(null);
  if (!rows.length) return null;
  return (
    <>
      <SectionHead title="Sent for you to record" aside={rows.length} />
      <Rows>
        {rows.map((s) => (
          <Row key={s.id} icon={s.direction === "in" ? ArrowDownLeft : ArrowUpRight} title={submissionTitle(s)} meta={submissionMeta(s, formatDate)}
            aside={amountOf(s, mask)} asideTone={toneOf(s)} onPress={() => setMenu(s)}
            accessibilityLabel={`${submissionTitle(s)}, ${s.place.name}${s.sender ? `, from ${s.sender}` : ""}. Tap to record it or not.`} />
        ))}
      </Rows>
      <ActionSheet open={Boolean(menu)} title={menu ? submissionTitle(menu) : ""} onClose={() => setMenu(null)}
        actions={menu ? [
          ...(subCan(menu, "confirm") ? [{ label: "Record it", onPress: () => setConfirming(menu) }] : []),
          ...(subCan(menu, "decline") ? [{ label: "Don't record it", destructive: true, onPress: () => setDeclining(menu) }] : []),
        ] : []} />
      <ConfirmSheet sub={confirming} onClose={() => setConfirming(null)} onDone={onChanged} />
      <ReasonSheet open={Boolean(declining)} title="Don't record it" prompt="Why not?" submitLabel="Send" destructive onClose={() => setDeclining(null)}
        onSubmit={async (reason) => {
          if (!declining) return;
          const problem = declineProblem(reason);
          if (problem) throw new Error(problem);
          await call(`/finance/submissions/${declining.id}/decline/`, { method: "POST", body: JSON.stringify({ reason }) });
          toast("They've been told.");
          onChanged();
        }} />
    </>
  );
}

/** What I sent, with Take it back while it waits. */
export function SentList({ rows, mask, onChanged }: { rows: Submission[]; mask: Mask; onChanged: () => void }) {
  const { call } = useSession();
  const toast = useToast();
  const [menu, setMenu] = useState<Submission | null>(null);
  if (!rows.length) return null;
  const withdraw = async (s: Submission) => {
    try {
      await call(`/finance/submissions/${s.id}/withdraw/`, { method: "POST", body: "{}" });
      toast("Taken back.");
      onChanged();
    } catch (err) {
      toast(errorText(err));
    }
  };
  return (
    <>
      <SectionHead title="What I sent" aside={rows.length} />
      <Rows>
        {sentOrder(rows).map((s) => (
          <Row key={s.id} icon={Send} title={submissionTitle(s)} meta={[s.place.name, formatDate(s.date), s.status === "declined" && s.reason ? s.reason : null].filter(Boolean).join(" \u00b7 ")}
            aside={amountOf(s, mask)} asideTone={toneOf(s)}
            status={{ label: s.status_label, tone: s.status === "waiting" ? "warning" : s.status === "recorded" ? "success" : "neutral" }}
            onPress={subCan(s, "withdraw") ? () => setMenu(s) : undefined} arrow={subCan(s, "withdraw")}
            accessibilityLabel={`${submissionTitle(s)}, ${s.place.name}, ${s.status_label}.`} />
        ))}
      </Rows>
      <ActionSheet open={Boolean(menu)} title={menu ? submissionTitle(menu) : ""} onClose={() => setMenu(null)}
        actions={menu ? [{ label: "Take it back", destructive: true, onPress: () => void withdraw(menu) }] : []} />
    </>
  );
}
