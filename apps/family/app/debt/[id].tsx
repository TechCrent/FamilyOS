import { useRef, useState } from "react";
import { Text, View } from "react-native";
import { useLocalSearchParams } from "expo-router";
import { Scale } from "lucide-react-native";
import { ChoiceSheet } from "@/design/ChoiceSheet";
import { DebtActionsBar, type DebtSheet } from "@/design/DebtActions";
import { EyeButton, useHiddenAmounts } from "@/design/HiddenAmounts";
import { FONT } from "@/design/fonts";
import { useTheme } from "@/design/theme";
import { ReasonSheet } from "@/design/forms";
import { ActionSheet, Body, Card, Empty, ErrorNote, Facts, Meta, NoAccess, Row, Rows, Screen, SectionHead, Skeleton, useToast, type SheetAction } from "@/design/ui";
import { maskFigures, money } from "@/lib/finance";
import { newKey, type DebtDetail, type DebtRepayment } from "@/lib/debts";
import { formatDate, formatDateTime, toDateParam } from "@/lib/format";
import { errorText } from "@/lib/api";
import { isAmount } from "@/lib/finance";
import { useSession } from "@/lib/session";
import { chargeFrom } from "@/lib/charges";
import { useApi } from "@/lib/useApi";
import { useRefocus } from "@/lib/useRefocus";

/** One debt, for the two people on it: what is left, payments, changes, and what you can do next. */
export default function DebtScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const { call } = useSession();
  const toast = useToast();
  const { colors } = useTheme();
  const hidden = useHiddenAmounts();
  const q = useApi<DebtDetail>(id ? `/finance/people-debts/${id}/` : null);
  useRefocus(() => void q.reload());
  const [sheet, setSheet] = useState<DebtSheet | null>(null);
  const [row, setRow] = useState<DebtRepayment | null>(null);
  const key = useRef(newKey());
  const d = q.data;

  async function step(body: Record<string, unknown>, done?: string) {
    await call(`/finance/people-debts/${id}/`, { method: "POST", body: JSON.stringify(body) });
    if (done) toast(done);
    void q.reload();
  }
  const attempt = (body: Record<string, unknown>, done?: string) => () => step(body, done).catch((err) => toast(errorText(err)));
  const fresh = () => { key.current = newKey(); };
  const m = (text: string) => hidden.mask(text);

  const rowActions = (r: DebtRepayment): SheetAction[] => [
    ...(r.can_answer ? [
      { label: "Yes, I got it", onPress: attempt({ action: "answer_repayment", repayment_id: r.id, accept: true }, "Confirmed") },
      { label: "No, I didn't get it", destructive: true, onPress: () => setSheet({ kind: "refuse", repayment: r.id }) },
    ] : []),
    ...(r.can_withdraw ? [{ label: "Take it back", destructive: true, onPress: attempt({ action: "withdraw_repayment", repayment_id: r.id }, "Taken back") }] : []),
    ...(r.can_add_to_book ? [{ label: "Add to my book", onPress: () => setSheet({ kind: "book", repayment: r.id }) }] : []),
  ];

  return (
    <Screen back title="Debt" onRefresh={() => void q.refresh()} refreshing={q.refreshing}>
      {q.loading ? <Skeleton rows={3} /> : q.forbidden ? <NoAccess /> : q.error ? <ErrorNote message={q.error} onRetry={q.refresh} /> : d ? (
        <>
          <Card>
            <View style={{ padding: 16, gap: 6 }}>
              <View style={{ flexDirection: "row", justifyContent: "space-between", alignItems: "center" }}>
                <Meta>{d.side === "lender" ? `${d.other} owes you` : `You owe ${d.other}`}</Meta>
                <EyeButton shown={hidden.shown} onToggle={hidden.toggle} />
              </View>
              <Text style={{ color: d.side === "lender" && d.status === "agreed" ? colors.success : colors.text, fontFamily: FONT.serif, fontSize: 32 }}>
                {m(money(d.status === "agreed" ? d.left : d.amount, d.currency))}
              </Text>
              <Meta>{d.status === "agreed" ? `left of ${m(money(d.amount, d.currency))}` : d.status_label}</Meta>
            </View>
          </Card>
          {d.dispute ? <ErrorNote message={`In dispute: ${d.dispute.reason}`} /> : null}
          {d.status === "declined" && d.decline_reason ? <ErrorNote message={`They said no: ${d.decline_reason}`} /> : null}
          <View style={{ height: 12 }} />
          <Facts items={[
            ["What for", d.reason], ["Date", formatDate(d.happened_on)],
            ["Pay back by", d.pay_back_by ? formatDate(d.pay_back_by) : null],
            ["Paid back", Number(d.paid) ? m(money(d.paid, d.currency)) : null],
            ["Forgiven", Number(d.forgiven) ? m(money(d.forgiven, d.currency)) : null],
            ["Waiting for a yes", Number(d.waiting) ? m(money(d.waiting, d.currency)) : null],
            ["Shared cost", d.split ? `${d.split.paid_by} paid ${m(money(d.split.total, d.split.currency))}` : null],
            ["Where it is", d.outside ? "Private to you" : null],
          ]} />
          {d.split?.shares ? (
            <>
              <SectionHead title="The shares" />
              <Rows>{d.split.shares.map((s) => <Row key={s.debt_id} arrow={false} title={s.who} aside={m(money(s.amount, d.currency))} meta={s.outside ? "Outside the family" : s.status === "agreed" ? "Agreed" : s.status === "waiting" ? "Waiting for a yes" : s.status} />)}</Rows>
              {d.split.payer_share && Number(d.split.payer_share) > 0 ? <Meta>{`Your own part: ${m(money(d.split.payer_share, d.currency))}`}</Meta> : null}
            </>
          ) : null}

          <DebtActionsBar debt={d} onSheet={setSheet} onQuick={(body, done) => void attempt(body, done)()} />

          {d.changes.length ? (
            <>
              <SectionHead title="A change is waiting" />
              <Rows>
                {d.changes.map((c) => (
                  <Row key={c.id} icon={Scale} title={c.by_me ? "You asked to change it" : `${d.other} asks to change it`}
                    meta={[c.amount ? `to ${m(money(c.amount, d.currency))}` : null, c.reason, c.pay_back_by ? `pay back by ${formatDate(c.pay_back_by)}` : null, c.why].filter(Boolean).join(" · ")}
                    onPress={() => setSheet({ kind: "change", change: c.id, mine: c.by_me })} />
                ))}
              </Rows>
            </>
          ) : null}

          <SectionHead title="Payments" aside={d.repayments.length} />
          {d.repayments.length ? (
            <Rows>
              {d.repayments.map((r) => (
                <Row key={r.id} title={r.forgiven ? "Forgiven" : "Paid back"} aside={m(money(r.amount, d.currency))}
                  meta={[formatDate(r.paid_on), r.status !== "confirmed" ? r.status_label : null, r.note, r.reason].filter(Boolean).join(" · ")}
                  status={r.status === "waiting" ? { label: r.can_answer ? "Needs your answer" : "Waiting for a yes", tone: r.can_answer ? "warning" : "neutral" } : null}
                  onPress={rowActions(r).length ? () => setRow(r) : undefined} arrow={rowActions(r).length > 0} />
              ))}
            </Rows>
          ) : <Empty>Nothing paid back yet.</Empty>}

          <SectionHead title="History" />
          {d.events.map((e, i) => <Body key={i} tone="secondary" style={{ marginBottom: 6 }}>{`${formatDateTime(e.at)} · ${maskFigures(e.text, hidden.mask)}`}</Body>)}
          <View style={{ height: 24 }} />
        </>
      ) : null}

      {d ? (
        <>
          <ChoiceSheet open={sheet?.kind === "repay"} title="Record a payment" submitLabel="Record" onClose={() => setSheet(null)}
            intro={d.side === "borrower" && !d.outside ? `${d.other} is asked to confirm it.` : undefined}
            fields={[
              { name: "amount", label: "Amount", money: true, required: true, initial: d.side === "borrower" ? "" : "", check: (v) => (isAmount(v) ? null : "Enter an amount more than zero.") },
              { name: "paid_on", label: "When", kind: "date", initial: toDateParam(new Date()), required: true },
              { name: "note", label: "Note (optional)" },
            ]}
            onSubmit={async (v) => { await step({ action: "repay", ...v, client_key: key.current }, "Recorded"); fresh(); }} />
          <ChoiceSheet open={sheet?.kind === "forgive"} title="Forgive some or all" submitLabel="Forgive" destructive onClose={() => setSheet(null)}
            intro="This can't be undone. What you forgive is no longer owed."
            fields={[
              { name: "amount", label: "Amount to forgive", money: true, initial: d.left, required: true, check: (v) => (isAmount(v) ? null : "Enter an amount more than zero.") },
              { name: "note", label: "Note (optional)" },
            ]}
            onSubmit={async (v) => { await step({ action: "forgive", ...v, client_key: key.current }, "Forgiven"); fresh(); }} />
          <ChoiceSheet open={sheet?.kind === "change" && !sheet.change} title="Change this debt" submitLabel={d.outside ? "Change" : "Ask them"} onClose={() => setSheet(null)}
            intro={d.outside ? undefined : `${d.other} has to say yes before it changes.`}
            fields={[
              { name: "amount", label: "Amount", money: true, initial: d.amount, required: true, check: (v) => (isAmount(v) ? null : "Enter an amount more than zero.") },
              { name: "reason", label: "What was it for?", initial: d.reason, required: true },
              { name: "pay_back_by", label: "Pay back by (optional)", kind: "date", initial: d.pay_back_by || "" },
              { name: "why", label: "Why the change?", when: () => !d.outside },
            ]}
            onSubmit={(v) => step({ action: d.status === "agreed" ? "propose_change" : "edit", ...v, clear_pay_back_by: !v.pay_back_by }, d.outside ? "Changed" : "Asked")} />
          <ChoiceSheet open={sheet?.kind === "book" || false} title="Add to my book" submitLabel="Add" onClose={() => setSheet(null)}
            intro={`This goes in your own book only. It is not income or spending.${d.book_shared ? " People you share this book with will see it." : ""}`}
            fields={[
              { name: "account_id", label: "From which account", kind: "choice", required: true, options: d.places.filter((p) => p.currency === d.currency).map((p) => ({ id: p.id, label: p.name })) },
              // A charge only where the money left your account: when you were the one who paid.
              { name: "charge", label: "Charge", kind: "charge", when: () => d.side === "borrower",
                charge: { account: (v) => v.account_id, amount: () => (sheet?.kind === "book" ? d.repayments.find((r) => r.id === sheet.repayment)?.amount : undefined) || "", currency: d.currency } },
            ]}
            onSubmit={(v) => step({ action: "add_to_book", account_id: v.account_id, repayment_id: sheet?.kind === "book" ? sheet.repayment : undefined, ...(d.side === "borrower" ? chargeFrom(v) : {}) }, "Added to your book")} />
          <ReasonSheet open={sheet?.kind === "decline"} title="Say no" prompt="Why?" submitLabel="Say no" onClose={() => setSheet(null)}
            intro="They can change it and ask again." onSubmit={(reason) => step({ action: "answer", accept: false, reason })} />
          <ReasonSheet open={sheet?.kind === "dispute"} title="Something is wrong" prompt="What is wrong?" submitLabel="Raise it" onClose={() => setSheet(null)}
            intro="It stays in the totals, marked, until you both close it." onSubmit={(reason) => step({ action: "dispute", reason })} />
          <ReasonSheet open={sheet?.kind === "refuse"} title="Not received" prompt="Why not?" submitLabel="Say no" onClose={() => setSheet(null)}
            onSubmit={(reason) => step({ action: "answer_repayment", repayment_id: sheet?.kind === "refuse" ? sheet.repayment : "", accept: false, reason })} />
          <ReasonSheet open={sheet?.kind === "refuse_change"} title="Say no to the change" prompt="Why?" submitLabel="Say no" onClose={() => setSheet(null)}
            onSubmit={(reason) => step({ action: "answer_change", change_id: sheet?.kind === "refuse_change" ? sheet.change : "", accept: false, reason })} />
          <ActionSheet open={sheet?.kind === "change" && Boolean(sheet.change)} title="A change to this debt" onClose={() => setSheet(null)}
            actions={sheet?.kind === "change" && sheet.change ? (sheet.mine
              ? [{ label: "Take it back", destructive: true, onPress: attempt({ action: "withdraw_change", change_id: sheet.change }, "Taken back") }]
              : [{ label: "Yes, agree", onPress: attempt({ action: "answer_change", change_id: sheet.change, accept: true }, "Agreed") },
                 { label: "No", destructive: true, onPress: () => setSheet({ kind: "refuse_change", change: sheet.change as string }) }]) : []} />
          <ActionSheet open={Boolean(row)} title="This payment" onClose={() => setRow(null)} actions={row ? rowActions(row) : []} />
        </>
      ) : null}
    </Screen>
  );
}
