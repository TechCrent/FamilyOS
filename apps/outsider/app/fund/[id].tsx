import { useState, type ReactNode } from "react";
import { Text, View } from "react-native";
import { useLocalSearchParams } from "expo-router";
import { ArrowDownLeft, ArrowUpRight, CalendarClock, HandCoins, Landmark } from "lucide-react-native";
import { Dropdown, ErrorNote, Facts, Meta, moneyColor, PrimaryButton, Row, Rows, Screen, SecondaryButton, SectionHead, Sheet, Skeleton, TextField, useToast } from "@/design/ui";
import { errorText } from "@/lib/api";
import { formatDate, toDateParam } from "@/lib/format";
import { accessLabel, money, type Fund, type Mine } from "@/lib/money";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";
import { useRefocus } from "@/lib/useRefocus";
import { FONT } from "@/design/fonts";
import { useTheme } from "@/design/theme";

const DAYS_BACK = 180;
/** Today and the days before it, to say when a payment was made. */
function recentDays() {
  return Array.from({ length: DAYS_BACK }, (_, i) => {
    const d = new Date();
    d.setDate(d.getDate() - i);
    const id = toDateParam(d);
    return { id, label: i === 0 ? `Today, ${formatDate(id)}` : i === 1 ? `Yesterday, ${formatDate(id)}` : formatDate(id) };
  });
}

/** Money in is green and money out is red, as in the family app. */
function Amount({ tone, children }: { tone: "in" | "out"; children: ReactNode }) {
  const { colors } = useTheme();
  return <Text style={{ textAlign: "right", color: moneyColor(colors, tone), fontFamily: FONT.bold, fontSize: 14 }}>{children}</Text>;
}

type Detail = Fund & { totals?: { currency: string; amount: string }[]; accounts: { id: string; name: string; balance: string; currency: string }[];
  month: { month: string; income: string; spent: string } | null };
type Tx = { id: string; date: string; description: string; amount: string; currency: string; direction: string; kind_label: string };

/** A fund shared with you, at the level you were given: the total, your dues and requests, or the records. */
export default function FundScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const { call } = useSession();
  const toast = useToast();
  const fund = useApi<Detail>(`/finance/entities/${id}/`);
  const mine = useApi<Mine>("/finance/me/");
  const view = Boolean(fund.data?.access?.view);
  const records = useApi<Tx[]>(view ? `/finance/entities/${id}/transactions/?limit=30` : null);
  // Back on the screen or back in the app: a share taken back or a new record shows.
  useRefocus(() => { void fund.reload(); void mine.reload(); void records.reload(); });
  const [asking, setAsking] = useState(false);
  const [paying, setPaying] = useState<Mine["dues"][number] | null>(null);
  // Each sheet keeps its own fields and its own error, and starts clean.
  const [form, setForm] = useState({ amount: "", what: "" });
  const [payForm, setPayForm] = useState({ amount: "", reference: "", date: toDateParam(new Date()) });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const d = fund.data;
  const member = Boolean(d?.access?.member);
  // By the fund's id: two funds can share a name.
  const dues = (mine.data?.dues || []).filter((x) => (x.entity_id ? x.entity_id === id : x.fund === d?.name));
  const requests = (mine.data?.requests || []).filter((r) => r.entity_id === id);
  const canAsk = (mine.data?.requestable || []).some((f) => f.id === id);

  async function ask() {
    setBusy(true);
    setError(null);
    try {
      await call(`/finance/entities/${id}/requests/`, { method: "POST", body: JSON.stringify({ amount: form.amount, description: form.what }) });
      toast("Sent");
      setAsking(false);
      setForm({ amount: "", what: "" });
      await mine.refresh();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  async function paid() {
    if (!paying) return;
    setBusy(true);
    setError(null);
    try {
      await call(`/finance/dues/${paying.id}/`, { method: "POST", body: JSON.stringify({ action: "paid", amount: payForm.amount, date: payForm.date, reference: payForm.reference }) });
      toast("Sent");
      setPaying(null);
      await mine.refresh();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Screen back title={d?.name || "Fund"} lead={d && !fund.forbidden ? accessLabel(d.access) : undefined}
      onRefresh={() => { void fund.refresh(); void mine.refresh(); void records.refresh(); }} refreshing={fund.refreshing}>
      {fund.loading ? <View style={{ marginTop: 12 }}><Skeleton rows={3} /></View> : fund.forbidden ? (
        <View style={{ marginTop: 16 }}><Rows><Row icon={Landmark} strong={false} title="This is no longer shared with you." /></Rows></View>
      ) : fund.error ? <ErrorNote message={fund.error} onRetry={fund.refresh} /> : d ? (
        <>
          {d.totals?.length || d.accounts?.length || d.month ? <SectionHead title="Balance" /> : null}
          {d.totals ? (
            <Facts items={d.totals.map((t): [string, string] => ["Total", money(t.amount, t.currency)])} />
          ) : (
            <Facts items={[
              ...d.accounts.map((a): [string, ReactNode] => [a.name, money(a.balance, a.currency)]),
              ...(d.month ? [[`In (${d.month.month})`, <Amount key="in" tone="in">{money(d.month.income, d.primary_currency)}</Amount>], [`Out (${d.month.month})`, <Amount key="out" tone="out">{money(d.month.spent, d.primary_currency)}</Amount>]] as [string, ReactNode][] : []),
            ]} />
          )}

          {member ? (
            <>
              <SectionHead title="Your dues" aside={dues.length || undefined} />
              {dues.length ? (
                <Rows>
                  {dues.map((x) => (
                    <Row key={x.id} icon={CalendarClock} title={`${money(x.outstanding, x.currency)} · ${x.plan}`}
                      meta={`Due ${formatDate(x.due_on)}`} metaDanger={x.overdue}
                      status={x.notice ? { label: "Waiting for confirmation", tone: "info" } : x.overdue ? { label: "Overdue", tone: "danger" } : null}
                      onPress={x.notice ? undefined : () => { setError(null); setPayForm({ amount: x.outstanding, reference: "", date: toDateParam(new Date()) }); setPaying(x); }} />
                  ))}
                </Rows>
              ) : <Rows><Row icon={CalendarClock} strong={false} title="Nothing due" /></Rows>}

              <SectionHead title="Your requests" aside={requests.length || undefined} />
              {requests.length ? (
                <Rows>
                  {requests.map((r) => (
                    <Row key={r.id} icon={HandCoins} title={`${money(r.amount, r.currency)} · ${r.description}`} status={{ label: r.status_label, tone: "neutral" }} />
                  ))}
                </Rows>
              ) : null}
              {canAsk ? <View style={{ marginTop: 12, alignItems: "flex-start" }}><SecondaryButton label="Ask for money" onPress={() => { setError(null); setForm({ amount: "", what: "" }); setAsking(true); }} /></View> : null}
            </>
          ) : null}

          {view ? (
            <>
              <SectionHead title="Records" />
              {records.loading ? <Skeleton rows={3} /> : records.error && !records.data ? (
                <ErrorNote message={records.error} onRetry={records.refresh} />
              ) : records.data?.length ? (
                <Rows>
                  {records.data.map((t) => (
                    <Row key={t.id} icon={t.direction === "in" ? ArrowDownLeft : ArrowUpRight} strong={false}
                      title={t.description || t.kind_label} meta={formatDate(t.date)} aside={money(t.amount, t.currency)} asideTone={t.direction === "in" ? "in" : t.direction === "out" ? "out" : "move"} />
                  ))}
                </Rows>
              ) : <Rows><Row icon={Landmark} strong={false} title="No records yet" /></Rows>}
            </>
          ) : null}
        </>
      ) : null}

      <Sheet open={asking} title="Ask for money" onClose={() => setAsking(false)}>
        <TextField label={`Amount (${d?.primary_currency || ""})`} value={form.amount} onChangeText={(v) => setForm((f) => ({ ...f, amount: v }))} keyboardType="decimal-pad" />
        <TextField label="What it's for" value={form.what} onChangeText={(v) => setForm((f) => ({ ...f, what: v }))} />
        {error ? <View style={{ marginBottom: 12 }}><ErrorNote message={error} /></View> : null}
        <PrimaryButton label="Send" onPress={() => void ask()} busy={busy} disabled={!form.amount || !form.what.trim()} />
      </Sheet>

      <Sheet open={Boolean(paying)} title="I've paid" onClose={() => setPaying(null)}>
        <TextField label={`Amount paid (${paying?.currency || ""})`} value={payForm.amount} onChangeText={(v) => setPayForm((f) => ({ ...f, amount: v }))} keyboardType="decimal-pad" />
        <Meta style={{ marginBottom: 6 }}>Date paid</Meta>
        <Dropdown label="Date paid" value={payForm.date} onChange={(v) => setPayForm((f) => ({ ...f, date: v }))} options={recentDays()} />
        <View style={{ height: 16 }} />
        <TextField label="Reference (optional)" value={payForm.reference} onChangeText={(v) => setPayForm((f) => ({ ...f, reference: v }))} />
        {error ? <View style={{ marginBottom: 12 }}><ErrorNote message={error} /></View> : null}
        <PrimaryButton label="Send" onPress={() => void paid()} busy={busy} disabled={!payForm.amount} />
      </Sheet>
    </Screen>
  );
}
