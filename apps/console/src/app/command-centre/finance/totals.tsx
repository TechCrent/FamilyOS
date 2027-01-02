"use client";

/**
 * The totals above the workspaces:
 * what the funds hold now and how it splits, then a line each for what is invested, owed and in deals. The server
 * counts only what this person may already see. Money in investments is not in the funds' figure, and different
 * currencies are listed, never added. Amounts stay hidden until the eye is pressed (one eye for every money page).
 */
import Link from "next/link";
import { useEffect, useState } from "react";
import { ChevronRight, Eye, EyeOff, HandCoins, Handshake, HardHat, Landmark, Sprout, type LucideIcon } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { useAmountsShown } from "@/lib/amountsShown";
import { fundShares, hideFigures, perCurrency as joinCurrencies } from "@/lib/fundsTotals";
import { fmt, send } from "./lib";

type Totals = {
  funds: {
    books: number; currencies: { currency: string; held: string; owed: string; net: string }[];
    /** A subtotal for each kind of book; absent from an older server. */
    groups?: { group: string; label: string; books: number; currencies: { currency: string; held: string }[] }[];
  };
  invested: { count: number; hidden_count: number; currencies: { currency: string; principal: string }[] };
  /** Money the family has borrowed, per currency; absent from an older server. */
  debts?: { count: number; currencies: { currency: string; owed: string }[] };
  /** Deals: what is in them now, and what we hold for partners. Absent from an older server. */
  in_deals?: { currency: string; amount: string }[];
  held_for_partners?: { currency: string; amount: string }[];
  building?: { currency: string; amount: string }[];
};

const NONE = "None";
const some = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`;
const per = (rows: { currency: string; amount: string }[]) => joinCurrencies(rows, fmt);
const SHADE: Record<string, string> = { funds: "var(--series-1)", businesses: "var(--accent)", properties: "color-mix(in srgb, var(--series-1) 55%, var(--text))", personal: "var(--text-muted)" };

export function hide(v: string) {
  return hideFigures(v);
}

/** One figure: icon, label and note on the left, the amount on the right, a chevron when it opens something. Money we owe is red with a minus once shown. */
function FigureLine({ icon: Icon, label, note, value, owed, shown, onOpen, href }: {
  icon: LucideIcon; label: string; note: string; value: string; owed?: boolean; shown: boolean; onOpen?: () => void; href?: string;
}) {
  const none = value === NONE;
  const hidden = !none && !shown;
  const parts = (hidden ? hide(value) : value).split(" · ");
  const body = (
    <>
      <span className="ft-icon" aria-hidden><Icon size={18} strokeWidth={1.75} /></span>
      <span className="ft-line-text"><span className="ft-line-label">{label}</span><span className="ft-line-note">{note}</span></span>
      <span className={`ft-amount num${none ? " is-none" : owed && !hidden ? " is-owed" : ""}`}>
        {parts.map((part) => <span key={part}>{owed && !none && !hidden ? `\u2212${part}` : part}</span>)}
      </span>
      {onOpen || href ? <ChevronRight size={16} className="ft-chevron" aria-hidden /> : null}
    </>
  );
  const said = `${label}: ${hidden ? "hidden" : `${value}${owed && !none ? " owed" : ""}`}. ${note}`;
  if (href) return <Link href={href} className="ft-line" aria-label={said}>{body}</Link>;
  if (onOpen) return <button type="button" className="ft-line" onClick={onOpen} aria-label={said}>{body}</button>;
  return <div className="ft-line" aria-label={said}>{body}</div>;
}

export function FinanceTotals({ onOpenInvestments, onOpenDebt, onOpenHistory }: { onOpenInvestments: () => void; onOpenDebt?: () => void; onOpenHistory?: () => void }) {
  const [t, setT] = useState<Totals | null>(null);
  const [shown, setShown] = useAmountsShown();
  useEffect(() => {
    let live = true;
    send<Totals>("/totals/", "GET").then((d) => { if (live) setT(d); }).catch(() => { if (live) setT(null); });
    return () => { live = false; };
  }, []);
  if (!t || (t.funds.books === 0 && t.invested.count === 0 && !t.debts?.count)) return null;
  const say = (v: string) => (shown || v === NONE ? v : hide(v));
  const held = per(t.funds.currencies.map((c) => ({ currency: c.currency, amount: c.held })));
  const onCards = per(t.funds.currencies.map((c) => ({ currency: c.currency, amount: c.owed })));
  const groups = (t.funds.groups || []).length > 1 ? t.funds.groups || [] : [];
  const shares = fundShares(groups);
  const I = shown ? Eye : EyeOff;
  const dealLines = ([["In deals", t.in_deals, "Partners' money included", Handshake, false, "/command-centre/deals"], ["Held for partners", t.held_for_partners, "What we owe partners from deals", HandCoins, true, "/command-centre/deals"], ["Spent on building", t.building, "Paid for building work, not a running cost", HardHat, false, "/command-centre/property"]] as const)
    .filter(([, rows]) => rows?.some((r) => Number(r.amount) !== 0));
  return (
    <section aria-label="Totals" className="finance-totals">
      <div className="section-head">
        <h2>Funds, investments and debt</h2>
        <Button type="button" variant="quiet" size="small" onClick={() => setShown((v) => !v)} aria-pressed={shown}>
          <I size={16} aria-hidden /> {shown ? "Hide amounts" : "Show amounts"}
        </Button>
      </div>
      <div className="ft-card">
        <div className="ft-funds">
          <p className="ft-kicker">Total in funds</p>
          <p className={`ft-total num${held === NONE ? " is-none" : ""}`} aria-label={shown || held === NONE ? `Total in funds: ${held}` : "Total in funds: hidden"}>{say(held)}</p>
          <p className="ft-note">
            {[`Held now in ${some(t.funds.books, "book", "books")}, not counting money in investments`, onCards === NONE ? null : `owed on cards and loans: ${say(onCards)}`].filter(Boolean).join(" · ")}
          </p>
          {shares.length ? (
            // While amounts are hidden the split is too: the bar is plain.
            <div className="ft-bar" aria-hidden>
              {shown ? shares.map((s) => <span key={s.group} style={{ flexGrow: s.share, background: SHADE[s.group] || "var(--text-muted)" }} />) : <span className="is-plain" />}
            </div>
          ) : null}
          {groups.length ? (
            <ul className="ft-legend">
              {groups.map((g) => (
                <li key={g.group}>
                  <span className="ft-dot" style={{ background: SHADE[g.group] || "var(--text-muted)" }} aria-hidden />
                  <span className="ft-legend-label">{g.label}</span>
                  <span className="num">{say(per(g.currencies.map((c) => ({ currency: c.currency, amount: c.held }))))}</span>
                </li>
              ))}
            </ul>
          ) : null}
          {onOpenHistory ? <Button type="button" variant="quiet" size="small" onClick={onOpenHistory}>See money history</Button> : null}
        </div>
        <div className="ft-lines">
          <FigureLine icon={Sprout} label="Total invested" shown={shown} onOpen={onOpenInvestments}
            value={per(t.invested.currencies.map((c) => ({ currency: c.currency, amount: c.principal })))}
            note={t.invested.count ? `In ${some(t.invested.count, "investment", "investments")}, not counted in the funds` : "Nothing invested right now"} />
          {t.debts ? (
            <FigureLine icon={Landmark} label="Family debt" owed shown={shown} onOpen={onOpenDebt}
              value={t.debts.count ? per(t.debts.currencies.map((c) => ({ currency: c.currency, amount: c.owed }))) : NONE}
              note={t.debts.count ? `Still owed on ${some(t.debts.count, "debt", "debts")}` : "The family owes nothing right now"} />
          ) : null}
          {dealLines.map(([label, rows, note, icon, owed, href]) => (
            <FigureLine key={label} icon={icon} label={label} note={note} owed={owed} shown={shown} href={href} value={per([...(rows || [])])} />
          ))}
        </div>
      </div>
    </section>
  );
}
