import { useEffect, useState } from "react";
import { Text, View } from "react-native";
import { ArrowDownToLine, Banknote, CircleCheck, X } from "lucide-react-native";
import { ActionSheet, Body, Chips, Dropdown, Empty, Meta, PrimaryButton, Row, Rows, SectionHead, Sheet, TextField, moneyColor, useToast } from "./ui";
import { FONT } from "./fonts";
import { useTheme } from "./theme";
import { DateField } from "./DateField";
import { MoneyField } from "./MoneyField";
import { ReasonSheet } from "./forms";
import { errorText } from "@/lib/api";
import { formatDate, toDateParam } from "@/lib/format";
import { amountProblem, amountText, dealCan, moneyChoices, moveTitle, moveTone, signTone, toned, type DealDetail, type DealMove, type MoneyChoice, type WaitingMove } from "@/lib/deals";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";
import { places } from "@/lib/accounts";
import { chargeNote } from "@/lib/charges";
import { maskFigures, type Account } from "@/lib/finance";
import { ChargeLine, useCharge } from "./ChargeLine";
import type { useHiddenAmounts } from "./HiddenAmounts";

/** Add money to a deal: put in, an extra cost, money back, or a share paid. Nothing is recorded until the last button is pressed. */
export function AddMoneySheet({ open, d, start, onClose, onDone }: { open: boolean; d: DealDetail; start?: MoneyChoice["id"]; onClose: () => void; onDone: () => Promise<void> | void }) {
  const { call } = useSession();
  const toast = useToast();
  const choices = moneyChoices(d);
  const [kind, setKind] = useState<MoneyChoice["id"]>("put_in");
  const [amount, setAmount] = useState("");
  const [day, setDay] = useState(toDateParam(new Date()));
  const [partner, setPartner] = useState("");
  const [account, setAccount] = useState("");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const accounts = useApi<{ accounts: Account[] }>(open && d.holder === "us" && d.book ? `/finance/entities/${d.book.id}/` : null);
  useEffect(() => {
    if (!open) return;
    setKind(start && choices.some((c) => c.id === start) ? start : choices[0]?.id || "put_in");
    setAmount(""); setDay(toDateParam(new Date())); setPartner(""); setAccount(d.book?.account_id || ""); setNote(""); setError(null);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);
  // Only places that really hold money, and only in the deal's currency: the server refuses the others.
  const usable = places(accounts.data?.accounts || []).filter((a) => a.currency === d.currency);
  // An account that is a multi-account, or in another currency, is swapped for one of the places offered.
  const usableKey = usable.map((a) => a.id).join(",");
  useEffect(() => {
    if (usable.length && !usable.some((a) => a.id === account)) setAccount(usable.find((a) => a.parent_id === d.book?.account_id)?.id || usable[0].id);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [usableKey, account]);
  const chosen = choices.find((c) => c.id === kind);
  // A charge belongs to money that leaves our account.
  const leaves = d.holder === "us" && (kind === "cost" || kind === "share_paid" || (kind === "put_in" && !partner));
  const charge = useCharge({ accountId: account, amount, currency: d.currency, open: open && leaves, itemKey: d.id });
  const others = d.partners.filter((p) => !p.ours && (p.agreed || !p.family));
  const needsPartner = kind === "share_paid";
  const mayPickPartner = kind === "put_in" || needsPartner;
  const partnerOptions = [...(kind === "put_in" ? [{ id: "", label: "Us" }] : []), ...(needsPartner ? others : kind === "put_in" ? others : []).map((p) => ({ id: p.id, label: p.name }))];

  async function save() {
    const problem = amountProblem(amount);
    if (problem) return setError(problem);
    if (needsPartner && !partner) return setError("Choose who the share is for.");
    setBusy(true);
    setError(null);
    try {
      const fee = leaves ? await charge.ready() : {};
      const out = await call<{ status: string; waiting_for: string | null }>(`/deals/${d.id}/moves/`, {
        method: "POST",
        body: JSON.stringify({ kind, amount: amount.trim(), date: day, ...(partner ? { partner_id: partner } : {}), ...(account && d.holder === "us" ? { account_id: account } : {}), ...fee, ...(note.trim() ? { note: note.trim() } : {}) }),
      });
      toast(out?.status === "waiting" ? `Recorded. It counts once ${out.waiting_for || "the account's keeper"} confirms it.` : "Recorded.");
      onClose();
      await onDone();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }
  return (
    <Sheet open={open} title="Add money" onClose={onClose}>
      <View style={{ paddingBottom: 8 }}>
        <Chips label="What happened?" value={kind} onChange={setKind} options={choices.map((c) => ({ id: c.id, label: c.label }))} />
        {chosen ? <Meta style={{ marginVertical: 8 }}>{chosen.line}</Meta> : null}
        <MoneyField label={`Amount (${d.currency})`} value={amount} onChangeText={setAmount} autoFocus />
        <DateField label="Date" value={day} onChange={setDay} max={toDateParam(new Date())} />
        {mayPickPartner && partnerOptions.length ? <><Meta style={{ marginBottom: 6 }}>{needsPartner ? "Who is it for?" : "Who put it in?"}</Meta><Dropdown label={needsPartner ? "Who is it for?" : "Who put it in?"} value={partner} onChange={setPartner} options={partnerOptions} /><View style={{ height: 12 }} /></> : null}
        {d.holder === "us" && usable.length ? <><Meta style={{ marginBottom: 6 }}>Account</Meta><Dropdown label="Account" value={account} onChange={setAccount} options={usable.map((a) => ({ id: a.id, label: a.name }))} /><View style={{ height: 12 }} /></> : null}
        {leaves ? <ChargeLine c={charge} /> : null}
        <TextField label="Note" hint="Optional." value={note} onChangeText={setNote} />
        {error ? <Body tone="danger">{error}</Body> : null}
        <Meta style={{ marginBottom: 8 }}>{amount.trim() && !amountProblem(amount) ? `You are recording ${amountText(amount, d.currency)}. Check it, then record it.` : "Check it, then record it."}</Meta>
        <PrimaryButton label="Record it" onPress={() => void save()} busy={busy} />
      </View>
    </Sheet>
  );
}

/** Money that came back, or a profit: green with +, red with − for a loss, and only its currency while amounts are hidden. */
export function DealAmount({ value, currency, eye }: { value: string | null | undefined; currency: string; eye: { shown: boolean; mask: (t: string) => string } }) {
  const { colors } = useTheme();
  const tone = signTone(value);
  return <Text style={{ textAlign: "right", color: eye.shown && tone !== "move" ? moneyColor(colors, tone) : colors.text, fontFamily: FONT.strong, fontSize: 14 }}>{eye.mask(toned(value, currency, tone))}</Text>;
}

/** The Money page: what is in, what came back, and the money records. Undo and confirm come from the server's flags. */
export function MoneyPage({ d, eye, reload, onAdd }: { d: DealDetail; eye: ReturnType<typeof useHiddenAmounts>; reload: () => Promise<void> | void; onAdd: () => void }) {
  const { call } = useSession();
  const toast = useToast();
  const [menu, setMenu] = useState<DealMove | null>(null);
  const [undoing, setUndoing] = useState<DealMove | null>(null);
  const [declining, setDeclining] = useState<DealMove | null>(null);
  const hidden = d.amounts_hidden;
  const act = async (path: string, body: object, done: string) => {
    await call(`/deals/${d.id}/moves/${path}`, { method: "POST", body: JSON.stringify(body) });
    toast(done);
    await reload();
  };
  const now = d.if_closed_now;
  const show = (value: string | null | undefined) => (hidden ? "Hidden" : eye.mask(amountText(value, d.currency)));
  const back = Number(d.money_back) > 0 && !hidden ? "in" : "move";
  return (
    <>
      <Rows>
        <Row title="Money put in" aside={show(d.put_in_total)} asideTone="move" arrow={false} />
        <Row title="Money back" aside={hidden ? "Hidden" : eye.mask(toned(d.money_back, d.currency, back))} asideTone={eye.shown ? back : "move"} arrow={false} />
        {d.holder === "us" && Number(d.in_progress) > 0 ? <Row title="Still in the deal" aside={show(d.in_progress)} asideTone="move" arrow={false} /> : null}
        {now && d.status === "open" ? <Row title={!eye.shown ? "If closed now" : Number(now.income) < 0 ? "Our loss if closed now" : "Our profit if closed now"} aside={eye.mask(toned(now.income, d.currency, signTone(now.income)))} asideTone={eye.shown ? signTone(now.income) : "move"} arrow={false} /> : null}
      </Rows>
      {d.holder === "partner" && d.investment ? <Meta style={{ marginTop: 8 }}>{`A partner holds the money. It is recorded as the investment ${d.investment.name}.`}</Meta> : null}
      {dealCan(d, "add_money") || dealCan(d, "pay_share") ? <View style={{ marginTop: 12 }}><PrimaryButton label={d.status === "closing" ? "Pay a share" : "Add money"} onPress={onAdd} /></View> : null}
      <SectionHead title="Money records" aside={d.moves.length || undefined} />
      {d.moves.length ? (
        <Rows>
          {d.moves.map((m) => {
            const tone = moveTone(m, d.closing?.figures?.profit);
            return <Row key={m.id} icon={Banknote} title={moveTitle(m)} aside={m.amount === null ? "Hidden" : eye.mask(toned(m.amount, m.currency, tone))} asideTone={eye.shown && m.amount !== null ? tone : "move"}
              status={m.undone ? { label: "Undone", tone: "neutral" } : m.status !== "recorded" ? { label: m.status_label, tone: m.status === "waiting" ? "warning" : "neutral" } : null} meta={[formatDate(m.date), m.recorded_by, m.account_name, m.charge ? maskFigures(chargeNote(m.charge, m.currency), eye.mask) : null, m.note || null, m.reason || null].filter(Boolean).join(" · ")}
              onPress={m.can_confirm || m.can_withdraw || m.can_undo ? () => setMenu(m) : undefined} arrow={m.can_confirm || m.can_withdraw || m.can_undo} />;
          })}
        </Rows>
      ) : <Empty icon={Banknote}>No money recorded yet.</Empty>}
      <ActionSheet open={Boolean(menu)} title={menu ? moveTitle(menu) : ""} onClose={() => setMenu(null)}
        actions={menu ? [
          ...(menu.can_confirm ? [{ label: "Yes, it happened", icon: CircleCheck, onPress: () => void act(`${menu.id}/confirm/`, {}, "Confirmed.").catch((e) => toast(errorText(e))) }] : []),
          ...(menu.can_confirm ? [{ label: "It didn't happen", icon: X, destructive: true, onPress: () => setDeclining(menu) }] : []),
          ...(menu.can_withdraw ? [{ label: "Take it back", destructive: true, onPress: () => void act(`${menu.id}/withdraw/`, {}, "Taken back.").catch((e) => toast(errorText(e))) }] : []),
          ...(menu.can_undo ? [{ label: "Undo it", destructive: true, icon: ArrowDownToLine, onPress: () => setUndoing(menu) }] : []),
        ] : []} />
      <ReasonSheet open={Boolean(declining)} title="It didn't happen" prompt="What should they know?" submitLabel="Send" destructive onClose={() => setDeclining(null)}
        onSubmit={async (reason) => { if (declining) await act(`${declining.id}/decline/`, { reason }, "They've been told."); }} />
      <ReasonSheet open={Boolean(undoing)} title="Undo this money?" intro="Nothing is deleted. A new record cancels it, and both stay in the history." prompt="Why?" submitLabel="Undo it" destructive onClose={() => setUndoing(null)}
        onSubmit={async (reason) => {
          if (!undoing) return;
          await call(`/deals/${d.id}/undo/`, { method: "POST", body: JSON.stringify({ move_id: undoing.id, reason }) });
          toast("Undone.");
          await reload();
        }} />
    </>
  );
}

/** Money records waiting for me as an account's keeper, next to the payments waiting to be sent. */
export function DealMovesToConfirm({ rows, eye, onChanged }: { rows: WaitingMove[]; eye: { shown: boolean; mask: (t: string) => string }; onChanged: () => void }) {
  const { call } = useSession();
  const toast = useToast();
  const [menu, setMenu] = useState<WaitingMove | null>(null);
  const [declining, setDeclining] = useState<WaitingMove | null>(null);
  if (!rows.length) return null;
  const answer = (m: WaitingMove, action: "confirm" | "decline", body: object = {}) => call(`/deals/${m.deal_id}/moves/${m.id}/${action}/`, { method: "POST", body: JSON.stringify(body) });
  const amount = (m: WaitingMove) => eye.mask(toned(m.amount, m.currency, moveTone(m)));
  const charge = (m: WaitingMove) => (m.charge ? maskFigures(chargeNote(m.charge, m.currency), eye.mask) : null);
  const words = (m: WaitingMove) => `${amount(m)}${m.charge ? ` ${charge(m)}` : ""}: ${m.kind_label.toLowerCase()}, ${m.deal_name}`;
  return (
    <>
      <SectionHead title="Deal money to confirm" aside={rows.length} />
      <Rows>
        {rows.map((m) => (
          <Row key={m.id} icon={Banknote} title={`${m.kind_label}: ${m.deal_name}`} aside={amount(m)} asideTone={eye.shown ? moveTone(m) : "move"} meta={[m.account_name, charge(m), m.recorded_by ? `from ${m.recorded_by}` : null, formatDate(m.date)].filter(Boolean).join(" · ")}
            onPress={() => setMenu(m)} accessibilityLabel={`${words(m)}. Tap to confirm or say it didn't happen.`} />
        ))}
      </Rows>
      <ActionSheet open={Boolean(menu)} title={menu ? words(menu) : ""} onClose={() => setMenu(null)}
        actions={menu ? [
          { label: "Yes, it happened", icon: CircleCheck, onPress: () => void answer(menu, "confirm").then(() => { toast("Confirmed"); onChanged(); }, (e) => toast(errorText(e))) },
          { label: "It didn't happen", icon: X, destructive: true, onPress: () => setDeclining(menu) },
        ] : []} />
      <ReasonSheet open={Boolean(declining)} title="It didn't happen" prompt="What should they know?" submitLabel="Send" destructive onClose={() => setDeclining(null)}
        onSubmit={async (reason) => { if (!declining) return; await answer(declining, "decline", { reason }); toast("They've been told"); onChanged(); }} />
    </>
  );
}
