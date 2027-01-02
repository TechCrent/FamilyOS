"use client";

import { PeopleField, usePeopleFilter } from "@/components/ui/PeopleFilter";
import React, { useCallback, useEffect, useState } from "react";
import { API_BASE, apiFetch, authFetch } from "@/lib/api";
import { askConfirm, askForm } from "@/components/ui/ask";
import { ActionMenu, type MenuAction } from "@/components/ui/ActionMenu";
import { Button } from "@/components/ui/Button";
import { MoneyInput } from "@/components/ui/MoneyInput";
import { list, text, type FieldSpec, type FormValues } from "@/components/ui/FormDialog";
import { useMembers } from "@/components/ui/PersonPicker";
import { Status } from "@/components/ui/Status";
import { ConsoleOnlyNote } from "./consoleOnly";
import { type Act, type ConsoleOnly, type Entity, type Who, ctx, fmt, label, send, today } from "./lib";
import { formatDateTime, formatDate, formatMoney, statusTone } from "@/lib/format";
import { DATE_MIN, dateMax } from "@/lib/dates";
import { asPage, withPage, type Page } from "@/lib/paging";
import { Pager, useLocalPages } from "@/components/ui/Pager";
import { Eye, EyeOff } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { PeriodPicker, periodQuery, THIS_MONTH, type Period as PickedPeriod } from "./PeriodPicker";
import { accountChoices } from "@/lib/accountChoices";
import { accountOption, inPlaces, waitsFor, type FundAccount } from "@/lib/fundAccounts";
import { FundAccounts } from "./accounts";
import { BookInvestments } from "./investments";
import { RegularPayments } from "./regular";
import { RecordDocuments } from "@/components/RecordDocuments";
import { SearchSelect } from "@/components/ui/SearchSelect";
import { WhoCanSee } from "@/components/WhoCanSee";
import { askChange, askEdit, ChangesPanel } from "./changes";
import { TabStrip } from "@/components/ui/TabStrip";
import { Part, Split } from "@/components/ui/Split";
import { addEach, usePersonNames } from "@/lib/addMany";
import { isPlaceBook, placeBookView } from "@/lib/placeBooks";
import { marksLine } from "@/lib/moneyMarks";
import { MarkPicker, markField, marksToSend, TxPlaces, usePlacesToMark } from "./marks";
import { askChangeCharge, waitForCharges, chargeField, chargeToSend, ChargeLine, type TxCharge } from "./charges";
import { chargeBody, chargeProblem, encodeCharge, NO_CHARGE } from "@/lib/charges";
import { claimsNote, claimWaitingFor } from "@/lib/claims";
import { disputeLine, type DecisionDispute } from "@/lib/disputes";
import { useAmountsShown } from "@/lib/amountsShown";
import { hideAmount, maskFigures } from "@/lib/moneyPages";
import { useClearInner } from "@/components/ui/ListDetail";
import { useCrumb } from "@/components/ui/Crumbs";
import { CRUMB_LEVEL, INNER_PARAMS } from "@/lib/crumbs";

type Account = FundAccount;
type Category = { id: string; code: string; name: string; kind: string; system: boolean };
type Detail = Entity & {
  accounts: Account[];
  /** With each multi-account whole, when `accounts` lists its places instead. */
  all_accounts?: Account[];
  categories: Category[];
  month: { month: string; income: string; spent: string; net: string; expected_income: string; expected_out: string };
  counts?: Record<string, number>;
  /** Nobody but the console can use this fund yet, and who to offer first. */
  console_only?: ConsoleOnly | null;
};
type Tx = {
  id: string; direction: "in" | "out" | "move"; reference: string; kind: string; kind_label: string; status: string; date: string; amount: string;
  currency: string; description: string; account: string; account_id: string; to_account: string | null; to_amount: string | null; category: string | null;
  counterparty: string; journal: string | null; status_reason: string; workflow: boolean;
  /** Expected money (phase 3): what this person may do with it, and every change made. */
  actions?: { arrive: boolean; edit: boolean; cancel: boolean; withdraw?: boolean; reverse?: boolean; dispute?: boolean; charge?: boolean };
  /** Whose yes it waits for before it counts. */
  waiting_for?: string | null;
  marks?: { target_type: string; target_id: string | null; name: string; amount: string | null }[];
  /** The charge paid with it, or (on the charge's own row) what it belongs to. */
  charge?: TxCharge;
  charge_of?: { id: string; reference: string } | null;
  revisions?: { at: string; by: string | null; action: string; reason: string; changes: Record<string, [unknown, unknown]> }[];
};
type Member = { person_id: string; display_name: string };

/** "PAY-1A2B cancelled.", never "PAY-1A2B: cancel". */
const DONE_WORDS: Record<string, string> = {
  approve: "approved", partial: "approved in part", reject: "rejected", reverse: "reversed", dispute: "disputed", cancel: "cancelled",
  receive: "marked as received", repay: "repayment recorded", write_off: "written off", disburse: "paid out", confirm: "confirmed",
  verify: "verified", send: "sent", release: "released", close: "closed", reopen: "reopened",
};
function doneWords(reference: string, action: string) {
  return `${reference} ${DONE_WORDS[action] || action.replace(/_/g, " ")}.`;
}

const TABS = [
  ["overview", "Overview", "summary"],
  ["transactions", "Transactions", "view"],
  ["budgets", "Budgets", "summary"],
  ["contributions", "Contributions", "view"],
  ["requests", "Money requests", "summary"],
  ["payments", "Payments", "view"],
  ["regular", "Regular payments", "view"],
  ["claims", "Claims", "view"],
  ["loans", "Loans", "view"],
  ["investments", "Investments", "summary"],
  ["reports", "Reports", "summary"],
  ["documents", "Documents", "view"],
  ["settings", "Access & settings", "view"],
] as const;

const GROUPS = [
  { label: "Overview", has: ["overview", "reports"] },
  { label: "Transactions", has: ["transactions"] },
  { label: "Contributions", has: ["contributions"] },
  { label: "Paying out", has: ["payments", "regular", "claims", "requests", "loans"] },
  { label: "Planning", has: ["budgets", "investments"] },
  { label: "Documents", has: ["documents"] },
  { label: "Access & settings", has: ["settings"] },
];

export function EntityWorkspace({ entity, onChanged }: { entity: Entity; onChanged: () => Promise<void> }) {
  const params = useSearchParams();
  const wanted = params.get("record");
  const [tab, setTabOnly] = useState<string>(wanted === "income" || wanted === "expense" ? "transactions" : "overview");
  // Changing the section closes whatever was open inside the old one (an investment).
  const clearInner = useClearInner();
  const setTab = (next: string) => { setTabOnly(next); clearInner(); };
  const [detail, setDetail] = useState<Detail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [version, setVersion] = useState(0);
  const base = `/entities/${entity.id}`;
  // "Money in" / "Money out" from a business or property open this book on its record form. Read once, then taken off the address.
  const router = useRouter();
  const pathname = usePathname();
  const [startKind] = useState<"income" | "expense" | null>(() => {
    const r = params.get("record");
    return r === "income" || r === "expense" ? r : null;
  });
  useEffect(() => {
    if (!params.has("record")) return;
    const query = new URLSearchParams(params.toString());
    query.delete("record");
    const next = query.toString();
    router.replace(next ? `${pathname}?${next}` : pathname, { scroll: false });
  }, [params, pathname, router]);

  // The section joins the trail when it is not Overview, or when something is open inside it.
  useCrumb(CRUMB_LEVEL.tab, TABS.find(([key]) => key === tab)?.[1] as string | undefined, () => setTab("overview"), tab !== "overview" || INNER_PARAMS.some((x) => params.get(x)));
  const load = useCallback(async () => {
    try {
      setDetail(placeBookView(await send<Detail>(`${base}/`, "GET")));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load");
    }
  }, [base]);

  useEffect(() => {
    void Promise.resolve().then(load);
  }, [load]);

  const act: Act = async (fn, done) => {
    setError(null);
    setNotice(null);
    try {
      // An action may return its own message: it is shown up here, which outlives the remount below.
      const said = await fn();
      const text = typeof said === "string" ? said : done;
      if (text) setNotice(text);
      await load();
      setVersion((v) => v + 1);
      await onChanged();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Something went wrong");
      throw err;
    }
  };
  const safeAct: Act = (fn, done) => act(fn, done).catch(() => undefined);

  if (!detail) return error ? <p className="ui-error" role="alert">{error}</p> : <p className="muted" role="status">Loading the workspace</p>;
  const a = detail.access;
  const money = inPlaces(detail);  // where money can be recorded: never a multi-account itself
  const tabs = TABS.filter(([key,, level]) => a[level as "summary" | "view"] && !(detail.personal && (key === "contributions" || key === "claims" || key === "requests")));
  const cur = detail.primary_currency;
  const waiting: Record<string, number> = { payments: detail.counts?.payments_awaiting_approval ?? 0, claims: detail.counts?.claims_to_review ?? 0 };
  const groups = GROUPS.map((g) => ({
    label: g.label,
    inside: tabs.filter(([key]) => g.has.includes(key)).map(([key, name]) => ({ id: key as string, label: name as string, count: waiting[key] ?? 0 })),
  })).filter((g) => g.inside.length);
  const group = groups.find((g) => g.inside.some((x) => x.id === tab)) ?? groups[0];

  return (
    <section className="finance-workspace" aria-label={`${detail.name} workspace`}>
      <header className="ws-head">
        <h2 className="ws-title">{detail.name}</h2>
        <p className="muted">{detail.entity_type_label} · {cur}{detail.purpose ? ` · ${detail.purpose}` : ""}</p>
      </header>
      {a.via_emergency ? <p className="private-note">Emergency access: read-only, and recorded.</p> : null}
      {detail.console_only && !isPlaceBook(detail) ? <ConsoleOnlyNote base={base} name={detail.name} first={detail.console_only.first} act={act} /> : null}
      <TabStrip label="Workspace sections" kind="line" value={group.label} onChange={(id) => setTab(groups.find((g) => g.label === id)!.inside[0].id)}
        tabs={groups.map((g) => ({ id: g.label, label: g.label, count: g.inside.reduce((n, x) => n + x.count, 0) }))} />
      {group.inside.length > 1 ? (
        <div className="ws-inner"><TabStrip label={group.label} value={tab} onChange={setTab} tabs={group.inside} /></div>
      ) : null}
      {error ? <p role="alert" className="notice notice-error">{error}</p> : null}
      {notice ? <p role="status" className="notice notice-done">{notice}</p> : null}
      <div key={version} className="property-module ws-body">
        {tab === "overview" ? <Overview d={detail} act={safeAct} base={base} /> : null}
        {tab === "transactions" ? <Transactions d={money} act={act} safeAct={safeAct} base={base} startKind={a.manage ? startKind : null} /> : null}
        {tab === "budgets" ? <Budgets d={detail} act={safeAct} base={base} /> : null}
        {tab === "contributions" ? <Contributions d={money} act={safeAct} base={base} /> : null}
        {tab === "requests" ? <Requests act={safeAct} base={base} /> : null}
        {tab === "payments" ? <Payments d={money} act={safeAct} base={base} /> : null}
        {tab === "regular" ? <RegularPayments d={money} act={safeAct} base={base} /> : null}
        {tab === "claims" ? <Claims d={money} act={safeAct} base={base} /> : null}
        {tab === "loans" ? <Loans d={money} act={safeAct} base={base} /> : null}
        {tab === "investments" ? <BookInvestments book={money} canManage={a.manage && !a.via_emergency} act={safeAct} base={base} /> : null}
        {tab === "reports" ? <Reports base={base} cur={cur} /> : null}
        {tab === "documents" ? <RecordDocuments recordType="FinancialEntity" recordId={detail.id} heading="Fund documents" /> : null}
        {tab === "settings" ? <Settings d={detail} act={safeAct} base={base} /> : null}
      </div>
      {tab === "overview" || tab === "settings" ? (
        <>
          <ChangesPanel book={detail.id} onChanged={() => void act(async () => undefined)} />
          <ChangesPanel book={detail.id} deleted onChanged={() => void act(async () => undefined)} />
        </>
      ) : null}
      {tab === "settings" && a.manage && !a.via_emergency ? (
        <p className="cluster">
          <Button type="button" size="small" variant="secondary" onClick={() => void askChange("delete", "book", detail.id, detail.name, act)}>Delete this book</Button>
        </p>
      ) : null}
    </section>
  );
}

function useData<T>(path: string, initial: T): [T, () => Promise<void>] {
  const [data, setData] = useState<T>(initial);
  const load = useCallback(async () => {
    try {
      setData(await send<T>(path, "GET"));
    } catch {
      /* the section shows its empty state; the server explains on actions */
    }
  }, [path]);
  useEffect(() => {
    void Promise.resolve().then(load);
  }, [load]);
  return [data, load];
}

/** A form dialog whose submit writes; errors stay in the dialog. On success the workspace refreshes. */
function writeDialog(act: Act, title: string, submitLabel: string, fields: FieldSpec[], sendFn: (v: FormValues) => Promise<unknown>,
  done?: string, opts?: { intro?: string; destructive?: boolean; after?: () => unknown }) {
  void askForm({
    title, submitLabel, fields, intro: opts?.intro, destructive: opts?.destructive,
    onSubmit: async (v) => {
      const said = await sendFn(v);  // it may say what happened itself
      void act(async () => (typeof said === "string" ? said : undefined), done).then(() => opts?.after?.());
    },
  });
}

/** A section heading with its action on the same line. */
function Head({ title, children }: { title: string; children?: React.ReactNode }) {
  return <div className="section-head"><h3>{title}</h3>{children}</div>;
}

const table = { width: "100%", borderCollapse: "collapse" as const, fontSize: 14 };
const num = { textAlign: "right" as const, whiteSpace: "nowrap" as const };

// --- overview -------------------------------------------------------------------------

/** Balances and totals stay hidden until the eye is pressed, and hide again when the page is left (phase 5). */
function EyeToggle({ shown, onToggle }: { shown: boolean; onToggle: () => void }) {
  // The eye shows the state: closed while hidden, open while shown.
  const I = shown ? Eye : EyeOff;
  return (
    <Button type="button" variant="quiet" size="small" onClick={onToggle} aria-pressed={shown}>
      <I size={16} aria-hidden /> {shown ? "Hide balances" : "Show balances"}
    </Button>
  );
}

function Overview({ d, act, base }: { d: Detail; act: Act; base: string }) {
  const m = d.month;
  const [shown, setShown] = useAmountsShown();
  const hide = (v: string) => (shown ? v : hideAmount(v));
  const net = Number(m.net);
  return (
    <div>
      <div className="section-head"><span /><EyeToggle shown={shown} onToggle={() => setShown((v) => !v)} /></div>
      <div className="figures four">
        <Stat label={`Income, ${m.month}`} value={hide(`+${fmt(m.income, d.primary_currency)}`)} tone={shown ? "in" : undefined} />
        <Stat label={`Spent, ${m.month}`} value={hide(`−${fmt(m.spent, d.primary_currency)}`)} tone={shown ? "out" : undefined} />
        <Stat label="Net" value={hide(fmt(m.net, d.primary_currency))} tone={shown && net ? (net > 0 ? "in" : "out") : undefined} />
        <Stat label="Expected in (not counted yet)" value={hide(fmt(m.expected_income, d.primary_currency))} tone={shown ? "expected" : undefined} />
        {Number(m.expected_out) ? <Stat label="Still to pay this month" value={hide(fmt(m.expected_out, d.primary_currency))} tone={shown ? "expected" : undefined} /> : null}
      </div>
      <AreaLink id={d.id} />
      <StartedNow base={base} hide={hide} shown={shown} accounts={d.all_accounts || d.accounts} />
      {d.counts ? (() => {
        const waiting = [
          [d.counts.payments_awaiting_approval, "payment awaiting approval", "payments awaiting approval"],
          [d.counts.payments_to_send, "approved payment not yet sent", "approved payments not yet sent"],
          [d.counts.claims_to_review, "claim to review", "claims to review"],
          [d.counts.loans_to_approve, "loan to approve", "loans to approve"],
          [d.counts.waiting_for_keepers, "record waiting for a keeper to confirm", "records waiting for a keeper to confirm"],
          [d.counts.expected_in, "expected amount to come in", "expected amounts to come in"],
        ].filter(([n]) => Number(n) > 0) as [number, string, string][];
        return waiting.length ? (
          <ul className="waiting-list" aria-label="Waiting">
            {waiting.map(([n, one, many]) => <li key={one}><span className="num">{n}</span> {n === 1 ? one : many}</li>)}
          </ul>
        ) : <p className="muted small">Nothing waiting for a decision.</p>;
      })() : null}
      <FundAccounts d={d} act={act} base={base} shown={shown} hide={hide} />
    </div>
  );
}

type MoneyTone = "in" | "out" | "expected";

type Balance = { currency: string; started_with: string; in: string; out: string; other: string; ended_with: string };

/** A book that keeps the money of a business or property says so, and links to it. */
function AreaLink({ id }: { id: string }) {
  const [a] = useData<{ linked: boolean; kind?: "business" | "property"; id?: string; name?: string } | null>(`/area-money/book/${id}/`, null);
  if (!a?.linked) return null;
  const what = `Money of a ${a.kind}`;
  return (
    <p className="muted">
      {a.id && a.kind ? <>{what}: <Link href={`/command-centre/${a.kind}?id=${a.id}&tab=money`}>{a.name || `Open the ${a.kind}`}</Link></> : `${what}. Its details are not shown to you.`}
    </p>
  );
}

/** Started with + money in - money out + other changes = now, so opening balances show without counting as income. */
function StartedNow({ base, hide, shown, accounts }: { base: string; hide: (v: string) => string; shown: boolean; accounts: Account[] }) {
  const [period, setPeriod] = useState<PickedPeriod>(THIS_MONTH);
  const [picked, setPicked] = useState<string[]>([]);
  const filter = picked.length ? `&accounts=${picked.join(",")}` : "";
  const [s] = useData<{ period: { current: boolean }; balances: Balance[] } | null>(`${base}/summary/?${periodQuery(period)}${filter}`, null);
  if (!s) return null;
  return (
    <>
      <div style={{ marginBottom: 8, display: "grid", gap: 8 }}>
        <PeriodPicker value={period} onChange={setPeriod} />
        {accountChoices(accounts).length > 1 ? (
          <fieldset style={{ border: 0, padding: 0, margin: 0, minWidth: 0 }}>
            <legend className="muted small">Accounts {picked.length ? "" : "(all)"}</legend>
            <div style={{ display: "flex", flexWrap: "wrap", gap: "4px 12px" }}>
              {accountChoices(accounts).map((x) => (
                <label key={x.id} className="small" style={{ display: "inline-flex", gap: 4, alignItems: "center" }}>
                  <input type="checkbox" checked={picked.includes(x.id)} onChange={(e) => setPicked(e.target.checked ? [...picked, x.id] : picked.filter((v) => v !== x.id))} /> {x.label}
                </label>
              ))}
            </div>
          </fieldset>
        ) : null}
      </div>
      {!s.balances?.length ? <p className="muted">No money in this period.</p> : null}
      {(s.balances || []).map((b) => (
        <div className="figures four" key={b.currency}>
          <Stat label="Started with" value={hide(fmt(b.started_with, b.currency))} />
          <Stat label="Money in" value={hide(`+${fmt(b.in, b.currency)}`)} tone={shown ? "in" : undefined} />
          <Stat label="Money out" value={hide(`−${fmt(b.out, b.currency)}`)} tone={shown ? "out" : undefined} />
          {Number(b.other) ? <Stat label="Other changes" value={hide(fmt(b.other, b.currency))} /> : null}
          <Stat label={s.period.current ? "Now" : "Ended with"} value={hide(fmt(b.ended_with, b.currency))} />
        </div>
      ))}
    </>
  );
}

function Stat({ label: l, value, tone }: { label: string; value: string; tone?: MoneyTone }) {
  return (
    <div className="figure">
      <p className="figure-label">{l}</p>
      <p className={`figure-value num${tone ? ` money-${tone}` : ""}`}>{value}</p>
    </div>
  );
}

// --- transactions ----------------------------------------------------------------------

function Transactions({ d, act, safeAct, base, startKind }: { d: Detail; act: Act; safeAct: Act; base: string; startKind?: "income" | "expense" | null }) {
  const [shown, setShown] = useAmountsShown();
  const hide = (v: string) => (shown ? v : hideAmount(v));
  const [status, setStatus] = useState("");
  const [q, setQ] = useState("");
  const [appliedQ, setAppliedQ] = useState("");
  const [exportNote, setExportNote] = useState<string | null>(null);
  useEffect(() => {
    const handle = window.setTimeout(() => setAppliedQ(q), 300);
    return () => window.clearTimeout(handle);
  }, [q]);
  // 10 at a time from the server, with page numbers.
  const [txPage, setTxPage] = useState(1);
  const [inAccount, setInAccount] = useState("");
  const txPath = `${base}/transactions/?status=${status}&q=${encodeURIComponent(appliedQ)}${inAccount ? `&account=${inAccount}` : ""}`;
  const [seenPath, setSeenPath] = useState(txPath);
  if (seenPath !== txPath) {
    setSeenPath(txPath);
    setTxPage(1);
  }
  const [txData, reload] = useData<Page<Tx> | Tx[]>(withPage(txPath, txPage), []);
  const txView = asPage(txData, txPage);
  const txs = txView.results;
  const blank = { kind: (startKind || "expense") as string, account_id: d.accounts[0]?.id ?? "", to_account_id: "", category_id: "", amount: "", to_amount: "", date: today(), description: "", counterparty: "", status: "settled", exchange_rate: "" };
  const [f, setF] = useState(blank);
  const places = usePlacesToMark(base);
  const [markValue, setMarkValue] = useState("");
  const [markError, setMarkError] = useState<string | null>(null);
  const [chargeValue, setChargeValue] = useState(encodeCharge(NO_CHARGE));
  const chargeNow = React.useRef(chargeValue);
  chargeNow.current = chargeValue;
  // Money leaves an account, and is checked against a statement, only by whoever may move it: its keeper, or the managers while it has none.
  const own = d.accounts.filter((x) => x.may_move);
  const [rec, setRec] = useState({ account_id: own[0]?.id ?? "", statement_date: today(), statement_balance: "" });
  const from = d.accounts.find((x) => x.id === f.account_id);
  const to = d.accounts.find((x) => x.id === f.to_account_id);
  const waits = f.status === "expected" ? null : waitsFor(from) || waitsFor(to);
  const cats = d.categories.filter((c) => c.kind === (f.kind === "income" ? "income" : "expense"));

  async function submit(allow_duplicate = false) {
    await waitForCharges(); // a charge still being worked out is waited for (a few seconds at most)
    let marks: ReturnType<typeof marksToSend> = {};
    try {
      marks = f.kind === "transfer" ? {} : marksToSend(markValue, places, f.amount);
      const problem = chargeProblem(chargeNow.current);
      if (problem) throw new Error(problem);
      setMarkError(null);
    } catch (err) {
      setMarkError(err instanceof Error ? err.message : "Check the places.");
      return;
    }
    // Only money going out pays a charge, and only from an account chosen here (never expected money).
    const charge = f.kind === "income" ? {} : chargeBody(chargeNow.current, f.account_id);
    try {
      await act(async () => {
        const tx = await send<Tx>(`${base}/transactions/`, "POST", { ...f, ...marks, ...charge, allow_duplicate });
        return tx.waiting_for ? `Waiting for ${tx.waiting_for} to confirm. It isn't counted until then.` : "Recorded";
      });
      setF({ ...blank, kind: f.kind, account_id: f.account_id });
      setMarkValue("");
      setChargeValue(encodeCharge(NO_CHARGE));
      await reload();
    } catch (err) {
      if ((err as Error & { code?: string }).code === "possible_duplicate" && await askConfirm(`${(err as Error).message}\n\nRecord it anyway?`, "Possible duplicate")) {
        await submit(true);
      }
    }
  }

  // Expected money (phase 3): arrived in full or part, changed or cancelled, always with a reason where it matters.
  function arrive(t: Tx) {
    const incoming = t.direction !== "out";
    writeDialog(safeAct, incoming ? `It arrived: ${t.reference}` : `It happened: ${t.reference}`, "Save", [
      { name: "date", label: "Date", type: "date", required: true, defaultValue: today() },
      ...(incoming ? [
        { name: "amount", label: `How much arrived (${t.currency})`, type: "money" as const, currency: t.currency, required: true, step: 0.01, defaultValue: t.amount },
        { name: "rest", label: "If less arrived, the rest", type: "select" as const, defaultValue: "keep", options: [{ value: "keep", label: "Is still expected" }, { value: "close", label: "Won't come" }] },
        { name: "reason", label: "Why the rest won't come", type: "text" as const, help: "Needed only if the rest won't come." },
      ] : []),
    ], (v) => send(`${base}/transactions/${t.id}/`, "POST", { action: "arrive", date: text(v, "date"), amount: incoming ? text(v, "amount") : undefined,
      rest: text(v, "rest") || "keep", reason: text(v, "reason") }), incoming ? "Marked as arrived" : "Marked as happened", { after: reload });
  }

  function change(t: Tx) {
    writeDialog(safeAct, `Change ${t.reference}`, "Save", [
      { name: "amount", label: `Amount (${t.currency})`, type: "money", currency: t.currency, required: true, step: 0.01, defaultValue: t.amount },
      { name: "date", label: "Expected on", type: "date", required: true, defaultValue: t.date },
      { name: "account", label: "Into which account", type: "select", required: true, defaultValue: t.account_id, options: d.accounts.map(accountOption) },
      { name: "counterparty", label: "From whom", type: "text", defaultValue: t.counterparty },
      { name: "description", label: "What for", type: "text", required: true, defaultValue: t.description },
      { name: "reason", label: "Why it's changing", type: "text", required: true },
    ], (v) => send(`${base}/transactions/${t.id}/`, "POST", { action: "edit", amount: text(v, "amount"), date: text(v, "date"), account_id: text(v, "account"),
      counterparty: text(v, "counterparty"), description: text(v, "description"), reason: text(v, "reason") }), "Changed", { after: reload });
  }

  function txAction(t: Tx, action: string) {
    const needsReason = action === "reverse" || action === "dispute" || action === "cancel";
    if (!needsReason) {
      void safeAct(() => send(`${base}/transactions/${t.id}/`, "POST", { action, reason: "" }), doneWords(t.reference, action)).then(reload);
      return;
    }
    const title = action === "reverse" ? `Reverse ${t.reference}` : action === "cancel" ? `Cancel ${t.reference}` : `Dispute ${t.reference}`;
    const prompt = action === "reverse" ? "Why is it being reversed?" : action === "cancel" ? "Why won't it come?" : "What's wrong with it?";
    writeDialog(safeAct, title, action === "reverse" ? "Reverse" : action === "cancel" ? "Cancel it" : "Dispute", [
      { name: "reason", label: prompt, type: "textarea", required: true },
    ], (v) => send(`${base}/transactions/${t.id}/`, "POST", { action, reason: text(v, "reason") }), doneWords(t.reference, action),
    { destructive: action !== "dispute", intro: action === "reverse" ? "The original stays on record; a reversing entry is added." : undefined, after: reload });
  }

  return (
    <div>
      {d.access.manage && d.accounts.length ? (
        <form className="finance-entry" onSubmit={(e) => { e.preventDefault(); void submit(); }}>
          <strong className="finance-entry-title">Record money in or out</strong>
          <SearchSelect aria-label="Type" value={f.kind} onChange={(e) => setF({ ...f, kind: e.target.value, category_id: "", to_account_id: "",
            account_id: e.target.value === "transfer" && !own.some((x) => x.id === f.account_id) ? own[0]?.id ?? "" : f.account_id, status: e.target.value === "income" ? f.status : "settled" })}>
            <option value="expense">Money out (expense)</option>
            <option value="income">Money in (income)</option>
            {own.length && d.accounts.length > 1 ? <option value="transfer">Move between accounts</option> : null}
          </SearchSelect>
          <SearchSelect aria-label="Account" value={f.account_id} onChange={(e) => setF({ ...f, account_id: e.target.value })}>
            {(f.kind === "transfer" ? own : d.accounts).map((x) => <option key={x.id} value={x.id}>{accountOption(x).label}</option>)}
          </SearchSelect>
          {f.kind === "transfer" ? (
            <SearchSelect aria-label="To account" value={f.to_account_id} onChange={(e) => setF({ ...f, to_account_id: e.target.value })} required>
              <option value="">To…</option>
              {d.accounts.filter((x) => x.id !== f.account_id).map((x) => <option key={x.id} value={x.id}>{accountOption(x).label}</option>)}
            </SearchSelect>
          ) : (
            <SearchSelect aria-label="Category" value={f.category_id} onChange={(e) => setF({ ...f, category_id: e.target.value })} required>
              <option value="">Category…</option>
              {cats.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
            </SearchSelect>
          )}
          <MoneyInput aria-label="Amount" value={f.amount} onChange={(amount) => setF({ ...f, amount })} placeholder={`Amount ${from?.currency ?? ""}`} required style={{ width: 130 }} />
          {to && from && to.currency !== from.currency ? (
            <MoneyInput aria-label="Amount received" value={f.to_amount} onChange={(to_amount) => setF({ ...f, to_amount })} placeholder={`Received ${to.currency}`} required style={{ width: 140 }} />
          ) : null}
          {from && from.currency !== d.primary_currency ? (
            <input aria-label="Exchange rate" inputMode="decimal" value={f.exchange_rate} onChange={(e) => setF({ ...f, exchange_rate: e.target.value })} placeholder={`1 ${from.currency} = ? ${d.primary_currency}`} style={{ width: 150 }} />
          ) : null}
          <input aria-label="Date" type="date" min={DATE_MIN} max={dateMax()} value={f.date} onChange={(e) => setF({ ...f, date: e.target.value })} required />
          <input aria-label="Description" value={f.description} onChange={(e) => setF({ ...f, description: e.target.value })} placeholder="What for?" required style={{ flex: 1, minWidth: 180 }} />
          {f.kind !== "transfer" ? <input aria-label="Counterparty" value={f.counterparty} onChange={(e) => setF({ ...f, counterparty: e.target.value })} placeholder={f.kind === "income" ? "From whom" : "Paid to"} /> : null}
          {f.kind === "income" ? (
            <SearchSelect aria-label="Has it arrived" value={f.status} onChange={(e) => setF({ ...f, status: e.target.value })}>
              <option value="settled">It arrived</option>
              <option value="expected">Expected (not counted until it arrives)</option>
            </SearchSelect>
          ) : null}
          {f.kind !== "transfer" ? <MarkPicker places={places} value={markValue} onChange={setMarkValue} /> : null}
          {f.kind !== "income" ? <ChargeLine value={chargeValue} onChange={setChargeValue} currency={from?.currency}
            where={{ account: f.account_id, to: f.kind === "transfer" ? f.to_account_id : "", amount: f.amount }} /> : null}
          <Button type="submit" size="small">Record</Button>
          {markError ? <span className="ui-error small" role="alert">{markError}</span> : null}
          {waits ? <span className="muted small">Counts once {waits} confirms it.</span> : null}
        </form>
      ) : null}
      {d.access.manage && !d.accounts.length ? <p className="muted">Add an account on the Overview tab first.</p> : null}

      <div className="filters">
        <SearchSelect aria-label="Filter by status" value={status} onChange={(e) => setStatus(e.target.value)}>
          <option value="">All statuses</option>
          {["settled", "expected", "awaiting", "reconciled", "disputed", "reversed", "cancelled"].map((s) => <option key={s} value={s}>{s === "settled" ? "happened" : s === "awaiting" ? "waiting for the keeper" : s}</option>)}
        </SearchSelect>
        {accountChoices(d.all_accounts || d.accounts).length > 1 ? (
          <SearchSelect aria-label="Filter by account" value={inAccount} onChange={(e) => setInAccount(e.target.value)}>
            <option value="">All accounts</option>
            {accountChoices(d.all_accounts || d.accounts).map((a) => <option key={a.id} value={a.id}>{a.label}</option>)}
          </SearchSelect>
        ) : null}
        <input aria-label="Search transactions" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search description, payee or TX-reference" style={{ flex: 1 }} />
        <EyeToggle shown={shown} onToggle={() => setShown((v) => !v)} />
        <Button type="button" variant="quiet" size="small" onClick={() => { void exportCsv(base, d.name).then(setExportNote); }}>Export CSV</Button>
      </div>
      {exportNote ? <p role="alert">{exportNote}</p> : null}
      <table style={{ ...table, marginTop: 8 }}>
        <thead><tr><th style={{ textAlign: "left" }}>Date</th><th style={{ textAlign: "left" }}>What</th><th style={{ textAlign: "left" }}>Status</th><th style={num}>Amount</th><th /></tr></thead>
        <tbody>
          {txs.map((t) => (
            <tr key={t.id} style={{ borderTop: "1px solid var(--line)", opacity: t.status === "reversed" || t.status === "cancelled" ? 0.55 : 1 }}>
              <td style={{ whiteSpace: "nowrap" }}>{formatDate(t.date)}</td>
              <td>
                {t.description} <span className="muted">· {t.kind_label} · {t.account}{t.to_account ? ` → ${t.to_account}` : ""}{t.category ? ` · ${t.category}` : ""}{t.counterparty ? ` · ${t.counterparty}` : ""} · {t.reference}</span>
                {t.status_reason ? <div className="muted">{t.status_reason}</div> : null}
                {t.charge ? <div className="muted small"><span className="money-out">{`+ ${hide(fmt(t.charge.amount, t.currency))} charge`}</span></div> : null}
                {t.charge_of ? <div className="muted small">Charge on {t.charge_of.reference}</div> : null}
                {!t.charge_of && places.length && d.access.manage ? <TxPlaces base={base} tx={t} places={places} onChanged={() => void safeAct(async () => "Places changed.")} /> : !t.charge_of && marksLine(t.marks) ? <div className="muted small">{marksLine(t.marks)}</div> : null}
                {t.revisions?.length ? (
                  <div className="muted small">{t.revisions.map((r) => `${label(r.action)} by ${r.by ?? "the system"} ${formatDate(r.at)}${r.reason ? `: ${r.reason}` : ""}`).join("; ")}</div>
                ) : null}
              </td>
              <td><Status tone={t.status === "awaiting" ? "warning" : statusTone(t.status)}>{t.status === "settled" ? "Happened" : t.status === "awaiting" ? `Waiting for ${t.waiting_for || "the keeper"}` : label(t.status)}</Status></td>
              <td style={num} className={!shown ? undefined : t.status === "expected" || t.status === "awaiting" ? "money-expected" : t.status === "reversed" || t.status === "cancelled" ? undefined : t.direction === "in" ? "money-in" : t.direction === "out" ? "money-out" : undefined}>
                {hide(`${t.direction === "in" ? "+" : t.direction === "out" ? "−" : ""}${fmt(t.amount, t.currency)}`)}{shown && t.to_amount && t.to_amount !== t.amount ? ` → ${fmt(t.to_amount)}` : ""}
                {t.status === "expected" ? <div className="small">Expected</div> : null}
              </td>
              <td style={{ whiteSpace: "nowrap" }}>
                {(d.access.manage || (t.actions && Object.values(t.actions).some(Boolean))) && !t.workflow && (!t.charge_of || t.actions?.charge) ? (
                  <ActionMenu label={`Actions for ${t.reference}`} align="end" actions={[
                    { label: "Change charge", hidden: !t.actions?.charge, onSelect: () => void askChangeCharge(base, t, () => safeAct(async () => "Charge changed.").then(reload), d.accounts.find((x) => x.id === t.account_id)?.provider_id) },
                    ...(t.charge_of ? [] : [
                    { label: t.direction === "out" ? "It happened" : "It arrived", hidden: !t.actions?.arrive, onSelect: () => arrive(t) },
                    { label: "Change it", hidden: !t.actions?.edit, onSelect: () => change(t) },
                    { label: "Resolve", hidden: !d.access.manage || t.status !== "disputed", onSelect: () => txAction(t, "resolve") },
                    { label: "Dispute", hidden: !t.actions?.dispute, onSelect: () => txAction(t, "dispute") },
                    { label: "Cancel it", destructive: true, hidden: !t.actions?.withdraw,
                      onSelect: () => void safeAct(() => send(`${base}/transactions/${t.id}/`, "POST", { action: "cancel" }), `${t.reference} cancelled. It was never counted.`).then(reload) },
                    { label: "Cancel", destructive: true, hidden: !t.actions?.cancel, onSelect: () => txAction(t, "cancel") },
                    { label: "Reverse", destructive: true, hidden: !t.actions?.reverse, onSelect: () => txAction(t, "reverse") },
                    { label: "Correct figures", hidden: !d.access.manage || !["settled", "disputed"].includes(t.status) || !["income", "expense", "transfer", "contribution", "opening_balance"].includes(t.kind),
                      onSelect: () => void askChange("correct", t.kind === "opening_balance" ? "opening_balance" : "transaction", t.id, t.description || t.reference, safeAct) },
                    ]),
                  ]} />
                ) : null}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <Pager page={txView} onChange={setTxPage} label="Transaction pages" />
      {txs.length === 0 ? <p className="muted">No transactions match.</p> : null}

      {own.length ? (
        <form className="finance-entry" onSubmit={(e) => { e.preventDefault(); void safeAct(async () => {
          const r = await send<{ status: string; difference: string }>(`${base}/reconciliations/`, "POST", rec);
          await reload();
          return r.status === "balanced" ? "Balanced: everything up to that date is now marked reconciled." : `Doesn't match: the statement differs from the books by ${r.difference}. Nothing was marked.`;
        }); }}>
          <strong className="finance-entry-title">Reconcile with a statement</strong>
          <SearchSelect aria-label="Account to reconcile" value={rec.account_id} onChange={(e) => setRec({ ...rec, account_id: e.target.value })}>
            {own.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
          </SearchSelect>
          <input aria-label="Statement date" type="date" min={DATE_MIN} max={dateMax()} value={rec.statement_date} onChange={(e) => setRec({ ...rec, statement_date: e.target.value })} />
          <MoneyInput aria-label="Statement balance" value={rec.statement_balance} onChange={(statement_balance) => setRec({ ...rec, statement_balance })} placeholder="Balance on statement" required />
          <Button type="submit" variant="secondary" size="small">Check</Button>
        </form>
      ) : null}
    </div>
  );
}

/** Downloads with the session token (a plain link would carry no credentials). The export is audited. */
async function exportCsv(base: string, name: string) {
  const { familyGroupId } = ctx();
  const res = await authFetch(`${API_BASE}/finance${base}/export/transactions.csv`, {
    headers: { "X-Family-Group-Id": familyGroupId ?? "" },
  });
  if (!res.ok) return "Export failed: you may not have view access.";
  const url = URL.createObjectURL(await res.blob());
  const link = document.createElement("a");
  link.href = url;
  link.download = `${name} transactions.csv`;
  link.click();
  URL.revokeObjectURL(url);
  return null;
}

// --- budgets ----------------------------------------------------------------------------

type Budget = { id: string; name: string; starts_on: string; ends_on: string; version: number; status: string; created_by: string | null; approved_by: string | null };
type BudgetDetail = Budget & { lines: { category_id: string; category: string; amount: string }[]; vs_actual: { rows: { category: string; kind: string; budgeted: string; actual: string; remaining: string; percent_used: number | null; over: boolean }[]; unbudgeted: { category: string; actual: string }[] } };

function Budgets({ d, act, base }: { d: Detail; act: Act; base: string }) {
  const [budgets, reload] = useData<Budget[]>(`${base}/budgets/`, []);
  const [open, setOpen] = useState<string | null>(null);
  const [detail, setDetail] = useState<BudgetDetail | null>(null);
  const year = new Date().getFullYear();

  function draft() {
    writeDialog(act, "Draft a budget", "Save draft", [
      { name: "name", label: "Name", type: "text", required: true, defaultValue: `${year} budget` },
      { name: "starts_on", label: "Starts", type: "date", required: true, defaultValue: `${year}-01-01` },
      { name: "ends_on", label: "Ends", type: "date", required: true, defaultValue: `${year}-12-31` },
      ...d.categories.map((c): FieldSpec => ({ name: `c_${c.id}`, label: `${c.name} (${c.kind})`, type: "money", currency: d.primary_currency, min: 0, step: 0.01 })),
    ], (v) => send(`${base}/budgets/`, "POST", {
      name: text(v, "name"), starts_on: text(v, "starts_on"), ends_on: text(v, "ends_on"),
      lines: d.categories.filter((c) => text(v, `c_${c.id}`)).map((c) => ({ category_id: c.id, amount: text(v, `c_${c.id}`) })),
    }), "Budget drafted, an approver must approve it", { intro: "Fill in only the categories you want to budget. An approver must approve the draft.", after: reload });
  }

  const show = useCallback(async (id: string) => {
    setOpen(id);
    setDetail(await send<BudgetDetail>(`${base}/budgets/${id}/`, "GET"));
  }, [base]);

  function change(b: Budget, action: string) {
    void act(() => send(`${base}/budgets/${b.id}/`, "POST", { action }), `Budget ${action}d`).then(async () => { await reload(); if (open) await show(open); });
  }

  return (
    <div>
      <Head title="Budgets">
        {d.access.manage ? <Button type="button" variant="secondary" size="small" onClick={draft}>Draft a budget</Button> : null}
      </Head>
      {budgets.length ? (
        <ul className="plain-list">
          {budgets.map((b) => {
            const actions: MenuAction[] = [
              { label: "Approve", hidden: !(b.status === "draft" && d.access.approve), onSelect: () => change(b, "activate") },
              { label: "Revise", hidden: !(b.status === "active" && d.access.manage), onSelect: () => change(b, "revise") },
              { label: "Archive", destructive: true, hidden: !(b.status !== "archived" && d.access.manage), onSelect: () => change(b, "archive") },
              { label: "Edit", hidden: !d.access.manage, onSelect: () => void askEdit("budget", b.id, { name: b.name }, act) },
              { label: "Delete", destructive: true, hidden: !d.access.manage, onSelect: () => void askChange("delete", "budget", b.id, b.name, act) },
            ];
            return (
              <li key={b.id} className={open === b.id ? "is-open" : undefined}>
                <button type="button" className="row-link" onClick={() => void show(b.id)} aria-expanded={open === b.id}>
                  <strong>{b.name}</strong> <span className="muted small">v{b.version}</span>
                  <span className="muted small block">{formatDate(b.starts_on)} to {formatDate(b.ends_on)} · drafted by {b.created_by}{b.approved_by ? `, approved by ${b.approved_by}` : ""}</span>
                </button>
                <span className="cluster">
                  <Status tone={statusTone(b.status)}>{label(b.status)}</Status>
                  {actions.some((x) => !x.hidden) ? <ActionMenu label={`Actions for ${b.name}`} actions={actions} /> : null}
                </span>
              </li>
            );
          })}
        </ul>
      ) : <p className="empty-line">No budgets yet.</p>}
      {detail && open === detail.id ? (
        <table style={table}>
          <thead><tr><th style={{ textAlign: "left" }}>Category</th><th style={num}>Budgeted</th><th style={num}>Actual</th><th style={{ width: "30%" }}>Used</th></tr></thead>
          <tbody>
            {detail.vs_actual.rows.map((r) => (
              <tr key={r.category} style={{ borderTop: "1px solid var(--line)" }}>
                <td>{r.category} <span className="muted">{r.kind}</span></td>
                <td style={num}>{fmt(r.budgeted)}</td>
                <td style={num}>{fmt(r.actual)}</td>
                <td>
                  <div style={{ height: 10, background: "var(--surface-2)", borderRadius: 4 }} title={`${r.percent_used ?? 0}% used`}>
                    <div style={{ width: `${Math.min(r.percent_used ?? 0, 100)}%`, height: "100%", borderRadius: 4, background: r.over ? "var(--danger)" : "var(--chart-1)" }} />
                  </div>
                  <span className="muted" style={{ fontSize: 12 }}>{r.percent_used ?? 0}%{r.over ? ", over budget" : ""}</span>
                </td>
              </tr>
            ))}
            {detail.vs_actual.unbudgeted.map((r) => (
              <tr key={r.category}><td>{r.category} <span className="muted">not budgeted</span></td><td style={num}>-</td><td style={num}>{fmt(r.actual)}</td><td /></tr>
            ))}
          </tbody>
        </table>
      ) : null}
    </div>
  );
}

// --- contributions ---------------------------------------------------------------------------

type Plan = { id: string; name: string; amount: string; currency: string; frequency: string; starts_on: string; ends_on: string | null; authority: string; contributors: { id: string; name: string }[] };
type Arrear = { contributor: string; overdue_count: number; outstanding: string; oldest: string };
type DueNotice = { id: string; amount: string; currency: string; paid_on: string; reference: string; note: string; contributor: string; plan: string; due_on: string };
type DueRow = { id: string; contributor: string; due_on: string; amount_due: string; amount_paid: string; outstanding: string; status: string; reason: string; overdue: boolean };

/**
 * The administrator view's person filter inside a fund.
 * Fund rows name people by display name, so the chosen people are matched by name.
 */
function usePersonFilter(): [React.ReactNode, (name: string | null | undefined) => boolean] {
  const [people, setPeople] = usePeopleFilter();
  const { members } = useMembers();
  const names = new Set(people.map((id) => members.find((m) => m.person_id === id)?.display_name).filter(Boolean) as string[]);
  const element = (
    <div className="filters" role="group" aria-label="Filter by person">
      <div className="filters-people">
        <PeopleField label="People" includeDeceased value={people} onChange={setPeople} />
      </div>
    </div>
  );
  return [element, (name) => !people.length || (name ? names.has(name) : false)];
}

function Contributions({ d, act, base }: { d: Detail; act: Act; base: string }) {
  const [data, reload] = useData<{ plans: Plan[]; arrears: Arrear[] }>(`${base}/plans/`, { plans: [], arrears: [] });
  // Payments members say they've made, waiting for a keeper. The server lists only the ones you may decide.
  const [waiting, reloadWaiting] = useData<DueNotice[]>(`${base}/due-notices/`, []);

  function confirmNotice(n: DueNotice) {
    writeDialog(act, `Confirm ${n.contributor}'s payment`, "Confirm and record", [
      { name: "account", label: "Into which account", type: "select", required: true, defaultValue: d.default_account_id || d.accounts[0]?.id,
        options: d.accounts.map(accountOption) },
    ], (v) => send(`/due-notices/${n.id}/`, "POST", { action: "confirm", account_id: text(v, "account") }), "Confirmed and recorded",
    { after: () => { void reload(); void reloadWaiting(); } });
  }

  function declineNotice(n: DueNotice) {
    writeDialog(act, `${n.contributor}'s payment hasn't arrived`, "Tell them", [
      { name: "reason", label: "What you found", type: "textarea", required: true },
    ], (v) => send(`/due-notices/${n.id}/`, "POST", { action: "decline", reason: text(v, "reason") }), "They've been told",
    { after: () => { void reloadWaiting(); }, destructive: true });
  }
  const [open, setOpen] = useState<string | null>(null);
  const [dues, setDues] = useState<DueRow[]>([]);
  const [personFilter, matches] = usePersonFilter();
  const duePages = useLocalPages(dues.filter((x) => matches(x.contributor)));

  const showDues = useCallback(async (id: string) => {
    setOpen(id);
    setDues(await send<DueRow[]>(`${base}/plans/${id}/dues/`, "GET"));
  }, [base]);

  function dueAction(due: DueRow, action: string) {
    const after = async () => { await reload(); if (open) await showDues(open); };
    if (action === "pay") {
      // The due is named by its date, and an older unpaid one is pointed out first.
      const older = dues.filter((x) => x.contributor === due.contributor && x.id !== due.id && x.due_on < due.due_on && x.outstanding !== "0.00" && !["waived", "disputed"].includes(x.status))
        .sort((a, b) => (a.due_on < b.due_on ? -1 : 1))[0];
      writeDialog(act, `Record a payment from ${due.contributor} for the due of ${formatDate(due.due_on)}`, "Record payment", [
        { name: "amount", label: `Amount received (outstanding ${formatMoney(due.outstanding, d.primary_currency)})`, type: "money", currency: d.primary_currency, required: true, min: 0, step: 0.01 },
        { name: "account", label: "Into which account", type: "select", required: true, defaultValue: d.default_account_id || d.accounts[0]?.id, options: d.accounts.map(accountOption) },
      ], async (v) => {
        await send(`/dues/${due.id}/`, "POST", { action, amount: text(v, "amount"), account_id: text(v, "account") });
        const keeper = waitsFor(d.accounts.find((x) => x.id === text(v, "account")));
        return keeper ? `Waiting for ${keeper} to confirm. It isn't counted until then.` : undefined;
      }, `Payment recorded against the due of ${formatDate(due.due_on)}.`,
      { after, intro: older ? `Their due of ${formatDate(older.due_on)} is still unpaid (${formatMoney(older.outstanding, d.primary_currency)}). To pay the oldest first, record it there instead.` : undefined });
    } else {
      writeDialog(act, action === "waive" ? "Waive this due" : "Reinstate this due", action === "waive" ? "Waive" : "Reinstate", [
        { name: "reason", label: action === "waive" ? "Why is this being waived?" : "Reason", type: "textarea", required: true },
      ], (v) => send(`/dues/${due.id}/`, "POST", { action, reason: text(v, "reason") }), "Recorded", { after, destructive: action === "waive" });
    }
  }

  async function newPlan() {
    // Circle people linked to this fund may owe its dues too.
    const linked = await send<{ grants: Grant[] }>(`${base}/grants/`, "GET").then((g) => g.grants, () => [] as Grant[]);
    const circle = linked.filter((g) => g.circle && g.level === "member" && g.person_id).map((g) => ({
      person_id: g.person_id as string, membership_id: "", display_name: `${g.name || g.username} (Circle)`, username: g.username,
      has_account: true, is_deceased: false, status: "active", branch: null,
    }));
    writeDialog(act, "New contribution plan", "Create plan", [
      { name: "name", label: "Plan name", type: "text", required: true, placeholder: "For example, monthly welfare dues" },
      { name: "amount", label: "Amount", type: "money", currency: d.primary_currency, required: true, min: 0, step: 0.01 },
      { name: "frequency", label: "How often", type: "select", required: true, defaultValue: "monthly", options: ["monthly", "quarterly", "annual", "one_time"].map((x) => ({ value: x, label: label(x) })) },
      { name: "starts_on", label: "Starts", type: "date", required: true, defaultValue: today() },
      { name: "authority", label: "Approved by", type: "text", required: true, placeholder: "For example, Family assembly, 1 Nov 2026" },
      { name: "contributor_ids", label: "Who contributes", type: "people", valueKey: "person_id", extra: circle },
    ], (v) => send(`${base}/plans/`, "POST", {
      name: text(v, "name"), amount: text(v, "amount"), frequency: text(v, "frequency"), starts_on: text(v, "starts_on"),
      authority: text(v, "authority"), contributor_ids: list(v, "contributor_ids"),
    }), "Plan created; dues generated", { after: reload });
  }

  return (
    <div>
      {personFilter}
      <Split label="Contributions" kind="pill" param="part">
        <Part label="Waiting for you" count={waiting.length}>
          {waiting.length ? (
            <>
              <h3>Waiting for the keeper</h3>
              <table style={table}><tbody>
                {waiting.filter((n) => matches(n.contributor)).map((n) => (
                  <tr key={n.id}>
                    <td>{n.contributor}<span className="muted small block">{n.plan} · paid {formatDate(n.paid_on)}{n.reference ? ` · ${n.reference}` : ""}</span></td>
                    <td style={num}>{fmt(n.amount, n.currency)}</td>
                    <td><span className="cluster">
                      <Button type="button" size="small" onClick={() => confirmNotice(n)}>It arrived</Button>
                      <Button type="button" size="small" variant="secondary" onClick={() => declineNotice(n)}>It hasn&apos;t arrived</Button>
                    </span></td>
                  </tr>
                ))}
              </tbody></table>
            </>
          ) : <p className="empty-line">Nothing is waiting for you. The keeper of the account a contribution was paid into confirms it.</p>}
        </Part>
        <Part label="Arrears" count={data.arrears.length}>
          {data.arrears.length ? (
            <>
              <h3>Arrears</h3>
              <table style={table}><tbody>
                {data.arrears.filter((r) => matches(r.contributor)).map((r) => <tr key={r.contributor}><td>{r.contributor}</td><td className="muted">{r.overdue_count} overdue since {r.oldest}</td><td style={num}>{fmt(r.outstanding, d.primary_currency)}</td></tr>)}
              </tbody></table>
            </>
          ) : <p className="muted">No one is behind.</p>}
        </Part>
        <Part label="Plans">
          <Head title="Contribution plans">
            {d.access.manage ? <Button type="button" variant="secondary" size="small" onClick={() => void newPlan()}>New plan</Button> : null}
          </Head>
          {data.plans.length ? (
            <ul className="plain-list">
              {data.plans.map((p) => (
                <li key={p.id} className={open === p.id ? "is-open" : undefined}>
                  <button type="button" className="row-link" onClick={() => void showDues(p.id)} aria-expanded={open === p.id}>
                    <strong>{p.name}</strong> <span className="muted small">{fmt(p.amount, p.currency)} {label(p.frequency).toLowerCase()}</span>
                    <span className="muted small block">From {formatDate(p.starts_on)} · {p.contributors.length} {p.contributors.length === 1 ? "contributor" : "contributors"} · Approved by {p.authority}</span>
                  </button>
                  {d.access.manage ? <ActionMenu label={`Actions for ${p.name}`} actions={[
                    { label: "Edit", onSelect: () => void askEdit("plan", p.id, { name: p.name }, act) },
                    { label: "Delete", destructive: true, onSelect: () => void askChange("delete", "plan", p.id, p.name, act) },
                  ]} /> : null}
                </li>
              ))}
            </ul>
          ) : <p className="empty-line">No contribution plans yet.</p>}
          {open ? (
            <>
            <table style={table}>
              <thead><tr><th style={{ textAlign: "left" }}>Who</th><th style={{ textAlign: "left" }}>Due</th><th style={num}>Outstanding</th><th style={{ textAlign: "left" }}>Status</th><th /></tr></thead>
              <tbody>
                {duePages.results.map((x) => (
                  <tr key={x.id} style={{ borderTop: "1px solid var(--line)" }}>
                    <td>{x.contributor}</td><td>{formatDate(x.due_on)}{x.overdue ? " (overdue)" : ""}</td><td style={num}>{fmt(x.outstanding)}</td>
                    <td>{label(x.status)}{x.reason ? <span className="muted"> · {x.reason}</span> : null}</td>
                    <td style={{ whiteSpace: "nowrap" }}>
                      <ActionMenu label={`Actions for ${x.contributor}'s due of ${formatDate(x.due_on)}`} align="end" actions={[
                        { label: "Record a payment", hidden: !(d.access.manage && x.outstanding !== "0.00"), onSelect: () => dueAction(x, "pay") },
                        { label: "Reinstate", hidden: !(d.access.approve && (x.status === "waived" || x.status === "disputed")), onSelect: () => dueAction(x, "reinstate") },
                        { label: "Waive", destructive: true, hidden: !(d.access.approve && x.outstanding !== "0.00"), onSelect: () => dueAction(x, "waive") },
                      ]} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            <Pager page={duePages} onChange={duePages.setPage} />
            </>
          ) : null}
        </Part>
      </Split>
    </div>
  );
}

// --- payments ----------------------------------------------------------------------------------

type Payment = { id: string; reference: string; kind: string; status: string; amount: string; currency: string; from_account: string; from_account_id?: string | null; payee: string; description: string; category: string | null; required_approvals: number; approvals: { approver: string; decision: string; reason: string }[]; prepared_by: string; executed_by: string | null; status_reason: string; prepared_by_me: boolean; actions?: string[]; waits_for_keeper?: boolean; release_from?: { id: string; name: string }[]; to_you?: boolean; to_themselves?: boolean; dispute?: DecisionDispute | null };

function Payments({ d, act, base }: { d: Detail; act: Act; base: string }) {
  const [payments, reload] = useData<Payment[]>(`${base}/payments/`, []);
  const payPages = useLocalPages(payments);
  const places = usePlacesToMark(base);

  function payAction(p: Payment, action: string) {
    const done = `${p.reference}: ${action}`;
    if (action === "reject" || action === "fail" || action === "cancel") {
      writeDialog(act, action === "reject" ? "Reject the payment" : action === "fail" ? "Mark the payment failed" : "Cancel the payment",
        action === "reject" ? "Reject" : action === "fail" ? "Mark failed" : "Cancel payment", [
          { name: "reason", label: action === "reject" ? "Why is it rejected?" : action === "fail" ? "What went wrong?" : "Why cancel it?", type: "textarea", required: true },
        ], (v) => send(`${base}/payments/${p.id}/`, "POST", { action, reason: text(v, "reason") }), done, { destructive: true, after: reload });
    } else if (action === "initiate") {
      writeDialog(act, "Mark the payment sent", "Mark sent", [
        { name: "provider_reference", label: "Bank or mobile-money reference", type: "text", help: "Optional." },
      ], (v) => send(`${base}/payments/${p.id}/`, "POST", { action, provider_reference: text(v, "provider_reference") }), done,
      { intro: "Sent isn't paid. The books change only once it's confirmed as settled.", after: reload });
    } else if (action === "settle" && p.waits_for_keeper) {
      const mine = p.release_from || [];
      writeDialog(act, "Release it", "Release", [
        { name: "account", label: "From which of your accounts", type: "select", required: true, defaultValue: mine.length === 1 ? mine[0].id : "", placeholder: "Choose", options: mine.map((a) => ({ value: a.id, label: a.name })) },
        { name: "date", label: "Date", type: "date", required: true, defaultValue: today() },
        chargeField({ account: (v) => text(v, "account"), amount: () => p.amount, currency: p.currency }),
      ], (v) => send(`${base}/payments/${p.id}/`, "POST", { action, account_id: text(v, "account"), date: text(v, "date"), ...chargeToSend(v, text(v, "account")) }), done,
      { intro: `${fmt(p.amount, p.currency)} to ${p.payee}. The money leaves that account now.`, after: reload });
    } else if (action === "settle" && p.from_account_id) {
      // The payment's own account: the charge may be added as it is confirmed. Without its id it stays one tap, with no charge.
      const from = { id: p.from_account_id };
      writeDialog(act, "Confirm paid", "Confirm paid", [
        chargeField({ account: () => from.id, amount: () => p.amount, currency: p.currency }),
      ], (v) => send(`${base}/payments/${p.id}/`, "POST", { action, ...chargeToSend(v, from.id) }), done,
      { intro: `${fmt(p.amount, p.currency)} to ${p.payee} was paid from ${p.from_account}.`, after: reload });
    } else {
      void act(() => send(`${base}/payments/${p.id}/`, "POST", { action }), done).then(reload);
    }
  }

  function prepare() {
    writeDialog(act, "Prepare a payment", "Prepare", [
      { name: "kind", label: "Kind", type: "select", required: true, defaultValue: "vendor", options: [
        { value: "vendor", label: "Bill or supplier" }, { value: "distribution", label: "Distribution to a beneficiary" },
        { value: "assistance", label: "Welfare assistance" }, { value: "other", label: "Other" },
      ] },
      { name: "amount", label: "Amount", type: "money", currency: d.primary_currency, required: true, min: 0, step: 0.01 },
      { name: "from_account_id", label: "Pay from", type: "select", required: true, defaultValue: d.accounts[0]?.id ?? "", options: d.accounts.map(accountOption) },
      { name: "payee", label: "Pay to", type: "text", required: true },
      { name: "category_id", label: "Category", type: "select", required: true, placeholder: "Choose", options: d.categories.filter((c) => c.kind === "expense").map((c) => ({ value: c.id, label: c.name })) },
      { name: "description", label: "What for?", type: "text", required: true },
      ...markField(places),
    ], (v) => send(`${base}/payments/`, "POST", {
      kind: text(v, "kind"), amount: text(v, "amount"), from_account_id: text(v, "from_account_id"), payee: text(v, "payee"),
      description: text(v, "description"), category_id: text(v, "category_id"), ...marksToSend(v.marks, places, text(v, "amount")),
    }), "Payment prepared, waiting for approval", { intro: "Someone other than you approves and sends it.", after: reload });
  }

  return (
    <div>
      <Head title="Payments">
        {d.access.manage && d.accounts.length ? <Button type="button" variant="secondary" size="small" onClick={prepare}>Prepare a payment</Button> : null}
      </Head>
      <p className="muted small">
        Whoever prepares a payment can&apos;t approve it. The keeper of the account that pays sends it, and any keeper can release an approved claim. One approval is enough, and the other approvers are told.
        &quot;Sent&quot; isn&apos;t &quot;paid&quot;: the books change only when it&apos;s confirmed as settled.
      </p>
      <table style={table}>
        <tbody>
          {payPages.results.map((p) => {
            const approved = p.approvals.filter((x) => x.decision === "approved").length;
            return (
              <tr key={p.id} style={{ borderTop: "1px solid var(--line)" }}>
                <td>
                  <strong>{fmt(p.amount, p.currency)}</strong> to {p.payee} · {p.description}
                  <div className="muted">{p.reference} · {label(p.kind)}{p.waits_for_keeper ? "" : ` · from ${p.from_account}`}{p.to_themselves ? " · paid to themselves" : ""} · prepared by {p.prepared_by}{p.executed_by ? ` · sent by ${p.executed_by}` : ""} · approvals {approved}/{p.required_approvals}{p.approvals.length ? ` (${p.approvals.map((x) => `${x.approver} ${x.decision}`).join(", ")})` : ""}{p.status_reason ? ` · ${p.status_reason}` : ""}{disputeLine(p.dispute) ? ` · ${disputeLine(p.dispute)}` : ""}</div>
                </td>
                <td>{p.waits_for_keeper ? <Status tone="warning">Waiting for a keeper to release</Status> : <Status tone={statusTone(p.status)}>{label(p.status)}</Status>}</td>
                <td style={{ whiteSpace: "nowrap" }}>
                  {(() => {
                    // The server says what this person may do (the same checks it enforces), so a button is never offered in vain.
                    const may = (a: string) => (p.actions || []).includes(a);
                    const actions: MenuAction[] = [
                      { label: "Approve", hidden: !may("approve"), onSelect: () => payAction(p, "approve") },
                      { label: "Mark sent", hidden: !may("initiate") || p.waits_for_keeper, onSelect: () => payAction(p, "initiate") },
                      { label: p.waits_for_keeper ? "Release it" : "Confirm paid", hidden: !may("settle"), onSelect: () => payAction(p, "settle") },
                      { label: "Mark failed", destructive: true, hidden: !may("fail"), onSelect: () => payAction(p, "fail") },
                      { label: "Reject", destructive: true, hidden: !may("reject"), onSelect: () => payAction(p, "reject") },
                      { label: "Cancel", destructive: true, hidden: !may("cancel"), onSelect: () => payAction(p, "cancel") },
                    ];
                    return actions.some((x) => !x.hidden) ? <ActionMenu label={`Actions for ${p.reference}`} align="end" actions={actions} /> : null;
                  })()}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
      <Pager page={payPages} onChange={payPages.setPage} />
      {payments.length === 0 ? <p className="muted">No payments.</p> : null}
    </div>
  );
}

// --- claims ------------------------------------------------------------------------------------

type ClaimRow = { id: string; reference: string; claimant: string; claimant_name?: string; category: string; amount: string; currency: string; spent_on: string; description: string; status: string; approved_amount: string | null; decision_reason: string; possible_duplicate_of: string | null; payment_status: string | null; dispute?: DecisionDispute | null };

function Claims({ d, act, base }: { d: Detail; act: Act; base: string }) {
  const [claims, reload] = useData<ClaimRow[]>(`${base}/claims/`, []);
  const [personFilter, matches] = usePersonFilter();
  const claimPages = useLocalPages(claims.filter((c) => matches(c.claimant)));

  function review(c: ClaimRow, action: string) {
    const done = doneWords(c.reference, action);
    if (action === "approve") {
      void act(() => send(`/claims/${c.id}/`, "POST", { action }), done).then(reload);
    } else if (action === "partial") {
      writeDialog(act, "Approve part of the claim", "Approve part", [
        { name: "approved_amount", label: `How much of ${formatMoney(c.amount, c.currency)} is approved?`, type: "money", currency: c.currency, required: true, min: 0, step: 0.01 },
        { name: "reason", label: "Why only part?", type: "textarea", required: true },
      ], (v) => send(`/claims/${c.id}/`, "POST", { action, approved_amount: text(v, "approved_amount"), reason: text(v, "reason") }), done, { after: reload });
    } else {
      writeDialog(act, "Reject the claim", "Reject", [
        { name: "reason", label: "Why is it rejected?", type: "textarea", required: true },
      ], (v) => send(`/claims/${c.id}/`, "POST", { action, reason: text(v, "reason") }), done, { destructive: true, after: reload });
    }
  }

  return (
    <div>
      {personFilter}
      <p className="muted">{claimsNote(d.access.approve, d.approvers ?? [])}</p>
      <table style={table}>
        <tbody>
          {claimPages.results.map((c) => (
            <tr key={c.id} style={{ borderTop: "1px solid var(--line)" }}>
              <td>
                <strong>{fmt(c.amount, c.currency)}</strong> · {c.claimant_name || c.claimant} · {c.description}
                <div className="muted">{c.reference} · {c.category} · spent {c.spent_on}{c.approved_amount ? ` · approved ${fmt(c.approved_amount)}` : ""}{c.payment_status === "approved" ? " · waiting for a keeper to release" : c.payment_status ? ` · payment ${label(c.payment_status)}` : ""}{c.decision_reason ? ` · ${c.decision_reason}` : ""}{disputeLine(c.dispute) ? ` · ${disputeLine(c.dispute)}` : ""}</div>
                {c.possible_duplicate_of ? <div><Status tone="danger">Possible duplicate of {c.possible_duplicate_of}</Status></div> : null}
              </td>
              <td>
                <Status tone={statusTone(c.status)}>{label(c.status)}</Status>
                {claimWaitingFor(c, d.approvers ?? []) ? <div className="muted small">{claimWaitingFor(c, d.approvers ?? [])}</div> : null}
              </td>
              <td style={{ whiteSpace: "nowrap" }}>
                {d.access.approve && (c.status === "submitted" || c.status === "disputed") ? (
                  <ActionMenu label={`Review ${c.reference}`} align="end" actions={[
                    { label: "Approve", hidden: c.status !== "submitted", onSelect: () => review(c, "approve") },
                    { label: "Approve part", hidden: c.status !== "submitted", onSelect: () => review(c, "partial") },
                    { label: "Reject", destructive: true, onSelect: () => review(c, "reject") },
                  ]} />
                ) : null}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <Pager page={claimPages} onChange={claimPages.setPage} />
      {claims.length === 0 ? <p className="muted">No claims.</p> : null}
    </div>
  );
}

// --- loans ---------------------------------------------------------------------------------------

type RepaymentReport = { id: string; amount: string; paid_on: string; note: string; status: string; status_label: string; decided_by: string | null; reason: string };
type LoanRow = {
  id: string; reference: string; direction: string; counterparty: string; principal: string; currency: string; annual_interest_rate: string;
  term_months: number | null; status: string; outstanding: string; verified: boolean; purpose: string; status_reason: string;
  /** Family loans (phase 4): from a money request, with an optional pay-back date. */
  repay_by?: string | null; from_request?: boolean; overdue?: boolean; reports?: RepaymentReport[];
  actions?: { repay: boolean; write_off: boolean; report: boolean } | null;
  schedule?: { instalment: string; arrears: string; rows: { n: number; due_on: string; payment: string; principal: string; interest: string; balance_after: string }[] } };

function Loans({ d, act, base }: { d: Detail; act: Act; base: string }) {
  const [loans, reload] = useData<LoanRow[]>(`${base}/loans/`, []);
  const [members, setMembers] = useState<Member[]>([]);
  const [open, setOpen] = useState<LoanRow | null>(null);
  const [personFilter, matches] = usePersonFilter();
  const loanPages = useLocalPages(loans.filter((l) => matches(l.counterparty)));

  useEffect(() => {
    if (d.access.manage) void apiFetch<Member[]>("/families/members/", ctx()).then(setMembers).catch(() => setMembers([]));
  }, [d.access.manage]);

  async function show(id: string) {
    setOpen(await send<LoanRow>(`${base}/loans/${id}/`, "GET"));
  }

  function loanAction(l: LoanRow, action: string) {
    const base_body = { action };
    // Which account: money coming in goes to one the person may record in, when they have any.
    const inCurrency = d.accounts.filter((x) => x.currency === l.currency);
    const own = inCurrency.filter((x) => x.may_move);
    const accountField = (rows: Account[], name: string): FieldSpec => ({ name: "account", label: name, type: "select", required: true, defaultValue: rows[0]?.id, options: rows.map(accountOption) });
    const done = doneWords(l.reference, action);
    const after = async () => { await reload(); await show(l.id); };
    if (action === "repay") {
      writeDialog(act, `Record a repayment on ${l.reference}`, "Record repayment", [
        { name: "amount", label: "Repayment amount", type: "money", currency: l.currency, required: true, min: 0, step: 0.01, help: "Interest due is taken first." },
        accountField(own.length ? own : inCurrency, l.direction === "lent" ? "Into which account" : "Paid from"),
        // Paying a loan back is money out; money coming in pays no charge.
        ...(l.direction === "lent" ? [] : [chargeField({ account: (v) => text(v, "account"), amount: (v) => text(v, "amount"), currency: l.currency })]),
      ], (v) => send(`${base}/loans/${l.id}/`, "POST", { ...base_body, amount: text(v, "amount"), account_id: text(v, "account"),
        ...(l.direction === "lent" ? {} : chargeToSend(v, text(v, "account"))) }), done, { after });
    } else if (action === "disburse" || action === "receive") {
      writeDialog(act, action === "disburse" ? "Prepare the payout" : "The money was received", action === "disburse" ? "Prepare payout" : "Record it", [
        action === "disburse" ? accountField(inCurrency, "Pay from") : accountField(own.length ? own : inCurrency, "Into which account"),
        ...(action === "disburse" ? [chargeField({ account: (v) => text(v, "account"), amount: () => l.principal, currency: l.currency })] : []),
      ], (v) => send(`${base}/loans/${l.id}/`, "POST", { ...base_body, account_id: text(v, "account"), ...(action === "disburse" ? chargeToSend(v, text(v, "account")) : {}) }), done, { after });
    } else if (action === "reject" || action === "write_off") {
      writeDialog(act, action === "reject" ? "Reject the loan" : "Write off the loan", action === "reject" ? "Reject" : "Write off", [
        { name: "reason", label: "Reason", type: "textarea", required: true },
      ], (v) => send(`${base}/loans/${l.id}/`, "POST", { ...base_body, reason: text(v, "reason") }), done, { destructive: true, after });
    } else {
      void act(() => send(`${base}/loans/${l.id}/`, "POST", base_body), done).then(after);
    }
  }

  function record() {
    writeDialog(act, "Record a loan", "Record loan", [
      // A fund lends to members only through money requests ("I'll pay it back"); here it records its own borrowing.
      { name: "direction", label: "Direction", type: "select", required: true, defaultValue: d.personal ? "lent" : "borrowed",
        options: d.personal ? [{ value: "lent", label: `${d.name} lends` }, { value: "borrowed", label: `${d.name} borrows` }] : [{ value: "borrowed", label: `${d.name} borrows` }] },
      { name: "counterparty_person_id", label: "Family member", type: "select", placeholder: "Not a family member", options: members.map((m) => ({ value: m.person_id, label: m.display_name })) },
      { name: "counterparty", label: "Other party", type: "text", help: "Filled from the family member if you chose one." },
      { name: "principal", label: "Amount", type: "money", currency: d.primary_currency, required: true, min: 0, step: 0.01 },
      { name: "annual_interest_rate", label: "Yearly interest (%)", type: "number", required: true, defaultValue: "0", min: 0, step: 0.01 },
      { name: "term_months", label: "Term in months", type: "number", required: true, defaultValue: "12", min: 1, step: 1 },
      { name: "first_due_on", label: "First repayment", type: "date", required: true, defaultValue: today() },
      { name: "purpose", label: "Purpose", type: "text" },
      { name: "verified", label: "A signed agreement exists", type: "checkbox" },
    ], (v) => {
      const person = members.find((m) => m.person_id === text(v, "counterparty_person_id"));
      const counterparty = text(v, "counterparty") || person?.display_name || "";
      if (!counterparty) throw new Error("Say who the other party is.");
      return send(`${base}/loans/`, "POST", {
        direction: text(v, "direction"), counterparty, counterparty_person_id: text(v, "counterparty_person_id"), principal: text(v, "principal"),
        annual_interest_rate: text(v, "annual_interest_rate"), term_months: text(v, "term_months"), first_due_on: text(v, "first_due_on"),
        purpose: text(v, "purpose"), verified: v.verified === true,
      });
    }, "Loan recorded", { after: reload });
  }

  return (
    <div>
      {personFilter}
      <Head title="Loans">
        {d.access.manage ? <Button type="button" variant="secondary" size="small" onClick={record}>{d.personal ? "Record a loan" : "Record borrowing"}</Button> : null}
      </Head>
      {!d.personal ? (
        <p className="muted small">
          Members borrow from the fund by asking for money with &quot;I&apos;ll pay it back&quot;. The account&apos;s keeper records repayments (or confirms what the
          borrower reports); an approver can forgive what&apos;s left.
        </p>
      ) : null}
      {!d.personal ? <p className="muted small">Money the family has borrowed has its own page in Finance, Family debt, with totals, repayments and reminders.</p> : null}
      <table style={table}>
        <tbody>
          {loanPages.results.map((l) => (
            <tr key={l.id} style={{ borderTop: "1px solid var(--line)" }}>
              <td>
                <strong>{l.direction === "lent" ? "Lent to" : "Borrowed from"} {l.counterparty}</strong> <span className="muted small">{l.reference}</span>{" "}
                <span className="block">{l.term_months ? `${fmt(l.principal, l.currency)} at ${l.annual_interest_rate}% over ${l.term_months} months`
                  : `${fmt(l.principal, l.currency)}${l.from_request ? " from a money request" : ""}${l.repay_by ? ` · ${l.overdue ? "was due" : "pay back by"} ${formatDate(l.repay_by)}` : " · no pay-back date"}`}</span>
                {l.reports?.length ? <div className="muted small">{l.reports.map((r) => `${fmt(r.amount, l.currency)} reported paid ${formatDate(r.paid_on)}: ${r.status_label}${r.reason ? ` (${r.reason})` : ""}`).join("; ")}</div> : null}
                <div className="muted">{l.direction === "borrowed" && (l.status === "approved" || l.status === "application")
                  ? "Not received yet" /* nothing is owed until the money arrives */
                  : `Outstanding ${fmt(l.outstanding, l.currency)}`} · {l.verified ? "verified by agreement" : "recorded, not verified"}{l.purpose ? ` · ${l.purpose}` : ""}{l.status_reason ? ` · ${l.status_reason}` : ""}</div>
              </td>
              <td><Status tone={statusTone(l.status)}>{label(l.status)}</Status></td>
              <td style={{ whiteSpace: "nowrap" }}>
                {(() => {
                  const actions: MenuAction[] = [
                    { label: "Show schedule", hidden: !l.term_months, onSelect: () => void show(l.id) },
                    ...(l.reports || []).filter((r) => r.status === "reported").flatMap((r): MenuAction[] => [
                      { label: `Confirm ${fmt(r.amount, l.currency)} paid ${formatDate(r.paid_on)}`, hidden: !l.actions?.repay, onSelect: () => writeDialog(act, "Confirm the repayment", "Confirm", [
                        { name: "account", label: "Into which account", type: "select", required: true, defaultValue: d.accounts.find((x) => x.currency === l.currency)?.id,
                          options: d.accounts.filter((x) => x.currency === l.currency).map((x) => ({ value: x.id, label: x.name })) },
                      ], (v) => send(`/repayments/${r.id}/`, "POST", { action: "confirm", account_id: text(v, "account") }), "Repayment confirmed", { after: reload }) },
                      { label: `It didn't come in (${fmt(r.amount, l.currency)})`, destructive: true, hidden: !l.actions?.repay, onSelect: () => writeDialog(act, "Not confirmed", "Save", [
                        { name: "reason", label: "Why isn't it confirmed? The borrower is told.", type: "textarea", required: true },
                      ], (v) => send(`/repayments/${r.id}/`, "POST", { action: "decline", reason: text(v, "reason") }), "Not confirmed", { destructive: true, after: reload }) },
                    ]),
                    { label: "Approve", hidden: !(l.status === "application" && d.access.approve), onSelect: () => loanAction(l, "approve") },
                    { label: l.direction === "lent" ? "Prepare payout" : "Money received", hidden: !(l.status === "approved" && d.access.manage), onSelect: () => loanAction(l, l.direction === "lent" ? "disburse" : "receive") },
                    { label: "Record a repayment", hidden: !(l.actions ? l.actions.repay : l.status === "active" && d.access.manage), onSelect: () => loanAction(l, "repay") },
                    { label: "Reject", destructive: true, hidden: !(l.status === "application" && d.access.approve), onSelect: () => loanAction(l, "reject") },
                    { label: "Forgive or write off", destructive: true, hidden: !(l.actions ? l.actions.write_off : l.status === "active" && l.direction === "lent" && d.access.approve), onSelect: () => loanAction(l, "write_off") },
                  ];
                  return <ActionMenu label={`Actions for ${l.reference}`} align="end" actions={actions} />;
                })()}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <Pager page={loanPages} onChange={loanPages.setPage} />
      {loans.length === 0 ? <p className="muted">No loans.</p> : null}
      {open?.schedule ? (
        <details open style={{ marginTop: 8 }}>
          <summary>{open.reference} schedule · {fmt(open.schedule.instalment, open.currency)} a month{Number(open.schedule.arrears) > 0 ? ` · behind by ${fmt(open.schedule.arrears, open.currency)}` : ""}</summary>
          <table style={table}>
            <thead><tr><th>#</th><th>Due</th><th style={num}>Payment</th><th style={num}>Principal</th><th style={num}>Interest</th><th style={num}>Left after</th></tr></thead>
            <tbody>{open.schedule.rows.map((r) => <tr key={r.n}><td>{r.n}</td><td>{formatDate(r.due_on)}</td><td style={num}>{fmt(r.payment)}</td><td style={num}>{fmt(r.principal)}</td><td style={num}>{fmt(r.interest)}</td><td style={num}>{fmt(r.balance_after)}</td></tr>)}</tbody>
          </table>
        </details>
      ) : null}
    </div>
  );
}

// --- reports -------------------------------------------------------------------------------------

type Line = { code: string; name: string; amount?: string; debit?: string; credit?: string };

function Reports({ base, cur }: { base: string; cur: string }) {
  const [kind, setKind] = useState("income-statement");
  const [from, setFrom] = useState(today().slice(0, 8) + "01");
  const [to, setTo] = useState(today());
  // Each result remembers which report it is, so switching reports never
  // renders one report's data with another's layout.
  const [result, setResult] = useState<{ kind: string; data: Record<string, unknown> } | null>(null);
  const [error, setError] = useState<string | null>(null);

  const run = useCallback(async () => {
    setError(null);
    try {
      const qs = kind === "income-statement" ? `?from=${from}&to=${to}` : `?as_of=${to}`;
      setResult({ kind, data: await send<Record<string, unknown>>(`${base}/reports/${kind}/${qs}`, "GET") });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not run the report");
    }
  }, [base, kind, from, to]);

  useEffect(() => {
    void Promise.resolve().then(run);
  }, [run]);

  const data = result?.data ?? null;
  const shown = result?.kind;
  const section = (title: string, rows: Line[] | undefined, total?: unknown) => (
    <>
      <tr><th colSpan={2} style={{ textAlign: "left", paddingTop: 10 }}>{title}</th></tr>
      {(rows ?? []).map((r) => <tr key={r.code + r.name}><td>{r.name}</td><td style={num}>{fmt(r.amount)}</td></tr>)}
      {total !== undefined ? <tr style={{ borderTop: "1px solid var(--line)" }}><td><strong>Total {title.toLowerCase()}</strong></td><td style={num}><strong>{fmt(total as string)}</strong></td></tr> : null}
    </>
  );

  return (
    <div>
      <div className="filters">
        <SearchSelect aria-label="Report" value={kind} onChange={(e) => setKind(e.target.value)}>
          <option value="income-statement">Income and spending</option>
          <option value="balance-sheet">What&apos;s owned and owed (balance sheet)</option>
          <option value="trial-balance">Trial balance</option>
        </SearchSelect>
        {kind === "income-statement" ? <input aria-label="From" type="date" min={DATE_MIN} max={dateMax()} value={from} onChange={(e) => setFrom(e.target.value)} /> : null}
        <input aria-label={kind === "income-statement" ? "To" : "As of"} type="date" min={DATE_MIN} max={dateMax()} value={to} onChange={(e) => setTo(e.target.value)} />
        <span className="muted">All figures in {cur}, settled transactions only. Re-running for a past date gives the same answer.</span>
      </div>
      {error ? <p role="alert" style={{ color: "var(--danger)" }}>{error}</p> : null}
      {data ? (
        <table style={{ ...table, maxWidth: 640 }}>
          <tbody>
            {shown === "income-statement" ? (
              <>
                {section("Income", data.income as Line[], data.total_income)}
                {section("Spending", data.expenses as Line[], data.total_expenses)}
                <tr><td><strong>Surplus (deficit)</strong></td><td style={num}><strong>{fmt(data.surplus as string)}</strong></td></tr>
              </>
            ) : shown === "balance-sheet" ? (
              <>
                {section("Assets", data.assets as Line[], data.total_assets)}
                {section("Liabilities", data.liabilities as Line[], data.total_liabilities)}
                {section("Equity", data.equity as Line[], data.total_equity)}
                <tr><td><strong>Net worth</strong></td><td style={num}><strong>{fmt(data.net_worth as string)}</strong></td></tr>
              </>
            ) : (
              <>
                <tr><th style={{ textAlign: "left" }}>Account</th><th style={num}>Debit / Credit</th></tr>
                {((data.rows as Line[] | undefined) ?? []).map((r) => <tr key={r.code}><td>{r.code} {r.name}</td><td style={num}>{Number(r.debit) ? fmt(r.debit) : `(${fmt(r.credit)})`}</td></tr>)}
                <tr><td><strong>{data.balanced ? "Balanced" : "NOT BALANCED"}</strong></td><td style={num}>{fmt(data.total_debit as string)} / {fmt(data.total_credit as string)}</td></tr>
              </>
            )}
          </tbody>
        </table>
      ) : null}
    </div>
  );
}

// --- money requests ---------------------------------------

type MoneyRequest = {
  id: string; reference: string; status: string; status_label: string; amount: string | null; currency: string; description: string;
  needed_by: string | null; requester: Who | null; from_account: { id: string; name: string } | null; account_change_reason: string;
  released_early: boolean; self_requested: boolean; waiting_acknowledgement: boolean; released_by: string | null; released_on: string | null;
  acknowledged_by: string | null; reason: string; concern: string; created_at: string;
  decisions: { by: string | null; decision: string; reason: string; at: string }[];
  actions: Record<"approve" | "reject" | "release" | "decline" | "change_account" | "cancel" | "acknowledge" | "concern", boolean>;
  dispute?: DecisionDispute | null;
};

const REQUEST_TONE: Record<string, "success" | "warning" | "danger" | "neutral" | "info"> = {
  requested: "warning", approved: "info", released: "success", acknowledged: "success",
  not_released: "neutral", rejected: "danger", cancelled: "neutral", disputed: "danger",
};

/** Open accounts in the request's currency that may pay it: a multi-account (its place is chosen at release) and each of its open places. */
function payFromOptions(accounts: Account[], currency: string, current?: string): { value: string; label: string }[] {
  return accounts.filter((x) => x.status === "active" && x.currency === currency).flatMap((x) => (x.account_type === "multi"
    ? [{ id: x.id, label: `${x.name} (you choose the place when you release it)` }, ...(x.places || []).filter((p) => p.status === "active").map((p) => ({ id: p.id, label: `${x.name}, ${p.name}` }))]
    : [{ id: x.id, label: x.name }])).filter((o) => o.id !== current).map((o) => ({ value: o.id, label: o.label }));
}

/** Members ask; any one approver decides; the account's keeper releases, or releases early and an approver acknowledges. */
function Requests({ act, base }: { act: Act; base: string }) {
  const [rows, reload] = useData<MoneyRequest[]>(`${base}/requests/`, []);
  const requestPages = useLocalPages(rows);
  const [detail] = useData<{ accounts: Account[] } | null>(`${base}/`, null);
  const accounts = detail?.accounts || [];
  const go = (r: MoneyRequest, body: Record<string, unknown>, done: string) => act(() => send(`/requests/${r.id}/`, "POST", body), done).then(reload);
  const withReason = (r: MoneyRequest, action: string, title: string, label: string, done: string, destructive = false) =>
    writeDialog(act, title, label, [{ name: "reason", label: "Reason", type: "text", required: true }],
      (v) => send(`/requests/${r.id}/`, "POST", { action, reason: text(v, "reason") }), done, { destructive, after: reload });

  function menu(r: MoneyRequest): MenuAction[] {
    const a = r.actions;
    return [
      { label: r.status === "requested" ? "Release now (before approval)" : "Release", hidden: !a.release, onSelect: () => {
        // A multi-account pays from one of its places: ask which, as the server will.
        const paying = accounts.find((x) => x.id === r.from_account?.id);
        const places = paying?.account_type === "multi" ? (paying.places || []).filter((x) => x.status === "active") : [];
        const source = (v: FormValues) => (places.length ? text(v, "place") : r.from_account?.id || "");
        writeDialog(act, "Release the money", "Release", [
          ...(places.length ? [{ name: "place", label: `Paid from which place in ${paying?.name}`, type: "select" as const, required: true, defaultValue: places[0].id, options: places.map((x) => ({ value: x.id, label: x.name })) }] : []),
          { name: "date", label: "Date released", type: "date", required: true, defaultValue: today() },
          { name: "reference", label: "Reference", type: "text", help: "Optional, e.g. the transfer ID." },
          chargeField({ account: source, amount: () => r.amount || "", currency: r.currency }),
        ], (v) => send(`/requests/${r.id}/`, "POST", { action: "release", date: text(v, "date"), reference: text(v, "reference"),
          ...(places.length ? { account_id: text(v, "place") } : {}), ...chargeToSend(v, source(v)) }), "Released", { after: reload });
      } },
      { label: "Pay from another account", hidden: !a.change_account, onSelect: () => writeDialog(act, "Pay from another account", "Save", [
        { name: "account", label: "Account", type: "select", required: true, options: payFromOptions(accounts, r.currency, r.from_account?.id) },
        { name: "reason", label: "Why", type: "text", required: true },
      ], (v) => send(`/requests/${r.id}/`, "POST", { action: "change_account", account_id: text(v, "account"), reason: text(v, "reason") }), "Account changed", { after: reload }) },
      { label: "It wasn't released", hidden: !a.decline, onSelect: () => withReason(r, "decline", "Not released", "Save", "Marked not released") },
      { label: "Approve", hidden: !a.approve, onSelect: () => void go(r, { action: "approve" }, "Approved") },
      { label: "Reject", hidden: !a.reject, destructive: true, onSelect: () => withReason(r, "reject", "Reject the request", "Reject", "Rejected", true) },
      { label: "Acknowledge the release", hidden: !a.acknowledge, onSelect: () => void go(r, { action: "acknowledge" }, "Acknowledged") },
      { label: "Raise a concern", hidden: !a.concern, destructive: true, onSelect: () => withReason(r, "concern", "Raise a concern", "Raise it", "Concern raised", true) },
      { label: "Cancel the request", hidden: !a.cancel, destructive: true, onSelect: () => withReason(r, "cancel", "Cancel the request", "Cancel it", "Cancelled", true) },
    ];
  }

  return (
    <div>
      <Head title="Money requests" />
      <p className="muted small">
        Members ask the fund for money. Any one approver decides; the keeper of the account that pays releases it.
        A keeper may release before approval; an approver then acknowledges it or raises a concern.
      </p>
      {rows.length ? (
        <>
        <ul className="plain-list">
          {requestPages.results.map((r) => (
            <li key={r.id}>
              <span>
                <strong>{r.amount === null ? "" : `${fmt(r.amount, r.currency)} · `}{r.description}</strong>{" "}
                <span className="muted small">{r.reference}</span>
                <span className="muted small block">
                  {[r.requester?.name ? `${r.requester.name} asked ${formatDate(r.created_at)}` : null, r.needed_by ? `needed by ${formatDate(r.needed_by)}` : null,
                    r.from_account ? `from ${r.from_account.name}` : null, r.account_change_reason ? `account changed: ${r.account_change_reason}` : null,
                    r.released_by ? `released by ${r.released_by}${r.released_on ? ` on ${formatDate(r.released_on)}` : ""}` : null,
                    r.self_requested ? "self-requested" : null, r.acknowledged_by && r.status === "acknowledged" ? `acknowledged by ${r.acknowledged_by}` : null,
                    r.reason || null, r.concern ? `Concern: ${r.concern}` : null, disputeLine(r.dispute)].filter(Boolean).join(" · ")}
                </span>
                {r.decisions.length ? <span className="muted small block">{r.decisions.map((x) => `${label(x.decision)} by ${x.by}${x.reason ? ` (${x.reason})` : ""}`).join("; ")}</span> : null}
              </span>
              <span className="cluster">
                <Status tone={r.waiting_acknowledgement ? "warning" : REQUEST_TONE[r.status] || "neutral"}>{r.waiting_acknowledgement ? "Released, waiting for approval" : r.status_label}</Status>
                {Object.values(r.actions).some(Boolean) ? <ActionMenu label={`Actions for ${r.reference}`} actions={menu(r)} /> : null}
              </span>
            </li>
          ))}
        </ul>
        <Pager page={requestPages} onChange={requestPages.setPage} />
        </>
      ) : <p className="muted">No money requests yet.</p>}
    </div>
  );
}

// --- roles -----------------------------------------------

type RolesData = {
  keepers: Who[]; default_account_id: string | null; approvers: Who[];
  approvers_from: "fund" | "family" | null; can_assign: boolean; candidates: Who[];
};
type FamilyApprovers = { can_assign: boolean; approvers: (Who & { row_id: string; since: string; reason: string })[]; candidates: Who[] };

/** Who approves this fund's releases, and which account pays them. Who keeps each account is on the Overview. */
function Roles({ d, act, base }: { d: Detail; act: Act; base: string }) {
  const [roles, reloadRoles] = useData<RolesData | null>(`${base}/roles/`, null);
  const [fam, reloadFam] = useData<FamilyApprovers>("/approvers/", { can_assign: false, approvers: [], candidates: [] });
  if (!roles) return null;
  const defaultAccount = d.accounts.find((x) => x.id === roles.default_account_id);
  const mayDefault = roles.can_assign || d.access.manage;
  const reload = () => Promise.all([reloadRoles(), reloadFam()]);

  return (
    <>
      <Head title="Who holds and approves" />
      <ul className="plain-list">
        <li><span><strong>{roles.keepers.length ? roles.keepers.map((k) => k.name).join(", ") : "Nobody yet"}</strong> <span className="muted small">{roles.keepers.length === 1 ? "Keeper" : "Keepers"}. Change one beside the account, on Overview.</span></span></li>
        <li>
          <span><strong>{defaultAccount ? defaultAccount.name : "No default account"}</strong> <span className="muted small">Money requests are paid from here unless another is chosen</span></span>
          {mayDefault && d.accounts.length ? <Button type="button" variant="quiet" size="small" onClick={() => writeDialog(act, "Default account", "Save", [
            { name: "account", label: "Account", type: "select", options: [{ value: "", label: "None" }, ...d.accounts.map((x) => ({ value: x.id, label: `${x.name} (${x.currency})` }))], defaultValue: roles.default_account_id ?? "" },
          ], (v) => send(`${base}/roles/`, "PUT", { default_account_id: text(v, "account") || null }), "Default account saved", { after: reload })}>Change</Button> : null}
        </li>
        <li>
          <span><strong>{roles.approvers.length ? roles.approvers.map((x) => x.name).join(", ") : "No approvers"}</strong>{" "}
            <span className="muted small">{roles.approvers_from === "fund" ? "This fund's approvers (Approve access above)" : roles.approvers_from === "family" ? "Family-wide approvers" : "Approvers"}. One approval is enough.</span></span>
        </li>
      </ul>
      <WhoCanSee type="FinancialEntity" id={d.id} />

      <Head title="Family-wide approvers">
        {fam.can_assign ? <Button type="button" variant="secondary" size="small" onClick={() => writeDialog(act, "Add a family-wide approver (every family fund)", "Add for every family fund", [
          { name: "account", label: "Person", type: "select", required: true, options: fam.candidates.filter((c) => !fam.approvers.some((x) => x.id === c.id)).map((c) => ({ value: c.id, label: c.name || c.id })) },
          { name: "reason", label: "Reason", type: "text", help: "Optional." },
        ], (v) => send("/approvers/", "POST", { account_id: text(v, "account"), reason: text(v, "reason") }), "Family-wide approver added.", {
          after: reload,
          // Named plainly: this isn't this fund's approver list.
          intro: "They will approve releases from every family and purpose fund that doesn't name its own approvers, not only this one. To let someone approve only this fund, give them Approve access under Who has access.",
        })}>Add</Button> : null}
      </Head>
      <p className="muted small">They approve releases from every family and purpose fund that doesn&apos;t name its own approvers. One approval is enough; the others are told.</p>
      <ul className="plain-list">
        {fam.approvers.length ? fam.approvers.map((x) => (
          <li key={x.row_id}>
            <span><strong>{x.name}</strong> <span className="muted small block">Since {formatDate(x.since)}{x.reason ? ` · ${x.reason}` : ""}</span></span>
            {fam.can_assign ? <ActionMenu label={`Actions for ${x.name}`} actions={[
              { label: "Remove", destructive: true, onSelect: () => { void askConfirm(`Remove ${x.name} as a family-wide approver?`, "Remove").then((ok) => { if (ok) void act(() => send(`/approvers/${x.row_id}/`, "DELETE"), "Approver removed").then(reload); }); } },
            ]} /> : null}
          </li>
        )) : <li><span className="muted">None yet.</span></li>}
      </ul>
    </>
  );
}

// --- settings --------------------------------------------------------------------------------------

type Grant = { id: string; username: string; level: string; reason: string; granted_by: string | null; expires_at: string | null;
  circle?: boolean; person_id?: string | null; name?: string };
type Period = { id: string; label: string; status: string; starts_on: string; history: { action: string; by: string; at: string; reason?: string }[] };
type Event = { at: string; actor: string | null; summary: string };

function Settings({ d, act, base }: { d: Detail; act: Act; base: string }) {
  const [shown] = useAmountsShown();
  const personName = usePersonNames("username");
  const [grants, reloadGrants] = useData<{ can_manage: boolean; grants: Grant[] }>(`${base}/grants/`, { can_manage: false, grants: [] });
  const [periods, reloadPeriods] = useData<Period[]>(`${base}/periods/`, []);
  const [events] = useData<Event[]>(`${base}/events/`, []);
  const last = new Date();
  last.setDate(0);
  // Only a month that's still open is offered.
  const lastKey = `${last.getFullYear()}-${String(last.getMonth() + 1).padStart(2, "0")}-01`;
  const lastClosed = periods.some((p) => p.starts_on === lastKey && p.status === "closed");

  return (
    <div>
      <Head title="Who has access">
        {grants.can_manage ? <Button type="button" variant="secondary" size="small" onClick={() => writeDialog(act, "Share this workspace", "Share", [
          { name: "usernames", label: "People", type: "people", valueKey: "username", required: true, taken: grants.grants.map((g) => g.username) },
          { name: "level", label: "Access", type: "select", required: true, defaultValue: "view", options: [
            { value: "summary", label: "Totals only" }, { value: "member", label: "Linked member (can ask for money)" },
            { value: "view", label: "View" }, { value: "manage", label: "Manage" }, { value: "approve", label: "Approve" },
          ] },
          { name: "expires_at", label: "Until", type: "date", help: "Optional." },
          { name: "reason", label: "Reason", type: "text", help: "Optional." },
        ], (v) => addEach("usernames", Array.isArray(v.usernames) ? v.usernames : [], personName, (username) => send(`${base}/grants/`, "POST", { username, level: text(v, "level"), reason: text(v, "reason"), expires_at: text(v, "expires_at") })),
        "Shared", { after: reloadGrants })}>Share</Button> : null}
      </Head>
      <p className="muted small">
        Totals only: balances and reports, never individual transactions. Linked member: totals, and can ask the fund for money.
        View: everything, read-only. Manage: record and prepare. Approve: approve payments, claims, budgets and loans.
        Under-18s never see amounts, whatever their access. {d.personal ? "Only you can share your personal workspace." : ""}
      </p>
      <ul className="plain-list">
        {d.personal ? <li><span><strong>You</strong> <span className="muted small">Owner</span></span></li> : null}
        {grants.grants.map((x) => (
          <li key={x.id}>
            <span><strong>{x.username}</strong> <span className="muted small">{x.level === "summary" ? "Totals only" : x.level === "member" ? "Linked member" : label(x.level)}</span>
              <span className="muted small block">Given by {x.granted_by}{x.expires_at ? ` · until ${formatDate(x.expires_at)}` : ""}{x.reason ? ` · ${x.reason}` : ""}</span></span>
            {grants.can_manage ? <ActionMenu label={`Actions for ${x.username}`} actions={[
              { label: "Remove access", destructive: true, onSelect: () => { void askConfirm(`Remove ${x.username}'s access?`, "Remove access").then((ok) => { if (ok) void act(() => send(`${base}/grants/${x.id}/`, "DELETE"), "Access removed").then(reloadGrants); }); } },
            ]} /> : null}
          </li>
        ))}
      </ul>

      {!d.personal ? <Roles d={d} act={act} base={base} /> : null}

      <Head title="Months">
        {d.access.manage && !lastClosed ? (
          <Button type="button" variant="secondary" size="small" onClick={() => void act(() => send(`${base}/periods/`, "POST", { year: last.getFullYear(), month: last.getMonth() + 1 }), "Month closed").then(reloadPeriods)}>
            Close {last.toLocaleString("en-GB", { month: "long", year: "numeric" })}
          </Button>
        ) : null}
      </Head>
      {periods.length ? (
        <ul className="plain-list">
          {periods.map((p) => (
            <li key={p.id}>
              <span>{p.label}
                {p.history.length ? <span className="muted small block">{p.history.map((h) => `${label(h.action)} by ${h.by}${h.reason ? ` (${h.reason})` : ""}`).join("; ")}</span> : null}</span>
              <span className="cluster">
                <Status tone={p.status === "closed" ? "neutral" : "success"}>{label(p.status)}</Status>
                {p.status === "closed" && d.access.approve ? <Button type="button" size="small" variant="quiet" onClick={() => writeDialog(act, `Reopen ${p.label}`, "Reopen", [
                  { name: "reason", label: "Why reopen this month?", type: "textarea", required: true },
                ], (v) => send(`${base}/periods/`, "POST", { action: "reopen", period_id: p.id, reason: text(v, "reason") }), "Reopened", { after: reloadPeriods })}>Reopen</Button> : null}
              </span>
            </li>
          ))}
        </ul>
      ) : <p className="empty-line">No months closed yet.</p>}

      {d.access.manage ? (
        <>
          <Head title="Categories">
            <Button type="button" variant="secondary" size="small" onClick={() => writeDialog(act, "Add a category", "Add", [
              { name: "name", label: "Name", type: "text", required: true },
              { name: "kind", label: "Kind", type: "select", required: true, defaultValue: "expense", options: [{ value: "expense", label: "Spending" }, { value: "income", label: "Income" }] },
            ], (v) => send(`${base}/categories/`, "POST", { name: text(v, "name"), kind: text(v, "kind") }), "Category added")}>Add a category</Button>
          </Head>
          <p className="muted small">Spending: {d.categories.filter((c) => c.kind === "expense").map((c) => c.name).join(", ")}</p>
          <p className="muted small">Income: {d.categories.filter((c) => c.kind === "income").map((c) => c.name).join(", ")}</p>
        </>
      ) : null}

      <details className="history">
        <summary>History</summary>
        <ol className="timeline">
          {events.map((e, i) => <li key={i} className="timeline-item"><span className="muted small">{formatDateTime(e.at)} · {e.actor}</span><span className="block">{shown ? e.summary : maskFigures(e.summary)}</span></li>)}
        </ol>
      </details>
    </div>
  );
}
