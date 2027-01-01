"use client";

/**
 * The two totals above the workspaces: what the funds hold now, and what is
 * still invested. The server counts only what this person may already see. Money in investments is not in the
 * funds' figure, and different currencies are listed, never added. Amounts stay hidden until the eye is pressed.
 */
import { useEffect, useState } from "react";
import { Eye, EyeOff } from "lucide-react";
import { useAmountsShown } from "@/lib/amountsShown";
import { Button } from "@/components/ui/Button";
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
};

function line(rows: { currency: string; amount: string }[]): string {
  const shown = rows.filter((r) => Number(r.amount) !== 0);
  return shown.length ? shown.map((r) => fmt(r.amount, r.currency)).join(" · ") : "None";
}

export function hide(v: string) {
  return v.split(" · ").map((p) => { const code = /[A-Z]{3}/.exec(p)?.[0]; return code ? `${code} *****` : "*****"; }).join(" · ");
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
  const show = (v: string) => (shown ? v : hide(v));
  const owes = t.funds.currencies.some((c) => Number(c.owed) !== 0);
  const I = shown ? Eye : EyeOff;
  return (
    <section aria-label="Totals" className="finance-totals">
      <div className="section-head">
        <h2>Funds, investments and debt</h2>
        <Button type="button" variant="quiet" size="small" onClick={() => setShown((v) => !v)} aria-pressed={shown}>
          <I size={16} aria-hidden /> {shown ? "Hide amounts" : "Show amounts"}
        </Button>
      </div>
      <div className="figures four">
        <div className="figure">
          <p className="figure-label">Total in funds</p>
          <p className="figure-value num">{show(line(t.funds.currencies.map((c) => ({ currency: c.currency, amount: c.held }))))}</p>
          <p className="muted">
            Held now in {t.funds.books} {t.funds.books === 1 ? "book" : "books"}, not counting money in investments
            {owes ? `. Owed on cards and loans: ${show(line(t.funds.currencies.map((c) => ({ currency: c.currency, amount: c.owed }))))}` : ""}
          </p>
          {(t.funds.groups || []).length > 1 ? (t.funds.groups || []).map((g) => (
            <p key={g.group} className="muted num">{g.label}: {show(line(g.currencies.map((c) => ({ currency: c.currency, amount: c.held }))))}</p>
          )) : null}
          {onOpenHistory ? <Button type="button" variant="quiet" size="small" onClick={onOpenHistory}>See money history</Button> : null}
        </div>
        <button type="button" className="figure" onClick={onOpenInvestments} style={{ textAlign: "left", font: "inherit", cursor: "pointer" }}>
          <span className="figure-label" style={{ display: "block" }}>Total invested</span>
          <span className="figure-value num" style={{ display: "block" }}>{show(line(t.invested.currencies.map((c) => ({ currency: c.currency, amount: c.principal }))))}</span>
          <span className="muted" style={{ display: "block" }}>
            {t.invested.count ? `Still in ${t.invested.count} ${t.invested.count === 1 ? "investment" : "investments"}. Open the list.` : "Nothing invested right now"}
          </span>
        </button>
        {t.debts ? (
          <button type="button" className="figure" onClick={onOpenDebt} disabled={!onOpenDebt} style={{ textAlign: "left", font: "inherit", cursor: onOpenDebt ? "pointer" : "default" }}>
            <span className="figure-label" style={{ display: "block" }}>Family debt</span>
            <span className="figure-value num" style={{ display: "block" }}>{t.debts.count ? show(line(t.debts.currencies.map((c) => ({ currency: c.currency, amount: c.owed })))) : "None"}</span>
            <span className="muted" style={{ display: "block" }}>
              {t.debts.count ? `Still owed on ${t.debts.count} ${t.debts.count === 1 ? "debt" : "debts"}, apart from the funds and the investments.` : "The family owes nothing right now"}
            </span>
          </button>
        ) : null}
      </div>
    </section>
  );
}
