import { ChangeAsk, ChangeList } from "@/design/FinanceChanges";
import { ChoiceSheet } from "@/design/ChoiceSheet";
import { useEffect, useState } from "react";
import { Text, View } from "react-native";
import { router, useLocalSearchParams } from "expo-router";
import { FileText, History as HistoryIcon, Plus } from "lucide-react-native";
import { ActionSheet, Body, Card, Chips, ErrorNote, NoAccess, Facts, Meta, PrimaryButton, Row, Rows, Screen, SecondaryButton, SectionHead, Sheet, Skeleton, TextField, useToast } from "@/design/ui";
import { ReasonSheet } from "@/design/forms";
import { RecordDocuments } from "@/design/RecordDocuments";
import { DateField } from "@/design/DateField";
import { MoneyField } from "@/design/MoneyField";
import { InvestmentProgress } from "@/design/InvestmentProgress";
import { InvestorParts } from "@/design/InvestorParts";
import { moneyColor } from "@/design/ui";
import { EyeButton, useHiddenAmounts } from "@/design/HiddenAmounts";
import { FONT } from "@/design/fonts";
import { useTheme } from "@/design/theme";
import { errorText } from "@/lib/api";
import { maskFigures, money, type Account } from "@/lib/finance";
import { places } from "@/lib/accounts";
import { ChargeLine, useCharge } from "@/design/ChargeLine";
import { formatDate, formatDateTime, toDateParam } from "@/lib/format";
import { addDays, daysBetween, dueWords, frequencyWords, partsPayload, partsProblem, type InvestmentDetail, type PartsMode } from "@/lib/investments";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";
import { useRefocus } from "@/lib/useRefocus";
import { useRecordNav } from "@/lib/navigation";

type Book = { accounts: Account[] };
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
  // Money put in leaves the account it is paid from, so it can carry a bank or mobile money charge.
  const charge = useCharge({ accountId, amount, currency: inv.data?.currency, open: kind === "top_up" || kind === "buy" });
  const [asset, setAsset] = useState("");
  const [quantity, setQuantity] = useState("");
  const [note, setNote] = useState("");
  const [newMaturity, setNewMaturity] = useState("");
  const [newStart, setNewStart] = useState("");
  const [newRate, setNewRate] = useState("");
  const [matTouched, setMatTouched] = useState(false);
  const [fixing, setFixing] = useState(false);
  const [sharing, setSharing] = useState(false);
  const [partsMode, setPartsMode] = useState<PartsMode>("percent");
  const [partValues, setPartValues] = useState<string[]>([]);
  const [partsError, setPartsError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const [disputing, setDisputing] = useState(false);
  const [showHistory, setShowHistory] = useState(false);
  const [editing, setEditing] = useState(false);
  const [asking, setAsking] = useState<"delete" | "correct" | null>(null);

  // The length it ran for: a bill's term, or (a bond, or a deposit) the days from its start to its maturity.
  const term = d ? d.term_days || d.figures?.term_days
    || (d.maturity_on && d.maturity_on > (d.start_on || d.invested_on) ? daysBetween(d.start_on || d.invested_on, d.maturity_on) : null) : null;
  // The new maturity follows the new start date and the same term, until it is changed by hand.
  useEffect(() => {
    if (kind === "rolled_over" && term && !matTouched) setNewMaturity(addDays(newStart || date, term));
  }, [kind, term, matTouched, newStart, date]);

  // Every hook is above this line: one below it would break the page as soon as the record arrives.
  if (!d) {
    return (
      <Screen back pin={nav} title="Investment">
        {inv.forbidden ? <NoAccess /> : inv.error ? <ErrorNote message={inv.error} onRetry={inv.reload} /> : <Skeleton rows={4} />}
      </Screen>
    );
  }
  const cur = d.currency;
  const m = (v: string | null | undefined) => (v === null || v === undefined ? "Not shown" : hidden.mask(money(v, cur)));
  // Places that hold money: a multi-account is offered by its places, never itself.
  const accounts = places(book.data?.accounts || []).filter((a) => a.currency === cur);
  const coin = d.kind === "digital_asset" || d.kind === "shares";
  const dated = d.kind === "tbill" || d.kind === "bond" || d.kind === "fixed_deposit" || Boolean(d.maturity_on);
  const rateHeading = d.return_heading || "Expected return";
  const paysAsItGoes = Boolean(d.payout_frequency && d.payout_frequency !== "once" && d.kind !== "tbill");
  const plan = d.rollover && d.rollover.kind !== "none" ? d.rollover : null;
  const st = d.standing;
  // Interest and what comes back are green, a loss red, with the sign and the label as well as the colour. Principal and dates stay plain.
  const green = (text: string | null, sign = "+") => (text === null ? null : <Text style={{ textAlign: "right", color: moneyColor(colors, "in"), fontFamily: FONT.bold, fontSize: 14 }}>{`${sign}${text}`}</Text>);
  const gainText = (v: string | undefined) => (v === undefined ? null : Number(v) >= 0
    ? green(m(v)) : <Text style={{ textAlign: "right", color: moneyColor(colors, "out"), fontFamily: FONT.bold, fontSize: 14 }}>{`−${m(String(Math.abs(Number(v))))}`}</Text>);

  function start(k: Kind) {
    setKind(k);
    // A bond or deposit that paid interest as it went gives back its face value; the last payment is added only if it rolls with interest.
    const lastCoupon = paysAsItGoes && d!.rollover?.kind === "principal_interest" ? Number(d!.figures?.last_payment || d!.figures?.coupon || 0) : 0;
    setAmount(k === "matured" || k === "rolled_over" ? (lastCoupon && d!.expected_total ? (Number(d!.expected_total) + lastCoupon).toFixed(2) : d!.expected_total || "") : "");
    setPart("");
    setDate(toDateParam(new Date()));
    setAccountId(ACCOUNT_NEEDED.includes(k) ? accounts[0]?.id || "" : "");
    setAsset(d!.holdings[0]?.asset || "");
    setQuantity("");
    setNote("");
    setNewStart("");
    setMatTouched(false);
    // Rolling over: the same term, the last rate, and (principal only) the interest as the part taken out.
    setNewMaturity(k === "rolled_over" && term ? addDays(toDateParam(new Date()), term) : "");
    setNewRate(k === "rolled_over" ? d!.return_kind === "percent_year" ? d!.return_value || "" : "" : "");
    if (k === "rolled_over" && !paysAsItGoes && d!.rollover?.kind === "principal" && d!.expected_total && d!.capital) {
      setPart(Math.max(Number(d!.expected_total) - Number(d!.capital), 0).toFixed(2));
    }
    setFormError(null);
  }

  function openParts() {
    const by: PartsMode = d!.parts_by === "amount" ? "amount" : "percent";
    setPartsMode(by);
    // Start from what is recorded; equal when nothing was set.
    setPartValues(d!.parts_by === "equal" ? d!.investors.map(() => "") : d!.investors.map((i) => (by === "amount" ? i.part : i.percent) || ""));
    setPartsError(null);
    setSharing(true);
  }

  async function saveParts() {
    const problem = partsProblem(partsMode, partValues, Number(d!.amount_invested));
    if (problem) return setPartsError(problem);
    setBusy(true);
    try {
      await call(`/finance/investments/${d!.id}/`, { method: "PATCH", body: JSON.stringify({ investors: partsPayload(d!.investors.map((i) => i.person_id), partsMode, partValues) }) });
      setSharing(false);
      toast("Parts changed");
      void inv.reload();
      void history.reload();
    } catch (err) {
      setPartsError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  async function fixRate() {
    if (!d?.rate_check) return;
    setFixing(true);
    try {
      await call(`/finance/investments/${d.id}/`, { method: "PATCH", body: JSON.stringify(d.rate_check.fix) });
      toast("Interest rate corrected");
      void inv.reload();
      void history.reload();
    } catch (err) {
      toast(errorText(err));
    } finally {
      setFixing(false);
    }
  }

  async function save() {
    if (!kind) return;
    if (!/^\d+(\.\d{1,2})?$/.test(amount.trim())) return setFormError("Write the amount, e.g. 150 or 150.50.");
    if (ACCOUNT_NEEDED.includes(kind) && !accountId) return setFormError("Choose the account the money came into.");
    if ((kind === "buy" || kind === "sell") && (!asset.trim() || !/^\d+(\.\d+)?$/.test(quantity.trim()))) return setFormError("Write the coin or unit and how much.");
    setBusy(true);
    setFormError(null);
    try {
      const fee = kind === "top_up" || kind === "buy" ? await charge.ready() : {};
      // Same records as the console's Record menu.
      await call(`/finance/investments/${d!.id}/records/`, {
        method: "POST",
        body: JSON.stringify({
          kind, amount: amount.trim(), date, account_id: accountId, ...fee, note: note.trim(), capital: kind === "withdrawal" ? part.trim() : "",
          taken_out: kind === "rolled_over" ? part.trim() : "",
          // Coins only on coin records, so a top-up or payout never looks like a coin movement.
          ...(kind === "buy" || kind === "sell" ? { asset: asset.trim(), quantity: quantity.trim() } : {}),
          new: kind === "rolled_over" ? { maturity_on: newMaturity, start_on: newStart, ...(newRate.trim() ? { return_kind: "percent_year", return_value: newRate.trim() } : {}),
            ...(paysAsItGoes ? {} : { access: newMaturity ? "maturity" : "on_request" }) } : undefined,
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

      {d.rate_check ? (
        <Card style={{ marginTop: 12, padding: 14, gap: 8, borderColor: colors.warning }}>
          <Text style={{ color: colors.text, fontFamily: FONT.bold, fontSize: 14 }}>{d.rate_check.question}</Text>
          <Meta>{`As a yearly rate it would pay ${m(d.rate_check.maturity_amount)} at maturity, ${m(d.rate_check.interest)} of it interest. It shows ${m(d.rate_check.now)} now.`}</Meta>
          <PrimaryButton label="Yes, it's a yearly rate" onPress={() => void fixRate()} busy={fixing} />
        </Card>
      ) : null}

      {d.progress ? <InvestmentProgress progress={d.progress} currency={cur} mask={hidden.mask} /> : null}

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
            ["Interest earned so far", st?.expected_so_far && dated ? green(m(st.expected_so_far)) : null],
            ["Return expected by now", st?.expected_so_far && !dated ? green(m(st.expected_so_far)) : null],
            ["Worth now", d.value ? `${m(d.value)}${d.value_on ? `, ${formatDate(d.value_on)}` : ""}` : null],
            [Number(st?.unrealised || 0) < 0 ? "Loss at that value" : "Gain at that value", Number(st?.unrealised || 0) ? gainText(st!.unrealised!) : null],
          ]}
        />
      )}

      <SectionHead title="Details" />
      <Facts
        items={[
          ["Where the money went", `${d.platform}${d.external_reference ? ` · ${d.external_reference}` : ""}`],
          ["Book", d.book],
          ["Paid from", d.paid_from_outside ? "Outside the books" : d.paid_from],
          [rateHeading, d.return_label],
          ["Purchase date", dated ? formatDate(d.invested_on) : null],
          ["Start date", d.start_on ? formatDate(d.start_on) : dated ? "Same as the purchase date" : null],
          ["Term", d.kind === "bond" ? null : term ? `${term} days` : null],
          ["Face value", d.face_value ? m(d.face_value) : null],
          [d.kind === "bond" || paysAsItGoes ? "Amount back at maturity" : "Maturity amount (principal and interest)", d.figures?.maturity_amount ? green(m(d.figures.maturity_amount), "") : d.expected_total ? green(m(d.expected_total), "") : null],
          ["Interest in total", d.figures?.total_interest ? green(m(d.figures.total_interest)) : null],
          ["Each interest payment", d.figures?.coupon ? green(m(d.figures.coupon)) : null],
          ["Last interest payment", d.figures?.last_payment && d.figures.last_payment !== d.figures.coupon ? green(m(d.figures.last_payment)) : null],
          ["Total back", d.figures?.total_back ? green(m(d.figures.total_back), "") : null],
          ["Gain or loss at maturity", gainText(d.figures?.gain)],
          ["Roll-over", plan ? plan.text : null],
          ["If the rate stays the same", plan?.estimate ? `About ${m(plan.estimate.final_amount)} by ${formatDate(plan.estimate.ends_on)}${Number(plan.estimate.interest_taken) > 0 ? `, ${m(plan.estimate.interest_taken)} interest taken out on the way` : ""}. ${plan.estimate.note}` : null],
          ["When the money can be taken", d.access_label],
          ["Maturity", d.maturity_on ? formatDate(d.maturity_on) : null],
          ["Payouts", d.first_payout_on ? `${frequencyWords(d.payout_frequency)} from ${formatDate(d.first_payout_on)}${d.payout_amount ? `, about ${m(d.payout_amount)}` : ""}` : null],
          ["Locked in until", d.lock_in_until ? formatDate(d.lock_in_until) : null],
          ["Network", d.network ? `${d.network}${d.address ? ` · ${d.address}` : ""}` : null],
          ["Keys", d.keys_kept],
          ["Risk", d.risk ? d.risk[0].toUpperCase() + d.risk.slice(1) : null],
          ["Recorded by", d.recorded_by],
          ["Notes", d.notes],
        ]}
      />

      {d.chain && d.chain.length > 1 ? (
        <>
          <SectionHead title="Rolled over from and into" aside={d.chain.length} />
          <Rows>
            {d.chain.map((c) => (
              <Row key={c.id} title={c.current ? `${c.name} (this one)` : c.name}
                meta={[formatDate(c.invested_on), c.maturity_on ? `matures ${formatDate(c.maturity_on)}` : null, c.status_label].filter(Boolean).join(" · ")}
                aside={c.amount !== null ? m(c.amount) : null}
                onPress={c.current ? undefined : () => router.push({ pathname: "/investment/[id]", params: { id: c.id } })} />
            ))}
          </Rows>
        </>
      ) : null}

      <SectionHead title="Who invested" aside={d.investors.length} action={d.can.manage && d.investors.length > 1 && d.amount_invested !== null ? { label: "Change parts", onPress: openParts } : undefined} />
      <Rows>
        {d.investors.map((i) => (
          <Row key={i.person_id} title={i.name}
            meta={[i.part ? `Put in ${m(i.part)}` : null, i.percent ? `${i.percent}%` : null, i.profit_part && dated ? `profit +${m(i.profit_part)}` : null, i.back_part && dated ? `back ${m(i.back_part)}` : null].filter(Boolean).join(" · ") || null}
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
          {(history.data || []).map((h, n) => <Row key={n} title={h.label} meta={[formatDateTime(h.at), h.by, h.summary && maskFigures(h.summary, hidden.mask)].filter(Boolean).join(" · ")} strong={false} />)}
        </Rows>
      ) : null}

      <Sheet open={sharing} title="Who invested what" onClose={() => setSharing(false)}>
        {partsError ? <View style={{ marginBottom: 10 }}><ErrorNote message={partsError} /></View> : null}
        <InvestorParts people={d.investors.map((i) => ({ id: i.person_id, name: i.name }))} mode={partsMode} values={partValues}
          onMode={setPartsMode} onValues={setPartValues} principal={Number(d.amount_invested)} currency={cur} />
        <View style={{ height: 12 }} />
        <PrimaryButton label="Save" onPress={() => void saveParts()} busy={busy} />
      </Sheet>
      <ActionSheet open={menu} title="Record" onClose={() => setMenu(false)} actions={actions.map((k) => ({ label: KIND_TITLES[k], onPress: () => start(k) }))} />
      <Sheet open={Boolean(kind)} title={kind ? KIND_TITLES[kind] : ""} onClose={() => setKind(null)}>
        {formError ? <View style={{ marginBottom: 10 }}><ErrorNote message={formError} /></View> : null}
        {kind === "buy" || kind === "sell" ? (
          <>
            <TextField label="Coin or unit" value={asset} onChangeText={(v) => setAsset(v.toUpperCase())} placeholder="BTC" autoCapitalize="characters" />
            <TextField label="Quantity" value={quantity} onChangeText={setQuantity} keyboardType="decimal-pad" />
          </>
        ) : null}
        <MoneyField
          label={kind === "valuation" ? `Worth now (${cur})` : kind === "top_up" || kind === "buy" ? `Amount put in (${cur})` : kind === "matured" || kind === "rolled_over" ? `Amount at maturity (${cur})` : `Amount received (${cur})`}
          value={amount} onChangeText={setAmount}
        />
        {kind === "withdrawal" ? <MoneyField label="Of which, money that was put in (optional)" value={part} onChangeText={setPart} hint="The rest counts as gain." /> : null}
        {kind === "rolled_over" ? (
          <>
            <MoneyField label="Part taken out (optional)" value={part} onChangeText={setPart}
              hint={d.rollover?.kind === "principal" ? "Rolling the principal only: the interest is taken out, so choose the account below." : "The rest goes straight into the new one."} />
            <DateField label="New start date (optional)" value={newStart} onChange={(v) => { setNewStart(v); }} min={date} hint="Blank: it starts on the date below." />
            <DateField label="New maturity date" value={newMaturity} onChange={(v) => { setMatTouched(true); setNewMaturity(v); }} min={newStart || date}
              hint={term ? `Worked out from the same ${term}-day term. You can change it.` : undefined} />
            <TextField label="Interest rate for the new one, % a year" value={newRate} onChangeText={(v) => setNewRate(v.replace(/[^\d.]/g, ""))} keyboardType="decimal-pad"
              hint="The last rate is filled in. Change it if the rate has changed." />
          </>
        ) : null}
        <DateField label="Date" value={date} onChange={setDate} max={toDateParam(new Date())} />
        {kind && kind !== "valuation" ? (
          <>
            <Meta style={{ marginBottom: 2 }}>{ACCOUNT_NEEDED.includes(kind) || (kind === "rolled_over" && part.trim()) ? "Into which account" : "Paid from"}</Meta>
            <Chips label="Account" value={accountId} onChange={setAccountId}
              options={[...(ACCOUNT_NEEDED.includes(kind) ? [] : [{ id: "", label: kind === "rolled_over" ? "None" : "Outside the books" }]), ...accounts.map((a) => ({ id: a.id, label: a.name }))]} />
            <View style={{ height: 12 }} />
            {kind === "top_up" || kind === "buy" ? <ChargeLine c={charge} /> : null}
          </>
        ) : null}
        <TextField label={kind === "valuation" ? "Source (optional)" : "Note (optional)"} value={note} onChangeText={setNote} />
        <PrimaryButton label="Save" onPress={() => void save()} busy={busy} />
      </Sheet>
      {d.can.manage ? (
        <>
          <SectionHead title="Fix or remove" />
          <View style={{ gap: 10 }}>
            <SecondaryButton label="Edit" onPress={() => setEditing(true)} />
            {d.amount_invested !== null ? <SecondaryButton label="Correct the figures" onPress={() => setAsking("correct")} /> : null}
            <SecondaryButton label="Delete" danger onPress={() => setAsking("delete")} />
          </View>
        </>
      ) : null}
      <ChangeList book={d.book_id} only={d.id} onChanged={() => void inv.reload()} />
      <ChoiceSheet open={editing} title="Edit" intro="Names and notes only. Amounts and dates are corrected with a request."
        fields={[{ name: "name", label: "Name", initial: d.name, required: true }, { name: "platform", label: "Where the money went", initial: d.platform, required: true },
          { name: "notes", label: "Notes (optional)", initial: d.notes || "" }]}
        submitLabel="Save" onClose={() => setEditing(false)}
        onSubmit={async (v) => {
          await call(`/finance/investments/${d.id}/`, { method: "PATCH", body: JSON.stringify(v) });
          toast("Saved");
          void inv.reload();
        }} />
      <ChangeAsk open={asking !== null} kind={asking || "delete"} targetType="investment" targetId={d.id} name={d.name}
        onClose={() => setAsking(null)} onDone={() => { setAsking(null); void inv.reload(); }} />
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
