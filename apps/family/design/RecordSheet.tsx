/**
 * One money record and its history: who did what,
 * when and why, from the fund's finance log. Under-18s see the steps without the details.
 */
import { ChangeAsk } from "./FinanceChanges";
import { useEffect, useState } from "react";
import { Text, View } from "react-native";
import { FONT } from "./fonts";
import { EyeButton, useHiddenAmounts } from "./HiddenAmounts";
import { useTheme } from "./theme";
import { Body, ErrorNote, Facts, Meta, PrimaryButton, SecondaryButton, Sheet, Skeleton, moneyColor } from "./ui";
import { errorText } from "@/lib/api";
import { formatDate, formatDateTime, labelFor } from "@/lib/format";
import { maskFigures, money, signedMoney, txTone, type Tx } from "@/lib/finance";
import { useSession } from "@/lib/session";
import { RecordPlaces } from "./MarksPicker";
import { RecordCharge } from "./RecordCharge";

/** What can be corrected from here; loans and investments are corrected from their own pages. */
const CORRECTABLE = ["income", "expense", "transfer", "contribution", "opening_balance"];

export type HistoryStep = { at: string; by: string | null; action: string; label: string; summary: string | null };

export function History({ steps }: { steps: HistoryStep[] }) {
  const { colors } = useTheme();
  if (!steps.length) return <Meta>Nothing recorded about it yet.</Meta>;
  return (
    <View style={{ gap: 12 }}>
      {steps.map((s, i) => (
        <View key={`${s.at}-${i}`} style={{ flexDirection: "row", gap: 12 }}>
          <View style={{ alignItems: "center", width: 10 }}>
            <View style={{ width: 8, height: 8, borderRadius: 4, backgroundColor: colors["text-muted"], marginTop: 7 }} />
            {i < steps.length - 1 ? <View style={{ flex: 1, width: 1, backgroundColor: colors.border, marginTop: 4 }} /> : null}
          </View>
          <View style={{ flex: 1, paddingBottom: 2 }}>
            <Text style={{ color: colors.text, fontFamily: FONT.strong, fontSize: 14 }}>{s.label}</Text>
            <Meta>{[s.by, formatDateTime(s.at)].filter(Boolean).join(" · ")}</Meta>
            {s.summary ? <Body tone="secondary" style={{ fontSize: 13, marginTop: 2 }}>{s.summary}</Body> : null}
          </View>
        </View>
      ))}
    </View>
  );
}

export function RecordSheet({ tx, base, onClose, onAct, onChanged }: {
  tx: Tx | null;
  base: string;
  onClose: () => void;
  /** Something about the record changed (its charge): the list behind it reloads. */
  onChanged?: () => void;
  /** Expected money: open its actions (it arrived, change it, cancel it). */
  onAct?: (tx: Tx) => void;
}) {
  const { call } = useSession();
  const { colors } = useTheme();
  const eye = useHiddenAmounts();
  const [steps, setSteps] = useState<HistoryStep[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [correcting, setCorrecting] = useState(false);
  useEffect(() => {
    if (!tx) return;
    setSteps(null);
    setError(null);
    call<HistoryStep[]>(`${base}/transactions/${tx.id}/history/`).then(setSteps, (e) => setError(errorText(e)));
  }, [tx, base, call]);
  if (!tx) return null;
  const tone = txTone(tx);
  const can = tx.actions;
  const waiting = tx.status === "awaiting";
  const canAct = Boolean(onAct && can && (can.arrive || can.edit || can.cancel || can.confirm || can.decline || can.withdraw));
  return (
    <Sheet open title={tx.description || tx.kind_label} onClose={onClose}>
      {tx.amount !== null ? (
        <View style={{ marginBottom: 12 }}>
          <View style={{ flexDirection: "row", alignItems: "center", gap: 8 }}>
            <Text style={{ color: !eye.shown ? colors["text-secondary"] : tone === "move" ? colors.text : moneyColor(colors, tone), fontFamily: FONT.serif, fontSize: 25 }}>{eye.mask(signedMoney(tx))}</Text>
            <EyeButton shown={eye.shown} onToggle={eye.toggle} />
          </View>
          <Meta>{waiting ? "Not counted until its keeper confirms it" : tone === "expected" ? "Expected: not counted until it arrives" : tone === "in" ? "Money in" : tone === "out" ? "Money out" : "Moved between accounts"}</Meta>
        </View>
      ) : (
        <Meta style={{ marginBottom: 12 }}>Amounts aren&apos;t shown to under-18s.</Meta>
      )}
      <Facts
        items={[
          ["Date", formatDate(tx.date)],
          ["What", tx.kind_label],
          ["Status", tx.status === "settled" ? "Happened" : waiting ? "Waiting for the keeper" : labelFor(tx.status)],
          ["Account", tx.account],
          ["Category", tx.category],
          [tx.direction === "in" ? "From" : "To", tx.counterparty],
          ["Charge", tx.charge ? eye.mask(money(tx.charge.amount, tx.currency)) : null],
          ["Charge on", tx.charge_of ? tx.charge_of.reference : null],
          ["Reference", tx.reference],
          ["Why", tx.status_reason || null],
        ]}
      />
      {!tx.charge_of ? <RecordCharge tx={tx} base={base} onChanged={() => { onChanged?.(); onClose(); }} /> : null}
      {(tx.kind === "income" || tx.kind === "expense") && !tx.charge_of ? <RecordPlaces base={base} txId={tx.id} total={tx.amount} currency={tx.currency} direction={tx.direction} showAmounts={tx.amount !== null && eye.shown} /> : null}
      {canAct ? (
        <View style={{ marginTop: 14 }}>
          <PrimaryButton label={waiting ? "Confirm or cancel it" : "Update this expected money"} onPress={() => onAct?.(tx)} />
        </View>
      ) : null}
      {tx.status === "settled" && tx.amount !== null && !tx.charge_of && CORRECTABLE.includes(tx.kind) ? (
        <View style={{ marginTop: 10 }}>
          <SecondaryButton label="Correct the figures" onPress={() => setCorrecting(true)} />
          <ChangeAsk open={correcting} kind="correct" targetType={tx.kind === "opening_balance" ? "opening_balance" : "transaction"} targetId={tx.id} name={tx.description || tx.kind_label}
            onClose={() => setCorrecting(false)} onDone={() => { setCorrecting(false); onClose(); }} />
        </View>
      ) : null}
      <Text accessibilityRole="header" style={{ color: colors.text, fontFamily: FONT.bold, fontSize: 16, marginTop: 20, marginBottom: 10 }}>History</Text>
      {error ? <ErrorNote message={error} /> : steps ? <History steps={eye.shown ? steps : steps.map((s) => ({ ...s, summary: s.summary && maskFigures(s.summary, eye.mask) }))} /> : <Skeleton rows={2} />}
    </Sheet>
  );
}
