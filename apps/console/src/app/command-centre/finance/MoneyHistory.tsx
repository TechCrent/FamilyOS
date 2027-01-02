"use client";

/**
 * Money history across every book the console may read: newest first, a page at a
 * time, with filters. Amounts stay hidden until the eye is pressed. A row opens its book, or its investment.
 * The console has no money of its own, so there is no "to or from me" here.
 */
import { useCallback, useEffect, useState } from "react";
import { usePathname, useRouter } from "next/navigation";
import { Eye, EyeOff } from "lucide-react";
import { useAmountsShown } from "@/lib/amountsShown";
import { Button } from "@/components/ui/Button";
import { Pager } from "@/components/ui/Pager";
import { SearchSelect } from "@/components/ui/SearchSelect";
import { Status } from "@/components/ui/Status";
import { formatDate, labelFor, statusTone } from "@/lib/format";
import { asPage, withPage, type Page } from "@/lib/paging";
import { type Entity, fmt, send } from "./lib";
import { groupOfBook } from "./areaMoney";
import { ALL_TIME, PeriodPicker, periodQuery, type Period } from "./PeriodPicker";
import { hide } from "./totals";
import { accountChoices, type Choosable } from "@/lib/accountChoices";

type Row = {
  id: string; reference: string; date: string; direction: "in" | "out" | "move"; amount: string | null; currency: string;
  fund: string; fund_id: string; account: string; to_account: string | null; kind_label: string; status: string; description: string;
  category: string | null; investment_id?: string | null; deal_id?: string | null; outside_books?: boolean;
  /** The charge paid with it, or on a charge's own row what it belongs to (when the server says). */
  charge?: { amount: string } | null; charge_of?: { reference: string } | null;
};

const GROUPS = [["", "All kinds of book"], ["funds", "Funds"], ["businesses", "Businesses"], ["properties", "Properties"], ["personal", "Personal"]] as const;
const DIRECTIONS = [["", "In, out and moves"], ["in", "Money in"], ["out", "Money out"], ["move", "Moves between accounts"]] as const;
const SEARCH_DELAY_MS = 350;

function meta(r: Row, show: (v: string) => string): string {
  const where = r.investment_id ? [r.kind_label, r.account].filter(Boolean).join(" · ")
    : r.direction === "move" ? `${r.account} → ${r.to_account || ""}` : r.account;
  const charge = r.charge ? `+ ${show(fmt(r.charge.amount, r.currency))} charge` : r.charge_of ? `Charge on ${r.charge_of.reference}` : null;
  return [r.fund, where, r.category, formatDate(r.date), charge].filter(Boolean).join(" · ");
}

export function MoneyHistory({ books }: { books: Entity[] }) {
  const router = useRouter();
  const pathname = usePathname();
  const [shown, setShown] = useAmountsShown();
  const [period, setPeriod] = useState<Period>(ALL_TIME);
  const [group, setGroup] = useState("");
  const [book, setBook] = useState("");
  const [account, setAccount] = useState("");
  const [direction, setDirection] = useState("");
  const [onlyInvestments, setOnlyInvestments] = useState(false);
  const [typed, setTyped] = useState("");
  const [q, setQ] = useState("");
  const [accounts, setAccounts] = useState<{ bookId: string; list: { id: string; label: string }[] } | null>(null);
  const [got, setGot] = useState<{ key: string; page: Page<Row> } | null>(null);
  const [failed, setFailed] = useState<string | null>(null);
  const [version, setVersion] = useState(0);
  const [pageAt, setPageAt] = useState({ path: "", page: 1 });

  // The search waits for a pause in typing, so each key press doesn't ask the server.
  useEffect(() => {
    const t = setTimeout(() => setQ(typed.trim()), SEARCH_DELAY_MS);
    return () => clearTimeout(t);
  }, [typed]);

  const visibleBooks = books.filter((e) => !group || groupOfBook(e) === group);
  const chosenBook = book && visibleBooks.some((e) => e.id === book) ? book : "";
  const bookAccounts = chosenBook && accounts?.bookId === chosenBook ? accounts.list : [];
  const chosenAccount = account && bookAccounts.some((a) => a.id === account) ? account : "";

  useEffect(() => {
    if (!chosenBook) return;
    let live = true;
    void send<{ accounts?: Choosable[] }>(`/entities/${chosenBook}/`, "GET")
      .then((b) => { if (live) setAccounts({ bookId: chosenBook, list: accountChoices(b.accounts) }); })
      .catch(() => { if (live) setAccounts({ bookId: chosenBook, list: [] }); });
    return () => { live = false; };
  }, [chosenBook]);

  const path = `/history/?${[
    periodQuery(period),
    chosenBook ? `books=${chosenBook}` : group ? `group=${group}` : "",
    chosenAccount ? `accounts=${chosenAccount}` : "",
    direction ? `direction=${direction}` : "",
    onlyInvestments ? "investments=only" : "investments=1",
    q ? `q=${encodeURIComponent(q)}` : "",
  ].filter(Boolean).join("&")}`;
  // A change of filter starts again at page 1.
  const page = pageAt.path === path ? pageAt.page : 1;
  const key = `${path}#${page}#${version}`;

  useEffect(() => {
    let live = true;
    send<unknown>(withPage(path, page), "GET")
      .then((r) => { if (live) { setGot({ key, page: asPage<Row>(r as Page<Row> | Row[], page) }); setFailed(null); } })
      .catch((err) => { if (live) setFailed(err instanceof Error ? err.message : "The money history could not be loaded."); });
    return () => { live = false; };
  }, [path, page, key]);

  const current = got && got.key === key ? got.page : null;
  const reload = () => setVersion((v) => v + 1);
  const open = useCallback((r: Row) => {
    router.push(r.deal_id ? `/command-centre/deals?id=${encodeURIComponent(r.deal_id)}` : r.investment_id ? `${pathname}?view=investments&investment=${encodeURIComponent(r.investment_id)}` : `${pathname}?id=${encodeURIComponent(r.fund_id)}`, { scroll: false });
  }, [router, pathname]);
  const I = shown ? Eye : EyeOff;
  const show = (v: string) => (shown ? v : hide(v));
  const filtered = Boolean(q || chosenBook || group || direction || onlyInvestments || period.period !== ALL_TIME.period);

  return (
    <section aria-label="Money history" className="money-history">
      <div className="section-head">
        <h2>Money history</h2>
        <Button type="button" variant="quiet" size="small" onClick={() => setShown((v) => !v)} aria-pressed={shown}>
          <I size={16} aria-hidden /> {shown ? "Hide amounts" : "Show amounts"}
        </Button>
      </div>
      <p className="muted small">Every movement in the books you can read, newest first.</p>

      <div className="cluster" style={{ margin: "12px 0", flexWrap: "wrap" }} role="search" aria-label="Filter money history">
        <input className="ui-input" type="search" placeholder="Search" aria-label="Search" value={typed} onChange={(e) => setTyped(e.target.value)} style={{ minWidth: 0, maxWidth: "100%" }} />
        <PeriodPicker value={period} onChange={setPeriod} />
        <SearchSelect className="ui-input" aria-label="Kind of book" value={group} onChange={(e) => { setGroup(e.target.value); setBook(""); setAccount(""); }}>
          {GROUPS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
        </SearchSelect>
        <SearchSelect className="ui-input" aria-label="Book" value={chosenBook} onChange={(e) => { setBook(e.target.value); setAccount(""); }}>
          <option value="">Every book</option>
          {visibleBooks.map((e) => <option key={e.id} value={e.id}>{e.name}</option>)}
        </SearchSelect>
        {chosenBook && bookAccounts.length > 1 ? (
          <SearchSelect className="ui-input" aria-label="Account" value={chosenAccount} onChange={(e) => setAccount(e.target.value)}>
            <option value="">Every account</option>
            {bookAccounts.map((a) => <option key={a.id} value={a.id}>{a.label}</option>)}
          </SearchSelect>
        ) : null}
        <SearchSelect className="ui-input" aria-label="In or out" value={direction} onChange={(e) => setDirection(e.target.value)}>
          {DIRECTIONS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
        </SearchSelect>
        <SearchSelect className="ui-input" aria-label="Investments" value={onlyInvestments ? "only" : "included"} onChange={(e) => setOnlyInvestments(e.target.value === "only")}>
          <option value="included">Investments included</option>
          <option value="only">Investments only</option>
        </SearchSelect>
      </div>

      {failed ? (
        <p className="ui-error" role="alert">{failed} <Button type="button" size="small" variant="quiet" onClick={reload}>Try again</Button></p>
      ) : !current ? <p className="muted" role="status">Loading the money history</p>
        : !current.results.length ? <p className="muted">{filtered ? "Nothing matches these filters." : "No money has moved yet."}</p> : (
          <>
            <ul className="ledger" aria-label="Money history">
              {current.results.map((r) => {
                const sign = r.direction === "in" ? "+" : r.direction === "out" ? "−" : "";
                const tone = r.status === "reversed" || r.status === "cancelled" || r.direction === "move" ? "" : r.direction === "in" ? "money-in" : "money-out";
                return (
                  <li key={r.id}>
                    <button type="button" className="ledger-main" onClick={() => open(r)} aria-label={`Open ${r.deal_id ? "the deal" : r.investment_id ? "the investment" : r.fund}: ${r.description || r.kind_label}`}
                      style={{ background: "none", border: 0, padding: 0, font: "inherit", color: "inherit", textAlign: "left", cursor: "pointer" }}>
                      <span className="ledger-title">{r.description || r.kind_label}</span>
                      <span className="ledger-meta">{meta(r, show)}</span>
                    </button>
                    <span>{r.status === "settled" || r.status === "reconciled" ? null : <Status tone={statusTone(r.status)}>{labelFor(r.status)}</Status>}</span>
                    <span className={`ledger-amount num ${shown ? tone : ""}`}>{r.amount === null ? "" : show(`${sign}${fmt(r.amount, r.currency)}`)}</span>
                  </li>
                );
              })}
            </ul>
            <Pager page={current} onChange={(n) => setPageAt({ path, page: n })} />
          </>
        )}
    </section>
  );
}
