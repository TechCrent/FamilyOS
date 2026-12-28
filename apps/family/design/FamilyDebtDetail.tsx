/** One family debt in a sheet: what was borrowed, repaid and left, what can be done, every repayment and the history. */
import { useEffect, useState } from "react";
import { Text, View } from "react-native";
import { ChangeAsk, ChangeList } from "./FinanceChanges";
import { DebtBar } from "./FamilyDebt";
import { EditDebtSheet, RepaySheet, type Lender } from "./FamilyDebtSheets";
import { DocumentsSheet } from "./DocumentsSheet";
import { FONT } from "./fonts";
import { History } from "./RecordSheet";
import { useTheme } from "./theme";
import { Body, ErrorNote, Facts, BRAND, Meta, PrimaryButton, SecondaryButton, Sheet, Skeleton, useToast } from "./ui";
import { maskFigures, money } from "@/lib/finance";
import { formatDate } from "@/lib/format";
import { monthsWords, type DebtDetail } from "@/lib/familyDebt";
import { useApi } from "@/lib/useApi";

type Ask = { target: "debt" | "debt_repayment"; id: string; action: string; title: string; submit: string; name: string };

export function DebtSheet({ id, members, mask, onClose, onChanged }: { id: string | null; members: Lender[]; mask: (text: string) => string; onClose: () => void; onChanged: () => void }) {
  const { colors } = useTheme();
  const api = useApi<DebtDetail>(id ? `/finance/family-debt/${id}/` : null);
  const toast = useToast();
  const [repaying, setRepaying] = useState(false);
  const [editing, setEditing] = useState(false);
  const [asking, setAsking] = useState<Ask | null>(null);
  const [docs, setDocs] = useState(false);
  const d = api.data && api.data.id === id ? api.data : null;
  // A notice about a loan that is not a family debt you can see (e.g. one lent to you) leaves you on the list.
  useEffect(() => {
    if (id && api.forbidden) {
      toast("That isn't a family debt you can see.");
      onClose();
    }
  }, [id, api.forbidden]);
  const changed = () => {
    void api.reload();
    onChanged();
  };
  const latest = d?.payments.find((p) => !p.undone);
  return (
    <>
      <Sheet open={Boolean(id)} title={d?.lender || "Family debt"} onClose={onClose}>
        {api.error ? <ErrorNote message={api.error} onRetry={api.refresh} /> : !d ? <Skeleton rows={3} /> : (
          <View style={{ gap: 12 }}>
            <View style={{ gap: 6 }}>
              <Text accessibilityLabel={d.settled ? "Paid off" : `${mask(money(d.left, d.currency))} left`} style={{ color: d.overdue ? colors.danger : BRAND, fontFamily: FONT.serif, fontSize: 28 }}>
                {d.settled ? "Paid off" : mask(money(d.left, d.currency))}
              </Text>
              <DebtBar percent={Number(d.progress)} late={d.overdue} label={`${d.progress} percent repaid`} />
              <Meta>{d.settled ? (d.forgiven !== "0.00" ? `${mask(money(d.forgiven, d.currency))} was let go${d.reason ? `: ${d.reason}` : ""}` : "Nothing is left to pay.")
                : d.overdue ? "A payment is overdue." : d.next ? `Next payment ${mask(money(d.next.amount, d.currency))} on ${formatDate(d.next.on)}` : "No pay-back date set."}</Meta>
            </View>
            {d.waiting ? <Body tone="secondary">{`A request to ${d.waiting.what.toLowerCase()} this is waiting for an answer.`}</Body> : null}
            {d.waiting ? <ChangeList only={d.id} onChanged={changed} /> : null}
            {d.waiting && latest ? <ChangeList only={latest.id} onChanged={changed} /> : null}
            <Facts items={[
              ["Fund", d.fund.name],
              ["Borrowed", mask(money(d.borrowed, d.currency))],
              ["Repaid", mask(money(d.repaid, d.currency))],
              ["Left", mask(money(d.left, d.currency))],
              ["Interest due", !d.settled && Number(d.interest_due) > 0 ? mask(money(d.interest_due, d.currency)) : null],
              ["Yearly interest", Number(d.rate) > 0 ? `${d.rate}%` : "None"],
              ["Paid in", d.term_months ? `${monthsWords(d.term_months)}, ${mask(money(d.instalment, d.currency))} each` : d.repay_by ? `One go, by ${formatDate(d.repay_by)}` : "No date"],
              ["Since", d.opening ? `${formatDate(d.owed_since)}, a debt we already had` : formatDate(d.owed_since || d.recorded_on)],
              ["For", d.purpose || null],
              ["Recorded by", d.recorded_by],
            ]} />
            {d.actions.repay ? <PrimaryButton label="Record a repayment" onPress={() => setRepaying(true)} /> : null}
            {d.actions.edit ? <SecondaryButton label="Correct a mistake" onPress={() => setEditing(true)} /> : null}
            <SecondaryButton label="Documents" onPress={() => setDocs(true)} />
            {d.actions.let_go ? <SecondaryButton danger label="The lender let the rest go" onPress={() => setAsking({ target: "debt", id: d.id, action: "let_go", name: `debt to ${d.lender}`, title: `Let go of what is left of the debt to ${d.lender}?`, submit: "Ask for approval" })} /> : null}
            {d.actions.undo && latest ? <SecondaryButton danger label="Undo the latest repayment" onPress={() => setAsking({ target: "debt_repayment", id: latest.id, action: "undo", name: `repayment of ${money(latest.amount, d.currency)}`, title: "Undo the latest repayment?", submit: "Ask for approval" })} /> : null}
            {d.actions.cancel ? <SecondaryButton danger label="Cancel this debt" onPress={() => setAsking({ target: "debt", id: d.id, action: "cancel", name: `debt to ${d.lender}`, title: `Cancel the debt to ${d.lender}?`, submit: "Ask for approval" })} /> : null}
            <Text accessibilityRole="header" style={{ color: colors.text, fontFamily: FONT.bold, fontSize: 16, marginTop: 8 }}>Repayments</Text>
            {d.payments.length ? d.payments.map((p) => (
              <View key={p.id} style={{ gap: 2 }}>
                <Body>{`${mask(money(p.amount, d.currency))} on ${formatDate(p.paid_on)}${p.undone ? " (undone)" : ""}`}</Body>
                <Meta>{[`From ${p.account}`, Number(p.interest) > 0 ? `${mask(money(p.interest, d.currency))} was interest` : null, p.by].filter(Boolean).join(" · ")}</Meta>
              </View>
            )) : <Meta>Nothing has been repaid yet.</Meta>}
            <Text accessibilityRole="header" style={{ color: colors.text, fontFamily: FONT.bold, fontSize: 16, marginTop: 8 }}>History</Text>
            <History steps={d.history.map((h) => ({ at: h.at, by: h.by, action: "", label: maskFigures(h.text, mask), summary: null }))} />
          </View>
        )}
      </Sheet>
      <RepaySheet debt={repaying ? d : null} onClose={() => setRepaying(false)} onDone={() => { setRepaying(false); changed(); }} />
      <EditDebtSheet debt={editing ? d : null} members={members} onClose={() => setEditing(false)} onDone={() => { setEditing(false); changed(); }} />
      <DocumentsSheet record={docs && d ? { type: "Loan", id: d.id, title: d.lender } : null} onClose={() => setDocs(false)} />
      <ChangeAsk open={Boolean(asking)} kind="correct" targetType={asking?.target || "debt"} targetId={asking?.id || ""} name={asking?.name || ""}
        action={asking?.action} title={asking?.title} submitLabel={asking?.submit} onClose={() => setAsking(null)} onDone={() => { setAsking(null); changed(); }} />
    </>
  );
}
