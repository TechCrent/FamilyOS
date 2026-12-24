import { useEffect, useState } from "react";
import { Text, View } from "react-native";
import { router, useLocalSearchParams } from "expo-router";
import { FileText, History as HistoryIcon, Plus } from "lucide-react-native";
import { ActionSheet, Body, Card, Chips, ErrorNote, NoAccess, Facts, Meta, PrimaryButton, Row, Rows, Screen, SecondaryButton, SectionHead, Sheet, Skeleton, TextField, useToast } from "@/design/ui";
import { ReasonSheet } from "@/design/forms";
import { RecordDocuments } from "@/design/RecordDocuments";
import { DateField } from "@/design/DateField";
import { EyeButton, useHiddenAmounts } from "@/design/HiddenAmounts";
import { FONT } from "@/design/fonts";
import { useTheme } from "@/design/theme";
import { errorText } from "@/lib/api";
import { money } from "@/lib/finance";
import { formatDate, formatDateTime, toDateParam } from "@/lib/format";
import { dueWords, type InvestmentDetail } from "@/lib/investments";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";
import { useRefocus } from "@/lib/useRefocus";
import { useRecordNav } from "@/lib/navigation";

type Book = { accounts: { id: string; name: string; currency: string; status: string }[] };
type Kind = "payout" | "withdrawal" | "top_up" | "valuation" | "matured" | "rolled_over" | "buy" | "sell";
const KIND_TITLES: Record<Kind, string> = {
  payout: "Payout received", withdrawal: "Money taken out", top_up: "Top-up", valuation: "What it's worth now", matured: "Matured",
  rolled_over: "Matured and rolled over", buy: "Bought", sell: "Sold",
};
const ACCOUNT_NEEDED: Kind[] = ["payout", "withdrawal", "matured", "sell"];

/**
 * One investment on the phone: everything about it,
 * expected against actual, its records and history, who invested, and confirming what the
 * console recorded. Simple by design: the analysis is in the console.
 */
export default function InvestmentScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const nav = useRecordNav("Investment", id);
  const { call } = useSession();
  const toast = useToast();
  const { colors } = useTheme();
  const inv = useApi<InvestmentDetail>(`/finance/investments/${id}/`);
  // Each document's own title, so the agreement can be found without opening each one.
  const docIds = (inv.data?.document_ids || []).join(",");
  const [docTitles, setDocTitles] = useState<Record<string, string>>({});
  useEffect(() => {
    if (!docIds) return;
    let live = true;
    void Promise.all(docIds.split(",").map((doc) => call<{ title?: string }>(`/documents/${doc}/`).then((x) => [doc, x.title || ""] as const).catch(() => [doc, ""] as const)))
      .then((pairs) => { if (live) setDocTitles(Object.fromEntries(pairs.filter(([, t]) => t))); });
    return () => { live = false; };
  }, [call, docIds]);
  const history = useApi<{ at: string; by: string | null; label: string; summary: string | null }[]>(`/finance/investments/${id}/history/`);
  const d = inv.data;
  const book = useApi<Book>(d?.can.record ? `/finance/entities/${d.book_id}/` : null);
  const hidden = useHiddenAmounts();
  useRefocus(() => { void inv.reload(); void history.reload(); });

  const [menu, setMenu] = useState(false);
  const [kind, setKind] = useState<Kind | null>(null);
  const [amount, setAmount] = useState("");
  const [part, setPart] = useState("");
  const [date, setDate] = useState(toDateParam(new Date()));
  const [accountId, setAccountId] = useState("");
  const [asset, setAsset] = useState("");
  const [quantity, setQuantity] = useState("");
  const [note, setNote] = useState("");
  const [newMaturity, setNewMaturity] = useState("");
  const [busy, setBusy] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const [disputing, setDisputing] = useState(false);
  const [showHistory, setShowHistory] = useState(false);

  if (!d) {
    return (
      <Screen back pin={nav} title="Investment">
        {inv.forbidden ? <NoAccess /> : inv.error ? <ErrorNote message={inv.error} onRetry={inv.reload} /> : <Skeleton rows={4} />}
      </Screen>
    );
  }
  const cur = d.currency;
  const m = (v: string | null | undefined) => (v === null || v === undefined ? "Not shown" : hidden.mask(money(v, cur)));
  const accounts = (book.data?.accounts || []).filter((a) => a.currency === cur && a.status === "active");
  const coin = d.kind === "digital_asset" || d.kind === "shares";
  const dated = d.kind === "tbill" || d.kind === "fixed_deposit" || Boolean(d.maturity_on);
  const st = d.standing;

  function start(k: Kind) {
    setKind(k);
    setAmount(k === "matured" || k === "rolled_over" ? d!.expected_total || "" : "");
    setPart("");
    setDate(toDateParam(new Date()));
    setAccountId(ACCOUNT_NEEDED.includes(k) ? accounts[0]?.id || "" : "");
    setAsset(d!.holdings[0]?.asset || "");
    setQuantity("");
    setNote("");
    setNewMaturity("");
    setFormError(null);
  }

  async function save() {
    if (!kind) return;
    if (!/^\d+(\.\d{1,2})?$/.test(amount.trim())) return setFormError("Write the amount, e.g. 150 or 150.50.");
    if (ACCOUNT_NEEDED.includes(kind) && !accountId) return setFormError("Choose the account the money came into.");
    if ((kind === "buy" || kind === "sell") && (!asset.trim() || !/^\d+(\.\d+)?$/.test(quantity.trim()))) return setFormError("Write the coin or unit and how much.");
    setBusy(true);
    setFormError(null);
    try {
      // Same records as the console's Record menu.
      await call(`/finance/investments/${d!.id}/records/`, {
        method: "POST",
        body: JSON.stringify({
          kind, amount: amount.trim(), date, account_id: accountId, note: note.trim(), capital: kind === "withdrawal" ? part.trim() : "",
          taken_out: kind === "rolled_over" ? part.trim() : "",
          // Coins only on coin records, so a top-up or payout never looks like a coin movement.
          ...(kind === "buy" || kind === "sell" ? { asset: asset.trim(), quantity: quantity.trim() } : {}),
          new: kind === "rolled_over" ? { maturity_on: newMaturity, access: newMaturity ? "maturity" : "on_request" } : undefined,
        }),
      });
      setKind(null);
      toast(`${KIND_TITLES[kind]} recorded`);
      void inv.reload();
      void history.reload();
    } catch (err) {
      setFormError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  async function confirm() {
    try {
      await call(`/finance/investments/${d!.id}/confirm/`, { method: "POST", body: JSON.stringify({}) });
      toast("Confirmed");
      void inv.reload();
    } catch (err) {
      toast(errorText(err));
    }
  }

  const actions: Kind[] = ["payout", "withdrawal", "top_up", "valuation", ...(dated ? (["matured", "rolled_over"] as Kind[]) : []), ...(coin ? (["buy", "sell"] as Kind[]) : [])];
  const late = st?.late || [];

  return (
    <Screen
      back
      pin={nav}
      title={d.name}
      lead={`${d.kind_label} · ${d.platform}`}
      action={d.can.record ? { icon: Plus, label: "Record", onPress: () => setMenu(true) } : undefined}
      onRefresh={() => { void inv.refresh(); void history.reload(); }}
      refreshing={inv.refreshing}
    >
      {d.can.confirm || d.confirmation === "disputed" ? (
        <Card style={{ marginTop: 12, padding: 14, gap: 10, borderColor: colors.warning }}>
          <Text style={{ color: colors.text, fontFamily: FONT.bold, fontSize: 14 }}>
            {d.confirmation === "disputed" ? "You disputed these details" : `${d.recorded_by || "Someone"} recorded this for you`}
          </Text>
          <Meta>{d.confirmation === "disputed" ? d.dispute_reason : "Check the details below. Confirm them, or say what's wrong."}</Meta>
          {d.can.confirm ? (
            <View style={{ flexDirection: "row", gap: 10 }}>
              <View style={{ flex: 1 }}><PrimaryButton label="Confirm" onPress={() => void confirm()} /></View>
              <View style={{ flex: 1 }}><SecondaryButton label="Something's wrong" onPress={() => setDisputing(true)} /></View>
            </View>
          ) : null}
        </Card>
      ) : null}

      {late.length ? (
        <View style={{ marginTop: 12 }}>
          <ErrorNote message={late.map((x) => `${x.what === "maturity" ? "Maturity" : "Payout"} expected ${formatDate(x.date)}${x.amount ? ` (about ${m(x.amount)})` : ""}: nothing recorded yet.`).join(" ")} />
        </View>
      ) : null}

      <View style={{ flexDirection: "row", alignItems: "center", justifyContent: "space-between", marginTop: 12 }}>
        <Text style={{ flex: 1, color: colors.text, fontFamily: FONT.bold, fontSize: 16 }}>{d.status === "active" ? dueWords(d.next) : d.status_label}</Text>
        {d.amount_invested !== null ? <EyeButton shown={hidden.shown} onToggle={hidden.toggle} /> : null}
      </View>
      {d.amount_invested === null ? <Meta>Amounts aren't shown to under-18s.</Meta> : (
        <Facts
          items={[
            ["Put in", `${m(d.amount_invested)} on ${formatDate(d.invested_on)}`],
            ["Still in", m(d.capital)],
            ["Back so far", st ? m(String(Number(st.received) + Number(st.money_back))) : null],
            ["Return expected by now", st?.expected_so_far ? m(st.expected_so_far) : null],
            ["Worth now", d.value ? `${m(d.value)}${d.value_on ? `, ${formatDate(d.value_on)}` : ""}` : null],
          ]}
        />
      )}

      <SectionHead title="Details" />
      <Facts
        items={[
          ["Where the money went", `${d.platform}${d.external_reference ? ` · ${d.external_reference}` : ""}`],
          ["Book", d.book],
          ["Paid from", d.paid_from_outside ? "Outside the books" : d.paid_from],
          ["Expected return", d.return_label],
          ["Expected back at the end", d.expected_total ? m(d.expected_total) : null],
          ["When the money can be taken", d.access_label],
          ["Maturity", d.maturity_on ? formatDate(d.maturity_on) : null],
          ["Payouts", d.first_payout_on ? `${d.payout_frequency || "once"} from ${formatDate(d.first_payout_on)}${d.payout_amount ? `, about ${m(d.payout_amount)}` : ""}` : null],
          ["Locked in until", d.lock_in_until ? formatDate(d.lock_in_until) : null],
          ["Network", d.network ? `${d.network}${d.address ? ` · ${d.address}` : ""}` : null],
          ["Keys", d.keys_kept],
          ["Risk", d.risk ? d.risk[0].toUpperCase() + d.risk.slice(1) : null],
          ["Recorded by", d.recorded_by],
          ["Notes", d.notes],
        ]}
      />

      <SectionHead title="Who invested" aside={d.investors.length} />
      <Rows>
        {d.investors.map((i) => (
          <Row key={i.person_id} title={i.name} meta={[i.amount ? m(i.amount) : null, i.share ? `${i.share}%` : null].filter(Boolean).join(" · ") || null}
            onPress={() => router.push({ pathname: "/person/[id]", params: { id: i.person_id } })} />
        ))}
      </Rows>

      {d.holdings.length ? (
        <>
          <SectionHead title="Held now" />
          <Rows>{d.holdings.map((h) => <Row key={h.asset} title={`${h.quantity} ${h.asset}`} meta={`Cost ${m(h.cost)}`} />)}</Rows>
        </>
      ) : null}

      {d.document_ids.length ? (
        <>
          <SectionHead title="Documents" aside={d.document_ids.length} />
          <Rows>{d.document_ids.map((doc, n) => <Row key={doc} icon={FileText} title={docTitles[doc] || `Document ${n + 1}`} onPress={() => router.push({ pathname: "/document/[id]", params: { id: doc } })} />)}</Rows>
        </>
      ) : null}

      <SectionHead title="Records" aside={d.activity.length} action={d.can.record ? { label: "Record", onPress: () => setMenu(true) } : undefined} />
      <Rows>
        {[...d.activity].reverse().map((a) => (
          <Row
            key={a.id}
            title={`${a.label}${a.asset ? ` ${a.quantity ?? ""} ${a.asset}` : ""}${a.reversed ? " (reversed)" : ""}`}
            meta={[formatDate(a.date), a.account, a.note, a.gain && Number(a.gain) !== 0 && a.kind !== "payout" ? `${Number(a.gain) > 0 ? "gain" : "loss"} ${m(String(Math.abs(Number(a.gain))))}` : null].filter(Boolean).join(" · ")}
            aside={a.amount !== null ? m(a.amount) : null}
            muted={a.reversed}
          />
        ))}
      </Rows>

      <View style={{ marginTop: 16 }}>
        <Row icon={HistoryIcon} title={showHistory ? "Hide the history" : "Show the history"} meta="Who did what, and when" onPress={() => setShowHistory((s) => !s)} />
      </View>
      {showHistory ? (
        <Rows>
          {(history.data || []).map((h, n) => <Row key={n} title={h.label} meta={[formatDateTime(h.at), h.by, h.summary].filter(Boolean).join(" · ")} strong={false} />)}
        </Rows>
      ) : null}

      <ActionSheet open={menu} title="Record" onClose={() => setMenu(false)} actions={actions.map((k) => ({ label: KIND_TITLES[k], onPress: () => start(k) }))} />
      <Sheet open={Boolean(kind)} title={kind ? KIND_TITLES[kind] : ""} onClose={() => setKind(null)}>
        {formError ? <View style={{ marginBottom: 10 }}><ErrorNote message={formError} /></View> : null}
        {kind === "buy" || kind === "sell" ? (
          <>
            <TextField label="Coin or unit" value={asset} onChangeText={(v) => setAsset(v.toUpperCase())} placeholder="BTC" autoCapitalize="characters" />
            <TextField label="Quantity" value={quantity} onChangeText={setQuantity} keyboardType="decimal-pad" />
          </>
        ) : null}
        <TextField
          label={kind === "valuation" ? `Worth now (${cur})` : kind === "top_up" || kind === "buy" ? `Amount put in (${cur})` : kind === "matured" || kind === "rolled_over" ? `Amount at maturity (${cur})` : `Amount received (${cur})`}
          value={amount} onChangeText={setAmount} keyboardType="decimal-pad" placeholder="0.00"
        />
        {kind === "withdrawal" ? <TextField label="Of which, money that was put in (optional)" value={part} onChangeText={setPart} keyboardType="decimal-pad" hint="The rest counts as gain." /> : null}
        {kind === "rolled_over" ? (
          <>
            <TextField label="Part taken out (optional)" value={part} onChangeText={setPart} keyboardType="decimal-pad" hint="The rest goes straight into the new one." />
            <DateField label="New maturity date (optional)" value={newMaturity} onChange={setNewMaturity} min={date} />
          </>
        ) : null}
        <DateField label="Date" value={date} onChange={setDate} max={toDateParam(new Date())} />
        {kind && kind !== "valuation" ? (
          <>
            <Meta style={{ marginBottom: 2 }}>{ACCOUNT_NEEDED.includes(kind) || (kind === "rolled_over" && part.trim()) ? "Into which account" : "Paid from"}</Meta>
            <Chips label="Account" value={accountId} onChange={setAccountId}
              options={[...(ACCOUNT_NEEDED.includes(kind) ? [] : [{ id: "", label: kind === "rolled_over" ? "None" : "Outside the books" }]), ...accounts.map((a) => ({ id: a.id, label: a.name }))]} />
            <View style={{ height: 12 }} />
          </>
        ) : null}
        <TextField label={kind === "valuation" ? "Source (optional)" : "Note (optional)"} value={note} onChangeText={setNote} />
        <PrimaryButton label="Save" onPress={() => void save()} busy={busy} />
      </Sheet>
      {/* Certificates, statements, proof of payment. */}
      <RecordDocuments recordType="Investment" recordId={d.id} />
      <ReasonSheet
        open={disputing}
        title="What's wrong?"
        prompt="Say what's wrong with these details. The person who recorded them is told."
        submitLabel="Send"
        onClose={() => setDisputing(false)}
        onSubmit={async (reason) => {
          await call(`/finance/investments/${d.id}/confirm/`, { method: "POST", body: JSON.stringify({ dispute: true, reason }) });
          toast("Sent");
          void inv.reload();
        }}
      />
    </Screen>
  );
}
