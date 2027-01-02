import { ChangeAsk, ChangeList } from "@/design/FinanceChanges";
import { ChoiceSheet } from "@/design/ChoiceSheet";
import { useCallback, useEffect, useRef, useState } from "react";
import { MultiPick, PeriodFilter, periodQuery, type PeriodValue } from "@/design/MoneyFilters";
import { Text, View } from "react-native";
import { router, useLocalSearchParams } from "expo-router";
import { ArrowLeftRight, ArrowUpRight, Banknote, BarChart3, CircleCheck, HandCoins, History, Inbox, LayoutDashboard, Plus, Receipt, Scale, Wallet, X } from "lucide-react-native";
import { ActionSheet, Body, Card, Chips, Empty, ErrorNote, Meta, PrimaryButton, Row, Rows, Screen, SecondaryButton, SectionHead, Segmented, Sheet, Skeleton, Title, TextField, moneyColor, useToast, type MoneyTone } from "@/design/ui";
import { MoneyField } from "@/design/MoneyField";
import { EyeButton, useHiddenAmounts } from "@/design/HiddenAmounts";
import { RecordSheet } from "@/design/RecordSheet";
import { ReasonSheet } from "@/design/forms";
import { FONT } from "@/design/fonts";
import { useTheme } from "@/design/theme";
import { errorText, loadError } from "@/lib/api";
import { formatDate, labelFor, statusTone, toDateParam } from "@/lib/format";
import { movable, places, waitsFor } from "@/lib/accounts";
import { accessWords, isAmount, money, paymentActions, paymentNeedsYou, paymentStage, type Book, type ClaimRow, type Mine, type Payment, type Tx } from "@/lib/finance";
import { useMemberNames } from "@/lib/members";
import { useSession } from "@/lib/session";
import { AskForMoney, RequestList, type MoneyRequest } from "@/design/MoneyRequests";
import { ExpectedActions } from "@/design/ExpectedMoney";
import { FundLoans, type LoanRow } from "@/design/FamilyLoans";
import { canAct, DueList, RegularPayments, type RegularBook } from "@/design/RegularPayments";
import { DateField } from "@/design/DateField";
import { ISO_DATE } from "@/lib/dates";
import { AreaBar, useAreaPage, type AreaAction, type AreaPage } from "@/design/AreaBar";
import { RecordDocuments } from "@/design/RecordDocuments";
import { LocalPages } from "@/design/PagedList";
import { FundRecords, TxRow } from "@/design/FundRecords";
import { FundAccounts } from "@/design/FundAccounts";
import { Handovers, MoneyToConfirm } from "@/design/AccountWaiting";
import { InvestmentRows } from "@/design/Investments";
import type { InvestmentRow } from "@/lib/investments";
import { useApi } from "@/lib/useApi";
import { BookReports } from "@/design/BookReports";
import { WhoCanSee } from "@/design/WhoCanSee";
import { useRecordNav } from "@/lib/navigation";
import { useDetailParams } from "@/design/Split";
import { MarksField, useMarks } from "@/design/MarksPicker";
import { BookAccess } from "@/design/BookAccess";
import { NO_MARKS, marksProblem, withMarks } from "@/lib/marks";
import { useRefocus } from "@/lib/useRefocus";
import { ChargeLine, useCharge } from "@/design/ChargeLine";
import { SettleSheet } from "@/design/SettlePayment";
import { useDispute } from "@/design/Disputes";
import { decidedLately, disputeLine, openLabel, outcome } from "@/lib/disputes";

const ALL_PAGES = ["overview", "waiting", "requests", "lending", "history", "reports"] as const;
/** An "I've paid", waiting for the keeper of the account it went to (finance plan, Part C). */
type Notice = { id: string; status: string; amount: string; currency: string; paid_on: string; reference: string; note: string;
  contributor: string; plan: string; due_on: string; outstanding: string; account_id: string | null; account: string | null };
type Page = (typeof ALL_PAGES)[number];

/**
 * One book, as an area whose bar follows your role:
 * keepers record and decide, approvers decide and ask, members ask, under-18s only look.
 */
export default function BookScreen() {
  const { id } = useDetailParams<{ id: string }>();
  // Opened from a business or property's Money section: start recording money in or out at once.
  const { record: wanted, place: wantedPlace } = useLocalSearchParams<{ record?: string; place?: string }>();
  const startRef = useRef<((as: "expense" | "income") => void) | null>(null);
  const started = useRef(false);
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
  const [mine, setMine] = useState<Mine | null>(null);
  const [asking, setAsking] = useState(false);
  const [removing, setRemoving] = useState<{ type: "book" | "account"; id: string; name: string } | null>(null);
  const [pickAccount, setPickAccount] = useState(false);
  const [renaming, setRenaming] = useState(false);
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
      setNotices((b.access.manage || b.access.approve || b.access.keeper) && !b.access.minor && !b.personal ? await call<Notice[]>(`${base}/due-notices/`).catch(() => [] as Notice[]) : []);
      setRegular(b.access.view && !b.access.minor ? await call<RegularBook>(`${base}/regular-payments/`).catch(() => null) : null);
      // What waits for your yes in this fund: money to confirm, and accounts being handed to you.
      setMine(b.personal || b.access.minor ? null : await call<Mine>("/finance/me/").catch(() => null));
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

  const dispute = useDispute(() => void load());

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
  // Which place it is for: asked only when the server lists places, and the place it came from is chosen already.
  const marks = useMarks(id ? `/finance/entities/${id}` : null, recording && kind !== "transfer", typeof wantedPlace === "string" ? wantedPlace : null);
  // The bank or mobile money charge on money that leaves an account (not on money in).
  const charge = useCharge({ accountId, toAccountId: kind === "transfer" ? toAccountId : undefined, amount, open: recording && kind !== "income" });
  const [settling, setSettling] = useState<Payment | null>(null);
  const [expectedTx, setExpectedTx] = useState<Tx | null>(null);
  const [openTx, setOpenTx] = useState<Tx | null>(null);
  const hidden = useHiddenAmounts();
  // The fund's investments, for people who may see the fund.
  // Whether a business or property keeps its money here (only its name if this person may see it).
  const belongs = useApi<{ linked: boolean; kind?: "business" | "property"; id?: string; name?: string; places?: { kind: "business" | "property"; id: string; name: string }[] }>(`/finance/area-money/book/${id}/`);
  const investments = useApi<InvestmentRow[]>(`/finance/entities/${id}/investments/?status=active`);
  const [oPeriod, setOPeriod] = useState<PeriodValue>({ period: "this_month", from: "", to: "" });
  const [oAccounts, setOAccounts] = useState<string[]>([]);
  const summary = useApi<{ period: { label: string; current?: boolean }; balances?: { currency: string; started_with: string; other: string; ended_with: string }[]; totals: { currency: string; in: string; out: string; net: string; expected_in: string; count: number }[] }>(
    `/finance/entities/${id}/summary/?${periodQuery(oPeriod)}${oAccounts.length ? `&accounts=${oAccounts.join(",")}` : ""}`,
  );
  const [busy, setBusy] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const [duplicate, setDuplicate] = useState<string | null>(null);

  // One last check before a money step that can't simply be undone.
  const [confirmStep, setConfirmStep] = useState<{ title: string; label: string; hint?: string; run: () => void } | null>(null);
  // Members' "I've paid", for its keeper to confirm (Part C).
  const [notices, setNotices] = useState<Notice[]>([]);
  const [noticeMenu, setNoticeMenu] = useState<Notice | null>(null);
  const [decliningNotice, setDecliningNotice] = useState<Notice | null>(null);

  // Decisions.
  const [paymentMenu, setPaymentMenu] = useState<Payment | null>(null);
  const [rejecting, setRejecting] = useState<{ pay: Payment; action: "reject" | "fail" | "cancel" } | null>(null);
  const [claimMenu, setClaimMenu] = useState<ClaimRow | null>(null);
  const [rejectingClaim, setRejectingClaim] = useState<ClaimRow | null>(null);

  useEffect(() => {
    if (!book || started.current || (wanted !== "income" && wanted !== "expense")) return;
    started.current = true;
    startRef.current?.(wanted);
  }, [book, wanted]);

  if (!book) return <Screen back pin={nav} title=" ">{error ? <ErrorNote message={error} onRetry={() => void load()} /> : <Skeleton rows={4} />}</Screen>;

  const b = book;
  // One card per currency, for money that moved and money that was there from the start.
  const totals = summary.data?.totals || [];
  const nothing = (currency: string) => ({ currency, in: "0", out: "0", net: "0", expected_in: "0", count: 0 });
  const still = (summary.data?.balances || []).filter((x) => !totals.some((t) => t.currency === x.currency)).map((x) => nothing(x.currency));
  const periodRows = totals.length || still.length ? [...totals, ...still] : [nothing(b?.primary_currency || "")];
  const spots = places(b.accounts);
  // Managers record anywhere (it waits for that account's keeper); a keeper only in their own.
  const recordIn = b.access.manage ? spots : movable(b.accounts);
  const moveFrom = movable(b.accounts);
  const canRecord = !b.access.minor && recordIn.length > 0;
  const canMove = moveFrom.length > 0 && spots.length > 1;
  const toConfirm = (mine?.to_confirm || []).filter((t) => t.entity_id === b.id);
  const handovers = (mine?.handovers || []).filter((h) => h.entity_id === b.id);
  const cats = b.categories.filter((c) => c.kind === (kind === "income" ? "income" : "expense"));
  const waitingPayments = payments.filter((p) => paymentNeedsYou(p, b.access));
  const otherPayments = payments.filter((p) => !paymentNeedsYou(p, b.access) && ["pending_approval", "approved", "initiated"].includes(p.status));
  // Already decided, by one approver: the others see the outcome, and can dispute it.
  const decidedPayments = payments.filter((p) => !["pending_approval", "approved", "initiated"].includes(p.status) && decidedLately(p.dispute));
  const decidedClaims = claims.filter((c) => !["submitted", "disputed"].includes(c.status) && decidedLately(c.dispute));
  const decided = [...decidedPayments.map((p) => ({ id: p.id, payment: p, claim: null })), ...decidedClaims.map((c) => ({ id: c.id, payment: null, claim: c }))];
  // Nobody decides their own claim (the server refuses too), so yours are left out here.
  const claimsToDecide = b.access.approve ? claims.filter((c) => ["submitted", "disputed"].includes(c.status) && c.claimant !== session?.username) : [];
  const defaultSpot = spots.find((a) => a.id === b.default_account_id || a.parent_id === b.default_account_id);

  function startRecord(as: "expense" | "income" | "transfer" = "expense") {
    setKind(as);
    const from = (as === "transfer" ? moveFrom : recordIn)[0]?.id || "";
    setAccountId(from);
    setToAccountId(spots.find((a) => a.id !== from)?.id || "");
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

  startRef.current = startRecord;

  async function record(allowDuplicate = false) {
    const moving = kind === "transfer";
    const from = spots.find((a) => a.id === accountId);
    const to = spots.find((a) => a.id === toAccountId);
    const waits = state === "settled" || moving ? waitsFor(from) || (moving ? waitsFor(to) : null) : null;
    if (!accountId) return setFormError(moving ? "Choose the account it comes from." : "Choose the account.");
    if (moving && !toAccountId) return setFormError("Choose the account it goes to.");
    if (moving && toAccountId === accountId) return setFormError("Choose two different accounts.");
    if (moving && from && to && from.currency !== to.currency && !isAmount(toAmount)) return setFormError(`Write how much arrived in ${to.currency}.`);
    if (!moving && !categoryId) return setFormError("Choose a category.");
    if (!isAmount(amount)) return setFormError("Write the amount, e.g. 120 or 120.50.");
    if (!ISO_DATE.test(date)) return setFormError("Write the date as day/month/year.");
    if (!what.trim()) return setFormError("Say what it was for.");
    const markProblem = moving ? null : marksProblem(marks.pick, amount);
    if (markProblem) return setFormError(markProblem);
    setBusy(true);
    setFormError(null);
    try {
      const fee = kind === "income" ? {} : await charge.ready();
      // Same payload as the console's "Record money in or out".
      await call(`${base}/transactions/`, {
        method: "POST",
        body: JSON.stringify(withMarks({
          kind, account_id: accountId, to_account_id: moving ? toAccountId : "", category_id: moving ? "" : categoryId, amount: amount.trim(),
          to_amount: moving && from && to && from.currency !== to.currency ? toAmount.trim() : "", date: date.trim(),
          description: what.trim(), counterparty: moving ? "" : who.trim(), status: moving ? "settled" : state, exchange_rate: "", allow_duplicate: allowDuplicate,
          ...fee,
        }, moving ? NO_MARKS : marks.pick)),
      });
      setRecording(false);
      setDuplicate(null);
      toast(waits ? `Waiting for ${waits} to confirm` : moving ? "Moved" : "Recorded");
      await load();
    } catch (err) {
      if ((err as { code?: string }).code === "possible_duplicate") setDuplicate(errorText(err));
      else setFormError(errorText(err));
    } finally {
      setBusy(false);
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
  // The keeper's bar is for whoever keeps some of the money (or owns a personal book). Someone else who
  // manages the book keeps Record as the + at the top instead.
  const keeper = Boolean(b.access.keeper || (b.personal && b.access.manage));
  const approver = !keeper && (b.access.approve || b.access.manage);
  const decides = keeper || approver;
  // Money due out that's yours to mark (once it's due) or to acknowledge.
  const today = toDateParam(new Date());
  const duesToAct = regular ? [...regular.dues.filter((d) => canAct(d) && (d.due_on <= today || d.actions.acknowledge)), ...regular.marked.filter((d) => d.actions.acknowledge && d.status !== "part_paid")] : [];
  const actionable = requests.filter((r) => Object.values(r.actions).some(Boolean)).length;
  const waitingCount = actionable + waitingPayments.length + claimsToDecide.length + notices.length + duesToAct.length + toConfirm.length + handovers.filter((h) => h.can_confirm).length;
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
  /** Where a contribution can be recorded: the account it was paid into (or its places), or the person's own ones. */
  const confirmInto = (n: Notice) => {
    const all = spots.filter((a) => a.currency === n.currency);
    const said = all.filter((a) => n.account_id && (a.id === n.account_id || a.parent_id === n.account_id));
    const own = all.filter((a) => a.may_move && !said.includes(a));
    return said.length || own.length ? [...said, ...own] : all;
  };
  const recordWaits = state === "expected" ? null : waitsFor(spots.find((a) => a.id === accountId)) || (kind === "transfer" ? waitsFor(spots.find((a) => a.id === toAccountId)) : null);
  const sortedRequests = [...requests].sort((x, y) => Number(Object.values(y.actions).some(Boolean)) - Number(Object.values(x.actions).some(Boolean)));
  const activeLoans = loans.filter((l) => l.status === "active");
  const page: Page = pages.some((x) => x.id === savedPage) ? savedPage : "overview";

  return (
    <Screen name={b.name}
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
                <Meta>
                  {b.approvers?.length
                    ? `Releases approved by ${b.approvers.map((x) => x.name).join(" or ")}${b.approvers_from === "family" ? " (family approvers)" : ""}. One approval is enough.`
                    : "No approvers yet."}
                </Meta>
              </View>
            </Card>
          ) : null}
          <View style={{ marginTop: 12 }}><WhoCanSee type="FinancialEntity" id={b.id} /></View>
          {belongs.data?.linked && (belongs.data.places?.length || 0) > 1 ? (
            <View style={{ marginTop: 12 }}>
              <Rows>
                {belongs.data.places!.map((p) => (
                  <Row key={`${p.kind}:${p.id}`} icon={Wallet} title={`Money of a ${p.kind}`} meta={p.name} onPress={() => router.push({ pathname: p.kind === "business" ? "/business/[id]" : "/property/[id]", params: { id: p.id } })} />
                ))}
              </Rows>
            </View>
          ) : belongs.data?.linked ? (
            <View style={{ marginTop: 12 }}>
              <Rows>
                <Row icon={Wallet} title={`Money of a ${belongs.data.kind}`} meta={belongs.data.name || "Its details are not shown to you."}
                  onPress={belongs.data.id ? () => router.push({ pathname: belongs.data!.kind === "business" ? "/business/[id]" : "/property/[id]", params: { id: belongs.data!.id! } }) : undefined} />
              </Rows>
            </View>
          ) : null}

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
              {periodRows.map((t) => (
                <Card key={t.currency} style={{ marginBottom: 8 }}>
                  {(() => {
                    // Started with + money in - money out + other changes = now: opening balances show here, not as income.
                    const line = summary.data?.balances?.find((x) => x.currency === t.currency);
                    return line ? (
                      <>
                        <View style={{ flexDirection: "row" }}>
                          {figure("Started with", money(line.started_with, t.currency))}
                          <View style={{ width: 1, backgroundColor: colors.border }} />
                          {figure(summary.data?.period.current === false ? "Ended with" : "Now", money(line.ended_with, t.currency))}
                        </View>
                        {Number(line.other) ? (
                          <>
                            <View style={{ height: 1, backgroundColor: colors.border }} />
                            <View style={{ flexDirection: "row" }}>{figure("Other changes", money(line.other, t.currency))}</View>
                          </>
                        ) : null}
                        <View style={{ height: 1, backgroundColor: colors.border }} />
                      </>
                    ) : null;
                  })()}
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

          <FundAccounts book={b} base={base} hidden={hidden} onChanged={() => void load()} />

          {regular ? (
            <RegularPayments data={regular} base={base} accounts={b.accounts} categories={b.categories} defaultAccount={b.default_account_id || b.accounts[0]?.id || ""} onChanged={() => void load()} mask={hidden.mask} />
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
          <Handovers rows={handovers} onChanged={() => void load()} />
          <MoneyToConfirm rows={toConfirm} onChanged={() => void load()} />
          {!waitingCount && !handovers.length && !otherPayments.length && !decided.length && !requests.length ? <View style={{ marginTop: 16 }}><Empty icon={Inbox}>Nothing is waiting for you.</Empty></View> : null}

          {notices.length ? (
            <>
              <SectionHead title="Contributions people say they've paid" aside={notices.length} />
              <Rows>
                {notices.map((n) => (
                  <Row key={n.id} icon={CircleCheck} title={`${n.contributor}: ${money(n.amount, n.currency)}`}
                    meta={[n.plan, `due ${formatDate(n.due_on)}`, `paid ${formatDate(n.paid_on)}`, n.account ? `into ${n.account}` : null, n.reference ? `ref ${n.reference}` : null].filter(Boolean).join(" · ")}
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
                        status={{ label: paymentActions(p, b.access).approve ? "Needs your decision" : paymentStage(p), tone: "warning" }}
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
                        status={{ label: labelFor(c.status), tone: "warning" }}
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
                      <Row key={p.id} icon={ArrowUpRight} title={`${money(p.amount, p.currency)} to ${p.payee}`} meta={[p.description, p.reference, disputeLine(p.dispute)].filter(Boolean).join(" · ")} status={openLabel(p.dispute) || (p.waits_for_keeper ? { label: paymentStage(p), tone: "warning" } : null) || { label: labelFor(p.status), tone: statusTone(p.status) }}
                        onPress={paymentActions(p, b.access).cancel || p.dispute?.can || p.dispute?.current ? () => setPaymentMenu(p) : undefined} />
                    ))}
                  </Rows>
                )}
              </LocalPages>
            </>
          ) : null}

          {decided.length ? (
            <>
              <SectionHead title="Decided lately" aside={decided.length} />
              <LocalPages keepScroll rows={decided}>
                {(rows) => (
                  <Rows>
                    {rows.map(({ id: key, payment: p, claim: c }) => p ? (
                      <Row key={key} icon={ArrowUpRight} title={`${money(p.amount, p.currency)} to ${p.payee}`} meta={[p.description, ...outcome(p.dispute)].join(" · ")}
                        status={openLabel(p.dispute) || { label: labelFor(p.status), tone: statusTone(p.status) }} onPress={() => setPaymentMenu(p)} />
                    ) : c ? (
                      <Row key={key} icon={Receipt} title={`${money(c.amount, c.currency)}: ${c.description}`} meta={[nameOf(c.claimant), ...outcome(c.dispute)].join(" · ")}
                        status={openLabel(c.dispute) || { label: labelFor(c.status), tone: statusTone(c.status) }} onPress={() => setClaimMenu(c)} />
                    ) : null)}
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
      {page === "overview" ? (
        <>
          <ChangeList book={b.id} onChanged={() => void load()} />
          <ChangeList book={b.id} deleted onChanged={() => void load()} />
          {b.access.manage && !b.access.minor ? <BookAccess bookId={b.id} /> : null}
          {b.access.manage && !b.access.minor ? (
            <View style={{ marginTop: 18, gap: 10 }}>
              <SectionHead title="Remove" />
              <SecondaryButton label="Edit an account" onPress={() => setRenaming(true)} />
              <SecondaryButton label="Delete an account" danger onPress={() => setPickAccount(true)} />
              <SecondaryButton label="Delete this book" danger onPress={() => setRemoving({ type: "book", id: b.id, name: b.name })} />
            </View>
          ) : null}
        </>
      ) : null}
      <ChoiceSheet open={pickAccount} title="Delete an account" intro="Pick the one to delete. Others must approve."
        fields={[{ name: "account", label: "Account", required: true, kind: "choice", options: b.accounts.map((a) => ({ id: a.id, label: `${a.name} (${a.currency})` })) }]}
        submitLabel="Next" onClose={() => setPickAccount(false)}
        onSubmit={async (v) => { const a = b.accounts.find((x) => x.id === v.account); if (a) setRemoving({ type: "account", id: a.id, name: a.name }); }} />
      <ChoiceSheet open={renaming} title="Edit an account" intro="The name only. Nothing about the money changes."
        fields={[{ name: "account", label: "Account", required: true, kind: "choice", options: b.accounts.map((a) => ({ id: a.id, label: a.name })) },
          { name: "name", label: "New name", required: true }]}
        submitLabel="Save" onClose={() => setRenaming(false)}
        onSubmit={async (v) => {
          await call("/finance/changes/edit/", { method: "POST", body: JSON.stringify({ target_type: "account", target_id: v.account, name: v.name }) });
          toast("Saved");
          void load();
        }} />
      <ChangeAsk open={removing !== null} kind="delete" targetType={removing?.type || "book"} targetId={removing?.id || ""} name={removing?.name || ""}
        onClose={() => setRemoving(null)} onDone={() => { setRemoving(null); void load(); }} />
      <RecordSheet tx={openTx} base={base} onClose={() => setOpenTx(null)} onChanged={() => void load()} onAct={(t) => { setOpenTx(null); setExpectedTx(t); }} />
      <ExpectedActions tx={expectedTx} base={base} accounts={b.accounts} onClose={() => setExpectedTx(null)} onDone={() => { setExpectedTx(null); void load(); }} />

      <ActionSheet
        open={newMenu}
        title="New"
        onClose={() => setNewMenu(false)}
        actions={[
          ...(canRecord ? [{ label: "Record money in or out", icon: Banknote, hint: "Money that came in or went out of this fund", onPress: () => startRecord() }] : []),
          ...(canMove ? [{ label: "Move between accounts", icon: ArrowLeftRight, hint: "From one of this fund's accounts to another", onPress: () => startRecord("transfer") }] : []),
          { label: "Ask for money", hint: "Keepers ask too: an approver decides, as for everyone", onPress: () => setAsking(true) },
        ]}
      />
      <AskForMoney open={asking} funds={[{ id: b.id, name: b.name, currency: b.primary_currency }]} fixedFund={b.id} onClose={() => setAsking(false)} onDone={() => void load()} />

      <Sheet open={recording} title={kind === "transfer" ? "Move between accounts" : "Record money in or out"} onClose={() => setRecording(false)}>
        <Segmented label="What happened" value={kind} onChange={(k) => { setKind(k); setCategoryId(""); if (!(k === "transfer" ? moveFrom : recordIn).some((a) => a.id === accountId)) setAccountId((k === "transfer" ? moveFrom : recordIn)[0]?.id || ""); if (k !== "income") setState("settled"); }}
          options={[{ id: "expense", label: "Money out" }, { id: "income", label: "Money in" }, ...(canMove ? [{ id: "transfer" as const, label: "Move" }] : [])]} />
        {(kind === "transfer" ? moveFrom : recordIn).length > 1 ? (
          <>
            <Meta style={{ marginTop: 14, marginBottom: 2 }}>{kind === "transfer" ? "From" : "Account"}</Meta>
            <Chips label={kind === "transfer" ? "From" : "Account"} value={accountId} onChange={setAccountId} options={(kind === "transfer" ? moveFrom : recordIn).map((a) => ({ id: a.id, label: `${a.name} (${a.currency})` }))} />
          </>
        ) : null}
        {kind === "transfer" ? (
          <>
            <Meta style={{ marginTop: 14, marginBottom: 2 }}>To</Meta>
            <Chips label="To" value={toAccountId} onChange={setToAccountId} options={spots.filter((a) => a.id !== accountId).map((a) => ({ id: a.id, label: `${a.name} (${a.currency})` }))} />
          </>
        ) : (
          <>
            <Meta style={{ marginTop: 14, marginBottom: 2 }}>Category</Meta>
            <Chips label="Category" value={categoryId} onChange={setCategoryId} options={cats.map((c) => ({ id: c.id, label: c.name }))} />
          </>
        )}
        <View style={{ height: 12 }} />
        <MoneyField label={`Amount (${spots.find((a) => a.id === accountId)?.currency || b.primary_currency})`} value={amount} onChangeText={setAmount} placeholder="0.00" error={formError} />
        {kind === "transfer" && spots.find((a) => a.id === toAccountId)?.currency !== spots.find((a) => a.id === accountId)?.currency ? (
          <MoneyField label={`Amount that arrived (${spots.find((a) => a.id === toAccountId)?.currency || ""})`} value={toAmount} onChangeText={setToAmount} placeholder="0.00" />
        ) : null}
        <DateField label="Date" value={date} onChange={setDate} max={state === "settled" ? toDateParam(new Date()) : undefined} />
        <TextField label={kind === "transfer" ? "Why it moved" : "What for?"} value={what} onChangeText={setWhat} />
        {kind !== "transfer" ? <TextField label={kind === "income" ? "From whom (optional)" : "Paid to (optional)"} value={who} onChangeText={setWho} /> : null}
        {kind !== "transfer" ? <MarksField places={marks.places} pick={marks.pick} onChange={marks.setPick} total={amount} currency={spots.find((a) => a.id === accountId)?.currency || b.primary_currency} /> : null}
        {kind !== "income" ? <ChargeLine c={charge} /> : null}
        {kind === "income" ? (
          <>
            <Segmented label="Has it arrived" value={state} onChange={setState} options={[{ id: "settled", label: "It arrived" }, { id: "expected", label: "Expected" }]} />
            {state === "expected" ? <Meta style={{ marginTop: 6 }}>Doesn&apos;t count until the keeper marks it as arrived.</Meta> : null}
            <View style={{ height: 16 }} />
          </>
        ) : <View style={{ height: 8 }} />}
        {recordWaits ? <Meta style={{ marginBottom: 12 }}>{`Counts once ${recordWaits} confirms it.`}</Meta> : null}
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

      <ActionSheet
        open={Boolean(noticeMenu)}
        title={noticeMenu ? `${noticeMenu.contributor}: ${money(noticeMenu.amount, noticeMenu.currency)}` : ""}
        onClose={() => setNoticeMenu(null)}
        actions={noticeMenu ? [
          ...confirmInto(noticeMenu).map((a) => ({
            label: `It arrived in ${a.name}`, icon: CircleCheck, 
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
        note={outcome(paymentMenu?.dispute)}
        onClose={() => setPaymentMenu(null)}
        actions={paymentMenu ? (() => {
          const pm = paymentMenu;
          const can = paymentActions(pm, b.access);
          const go = (action: string, done: string) => void act(`${base}/payments/${pm.id}/`, { action }, done);
          return [
            ...(can.approve ? [{ label: "Approve this payment", hint: "The account's keeper sends it after approval.", onPress: () => {
              setConfirmStep({ title: `Approve ${money(pm.amount, pm.currency)} to ${pm.payee}?`, label: "Approve", hint: "The account's keeper sends it after approval.",
                run: () => go("approve", "Payment approved") });
            } }] : []),
            ...(can.paid && pm.waits_for_keeper ? [{ label: "Release it", hint: pm.to_you ? "This one is yours. It's recorded as paid to yourself." : "The money leaves your account now.", onPress: () => setSettling(pm) }] : []),
            ...(can.send && !pm.waits_for_keeper ? [{ label: "Mark as sent", hint: "Sent isn't paid yet.", onPress: () => go("initiate", "Marked as sent") }] : []),
            ...(can.paid && !pm.waits_for_keeper ? [{ label: "Mark as paid", hint: "The money has left the account.", onPress: () => setSettling(pm) }] : []),
            ...(can.failed ? [{ label: "It failed", destructive: true, onPress: () => setRejecting({ pay: pm, action: "fail" }) }] : []),
            ...(can.reject ? [{ label: "Reject", destructive: true, onPress: () => setRejecting({ pay: pm, action: "reject" }) }] : []),
            ...(can.cancel ? [{ label: "Cancel this payment", destructive: true, onPress: () => setRejecting({ pay: pm, action: "cancel" }) }] : []),
            ...dispute.actions({ type: "payment", id: pm.id, dispute: pm.dispute }),
          ];
        })() : []}
      />
      <ReasonSheet
        open={Boolean(rejecting)}
        title={rejecting?.action === "fail" ? "The payment failed" : rejecting?.action === "cancel" ? "Cancel the payment" : "Reject the payment"}
        intro={rejecting ? `${money(rejecting.pay.amount, rejecting.pay.currency)} to ${rejecting.pay.payee}` : undefined}
        prompt={rejecting?.action === "fail" ? "What went wrong?" : rejecting?.action === "cancel" ? "Why cancel it?" : "Why is it rejected?"}
        submitLabel={rejecting?.action === "fail" ? "It failed" : rejecting?.action === "cancel" ? "Cancel payment" : "Reject"}
        destructive
        onClose={() => setRejecting(null)}
        onSubmit={async (reason) => {
          if (!rejecting) return;
          await call(`${base}/payments/${rejecting.pay.id}/`, { method: "POST", body: JSON.stringify({ action: rejecting.action, reason }) });
          toast(rejecting.action === "fail" ? "Marked as failed" : rejecting.action === "cancel" ? "Payment cancelled" : "Payment rejected");
          await load();
        }}
      />
      <ActionSheet
        open={Boolean(claimMenu)}
        title={claimMenu ? `${money(claimMenu.amount, claimMenu.currency)}: ${claimMenu.description}` : ""}
        note={outcome(claimMenu?.dispute)}
        onClose={() => setClaimMenu(null)}
        actions={claimMenu && !["submitted", "disputed"].includes(claimMenu.status) ? dispute.actions({ type: "claim", id: claimMenu.id, dispute: claimMenu.dispute }) : claimMenu ? [
          { label: "Approve the claim", hint: "A keeper then releases the money.", onPress: () => {
            const cm = claimMenu;
            setConfirmStep({ title: `Approve ${money(cm.amount, cm.currency)} for ${nameOf(cm.claimant)}?`, label: "Approve", hint: "A keeper then releases the money.",
              run: () => void act(`/finance/claims/${cm.id}/`, { action: "approve" }, "Claim approved") });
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
          await call(`/finance/claims/${rejectingClaim.id}/`, { method: "POST", body: JSON.stringify({ action: "reject", reason }) });
          toast("Claim rejected");
          await load();
        }}
      />
      {dispute.sheet}
      <SettleSheet payment={settling} accountId={settling?.from_account_id || spots.find((a) => a.name === settling?.from_account)?.id || ""} onClose={() => setSettling(null)}
        onSettle={async (fee) => {
          if (!settling) return;
          await call(`${base}/payments/${settling.id}/`, { method: "POST", body: JSON.stringify({ action: "settle", ...fee }) });
          toast(settling.waits_for_keeper ? "Released" : "Payment recorded");
          await load();
        }} />
      <ActionSheet open={Boolean(confirmStep)} title={confirmStep?.title || ""} onClose={() => setConfirmStep(null)}
        actions={confirmStep ? [{ label: confirmStep.label, hint: confirmStep.hint, onPress: confirmStep.run }] : []} />
    </Screen>
  );
}
