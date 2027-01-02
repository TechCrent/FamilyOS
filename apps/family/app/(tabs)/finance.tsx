import { ChangeList } from "@/design/FinanceChanges";
import { DeletedPlaces } from "@/design/PlaceLists";
import { useEffect, useState } from "react";
import { DocumentsSheet } from "@/design/DocumentsSheet";
import { View } from "react-native";
import { router, useLocalSearchParams } from "expo-router";
import { ArrowUpRight, Building2, CircleCheck, HandCoins, History, House, Landmark, LayoutDashboard, Lock, MessageSquareWarning, Plus, Receipt, Scale, Sprout, Wallet } from "lucide-react-native";
import { ActionSheet, Chips, Empty, ErrorNote, Meta, PrimaryButton, Row, Rows, Screen, SectionHead, Skeleton, TextField, Sheet, useToast } from "@/design/ui";
import { FormSheet, ReasonSheet } from "@/design/forms";
import { clearParams } from "@/lib/usedParams";
import { errorText } from "@/lib/api";
import { formatDate, formatDue, labelFor, statusTone, toDateParam } from "@/lib/format";
import { accountChoices, type Choosable } from "@/lib/accountChoices";
import { accessWords, isAmount, money, paymentStage, totals, type Entity, type Mine, type MyClaim, type Due } from "@/lib/finance";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";
import { AskForMoney, RequestList } from "@/design/MoneyRequests";
import { DueList, type PaymentDue } from "@/design/RegularPayments";
import { MyLoans } from "@/design/FamilyLoans";
import { Handovers, MoneyToConfirm } from "@/design/AccountWaiting";
import { DealMovesToConfirm } from "@/design/DealMoney";
import { SentList, SubmissionsToConfirm } from "@/design/SubmissionLists";
import { SendToRecordSheet, usePlacesToSend } from "@/design/PlaceBookSetup";
import { MarksField, useMarks } from "@/design/MarksPicker";
import { sendablePlaces, submissionsOf } from "@/lib/submissions";
import { marksProblem, withMarks } from "@/lib/marks";
import { type WaitingMove } from "@/lib/deals";
import { useRefocus } from "@/lib/useRefocus";
import { EyeButton, useHiddenAmounts } from "@/design/HiddenAmounts";
import { BookMoneyRows, type BookMoney } from "@/design/MoneyHistory";
import { SearchSelect } from "@/design/SearchSelect";
import { GroupFilter, groupQuery, MultiPick, PeriodFilter, periodQuery, type PeriodValue } from "@/design/MoneyFilters";
import { Segmented } from "@/design/ui";
import { MoneyField } from "@/design/MoneyField";
import { DateField } from "@/design/DateField";
import { ISO_DATE } from "@/lib/dates";
import { AreaBar, useAreaPage } from "@/design/AreaBar";
import { LocalPages, PagedList } from "@/design/PagedList";
import { usePaged } from "@/lib/usePaged";
import { InvestmentRows } from "@/design/Investments";
import { InvestmentSummaryCard } from "@/design/InvestmentSummaryCard";
import { FundsCard, type Totals } from "@/design/FundsCard";
import { PositionCard } from "@/design/PositionCard";
import type { InvestmentRow, InvestmentSummary } from "@/lib/investments";
import { useOpenDetail, withSplit } from "@/design/Split";
import BookDetail from "@/app/book/[id]";
import { groupBooks, groupOf, type BookGroup } from "@/lib/bookGroups";

const PAGES = ["overview", "requests", "investments", "history"] as const;
type Page = (typeof PAGES)[number];
const GROUP_ICON = { funds: Landmark, businesses: Building2, properties: House, personal: Wallet } as const;

/**
 * D07 on the phone, as an area: Overview (your position,
 * what you owe and the books you can open), Requests, Investments and History, with New in the centre.
 * Your money is private unless you share it.
 */
function FinanceScreen() {
  const openBook = useOpenDetail("/book/[id]");
  const { call } = useSession();
  const toast = useToast();
  const [page, setPage] = useAreaPage<Page>("finance", PAGES);
  const mine = useApi<Mine>("/finance/me/");
  // Regular payments to mark or acknowledge, across your books.
  const toPay = useApi<PaymentDue[]>("/finance/payments-due/");
  const books = useApi<Entity[]>("/finance/entities/");
  const totalsApi = useApi<Totals>("/finance/totals/");
  const dealMoves = useApi<WaitingMove[]>(page === "requests" ? "/deals/waiting/" : null);
  const sendTo = usePlacesToSend();
  const [sending, setSending] = useState(false);
  // History: every movement in the books you may read, filtered.
  const [hPeriod, setHPeriod] = useState<PeriodValue>({ period: "all", from: "", to: "" });
  const [hBooks, setHBooks] = useState<string[]>([]);
  const [hAccounts, setHAccounts] = useState<string[]>([]);
  const [hDirection, setHDirection] = useState<"" | "in" | "out" | "move">("");
  const [hMine, setHMine] = useState<"all" | "mine">("all");
  // Investments are money too: they're in the history, and can be shown on their own.
  const [hWhat, setHWhat] = useState<"all" | "investments">("all");
  const [hGroup, setHGroup] = useState("");
  const oneBook = hBooks.length === 1 ? hBooks[0] : null;
  const oneBookDetail = useApi<{ accounts: Choosable[] }>(page === "history" && oneBook ? `/finance/entities/${oneBook}/` : null);
  const historyQuery = [
    periodQuery(hPeriod),
    hBooks.length ? "" : groupQuery(hGroup),
    hBooks.length ? `books=${hBooks.join(",")}` : "",
    oneBook && hAccounts.length ? `accounts=${hAccounts.join(",")}` : "",
    hDirection ? `direction=${hDirection}` : "",
    hMine === "mine" ? "mine=1" : "",
    hWhat === "investments" ? "investments=only" : "investments=1",
  ].filter(Boolean).join("&");
  const history = usePaged<BookMoney>(page === "history" ? `/finance/history/?${historyQuery}` : null);
  const [yoursOnly, setYoursOnly] = useState(false);
  const investments = usePaged<InvestmentRow>(page === "investments" ? `/finance/investments/${yoursOnly ? "mine/" : ""}` : null);
  const invested = useApi<InvestmentSummary>(page === "investments" ? `/finance/investments/summary/${yoursOnly ? "?mine=1" : ""}` : null);
  const hidden = useHiddenAmounts();
  useRefocus(() => {
    void mine.reload();
    void toPay.reload();
    void books.reload();
    void totalsApi.reload();
    void history.reload();
    void investments.reload();
    void invested.reload();
  });
  const [error, setError] = useState<string | null>(null);
  const [disputing, setDisputing] = useState<{ path: string; title: string; prompt: string; done: string } | null>(null);
  const [claimMenu, setClaimMenu] = useState<MyClaim | null>(null);
  // Cancelling a claim asks first.
  const [confirmCancel, setConfirmCancel] = useState<MyClaim | null>(null);
  const [claimDocs, setClaimDocs] = useState<MyClaim | null>(null);
  const [asking, setAsking] = useState(false);
  // Books by kind: funds, businesses, properties and personal.
  const [bookKind, setBookKind] = useState<"all" | BookGroup>("all");
  const [bookSearch, setBookSearch] = useState("");
  const allBooks = books.data || [];
  // A control that's hidden never filters: a choice left over from a longer list can't hide every book.
  const bookGroups = groupBooks(allBooks);
  const showKinds = bookGroups.length > 1;
  const showSearch = allBooks.length > 10;
  const kind = showKinds && bookGroups.some((g) => g.group === bookKind) ? bookKind : "all";
  const search = showSearch ? bookSearch.trim().toLowerCase() : "";
  const shownBooks = bookGroups.filter((g) => kind === "all" || g.group === kind).flatMap((g) => g.books)
    .filter((e) => !search || e.name.toLowerCase().includes(search));

  const m = mine.data;
  const owed = (m?.dues || []).filter((d) => d.outstanding !== "0.00" && d.status !== "waived");
  const openClaims = (m?.claims || []).filter((c) => ["submitted", "under_review", "approved"].includes(c.status));
  const owedTotal = totals(owed.map((d) => ({ amount: d.outstanding, currency: d.currency })));
  const loanTotal = totals((m?.loans || []).map((l) => ({ amount: l.outstanding, currency: l.currency })));
  const claimTotal = totals(openClaims.map((c) => ({ amount: c.approved_amount || c.amount, currency: c.currency })));

  // Claim an expense.
  const [claiming, setClaiming] = useState(false);
  const [fund, setFund] = useState("");
  const [category, setCategory] = useState("");
  const [amount, setAmount] = useState("");
  const [spentOn, setSpentOn] = useState(toDateParam(new Date()));
  const [what, setWhat] = useState("");
  const [busy, setBusy] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const claimFunds = (m?.claimable || []).filter((c) => c.categories.length);
  const claimFund = claimFunds.find((c) => c.id === fund);

  const claimMarks = useMarks(claiming && fund ? `/finance/entities/${fund}` : null, claiming);
  function startClaim() {
    setFund(claimFunds.length === 1 ? claimFunds[0].id : "");
    setCategory("");
    setAmount("");
    setSpentOn(toDateParam(new Date()));
    setWhat("");
    setFormError(null);
    setClaiming(true);
  }

  async function submitClaim() {
    if (!claimFund) return setFormError("Choose the fund.");
    if (!category) return setFormError("Choose what kind of expense it was.");
    if (!isAmount(amount)) return setFormError("Write the amount, e.g. 120 or 120.50.");
    if (!ISO_DATE.test(spentOn)) return setFormError("Write the date spent as day/month/year.");
    if (!what.trim()) return setFormError("Say what it was for.");
    const markProblem = marksProblem(claimMarks.pick, amount);
    if (markProblem) return setFormError(markProblem);
    setBusy(true);
    setFormError(null);
    try {
      // Same payload as the console's "Claim an expense".
      await call(`/finance/entities/${claimFund.id}/claims/`, { method: "POST", body: JSON.stringify(withMarks({ category_id: category, amount: amount.trim(), spent_on: spentOn.trim(), description: what.trim() }, claimMarks.pick)) });
      setClaiming(false);
      toast("Claim submitted");
      void mine.reload();
    } catch (err) {
      setFormError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  async function cancelClaim(c: MyClaim) {
    setError(null);
    try {
      await call(`/finance/claims/${c.id}/`, { method: "POST", body: JSON.stringify({ action: "cancel" }) });
      toast("Claim cancelled");
      void mine.reload();
    } catch (err) {
      setError(errorText(err));
    }
  }

  // What you owe: say you've paid it (the keeper confirms it), or dispute it (finance plan, Part C).
  const [dueMenu, setDueMenu] = useState<Due | null>(null);
  const [paying, setPaying] = useState<Due | null>(null);
  // Where it was paid, so the right keeper is asked. Chosen first when the fund has more than one account.
  const [choosingWhere, setChoosingWhere] = useState<Due | null>(null);
  const [paidInto, setPaidInto] = useState("");
  const startPaying = (d: Due) => {
    const accounts = d.accounts || [];
    setPaidInto(accounts.length === 1 ? accounts[0].id : "");
    if (accounts.length > 1) setChoosingWhere(d);
    else setPaying(d);
  };
  const paidTo = paying?.accounts?.find((a) => a.id === paidInto);
  const dueRow = (d: Due) => {
    const waitingKeeper = d.notice?.status === "waiting";
    const declined = d.notice?.status === "declined";
    return (
      <Row
        key={d.id}
        icon={HandCoins}
        title={d.plan}
        meta={[d.fund, formatDue(d.due_on), d.status === "disputed" ? `Disputed: ${d.reason}` : null,
          waitingKeeper ? `You said you paid ${money(d.notice!.amount, d.currency)}` : null,
          declined ? `Not confirmed: ${d.notice!.reason}` : null].filter(Boolean).join(" · ")}
        metaDanger={d.overdue && !waitingKeeper}
        aside={hidden.mask(money(d.outstanding, d.currency))}
        status={d.status === "disputed" ? { label: "Disputed", tone: "warning" } : waitingKeeper ? { label: `Waiting for ${d.notice!.keeper || "the keeper"}`, tone: "info" } : null}
        onPress={d.status === "disputed" ? undefined : () => setDueMenu(d)}
        accessibilityLabel={`${d.plan}, ${hidden.shown ? `${money(d.outstanding, d.currency)} owed` : "amount hidden"}.${waitingKeeper ? " You said you paid; waiting for the keeper." : ""} Tap for options.`}
      />
    );
  };

  const dues = toPay.data || [];
  const changed = () => {
    void mine.reload();
    void books.reload();
  };
  const { toConfirm: sentForMe, sent: iSent } = submissionsOf(m);
  const waiting = sentForMe.length + (m?.requests_to_act?.length || 0) + dues.length + (m?.to_confirm?.length || 0) + (m?.payments_to_send?.length || 0) + (m?.handovers || []).filter((h) => h.can_confirm).length;
  const canAsk = Boolean(m?.requestable?.length);
  // "Ask for money" from a quick action opens the form once the funds you can ask are known (Batch 8.1).
  const { ask: askedFromQuick, page: askedPage } = useLocalSearchParams<{ ask?: string; page?: string }>();
  // Back from one investment to the list it is in.
  useEffect(() => {
    if (askedPage !== "investments") return;
    setPage("investments");
    clearParams({ page: undefined });
  }, [askedPage, setPage]);
  useEffect(() => {
    if (!askedFromQuick || !m) return;
    // Requests lists what you've asked for, and says so when there's no fund you can ask.
    setPage("requests");
    if (canAsk) setAsking(true);
    clearParams({ ask: undefined });
  }, [askedFromQuick, canAsk, m, setPage]);
  const [newMenu, setNewMenu] = useState(false);
  const TITLES: Record<Page, string> = { overview: "Finance", requests: "Requests and claims", investments: "Investments", history: "Money history" };
  // Everyone can keep their own investments, under-18s too.
  const canInvest = Boolean(books.data);
  const refreshAll = () => {
    void mine.refresh();
    void books.reload();
    void totalsApi.reload();
    void history.reload();
    void investments.reload();
    void invested.reload();
  };

  return (
    <Screen
      back
      title={TITLES[page]}
      onRefresh={refreshAll}
      refreshing={mine.refreshing}
      footer={
        <AreaBar
          value={page}
          onChange={setPage}
          pages={[
            { id: "overview", label: "Overview", icon: LayoutDashboard },
            { id: "requests", label: "Requests", icon: HandCoins, badge: waiting || undefined },
            { id: "investments", label: "Investments", icon: Sprout },
            { id: "history", label: "History", icon: History },
          ]}
          action={canAsk || claimFunds.length || canInvest ? { label: "New", icon: Plus, onPress: () => setNewMenu(true) } : undefined}
        />
      }
    >
      {error ? <View style={{ marginTop: 12 }}><ErrorNote message={error} /></View> : null}

      {page === "history" ? (
        <>
          <View style={{ flexDirection: "row", alignItems: "center", gap: 8, marginTop: 2, marginBottom: 12 }}>
            <Meta style={{ flex: 1 }}>Newest first</Meta>
            <EyeButton shown={hidden.shown} onToggle={hidden.toggle} />
          </View>
          <View style={{ gap: 10, marginBottom: 12 }}>
            <Segmented label="Whose money" value={hMine} onChange={setHMine} options={[{ id: "all", label: "Everything" }, { id: "mine", label: "To or from me" }]} />
            <PeriodFilter value={hPeriod} onChange={setHPeriod} />
            <Chips label="What" value={hWhat} onChange={setHWhat}
              options={[{ id: "all", label: "Everything" }, { id: "investments", label: "Investments" }]} />
            <Chips label="In or out" value={hDirection} onChange={setHDirection}
              options={[{ id: "", label: "All" }, { id: "in", label: "In" }, { id: "out", label: "Out" }, { id: "move", label: "Moves" }]} />
            {showKinds && !hBooks.length ? <GroupFilter value={hGroup} onChange={setHGroup} /> : null}
            {(books.data || []).length > 1 ? (
              <MultiPick label="Books" allLabel="All books" value={hBooks} onChange={(v) => { setHBooks(v); setHAccounts([]); }}
                options={(books.data || []).map((b) => ({ id: b.id, label: b.name }))} />
            ) : null}
            {oneBook && accountChoices(oneBookDetail.data?.accounts).length > 1 ? (
              <MultiPick label="Accounts" allLabel="All accounts" value={hAccounts} onChange={setHAccounts}
                options={accountChoices(oneBookDetail.data?.accounts)} />
            ) : null}
          </View>
          <PagedList load={history} empty={hMine === "mine" ? "No money has moved to or from you in this period." : "Nothing moved in this period."} emptyIcon={HandCoins}>
            {(rows) => <BookMoneyRows rows={rows} mask={hidden.mask} />}
          </PagedList>
        </>
      ) : page === "investments" && invested.loading && !invested.data ? (
        <View style={{ marginTop: 12 }}><Skeleton rows={4} /></View>
      ) : page === "investments" ? (
        <>
          {invested.data && (invested.data.count || invested.data.closed_count) ? (
            <InvestmentSummaryCard summary={invested.data} shown={hidden.shown} onToggle={hidden.toggle} onOpen={(id) => router.push({ pathname: "/investment/[id]", params: { id } })} />
          ) : (
            <View style={{ flexDirection: "row", alignItems: "center", marginTop: 2 }}>
              <Meta style={{ flex: 1 }}>Yours and the family's</Meta>
              <EyeButton shown={hidden.shown} onToggle={hidden.toggle} />
            </View>
          )}
          {invested.data && invested.data.yours && invested.data.yours !== invested.data.all ? (
            <View style={{ marginTop: 14 }}>
              <Chips label="Whose" value={yoursOnly ? "yours" : "all"} onChange={(v) => setYoursOnly(v === "yours")} options={[{ id: "all", label: `All (${invested.data.all})` }, { id: "yours", label: `Yours (${invested.data.yours})` }]} />
            </View>
          ) : null}
          <View style={{ height: 12 }} />
          <PagedList load={investments} emptyIcon={Sprout} empty={canInvest ? "None yet. Tap New to add an investment." : "No investments you can see."}>
            {(rows) => <InvestmentRows rows={rows} mask={hidden.mask} />}
          </PagedList>
        </>
      ) : mine.loading ? <View style={{ marginTop: 16 }}><Skeleton rows={3} /></View> : mine.error ? <View style={{ marginTop: 16 }}><ErrorNote message={mine.error} onRetry={mine.refresh} /></View> : m ? (
        page === "overview" ? (
          <>
            <View style={{ flexDirection: "row", gap: 8, alignItems: "flex-start", marginTop: 2 }}>
              <Lock size={14} color="#8A8A8A" style={{ marginTop: 3 }} />
              <Meta style={{ flex: 1 }}>Your money is private unless you share it.</Meta>
            </View>
            <PositionCard owed={owedTotal} owedCount={owed.length} overdue={owed.some((d) => d.overdue)} loans={loanTotal} loanCount={m.loans.length}
              claims={claimTotal} claimCount={openClaims.length} shown={hidden.shown} onToggle={hidden.toggle} onClaims={() => setPage("requests")} />
            {waiting ? (
              <View style={{ marginTop: 12 }}>
                <Rows><Row icon={HandCoins} title={`${waiting} ${waiting === 1 ? "thing is" : "things are"} waiting for you`} meta="Open Requests to decide" onPress={() => setPage("requests")} /></Rows>
              </View>
            ) : null}

            <View style={{ marginTop: 12 }}>
              <Rows><Row icon={Scale} title="Debts between people" meta="What you owe and what you're owed, and shared costs" onPress={() => router.push("/debts")} /></Rows>
            </View>

            {/* What you owe sits under the position card that sums it up. */}
            {owed.length ? (
              <>
                <SectionHead title="Contributions you owe" aside={owed.length} />
                <LocalPages keepScroll rows={owed}>{(rows) => <Rows>{rows.map(dueRow)}</Rows>}</LocalPages>
              </>
            ) : null}
            {m.loans.length ? (
              <>
                <SectionHead title="Your loans from family funds" aside={m.loans.length} />
                <LocalPages keepScroll rows={m.loans}>{(rows) => <MyLoans loans={rows} onChanged={() => void mine.reload()} mask={hidden.mask} />}</LocalPages>
              </>
            ) : null}

            {totalsApi.data && (totalsApi.data.funds.books > 0 || totalsApi.data.invested.count > 0) ? (
              <FundsCard totals={totalsApi.data} shown={hidden.shown} onToggle={hidden.toggle} onInvestments={() => setPage("investments")} onOpen={(path) => router.push(path)} />
            ) : null}

            <SectionHead title="Books you can open" aside={allBooks.length || undefined} />
            {showKinds ? (
              <View style={{ marginBottom: 10 }}>
                <Chips
                  label="Which books"
                  value={kind}
                  onChange={setBookKind}
                  options={[
                    { id: "all", label: `All (${allBooks.length})` },
                    ...bookGroups.map((g) => ({ id: g.group, label: `${g.label} (${g.books.length})` })),
                  ]}
                />
              </View>
            ) : null}
            {showSearch ? <TextField label="Find a book" value={bookSearch} onChangeText={setBookSearch} placeholder="Name of the book or fund" /> : null}
            {books.loading ? <Skeleton rows={2} /> : books.error ? <ErrorNote message={books.error} onRetry={books.refresh} /> : shownBooks.length ? (
              <LocalPages keepScroll rows={shownBooks} resetKey={`${kind}|${search}`}>
                {(rows) => (
                  <Rows>
                    {rows.map((e) => (
                      <Row
                        key={e.id}
                        icon={GROUP_ICON[groupOf(e)]}
                        tour="book.first" title={e.name}
                        meta={[e.entity_type_label, e.primary_currency, accessWords(e.access), e.restricted ? "Restricted fund" : null].filter(Boolean).join(" · ")}
                        status={e.status !== "active" ? { label: labelFor(e.status), tone: statusTone(e.status) } : null}
                        onPress={() => openBook({ id: e.id })}
                      />
                    ))}
                  </Rows>
                )}
              </LocalPages>
            ) : (
              <Empty icon={Wallet}>{allBooks.length ? "No books match." : "No books you can see yet."}</Empty>
            )}
          </>
        ) : page === "requests" ? (
          <>
            <Handovers rows={m.handovers || []} showFund onChanged={changed} />
            <MoneyToConfirm rows={m.to_confirm || []} showFund onChanged={changed} />
            <DealMovesToConfirm rows={dealMoves.data || []} eye={hidden} onChanged={() => { changed(); void dealMoves.reload(); }} />
            {sentForMe.length || iSent.length ? (
              <View style={{ flexDirection: "row", alignItems: "center", marginTop: 2 }}>
                <Meta style={{ flex: 1 }}>Money sent to be recorded</Meta>
                <EyeButton shown={hidden.shown} onToggle={hidden.toggle} />
              </View>
            ) : null}
            <SubmissionsToConfirm rows={sentForMe} mask={hidden.mask} onChanged={changed} />
            <SentList rows={iSent} mask={hidden.mask} onChanged={changed} />
            {m.payments_to_send?.length ? (
              <>
                <SectionHead title="Payments to send" aside={m.payments_to_send.length} />
                <Rows>
                  {m.payments_to_send.map((p) => (
                    <Row key={p.id} icon={ArrowUpRight} title={`${money(p.amount, p.currency)} to ${p.payee}`}
                      meta={[p.fund, p.waits_for_keeper ? null : `from ${p.from_account}`, p.description, p.to_you ? "To you" : null].filter(Boolean).join(" · ")}
                      status={{ label: paymentStage(p), tone: "warning" }}
                      onPress={() => openBook({ id: p.entity_id })} />
                  ))}
                </Rows>
              </>
            ) : null}
            {dues.length ? (
              <>
                <SectionHead title="Regular payments" aside={dues.length} />
                <LocalPages keepScroll rows={dues}>{(rows) => <DueList rows={rows} showFund onChanged={() => void toPay.reload()} />}</LocalPages>
              </>
            ) : null}

            {m.requests_to_act?.length ? (
              <>
                <SectionHead title="Waiting for you" aside={m.requests_to_act.length} />
                <LocalPages keepScroll rows={m.requests_to_act}>{(rows) => <RequestList rows={rows} showFund onChanged={() => void mine.reload()} />}</LocalPages>
              </>
            ) : null}

            <SectionHead title="Your money requests" aside={m.requests?.length || undefined} action={canAsk ? { label: "Ask", onPress: () => setAsking(true) } : undefined} />
            {m.requests?.length ? (
              <LocalPages keepScroll rows={m.requests}>{(rows) => <RequestList rows={rows} showFund onChanged={() => void mine.reload()} />}</LocalPages>
            ) : (
              <Empty icon={HandCoins}>
                {canAsk ? "You haven't asked for money. Tap New to ask." : "You're not linked to a fund you can ask for money."}
              </Empty>
            )}

            <SectionHead title="Your expense claims" aside={m.claims.length || undefined} action={claimFunds.length ? { label: "Claim", onPress: startClaim } : undefined} />
            {m.claims.length ? (
              <LocalPages keepScroll rows={m.claims}>
                {(rows) => (
                  <Rows>
                    {rows.map((c) => {
                      const canCancel = c.status === "submitted";
                      const canDispute = c.status === "rejected" || (c.approved_amount !== null && Number(c.approved_amount) < Number(c.amount) && c.status !== "disputed");
                      return (
                        <Row
                          key={c.id}
                          icon={Receipt}
                          title={c.description}
                          meta={[c.entity, formatDate(c.spent_on), c.approved_amount && c.approved_amount !== c.amount ? `approved ${money(c.approved_amount, c.currency)}` : null, c.decision_reason || null].filter(Boolean).join(" · ")}
                          aside={money(c.amount, c.currency)}
                          status={{ label: labelFor(c.status), tone: statusTone(c.status) }}
                          onPress={() => setClaimMenu(c)}
                        />
                      );
                    })}
                  </Rows>
                )}
              </LocalPages>
            ) : (
              <Empty icon={Receipt}>{claimFunds.length ? "You haven't claimed anything." : "You haven't claimed anything."}</Empty>
            )}
          </>
        ) : null
      ) : null}

      <ActionSheet
        open={newMenu}
        title="New"
        onClose={() => setNewMenu(false)}
        actions={[
          ...(canAsk ? [{ label: "Ask for money", hint: "From a fund you're linked to", onPress: () => setAsking(true) }] : []),
          ...(claimFunds.length ? [{ label: "Claim an expense", hint: "Get back money you spent for a fund", onPress: startClaim }] : []),
          ...(sendablePlaces(sendTo.places).length ? [{ label: "Send to be recorded", hint: "Money in or out for a business, property or deal", onPress: () => setSending(true) }] : []),
          ...(canInvest ? [{ label: "Add an investment", hint: "A T-bill, crypto, money in someone else's business or anything else", onPress: () => router.push("/investment/new") }] : []),
          { label: "Start a deal", hint: "Money and partners for one piece of business", onPress: () => router.push("/deals?new=1") },
        ]}
      />
      <SendToRecordSheet open={sending} places={sendTo.places} onClose={() => setSending(false)} onDone={() => { changed(); void sendTo.reload(); }} />
      <AskForMoney open={asking} funds={m?.requestable || []} onClose={() => setAsking(false)} onDone={() => void mine.reload()} />

      <Sheet open={claiming} title="Claim an expense" onClose={() => setClaiming(false)}>
        <Meta style={{ marginBottom: 12 }}>Nothing is paid until an approver says yes. A keeper then releases it.</Meta>
        <SearchSelect label="Which fund?" value={fund} anyLabel="Choose the fund" placeholder="Type a fund's name"
          onChange={(id) => { if (id !== fund) setCategory(""); setFund(id); }} options={claimFunds.map((c) => ({ id: c.id, label: c.name }))} />
        {claimFund ? (
          <SearchSelect label="What kind of expense?" value={category} anyLabel="Choose one" placeholder="Type a kind, e.g. transport" onChange={setCategory}
            options={claimFund.categories.map((c) => ({ id: c.id, label: c.name }))} />
        ) : null}
        <MoneyField label="Amount" value={amount} onChangeText={setAmount} error={formError} />
        <DateField label="Date spent" value={spentOn} onChange={setSpentOn} max={toDateParam(new Date())} />
        <TextField label="What was it for?" value={what} onChangeText={setWhat} />
        <MarksField places={claimMarks.places} pick={claimMarks.pick} onChange={claimMarks.setPick} total={amount} />
        <PrimaryButton label="Submit claim" onPress={submitClaim} busy={busy} />
      </Sheet>
      <DocumentsSheet record={claimDocs ? { type: "ExpenseClaim", id: claimDocs.id, title: claimDocs.description } : null} onClose={() => setClaimDocs(null)} />
      <ActionSheet open={Boolean(confirmCancel)} title={confirmCancel ? `Cancel your claim "${confirmCancel.description}"?` : ""} onClose={() => setConfirmCancel(null)}
        actions={confirmCancel ? [{ label: "Cancel the claim", destructive: true, hint: "It won't be paid. You can make a new claim later.", onPress: () => void cancelClaim(confirmCancel) }] : []} />
      <ActionSheet
        open={Boolean(claimMenu)}
        title={claimMenu?.description || ""}
        onClose={() => setClaimMenu(null)}
        actions={
          claimMenu
            ? [
                ...(claimMenu.status === "submitted" ? [{ label: "Cancel this claim", destructive: true, onPress: () => setConfirmCancel(claimMenu) }] : []),
                ...(claimMenu.status !== "disputed" && (claimMenu.status === "rejected" || (claimMenu.approved_amount !== null && Number(claimMenu.approved_amount) < Number(claimMenu.amount)))
                  ? [{ label: "Dispute the decision", onPress: () => setDisputing({ path: `/finance/claims/${claimMenu.id}/`, title: "Dispute a claim decision", prompt: "What do you disagree with?", done: "Dispute sent" }) }]
                  : []),
                { label: "Receipts and documents", onPress: () => setClaimDocs(claimMenu) },
              ]
            : []
        }
      />
      <ActionSheet
        open={Boolean(dueMenu)}
        title={dueMenu ? `${dueMenu.plan} · ${money(dueMenu.outstanding, dueMenu.currency)}` : ""}
        onClose={() => setDueMenu(null)}
        actions={dueMenu ? [
          ...(dueMenu.notice?.status === "waiting" ? [] : [{ label: "I've paid this", icon: CircleCheck, hint: "The keeper confirms it once the money is in", onPress: () => startPaying(dueMenu) }]),
          { label: "Dispute it", icon: MessageSquareWarning, hint: "If the amount or the date is wrong", onPress: () => setDisputing({ path: `/finance/dues/${dueMenu.id}/`, title: "Dispute a contribution", prompt: "What's wrong with this contribution?", done: "Dispute recorded" }) },
        ] : []}
      />
      <ActionSheet
        open={Boolean(choosingWhere)}
        title="Where did you pay it?"
        onClose={() => setChoosingWhere(null)}
        actions={(choosingWhere?.accounts || []).map((a) => ({ label: a.name, hint: a.held_by ? `Held by ${a.held_by}` : a.keeper ? `Kept by ${a.keeper}` : undefined,
          onPress: () => { setPaidInto(a.id); setPaying(choosingWhere); } }))}
      />
      <FormSheet
        open={Boolean(paying)}
        title="I've paid this"
        intro={paying ? `${paying.plan} for ${paying.fund}. It counts once ${paidTo?.keeper || "the keeper"} confirms the money arrived.` : undefined}
        fields={paying ? [
          { name: "amount", label: `Amount paid (${paying.currency})`, initial: paying.outstanding, money: true, required: true },
          { name: "date", label: "Date paid", date: true, initial: toDateParam(new Date()), required: true },
          { name: "reference", label: "Reference (optional)", hint: "A mobile money or bank reference helps the keeper find it" },
        ] : []}
        submitLabel="Send"
        onClose={() => setPaying(null)}
        onSubmit={async (v) => {
          if (!paying) return;
          await call(`/finance/dues/${paying.id}/`, { method: "POST", body: JSON.stringify({ action: "paid", amount: v.amount, date: v.date, reference: v.reference, account_id: paidInto || undefined }) });
          toast("Sent. The keeper will confirm it.");
          void mine.reload();
        }}
      />
      <ReasonSheet
        open={Boolean(disputing)}
        title={disputing?.title || ""}
        prompt={disputing?.prompt || ""}
        submitLabel="Send dispute"
        onClose={() => setDisputing(null)}
        onSubmit={async (reason) => {
          if (!disputing) return;
          await call(disputing.path, { method: "POST", body: JSON.stringify({ action: "dispute", reason }) });
          toast(disputing.done);
          void mine.reload();
        }}
      />
      <ChangeList />
      <ChangeList deleted onChanged={() => void mine.reload()} />
      <DeletedPlaces />
    </Screen>
  );
}

export default withSplit(FinanceScreen, BookDetail, "/book/[id]", "Choose a book to see it here.");
