import { useCallback, useEffect, useState } from "react";
import { MultiPick, PeriodFilter, periodQuery, type PeriodValue } from "@/design/MoneyFilters";
import { Text, View } from "react-native";
import { router, useLocalSearchParams } from "expo-router";
import { ArrowLeftRight, ArrowUpRight, Banknote, BarChart3, CircleCheck, HandCoins, History, Inbox, LayoutDashboard, Plus, Receipt, Scale, Star, X } from "lucide-react-native";
import { ActionSheet, Body, Card, Chips, Dropdown, Empty, ErrorNote, Meta, PrimaryButton, Row, Rows, Screen, SecondaryButton, SectionHead, Segmented, Sheet, Skeleton, Title, TextField, moneyColor, useToast, type MoneyTone } from "@/design/ui";
import { EyeButton, useHiddenAmounts } from "@/design/HiddenAmounts";
import { RecordSheet } from "@/design/RecordSheet";
import { ReasonSheet } from "@/design/forms";
import { FONT } from "@/design/fonts";
import { useTheme } from "@/design/theme";
import { errorText, loadError } from "@/lib/api";
import { formatDate, labelFor, statusTone, toDateParam } from "@/lib/format";
import { accessWords, isAmount, money, paymentActions, type Book, type ClaimRow, type Payment, type Tx, type Who } from "@/lib/finance";
import { useMemberNames } from "@/lib/members";
import { useSession } from "@/lib/session";
import { AskForMoney, RequestList, type MoneyRequest } from "@/design/MoneyRequests";
import { ExpectedActions } from "@/design/ExpectedMoney";
import { FundLoans, type LoanRow } from "@/design/FamilyLoans";
import { canAct, DueList, RegularPayments, type RegularBook } from "@/design/RegularPayments";
import { DateField } from "@/design/DateField";
import { CURRENCIES, withCurrent } from "@/lib/choices";
import { ISO_DATE } from "@/lib/dates";
import { AreaBar, useAreaPage, type AreaAction, type AreaPage } from "@/design/AreaBar";
import { RecordDocuments } from "@/design/RecordDocuments";
import { LocalPages } from "@/design/PagedList";
import { FundRecords, TxRow } from "@/design/FundRecords";
import { InvestmentRows } from "@/design/Investments";
import type { InvestmentRow } from "@/lib/investments";
import { useApi } from "@/lib/useApi";
import { BookReports } from "@/design/BookReports";
import { WhoCanSee } from "@/design/WhoCanSee";
import { useRecordNav } from "@/lib/navigation";
import { useDetailParams } from "@/design/Split";
import { useRefocus } from "@/lib/useRefocus";

const ALL_PAGES = ["overview", "waiting", "requests", "lending", "history", "reports"] as const;
/** A member's "I've paid", waiting for a keeper to confirm (finance plan, Part C). */
type Notice = { id: string; status: string; amount: string; currency: string; paid_on: string; reference: string; note: string;
  contributor: string; plan: string; due_on: string; outstanding: string };
type Page = (typeof ALL_PAGES)[number];

/**
 * One book, as an area whose bar follows your role:
 * keepers record and decide, approvers decide and ask, members ask, under-18s only look.
 */
export default function BookScreen() {
  const { id } = useDetailParams<{ id: string }>();
  const nav = useRecordNav("FinancialEntity", id);
  const { call, session } = useSession();
  const { colors } = useTheme();
  const toast = useToast();
  const { nameOf } = useMemberNames();
  const base = `/finance/entities/${id}`;
  const [book, setBook] = useState<Book | null>(null);
  const [txs, setTxs] = useState<Tx[]>([]);
  const [payments, setPayments] = useState<Payment[]>([]);
  const [claims, setClaims] = useState<ClaimRow[]>([]);
  const [requests, setRequests] = useState<MoneyRequest[]>([]);
  const [loans, setLoans] = useState<LoanRow[]>([]);
  const [regular, setRegular] = useState<RegularBook | null>(null);
  const [asking, setAsking] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [refreshing, setRefreshing] = useState(false);
  const [newMenu, setNewMenu] = useState(false);
  // Bumped on every reload, so the History page reloads its own list too.
  const [recordsKey, setRecordsKey] = useState(0);
  const [savedPage, setPage] = useAreaPage<Page>(`fund:${id}`, ALL_PAGES);

  const load = useCallback(async () => {
    try {
      const b = await call<Book>(`${base}/`);
      setBook(b);
      setRequests(b.personal ? [] : await call<MoneyRequest[]>(`${base}/requests/`).catch(() => [] as MoneyRequest[]));
      setLoans(b.access.view && !b.access.minor ? await call<LoanRow[]>(`${base}/loans/`).catch(() => [] as LoanRow[]) : []);
      setNotices((b.access.manage || b.access.approve) && !b.access.minor && !b.personal ? await call<Notice[]>(`${base}/due-notices/`).catch(() => [] as Notice[]) : []);
      setRegular(b.access.view && !b.access.minor ? await call<RegularBook>(`${base}/regular-payments/`).catch(() => null) : null);
      const [t, p, c] = await Promise.all([
        b.access.view ? call<Tx[]>(`${base}/transactions/?limit=5`).catch(() => [] as Tx[]) : Promise.resolve([] as Tx[]),
        b.access.view ? call<Payment[]>(`${base}/payments/`).catch(() => [] as Payment[]) : Promise.resolve([] as Payment[]),
        b.access.manage || b.access.approve ? call<ClaimRow[]>(`${base}/claims/`).catch(() => [] as ClaimRow[]) : Promise.resolve([] as ClaimRow[]),
      ]);
      setTxs(t);
      setPayments(p);
      setClaims(c);
      setRecordsKey((k) => k + 1);
      setError(null);
    } catch (err) {
      setError(loadError(err, "Could not load this book"));
    }
  }, [base, call]);
  useEffect(() => {
    void load();
  }, [load]);
  useRefocus(() => void load());

  // Record money in or out.
  const [recording, setRecording] = useState(false);
  const [kind, setKind] = useState<"expense" | "income" | "transfer">("expense");
  // A move between two of the fund's accounts (finance plan, Part C).
  const [toAccountId, setToAccountId] = useState("");
  const [toAmount, setToAmount] = useState("");
  const [accountId, setAccountId] = useState("");
  const [categoryId, setCategoryId] = useState("");
  const [amount, setAmount] = useState("");
  const [date, setDate] = useState(toDateParam(new Date()));
  const [what, setWhat] = useState("");
  const [who, setWho] = useState("");
  const [state, setState] = useState<"settled" | "expected">("settled");
  const [expectedTx, setExpectedTx] = useState<Tx | null>(null);
  const [openTx, setOpenTx] = useState<Tx | null>(null);
  const hidden = useHiddenAmounts();
  // The fund's investments, for people who may see the fund.
  const investments = useApi<InvestmentRow[]>(`/finance/entities/${id}/investments/?status=active`);
  const [oPeriod, setOPeriod] = useState<PeriodValue>({ period: "this_month", from: "", to: "" });
  const [oAccounts, setOAccounts] = useState<string[]>([]);
  const summary = useApi<{ period: { label: string }; totals: { currency: string; in: string; out: string; net: string; expected_in: string; count: number }[] }>(
    `/finance/entities/${id}/summary/?${periodQuery(oPeriod)}${oAccounts.length ? `&accounts=${oAccounts.join(",")}` : ""}`,
  );
  const [busy, setBusy] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const [duplicate, setDuplicate] = useState<string | null>(null);

  // Handing the fund over (keepers only).
  const [handing, setHanding] = useState(false);
  // One last check before a money step that can't simply be undone.
  const [confirmStep, setConfirmStep] = useState<{ title: string; label: string; hint?: string; run: () => void } | null>(null);
  const [people, setPeople] = useState<Who[]>([]);
  const [handTo, setHandTo] = useState("");
  const [handWhy, setHandWhy] = useState("");
  const [handError, setHandError] = useState<string | null>(null);

  // Members' "I've paid", for a keeper to confirm; adding an account; the default account (Part C).
  const [notices, setNotices] = useState<Notice[]>([]);
  const [noticeMenu, setNoticeMenu] = useState<Notice | null>(null);
  const [decliningNotice, setDecliningNotice] = useState<Notice | null>(null);
  const [addingAccount, setAddingAccount] = useState(false);
  const [newAccount, setNewAccount] = useState({ name: "", type: "bank", currency: "", institution: "", opening: "" });
  const [accountMenu, setAccountMenu] = useState<Book["accounts"][number] | null>(null);

  // Decisions.
  const [paymentMenu, setPaymentMenu] = useState<Payment | null>(null);
  const [rejecting, setRejecting] = useState<Payment | null>(null);
  const [claimMenu, setClaimMenu] = useState<ClaimRow | null>(null);
  const [rejectingClaim, setRejectingClaim] = useState<ClaimRow | null>(null);

  if (!book) return <Screen back pin={nav} title=" ">{error ? <ErrorNote message={error} onRetry={() => void load()} /> : <Skeleton rows={4} />}</Screen>;

  const b = book;
  const canRecord = b.access.manage && b.accounts.length > 0;
  const cats = b.categories.filter((c) => c.kind === (kind === "income" ? "income" : "expense"));
  const waitingPayments = payments.filter((p) => paymentActions(p, b.access).approve);
  const otherPayments = payments.filter((p) => !paymentActions(p, b.access).approve && ["pending_approval", "approved", "initiated"].includes(p.status));
  // Nobody decides their own claim (the server refuses too), so yours are left out here.
  const claimsToDecide = b.access.approve ? claims.filter((c) => c.status === "submitted" && c.claimant !== session?.username) : [];
  const payFrom = (b.default_account_id && b.accounts.some((a) => a.id === b.default_account_id) ? b.default_account_id : b.accounts[0]?.id) || "";
  const payFromName = b.accounts.find((a) => a.id === payFrom)?.name;
  const holdsMoney = Boolean(b.access.keeper && !b.personal);

  async function startHandOver() {
    setHandTo("");
    setHandWhy("");
    setHandError(null);
    setHanding(true);
    try {
      const r = await call<{ candidates: Who[] }>(`${base}/roles/`);
      setPeople(r.candidates.filter((p) => p.id !== b.keeper?.id && p.id !== b.second_keeper?.id));
    } catch (err) {
      setHandError(errorText(err));
    }
  }

  function handOver() {
    if (!handTo) return setHandError("Choose who takes it over.");
    if (!handWhy.trim()) return setHandError("Say why you're handing it over.");
    setHandError(null);
    const who = people.find((p) => p.id === handTo);
    setHanding(false);
    setTimeout(() => setConfirmStep({
      title: `Hand ${b.name} over to ${who?.name || "them"}?`,
      label: "Hand it over",
      hint: "They keep the book from now on.",
      run: () => void doHandOver(),
    }), 320);
  }

  async function doHandOver() {
    setBusy(true);
    try {
      await call(`${base}/hand-over/`, { method: "POST", body: JSON.stringify({ to_id: handTo, reason: handWhy.trim() }) });
      toast("Handed over");
      await load();
    } catch (err) {
      toast(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  function startRecord(as: "expense" | "income" | "transfer" = "expense") {
    setKind(as);
    setAccountId(b.accounts[0]?.id || "");
    setToAccountId(b.accounts[1]?.id || "");
    setToAmount("");
    setCategoryId("");
    setAmount("");
    setDate(toDateParam(new Date()));
    setWhat("");
    setWho("");
    setState("settled");
    setFormError(null);
    setRecording(true);
  }

  async function record(allowDuplicate = false) {
    const moving = kind === "transfer";
    const from = b.accounts.find((a) => a.id === accountId);
    const to = b.accounts.find((a) => a.id === toAccountId);
    if (!accountId) return setFormError(moving ? "Choose the account it comes from." : "Choose the account.");
    if (moving && !toAccountId) return setFormError("Choose the account it goes to.");
    if (moving && toAccountId === accountId) return setFormError("Choose two different accounts.");
    if (moving && from && to && from.currency !== to.currency && !isAmount(toAmount)) return setFormError(`Write how much arrived in ${to.currency}.`);
    if (!moving && !categoryId) return setFormError("Choose a category.");
    if (!isAmount(amount)) return setFormError("Write the amount, e.g. 120 or 120.50.");
    if (!ISO_DATE.test(date)) return setFormError("Write the date as day/month/year.");
    if (!what.trim()) return setFormError("Say what it was for.");
    setBusy(true);
    setFormError(null);
    try {
      // Same payload as the console's "Record money in or out".
      await call(`${base}/transactions/`, {
        method: "POST",
        body: JSON.stringify({
          kind, account_id: accountId, to_account_id: moving ? toAccountId : "", category_id: moving ? "" : categoryId, amount: amount.trim(),
          to_amount: moving && from && to && from.currency !== to.currency ? toAmount.trim() : "", date: date.trim(),
          description: what.trim(), counterparty: moving ? "" : who.trim(), status: moving ? "settled" : state, exchange_rate: "", allow_duplicate: allowDuplicate,
        }),
      });
      setRecording(false);
      setDuplicate(null);
      toast(moving ? "Moved" : "Recorded");
      await load();
    } catch (err) {
      if ((err as { code?: string }).code === "possible_duplicate") setDuplicate(errorText(err));
      else setFormError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  function startAddAccount() {
    setNewAccount({ name: "", type: "bank", currency: b.primary_currency, institution: "", opening: "" });
    setFormError(null);
    setAddingAccount(true);
  }

  async function addAccount() {
    if (!newAccount.name.trim()) return setFormError("Give the account a name.");
    if (newAccount.opening.trim() && !isAmount(newAccount.opening)) return setFormError("Write the amount, e.g. 120 or 120.50.");
    setBusy(true);
    setFormError(null);
    try {
      await call(`${base}/accounts/`, { method: "POST", body: JSON.stringify({ name: newAccount.name.trim(), account_type: newAccount.type,
        currency: newAccount.currency.trim() || b.primary_currency, institution_name: newAccount.institution.trim(), opening_balance: newAccount.opening.trim() }) });
      setAddingAccount(false);
      toast("Account added");
      await load();
    } catch (err) {
      setFormError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  async function makeDefault(a: Book["accounts"][number]) {
    try {
      await call(`${base}/roles/`, { method: "PUT", body: JSON.stringify({ default_account_id: a.id, reason: `${a.name} is the default for payments` }) });
      toast(`${a.name} is now the default`);
      await load();
    } catch (err) {
      setError(errorText(err));
    }
  }

  async function act(path: string, body: Record<string, unknown>, done: string) {
    setError(null);
    try {
      await call(path, { method: "POST", body: JSON.stringify(body) });
      toast(done);
      await load();
    } catch (err) {
      setError(errorText(err));
    }
  }

  // Totals: hidden until the eye is tapped; in green, out red, expected quieter (phase 5).
  const figure = (label: string, value: string, tone?: MoneyTone) => (
    <View style={{ flex: 1, padding: 14 }}>
      <Text style={{ color: colors["text-muted"], fontFamily: FONT.strong, fontSize: 12 }}>{label}</Text>
      <Text
        style={{ color: !hidden.shown ? colors["text-secondary"] : tone ? moneyColor(colors, tone) : colors.text, fontFamily: FONT.serif, fontSize: 19, marginTop: 4 }}
        numberOfLines={1}
        adjustsFontSizeToFit
        accessibilityLabel={hidden.shown ? `${label} ${value}` : `${label} hidden`}
      >
        {hidden.mask(value)}
      </Text>
    </View>
  );

  // The bar follows your role on this fund.
  // The keeper's bar is for whoever holds the money (or owns a personal book). Someone else who
  // manages the book keeps Record as the + at the top instead.
  const keeper = Boolean(b.access.keeper || (b.personal && b.access.manage));
  const approver = !keeper && (b.access.approve || b.access.manage);
  const decides = keeper || approver;
  // Money due out that's yours to mark (once it's due) or to acknowledge.
  const today = toDateParam(new Date());
  const duesToAct = regular ? [...regular.dues.filter((d) => canAct(d) && (d.due_on <= today || d.actions.acknowledge)), ...regular.marked.filter((d) => d.actions.acknowledge && d.status !== "part_paid")] : [];
  const actionable = requests.filter((r) => Object.values(r.actions).some(Boolean)).length;
  const waitingCount = actionable + waitingPayments.length + claimsToDecide.length + notices.length + duesToAct.length;
  const lending = decides && !b.personal && !b.access.minor && b.access.view;
  const pages: AreaPage<Page>[] = [
    { id: "overview", label: "Overview", icon: LayoutDashboard },
    ...(b.personal ? [] : decides ? [{ id: "waiting" as const, label: "Waiting", icon: Inbox, badge: waitingCount || undefined }] : b.access.minor ? [] : [{ id: "requests" as const, label: "Requests", icon: HandCoins, badge: actionable || undefined }]),
    ...(lending ? [{ id: "lending" as const, label: "Lending", icon: Scale }] : []),
    ...(b.access.view ? [{ id: "history" as const, label: "History", icon: History }] : []),
    // D19 Phase 3: the book's own reports. Under-18s never see amounts, so they get none.
    ...(!b.access.minor ? [{ id: "reports" as const, label: "Reports", icon: BarChart3 }] : []),
  ];
  // Keepers ask for money through the system like everyone else:
  // on a family fund their centre button offers both Record and Ask.
  const center: AreaAction | undefined = b.access.minor
    ? undefined
    : keeper
      ? !b.personal
        ? { label: "New", icon: Plus, onPress: () => setNewMenu(true) }
        : canRecord ? { label: "Record", icon: Plus, onPress: () => startRecord() } : undefined
      : !b.personal ? { label: "Ask", icon: HandCoins, onPress: () => setAsking(true) } : undefined;
  const sortedRequests = [...requests].sort((x, y) => Number(Object.values(y.actions).some(Boolean)) - Number(Object.values(x.actions).some(Boolean)));
  const activeLoans = loans.filter((l) => l.status === "active");
  const page: Page = pages.some((x) => x.id === savedPage) ? savedPage : "overview";

  return (
    <Screen
      back
      pin={nav}
      action={canRecord && !keeper ? { icon: Plus, label: "Record money in or out", onPress: () => startRecord() } : undefined}
      onRefresh={async () => {
        setRefreshing(true);
        await load();
        setRefreshing(false);
      }}
      refreshing={refreshing}
      footer={<AreaBar pages={pages} value={page} onChange={setPage} action={center} />}
    >
      <Title size={25}>{b.name}</Title>
      <Meta style={{ marginTop: 6 }}>{[b.entity_type_label, b.primary_currency, accessWords(b.access), b.restricted ? `Restricted: ${b.purpose}` : b.purpose || null].filter(Boolean).join(" · ")}</Meta>
      {error ? <View style={{ marginTop: 12 }}><ErrorNote message={error} /></View> : null}

      {page === "overview" ? (
        <>
          {!b.personal ? (
            <Card style={{ marginTop: 14 }}>
              <View style={{ padding: 14, gap: 4 }}>
                <Body>{b.keeper ? `Held by ${b.keeper.name}${b.second_keeper ? ` and ${b.second_keeper.name}` : ""}` : "Nobody holds this money yet"}</Body>
                <Meta>
                  {b.approvers?.length
                    ? `Releases approved by ${b.approvers.map((x) => x.name).join(" or ")}${b.approvers_from === "family" ? " (family approvers)" : ""}. One approval is enough.`
                    : "No approvers yet."}
                </Meta>
                {b.access.keeper ? <View style={{ marginTop: 6, alignItems: "flex-start" }}><SecondaryButton label="Hand this fund over" onPress={() => void startHandOver()} /></View> : null}
              </View>
            </Card>
          ) : null}
          <View style={{ marginTop: 12 }}><WhoCanSee type="FinancialEntity" id={b.id} /></View>

          {decides && !b.personal && waitingCount ? (
            <View style={{ marginTop: 12 }}>
              <Rows><Row icon={Inbox} title={`${waitingCount} ${waitingCount === 1 ? "thing is" : "things are"} waiting for you`} meta="Open Waiting to decide" onPress={() => setPage("waiting")} /></Rows>
            </View>
          ) : null}

          {b.access.minor ? (
            <Body tone="secondary" style={{ marginTop: 16 }}>You can see what this fund records. Amounts are hidden until a parent allows it, or until you turn 18.</Body>
          ) : b.month ? (
            <>
              {/* Any period, any accounts; this month to begin with. */}
              <View style={{ flexDirection: "row", alignItems: "flex-end", justifyContent: "space-between" }}>
                <View style={{ flex: 1 }}><SectionHead title={summary.data?.period.label || "This month"} /></View>
                <View style={{ marginBottom: 6 }}><EyeButton shown={hidden.shown} onToggle={hidden.toggle} /></View>
              </View>
              <View style={{ gap: 8, marginBottom: 10 }}>
                <PeriodFilter value={oPeriod} onChange={setOPeriod} />
                {b.accounts.length > 1 ? (
                  <MultiPick label="Accounts" allLabel="All accounts" value={oAccounts} onChange={setOAccounts}
                    options={b.accounts.map((a) => ({ id: a.id, label: a.name }))} />
                ) : null}
              </View>
              {(summary.data?.totals.length ? summary.data.totals : [{ currency: b.primary_currency, in: "0", out: "0", net: "0", expected_in: "0", count: 0 }]).map((t) => (
                <Card key={t.currency} style={{ marginBottom: 8 }}>
                  <View style={{ flexDirection: "row" }}>
                    {figure("Money in", `+${money(t.in, t.currency)}`, "in")}
                    <View style={{ width: 1, backgroundColor: colors.border }} />
                    {figure("Money out", `\u2212${money(t.out, t.currency)}`, "out")}
                  </View>
                  <View style={{ height: 1, backgroundColor: colors.border }} />
                  <View style={{ flexDirection: "row" }}>
                    {figure("Net", money(t.net, t.currency), Number(t.net) > 0 ? "in" : Number(t.net) < 0 ? "out" : undefined)}
                    <View style={{ width: 1, backgroundColor: colors.border }} />
                    {figure("Expected in", money(t.expected_in, t.currency), "expected")}
                  </View>
                </Card>
              ))}
              {summary.error ? <Meta>{summary.error}</Meta> : null}
            </>
          ) : null}

          {b.accounts.length ? (
            <>
              <SectionHead title="Accounts" aside={b.month || b.access.minor ? b.accounts.length : <EyeButton shown={hidden.shown} onToggle={hidden.toggle} />}
                action={b.access.manage && !b.access.minor ? { label: "Add", onPress: startAddAccount } : undefined} />
              <Rows>
                {b.accounts.map((a) => {
                  const isDefault = !b.personal && a.id === b.default_account_id;
                  return (
                    <Row key={a.id} icon={isDefault ? Star : Banknote} title={a.name}
                      meta={[isDefault ? "Default for payments" : null, labelFor(a.account_type), a.institution_name, a.masked_reference].filter(Boolean).join(" · ")}
                      aside={a.balance === null ? undefined : hidden.mask(money(a.balance, a.currency))}
                      onPress={holdsMoney && !isDefault ? () => setAccountMenu(a) : undefined}
                      accessibilityLabel={`${a.name}${isDefault ? ", default for payments" : ""}${a.balance === null || hidden.shown ? "" : ", balance hidden"}`} />
                  );
                })}
              </Rows>
            </>
          ) : b.access.manage && !b.access.minor ? (
            <>
              <SectionHead title="Accounts" action={{ label: "Add", onPress: startAddAccount }} />
              <Empty icon={Banknote}>No accounts yet. Add the bank account, mobile money or cash box this money is kept in.</Empty>
            </>
          ) : null}

          {regular ? (
            <RegularPayments data={regular} base={base} accounts={b.accounts} categories={b.categories} defaultAccount={payFrom} onChanged={() => void load()} mask={hidden.mask} />
          ) : null}

          {b.access.view ? (
            <>
              <SectionHead title="Latest money in and out" action={{ label: "See all", onPress: () => setPage("history") }} />
              {txs.length ? (
                <Rows>{txs.slice(0, 5).map((t) => <TxRow key={t.id} t={t} onPress={() => setOpenTx(t)} />)}</Rows>
              ) : (
                <Empty>No transactions recorded yet.</Empty>
              )}
            </>
          ) : (
            <Body tone="secondary" style={{ marginTop: 16 }}>You see this book&apos;s summary only.</Body>
          )}
          {(investments.data || []).length ? (
            <>
              <SectionHead title="Investments" aside={(investments.data || []).length} />
              <LocalPages keepScroll rows={investments.data || []}>{(rows) => <InvestmentRows rows={rows} mask={hidden.mask} />}</LocalPages>
            </>
          ) : null}
          {/* Fund rules, statements, minutes. */}
          <RecordDocuments recordType="FinancialEntity" recordId={book.id} />
        </>
      ) : page === "requests" ? (
        <>
          <SectionHead title="Money requests" aside={requests.length || undefined} action={!b.access.minor ? { label: "Ask", onPress: () => setAsking(true) } : undefined} />
          {requests.length ? (
            <LocalPages keepScroll rows={sortedRequests}>{(rows) => <RequestList rows={rows} onChanged={() => void load()} />}</LocalPages>
          ) : (
            <Empty icon={HandCoins}>No money requests yet. Tap Ask to ask this fund for money.</Empty>
          )}
        </>
      ) : page === "waiting" ? (
        <>
          {!waitingCount && !otherPayments.length && !requests.length ? <View style={{ marginTop: 16 }}><Empty icon={Inbox}>Nothing is waiting for you.</Empty></View> : null}

          {notices.length ? (
            <>
              <SectionHead title="Contributions people say they've paid" aside={notices.length} />
              <Rows>
                {notices.map((n) => (
                  <Row key={n.id} icon={CircleCheck} title={`${n.contributor}: ${money(n.amount, n.currency)}`}
                    meta={[n.plan, `due ${formatDate(n.due_on)}`, `paid ${formatDate(n.paid_on)}`, n.reference ? `ref ${n.reference}` : null].filter(Boolean).join(" · ")}
                    onPress={() => setNoticeMenu(n)} accessibilityLabel={`${n.contributor} says they paid ${money(n.amount, n.currency)}. Tap to confirm or decline.`} />
                ))}
              </Rows>
            </>
          ) : null}

          {duesToAct.length ? (
            <>
              <SectionHead title="Regular payments" aside={duesToAct.length} />
              <LocalPages keepScroll rows={duesToAct}>{(rows) => <DueList rows={rows} accounts={b.accounts} onChanged={() => void load()} />}</LocalPages>
            </>
          ) : null}

          {waitingPayments.length ? (
            <>
              <SectionHead title="Payments waiting for you" aside={waitingPayments.length} />
              <LocalPages keepScroll rows={waitingPayments}>
                {(rows) => (
                  <Rows>
                    {rows.map((p) => (
                      <Row
                        key={p.id}
                        icon={ArrowUpRight}
                        title={`${money(p.amount, p.currency)} to ${p.payee}`}
                        meta={`${p.description} · prepared by ${nameOf(p.prepared_by)} · ${p.approvals.filter((x) => x.decision === "approved").length} of ${p.required_approvals} approvals`}
                        status={{ label: "Needs your decision", tone: "warning" }}
                        onPress={() => setPaymentMenu(p)}
                      />
                    ))}
                  </Rows>
                )}
              </LocalPages>
            </>
          ) : null}

          {claimsToDecide.length ? (
            <>
              <SectionHead title="Claims to decide" aside={claimsToDecide.length} />
              <LocalPages keepScroll rows={claimsToDecide}>
                {(rows) => (
                  <Rows>
                    {rows.map((c) => (
                      <Row
                        key={c.id}
                        icon={Receipt}
                        title={`${money(c.amount, c.currency)}: ${c.description}`}
                        meta={`${nameOf(c.claimant)} · ${c.category} · spent ${formatDate(c.spent_on)}`}
                        status={{ label: "Submitted", tone: "warning" }}
                        onPress={() => setClaimMenu(c)}
                      />
                    ))}
                  </Rows>
                )}
              </LocalPages>
            </>
          ) : null}

          {requests.length ? (
            <>
              <SectionHead title="Money requests" aside={requests.length} action={!b.personal && !b.access.minor ? { label: "Ask", onPress: () => setAsking(true) } : undefined} />
              <LocalPages keepScroll rows={sortedRequests}>{(rows) => <RequestList rows={rows} onChanged={() => void load()} />}</LocalPages>
            </>
          ) : null}

          {otherPayments.length ? (
            <>
              <SectionHead title="Payments in progress" aside={otherPayments.length} />
              <LocalPages keepScroll rows={otherPayments}>
                {(rows) => (
                  <Rows>
                    {rows.map((p) => (
                      <Row key={p.id} icon={ArrowUpRight} title={`${money(p.amount, p.currency)} to ${p.payee}`} meta={`${p.description} · ${p.reference}`} status={{ label: labelFor(p.status), tone: statusTone(p.status) }} />
                    ))}
                  </Rows>
                )}
              </LocalPages>
            </>
          ) : null}
        </>
      ) : page === "lending" ? (
        <>
          <View style={{ flexDirection: "row", alignItems: "flex-end", justifyContent: "space-between" }}>
            <View style={{ flex: 1 }}><SectionHead title="Who owes this fund" aside={activeLoans.length || undefined} /></View>
            <View style={{ marginBottom: 6 }}><EyeButton shown={hidden.shown} onToggle={hidden.toggle} /></View>
          </View>
          {activeLoans.length ? (
            <LocalPages keepScroll rows={activeLoans}>
              {(rows) => <FundLoans loans={rows} base={base} accounts={b.accounts} onChanged={() => void load()} mask={hidden.mask} />}
            </LocalPages>
          ) : (
            <Empty icon={Scale}>Nobody owes this fund.</Empty>
          )}
        </>
      ) : page === "reports" ? (
        <BookReports bookId={b.id} currency={b.primary_currency} canSetAlert={Boolean(b.access.keeper || b.access.manage) && !b.personal} />
      ) : (
        <FundRecords book={b} base={base} onChanged={() => void load()} refreshKey={recordsKey} />
      )}
      <RecordSheet tx={openTx} base={base} onClose={() => setOpenTx(null)} onAct={(t) => { setOpenTx(null); setExpectedTx(t); }} />
      <ExpectedActions tx={expectedTx} base={base} accounts={b.accounts} onClose={() => setExpectedTx(null)} onDone={() => { setExpectedTx(null); void load(); }} />

      <ActionSheet
        open={newMenu}
        title="New"
        onClose={() => setNewMenu(false)}
        actions={[
          ...(canRecord ? [{ label: "Record money in or out", icon: Banknote, hint: "Money that came in or went out of this fund", onPress: () => startRecord() }] : []),
          ...(canRecord && b.accounts.length > 1 ? [{ label: "Move between accounts", icon: ArrowLeftRight, hint: "From one of this fund's accounts to another", onPress: () => startRecord("transfer") }] : []),
          { label: "Ask for money", hint: "Keepers ask too: an approver decides, as for everyone", onPress: () => setAsking(true) },
        ]}
      />
      <AskForMoney open={asking} funds={[{ id: b.id, name: b.name, currency: b.primary_currency }]} fixedFund={b.id} onClose={() => setAsking(false)} onDone={() => void load()} />

      <Sheet open={handing} title="Hand this fund over" onClose={() => setHanding(false)}>
        <Meta style={{ marginBottom: 12 }}>They become its keeper in your place. The approvers are told.</Meta>
        <Meta style={{ marginBottom: 2 }}>Who takes it over</Meta>
        <Chips label="Who takes it over" value={handTo} onChange={setHandTo} options={people.map((p) => ({ id: p.id, label: p.name || p.id }))} />
        <View style={{ height: 12 }} />
        <TextField label="Why" value={handWhy} onChangeText={setHandWhy} error={handError} />
        <PrimaryButton label="Hand it over" onPress={handOver} busy={busy} />
      </Sheet>

      <Sheet open={recording} title={kind === "transfer" ? "Move between accounts" : "Record money in or out"} onClose={() => setRecording(false)}>
        <Segmented label="What happened" value={kind} onChange={(k) => { setKind(k); setCategoryId(""); if (k !== "income") setState("settled"); }}
          options={[{ id: "expense", label: "Money out" }, { id: "income", label: "Money in" }, ...(b.accounts.length > 1 ? [{ id: "transfer" as const, label: "Move" }] : [])]} />
        {b.accounts.length > 1 ? (
          <>
            <Meta style={{ marginTop: 14, marginBottom: 2 }}>{kind === "transfer" ? "From" : "Account"}</Meta>
            <Chips label={kind === "transfer" ? "From" : "Account"} value={accountId} onChange={setAccountId} options={b.accounts.map((a) => ({ id: a.id, label: `${a.name} (${a.currency})` }))} />
          </>
        ) : null}
        {kind === "transfer" ? (
          <>
            <Meta style={{ marginTop: 14, marginBottom: 2 }}>To</Meta>
            <Chips label="To" value={toAccountId} onChange={setToAccountId} options={b.accounts.filter((a) => a.id !== accountId).map((a) => ({ id: a.id, label: `${a.name} (${a.currency})` }))} />
          </>
        ) : (
          <>
            <Meta style={{ marginTop: 14, marginBottom: 2 }}>Category</Meta>
            <Chips label="Category" value={categoryId} onChange={setCategoryId} options={cats.map((c) => ({ id: c.id, label: c.name }))} />
          </>
        )}
        <View style={{ height: 12 }} />
        <TextField label={`Amount (${b.accounts.find((a) => a.id === accountId)?.currency || b.primary_currency})`} value={amount} onChangeText={setAmount} keyboardType="decimal-pad" placeholder="0.00" error={formError} />
        {kind === "transfer" && b.accounts.find((a) => a.id === toAccountId)?.currency !== b.accounts.find((a) => a.id === accountId)?.currency ? (
          <TextField label={`Amount that arrived (${b.accounts.find((a) => a.id === toAccountId)?.currency || ""})`} value={toAmount} onChangeText={setToAmount} keyboardType="decimal-pad" placeholder="0.00" />
        ) : null}
        <DateField label="Date" value={date} onChange={setDate} max={state === "settled" ? toDateParam(new Date()) : undefined} />
        <TextField label={kind === "transfer" ? "Why it moved" : "What for?"} value={what} onChangeText={setWhat} />
        {kind !== "transfer" ? <TextField label={kind === "income" ? "From whom (optional)" : "Paid to (optional)"} value={who} onChangeText={setWho} /> : null}
        {kind === "income" ? (
          <>
            <Segmented label="Has it arrived" value={state} onChange={setState} options={[{ id: "settled", label: "It arrived" }, { id: "expected", label: "Expected" }]} />
            <Meta style={{ marginTop: 6, marginBottom: 16 }}>Doesn&apos;t count until the keeper marks it as arrived.</Meta>
          </>
        ) : <View style={{ height: 8 }} />}
        {duplicate ? (
          <Card style={{ marginBottom: 12 }}>
            <View style={{ padding: 14, gap: 10 }}>
              <Body tone="secondary">{duplicate}</Body>
              <SecondaryButton label="Record it anyway" onPress={() => void record(true)} />
            </View>
          </Card>
        ) : null}
        <PrimaryButton label={kind === "transfer" ? "Move it" : "Record"} onPress={() => void record(false)} busy={busy} />
      </Sheet>

      <Sheet open={addingAccount} title="Add an account" onClose={() => setAddingAccount(false)}>
        <TextField label="Name" value={newAccount.name} onChangeText={(v) => setNewAccount((x) => ({ ...x, name: v }))} placeholder="e.g. GCB current account" />
        <Meta style={{ marginBottom: 2 }}>Kind</Meta>
        <Chips label="Kind" value={newAccount.type} onChange={(v) => setNewAccount((x) => ({ ...x, type: v }))}
          options={[{ id: "bank", label: "Bank" }, { id: "mobile_money", label: "Mobile money" }, { id: "cash", label: "Cash" }, { id: "savings", label: "Savings" }]} />
        <View style={{ height: 12 }} />
        <Meta style={{ marginBottom: 6 }}>Currency</Meta>
        <Dropdown label="Currency" value={newAccount.currency} onChange={(v) => setNewAccount((x) => ({ ...x, currency: v }))} options={withCurrent(CURRENCIES, b.primary_currency).map((c) => ({ id: c.value, label: c.label }))} />
        <View style={{ height: 16 }} />
        <TextField label="Bank or provider (optional)" value={newAccount.institution} onChangeText={(v) => setNewAccount((x) => ({ ...x, institution: v }))} />
        <TextField label="Money in it today (optional)" value={newAccount.opening} onChangeText={(v) => setNewAccount((x) => ({ ...x, opening: v }))} keyboardType="decimal-pad" placeholder="0.00" error={formError} />
        <PrimaryButton label="Add the account" onPress={() => void addAccount()} busy={busy} />
      </Sheet>
      <ActionSheet
        open={Boolean(accountMenu)}
        title={accountMenu?.name || ""}
        onClose={() => setAccountMenu(null)}
        actions={accountMenu ? [{ label: "Make this the default", icon: Star, hint: "Released requests and approved claims are paid from it", onPress: () => void makeDefault(accountMenu) }] : []}
      />
      <ActionSheet
        open={Boolean(noticeMenu)}
        title={noticeMenu ? `${noticeMenu.contributor}: ${money(noticeMenu.amount, noticeMenu.currency)}` : ""}
        onClose={() => setNoticeMenu(null)}
        actions={noticeMenu ? [
          ...b.accounts.filter((a) => a.currency === noticeMenu.currency).sort((x, y) => Number(y.id === payFrom) - Number(x.id === payFrom)).map((a) => ({
            label: `It arrived in ${a.name}`, icon: CircleCheck, hint: a.id === payFrom ? "The default account" : undefined,
            onPress: () => void act(`/finance/due-notices/${noticeMenu.id}/`, { action: "confirm", account_id: a.id }, "Confirmed and recorded"),
          })),
          { label: "It hasn't arrived", icon: X, destructive: true, onPress: () => setDecliningNotice(noticeMenu) },
        ] : []}
      />
      <ReasonSheet
        open={Boolean(decliningNotice)}
        title="Not confirmed"
        intro={decliningNotice ? `${decliningNotice.contributor} says they paid ${money(decliningNotice.amount, decliningNotice.currency)}.` : undefined}
        prompt="What should they know?"
        submitLabel="Send"
        destructive
        onClose={() => setDecliningNotice(null)}
        onSubmit={async (reason) => {
          if (!decliningNotice) return;
          await call(`/finance/due-notices/${decliningNotice.id}/`, { method: "POST", body: JSON.stringify({ action: "decline", reason }) });
          toast("They've been told");
          await load();
        }}
      />

      <ActionSheet
        open={Boolean(paymentMenu)}
        title={paymentMenu ? `${money(paymentMenu.amount, paymentMenu.currency)} to ${paymentMenu.payee}` : ""}
        onClose={() => setPaymentMenu(null)}
        actions={paymentMenu ? [
          { label: "Approve this payment", hint: "Someone who manages the book sends it after approval.", onPress: () => {
            const pm = paymentMenu;
            setConfirmStep({ title: `Approve ${money(pm.amount, pm.currency)} to ${pm.payee}?`, label: "Approve", hint: "Someone who manages the book sends it after approval.",
              run: () => void act(`${base}/payments/${pm.id}/`, { action: "approve" }, "Payment approved") });
          } },
          { label: "Reject", destructive: true, onPress: () => setRejecting(paymentMenu) },
        ] : []}
      />
      <ReasonSheet
        open={Boolean(rejecting)}
        title="Reject the payment"
        intro={rejecting ? `${money(rejecting.amount, rejecting.currency)} to ${rejecting.payee}` : undefined}
        prompt="Why is it rejected?"
        submitLabel="Reject"
        destructive
        onClose={() => setRejecting(null)}
        onSubmit={async (reason) => {
          if (!rejecting) return;
          await call(`${base}/payments/${rejecting.id}/`, { method: "POST", body: JSON.stringify({ action: "reject", reason }) });
          toast("Payment rejected");
          await load();
        }}
      />
      <ActionSheet
        open={Boolean(claimMenu)}
        title={claimMenu ? `${money(claimMenu.amount, claimMenu.currency)}: ${claimMenu.description}` : ""}
        onClose={() => setClaimMenu(null)}
        actions={claimMenu ? [
          { label: "Approve the claim", hint: payFromName ? `Paid from ${payFromName}` : undefined, onPress: () => {
            const cm = claimMenu;
            setConfirmStep({ title: `Approve ${money(cm.amount, cm.currency)} for ${nameOf(cm.claimant)}?`, label: "Approve", hint: payFromName ? `Paid from ${payFromName}` : undefined,
              run: () => void act(`/finance/claims/${cm.id}/`, { action: "approve", pay_from_account_id: payFrom }, "Claim approved") });
          } },
          { label: "Reject", destructive: true, onPress: () => setRejectingClaim(claimMenu) },
        ] : []}
      />
      <ReasonSheet
        open={Boolean(rejectingClaim)}
        title="Reject the claim"
        prompt="Why is it rejected?"
        submitLabel="Reject"
        destructive
        onClose={() => setRejectingClaim(null)}
        onSubmit={async (reason) => {
          if (!rejectingClaim) return;
          await call(`/finance/claims/${rejectingClaim.id}/`, { method: "POST", body: JSON.stringify({ action: "reject", pay_from_account_id: payFrom, reason }) });
          toast("Claim rejected");
          await load();
        }}
      />
      <ActionSheet open={Boolean(confirmStep)} title={confirmStep?.title || ""} onClose={() => setConfirmStep(null)}
        actions={confirmStep ? [{ label: confirmStep.label, hint: confirmStep.hint, onPress: confirmStep.run }] : []} />
    </Screen>
  );
}
