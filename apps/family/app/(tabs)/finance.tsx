import { ChangeList } from "@/design/FinanceChanges";
import { useEffect, useState } from "react";
import { DocumentsSheet } from "@/design/DocumentsSheet";
import { Pressable, Text, View } from "react-native";
import { router, useLocalSearchParams } from "expo-router";
import { ArrowUpRight, Building2, CircleCheck, HandCoins, History, House, Landmark, LayoutDashboard, Lock, MessageSquareWarning, Plus, Receipt, Scale, Sprout, Wallet } from "lucide-react-native";
import { ActionSheet, Chips, Empty, ErrorNote, BRAND, INK, Meta, PrimaryButton, Row, Rows, Screen, SectionHead, Skeleton, TextField, Sheet, useToast } from "@/design/ui";
import { FormSheet, ReasonSheet } from "@/design/forms";
import { FONT } from "@/design/fonts";
import { clearParams } from "@/lib/usedParams";
import { errorText } from "@/lib/api";
import { formatDate, formatDue, labelFor, statusTone, toDateParam } from "@/lib/format";
import { accessWords, hideAmount, isAmount, money, totals, type Entity, type Mine, type MyClaim, type Due } from "@/lib/finance";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";
import { AskForMoney, RequestList } from "@/design/MoneyRequests";
import { DueList, type PaymentDue } from "@/design/RegularPayments";
import { MyLoans } from "@/design/FamilyLoans";
import { Handovers, MoneyToConfirm } from "@/design/AccountWaiting";
import { useRefocus } from "@/lib/useRefocus";
import { EyeButton, useHiddenAmounts } from "@/design/HiddenAmounts";
import { BookMoneyRows, type BookMoney } from "@/design/MoneyHistory";
import { GroupFilter, groupQuery, MultiPick, PeriodFilter, periodQuery, type PeriodValue } from "@/design/MoneyFilters";
import { Segmented } from "@/design/ui";
import { MoneyField } from "@/design/MoneyField";
import { DateField } from "@/design/DateField";
import { ISO_DATE } from "@/lib/dates";
import { AreaBar, useAreaPage } from "@/design/AreaBar";
import { LocalPages, PagedList } from "@/design/PagedList";
import { usePaged } from "@/lib/usePaged";
import { InvestmentRows } from "@/design/Investments";
import type { InvestmentRow } from "@/lib/investments";
import { useOpenDetail, withSplit } from "@/design/Split";
import BookDetail from "@/app/book/[id]";
import { groupBooks, groupOf, type BookGroup } from "@/lib/bookGroups";

const PAGES = ["overview", "requests", "investments", "history"] as const;
type Page = (typeof PAGES)[number];
const GROUP_ICON = { funds: Landmark, businesses: Building2, properties: House, personal: Wallet } as const;

/** The two totals on the overview (the server counts only what you may see). Money in investments is not in the funds' figure. */
type Totals = {
  funds: {
    books: number; currencies: { currency: string; held: string; owed: string; net: string }[];
    /** A subtotal for each kind of book. Missing from an older server. */
    groups?: { group: BookGroup; label: string; books: number; currencies: { currency: string; held: string }[] }[];
  };
  /** What the family still owes on money it borrowed. Missing from an older server. */
  debts?: { count: number; currencies: { currency: string; owed: string }[] };
  invested: { count: number; hidden_count: number; currencies: { currency: string; principal: string }[] };
};

/** "GHS 4,300.00 · USD 20.00": the main currency first, the others listed, never added together. */
function perCurrency(rows: { currency: string; amount: string }[]): string {
  const shown = rows.filter((r) => Number(r.amount) !== 0);
  return shown.length ? shown.map((r) => money(r.amount, r.currency)).join(" · ") : "None";
}

/** One figure on the position card. */
function Figure({ label, value, note, shown, onPress, hint }: { label: string; value: string; note: string; shown: boolean; onPress?: () => void; hint?: string }) {
  const empty = value === "Nothing" || value === "None";
  return (
    <Pressable onPress={onPress} disabled={!onPress} accessibilityRole={onPress ? "button" : undefined} accessibilityHint={hint}
      style={({ pressed }) => ({ paddingVertical: 12, paddingHorizontal: 16, borderTopWidth: 1, borderTopColor: "#2A2A2A", opacity: pressed ? 0.7 : 1 })}>
      <Text style={{ color: "#C8C8C8", fontFamily: FONT.strong, fontSize: 12 }}>{label}</Text>
      <Text accessibilityLabel={shown || empty ? `${label}: ${value}` : `${label}: hidden`} style={{ color: empty ? "#A3A3A3" : BRAND, fontFamily: FONT.serif, fontSize: 21, marginTop: 2 }}>{shown || empty ? value : hideAmount(value)}</Text>
      <Text style={{ color: "#A3A3A3", fontFamily: FONT.body, fontSize: 12 }}>{note}</Text>
    </Pressable>
  );
}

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
  const oneBookDetail = useApi<{ accounts: { id: string; name: string }[] }>(page === "history" && oneBook ? `/finance/entities/${oneBook}/` : null);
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
  const investments = usePaged<InvestmentRow>(page === "investments" ? "/finance/investments/mine/" : null);
  const hidden = useHiddenAmounts();
  useRefocus(() => {
    void mine.reload();
    void toPay.reload();
    void books.reload();
    void totalsApi.reload();
    void history.reload();
    void investments.reload();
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
  const [target, setTarget] = useState("");
  const [amount, setAmount] = useState("");
  const [spentOn, setSpentOn] = useState(toDateParam(new Date()));
  const [what, setWhat] = useState("");
  const [busy, setBusy] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const targets = (m?.claimable || []).flatMap((c) => c.categories.map((cat) => ({ id: `${c.id}|${cat.id}`, label: `${c.name}: ${cat.name}` })));

  function startClaim() {
    setTarget(targets[0]?.id || "");
    setAmount("");
    setSpentOn(toDateParam(new Date()));
    setWhat("");
    setFormError(null);
    setClaiming(true);
  }

  async function submitClaim() {
    if (!target) return setFormError("Choose the fund and category.");
    if (!isAmount(amount)) return setFormError("Write the amount, e.g. 120 or 120.50.");
    if (!ISO_DATE.test(spentOn)) return setFormError("Write the date spent as day/month/year.");
    if (!what.trim()) return setFormError("Say what it was for.");
    const [entity, category_id] = target.split("|");
    setBusy(true);
    setFormError(null);
    try {
      // Same payload as the console's "Claim an expense".
      await call(`/finance/entities/${entity}/claims/`, { method: "POST", body: JSON.stringify({ entity, category_id, amount: amount.trim(), spent_on: spentOn.trim(), description: what.trim() }) });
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
        accessibilityLabel={`${d.plan}, ${money(d.outstanding, d.currency)} owed.${waitingKeeper ? " You said you paid; waiting for the keeper." : ""} Tap for options.`}
      />
    );
  };

  const dues = toPay.data || [];
  const changed = () => {
    void mine.reload();
    void books.reload();
  };
  const waiting = (m?.requests_to_act?.length || 0) + dues.length + (m?.to_confirm?.length || 0) + (m?.payments_to_send?.length || 0) + (m?.handovers || []).filter((h) => h.can_confirm).length;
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
          action={canAsk || targets.length || canInvest ? { label: "New", icon: Plus, onPress: () => setNewMenu(true) } : undefined}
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
            {oneBook && (oneBookDetail.data?.accounts || []).length > 1 ? (
              <MultiPick label="Accounts" allLabel="All accounts" value={hAccounts} onChange={setHAccounts}
                options={(oneBookDetail.data?.accounts || []).map((a) => ({ id: a.id, label: a.name }))} />
            ) : null}
          </View>
          <PagedList load={history} empty={hMine === "mine" ? "No money has moved to or from you in this period." : "Nothing moved in this period."} emptyIcon={HandCoins}>
            {(rows) => <BookMoneyRows rows={rows} mask={hidden.mask} />}
          </PagedList>
        </>
      ) : page === "investments" ? (
        <>
          <View style={{ flexDirection: "row", alignItems: "center", marginTop: 2, marginBottom: 4 }}>
            <Meta style={{ flex: 1 }}>Yours and the family's</Meta>
            <EyeButton shown={hidden.shown} onToggle={hidden.toggle} />
          </View>
          <PagedList load={investments} emptyIcon={Sprout} empty={canInvest ? "None yet. Tap New to add an investment." : "You're not tagged on any investment."}>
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
            {owedTotal || loanTotal || claimTotal ? (
              <View style={{ marginTop: 16, backgroundColor: INK, borderRadius: 24, borderWidth: 1, borderColor: "#2A2A2A", overflow: "hidden" }}>
                <View style={{ flexDirection: "row", alignItems: "center", justifyContent: "space-between", paddingLeft: 16, paddingRight: 8, paddingVertical: 6 }}>
                  <Text style={{ color: "#F5F5F5", fontFamily: FONT.bold, fontSize: 14 }}>Your position</Text>
                  <EyeButton shown={hidden.shown} onToggle={hidden.toggle} color="#C8C8C8" />
                </View>
                <Figure shown={hidden.shown} label="You owe in contributions" value={owedTotal ? owedTotal.join(" · ") : "Nothing"} note={owed.length ? `${owed.length} ${owed.length === 1 ? "contribution" : "contributions"}${owed.some((d) => d.overdue) ? ", some overdue" : ""}` : "All settled"} />
                <Figure shown={hidden.shown} label="Left on your family loans" value={loanTotal ? loanTotal.join(" · ") : "None"} note={m.loans.length ? `${m.loans.length} ${m.loans.length === 1 ? "loan" : "loans"}` : "No loans"} />
                <Figure shown={hidden.shown} label="Claims in progress" value={claimTotal ? claimTotal.join(" · ") : "None"} note={openClaims.length ? `${openClaims.length} not yet paid` : "Nothing waiting"}
                  onPress={openClaims.length ? () => setPage("requests") : undefined} hint="Opens Requests, where your claims are" />
              </View>
            ) : (
              // Everything settled: one calm line instead of three empty figures.
              <View style={{ marginTop: 16, backgroundColor: INK, borderRadius: 24, borderWidth: 1, borderColor: "#2A2A2A", padding: 16 }}>
                <Text style={{ color: "#F5F5F5", fontFamily: FONT.bold, fontSize: 14 }}>Your position</Text>
                <Text style={{ color: "#F5F5F5", fontFamily: FONT.serif, fontSize: 23, marginTop: 8 }}>All settled</Text>
                <Text style={{ color: "#A3A3A3", fontFamily: FONT.body, fontSize: 13, marginTop: 2 }}>No contributions owed, no loans from funds, no claims waiting.</Text>
              </View>
            )}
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
              <View style={{ marginTop: 16, backgroundColor: INK, borderRadius: 24, borderWidth: 1, borderColor: "#2A2A2A", overflow: "hidden" }}>
                <View style={{ flexDirection: "row", alignItems: "center", justifyContent: "space-between", paddingLeft: 16, paddingRight: 8, paddingVertical: 6 }}>
                  <Text style={{ color: "#F5F5F5", fontFamily: FONT.bold, fontSize: 14 }}>Funds and investments</Text>
                  <EyeButton shown={hidden.shown} onToggle={hidden.toggle} color="#C8C8C8" />
                </View>
                <Figure shown={hidden.shown} label="Total in funds"
                  value={perCurrency(totalsApi.data.funds.currencies.map((c) => ({ currency: c.currency, amount: c.held })))}
                  note={[`Held now in ${totalsApi.data.funds.books} ${totalsApi.data.funds.books === 1 ? "book" : "books"}, listed below`,
                    totalsApi.data.funds.currencies.some((c) => Number(c.owed) !== 0)
                      ? `owed on cards and loans: ${perCurrency(totalsApi.data.funds.currencies.map((c) => ({ currency: c.currency, amount: c.owed })))}` : null,
                  ].filter(Boolean).join(" · ")} />
                {(totalsApi.data.funds.groups || []).length > 1 ? (
                  <View style={{ paddingHorizontal: 16, paddingBottom: 12, gap: 4 }}>
                    {(totalsApi.data.funds.groups || []).map((g) => {
                      const value = perCurrency(g.currencies.map((c) => ({ currency: c.currency, amount: c.held })));
                      return (
                        <View key={g.group} style={{ flexDirection: "row", justifyContent: "space-between", gap: 12 }}>
                          <Text style={{ color: "#A3A3A3", fontFamily: FONT.body, fontSize: 13 }}>{g.label}</Text>
                          <Text style={{ color: "#C8C8C8", fontFamily: FONT.strong, fontSize: 13, flexShrink: 1, textAlign: "right" }}>{value === "None" ? value : hidden.mask(value)}</Text>
                        </View>
                      );
                    })}
                  </View>
                ) : null}
                <Figure shown={hidden.shown} label="Total invested"
                  value={perCurrency(totalsApi.data.invested.currencies.map((c) => ({ currency: c.currency, amount: c.principal })))}
                  note={totalsApi.data.invested.count ? `Money still in ${totalsApi.data.invested.count} ${totalsApi.data.invested.count === 1 ? "investment" : "investments"}, not counted in the funds`
                    : "Nothing invested right now"}
                  onPress={() => setPage("investments")} hint="Opens Investments" />
                {totalsApi.data.debts ? (
                  <Figure shown={hidden.shown} label="Family debt"
                    value={perCurrency(totalsApi.data.debts.currencies.map((c) => ({ currency: c.currency, amount: c.owed })))}
                    note={totalsApi.data.debts.count ? `Still owed on ${totalsApi.data.debts.count} ${totalsApi.data.debts.count === 1 ? "debt" : "debts"}` : "Nothing borrowed right now"}
                    onPress={() => router.push("/family-debt")} hint="Opens Family debt" />
                ) : null}
              </View>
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
            {m.payments_to_send?.length ? (
              <>
                <SectionHead title="Payments to send" aside={m.payments_to_send.length} />
                <Rows>
                  {m.payments_to_send.map((p) => (
                    <Row key={p.id} icon={ArrowUpRight} title={`${money(p.amount, p.currency)} to ${p.payee}`}
                      meta={`${p.fund} · from ${p.from_account} · ${p.description}`}
                      status={{ label: p.status === "initiated" ? "Sent, confirm it arrived" : "Ready to send", tone: "warning" }}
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

            <SectionHead title="Your expense claims" aside={m.claims.length || undefined} action={targets.length ? { label: "Claim", onPress: startClaim } : undefined} />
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
              <Empty icon={Receipt}>{targets.length ? "You haven't claimed anything." : "You haven't claimed anything."}</Empty>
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
          ...(targets.length ? [{ label: "Claim an expense", hint: "Get back money you spent for a fund", onPress: startClaim }] : []),
          ...(canInvest ? [{ label: "Add an investment", hint: "A T-bill, crypto, a business stake or anything else", onPress: () => router.push("/investment/new") }] : []),
        ]}
      />
      <AskForMoney open={asking} funds={m?.requestable || []} onClose={() => setAsking(false)} onDone={() => void mine.reload()} />

      <Sheet open={claiming} title="Claim an expense" onClose={() => setClaiming(false)}>
        <Meta style={{ marginBottom: 12 }}>Nothing is paid until the fund's managers approve.</Meta>
        <Meta style={{ marginBottom: 2 }}>Fund and category</Meta>
        <Chips label="Fund and category" value={target} onChange={setTarget} options={targets} />
        <View style={{ height: 12 }} />
        <MoneyField label="Amount" value={amount} onChangeText={setAmount} error={formError} />
        <DateField label="Date spent" value={spentOn} onChange={setSpentOn} max={toDateParam(new Date())} />
        <TextField label="What was it for?" value={what} onChangeText={setWhat} />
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
    </Screen>
  );
}

export default withSplit(FinanceScreen, BookDetail, "/book/[id]", "Choose a book to see it here.");
