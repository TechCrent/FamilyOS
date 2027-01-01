"use client";

/**
 * The summary at the top of the Investments page, in the look of the Finance totals card: what is
 * still invested, what it is worth, what came back, the gain so far, the yearly return, how many are active and the
 * next date. Each currency stands on its own and is never added to another. Amounts stay hidden until the eye is
 * pressed (the one eye for every money page), and nothing here gives a hidden amount away: no sign, no colour.
 */
import { useEffect, useState } from "react";
import { CalendarClock, Eye, EyeOff, HandCoins, Percent, Sprout, TrendingUp, type LucideIcon } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { useAmountsShown } from "@/lib/amountsShown";
import { formatDate } from "@/lib/format";
import { activeNote, kindRows, lateNote, nextLine, NONE, pieces, returnPieces, returnsFrom, type InvestmentSummary as Summary, type Piece } from "@/lib/investmentSummary";
import { send } from "./lib";

const SHADES = ["var(--series-1)", "var(--accent)", "color-mix(in srgb, var(--series-1) 55%, var(--text))"];
const shade = (i: number) => SHADES[i] || "var(--text-muted)";

type AnalysisForReturn = Parameters<typeof returnsFrom>[0];

/** One figure line: icon, label and note on the left, the amounts on the right (one per currency). */
function Line({ icon: Icon, label, note, value, alert }: { icon: LucideIcon; label: string; note?: string | null; value: Piece[] | string; alert?: boolean }) {
  const none = value === NONE || (Array.isArray(value) && value.length === 0);
  return (
    <div className="ft-line">
      <span className="ft-icon" aria-hidden><Icon size={18} strokeWidth={1.75} /></span>
      <span className="ft-line-text"><span className="ft-line-label">{label}</span>{note ? <span className={`ft-line-note${alert ? " is-late" : ""}`}>{note}</span> : null}</span>
      <span className={`ft-amount num${none ? " is-none" : ""}`}>
        {none ? NONE : Array.isArray(value) ? value.map((p) => <span key={p.text} className={p.tone}>{p.text}</span>) : <span>{value}</span>}
      </span>
    </div>
  );
}

export function InvestmentSummary({ query, refresh, analysis, words }: {
  /** The register's filters, so the summary agrees with the list below it. */
  query: string;
  /** Changes when the register does, so the summary is read again. */
  refresh: unknown;
  /** Only for the yearly return, which the summary answer does not carry. */
  analysis: AnalysisForReturn;
  words: Record<string, string>;
}) {
  const [s, setS] = useState<Summary | null>(null);
  const [failed, setFailed] = useState(false);
  const [shown, setShown] = useAmountsShown();
  useEffect(() => {
    let live = true;
    send<Summary>(`/investments/summary/?${query}`, "GET")
      .then((d) => { if (live) { setS(d); setFailed(false); } })
      .catch(() => { if (live) setFailed(true); });
    return () => { live = false; };
  }, [query, refresh]);
  if (!s) return failed ? <p className="muted small" role="status">The summary could not be loaded.</p> : <p className="muted small" role="status">Loading the summary</p>;

  const I = shown ? Eye : EyeOff;
  const invested = pieces(s.currencies, "invested", shown);
  const kinds = kindRows(s.kinds, shown);
  const next = nextLine(s.next, words, formatDate, shown);
  const late = lateNote(s.late);
  const unrealised = pieces(s.currencies, "unrealised", shown, true);
  const gainNote = unrealised.length ? `Not yet taken: ${unrealised.map((p) => p.text).join(" · ")}` : "Counted when money is taken out";
  const yearly = returnPieces(returnsFrom(analysis), shown);
  return (
    <section aria-label="Investments at a glance" className="finance-totals investments-summary">
      <div className="section-head">
        <h2>At a glance</h2>
        <Button type="button" variant="quiet" size="small" onClick={() => setShown((v) => !v)} aria-pressed={shown}>
          <I size={16} aria-hidden /> {shown ? "Hide amounts" : "Show amounts"}
        </Button>
      </div>
      <div className="ft-card">
        <div className="ft-funds">
          <p className="ft-kicker">Total invested</p>
          {invested.length ? invested.map((p) => <p key={p.text} className="ft-total num">{p.text}</p>) : <p className="ft-total num is-none">{NONE}</p>}
          <p className="ft-note">{activeNote(s)}</p>
          {kinds.length ? (
            // While amounts are hidden the split is too: the bar is plain.
            <div className="ft-bar" aria-hidden>
              {kinds.some((k) => k.share) ? kinds.map((k, i) => <span key={k.kind} style={{ flexGrow: k.share || 0, background: shade(i) }} />) : <span className="is-plain" />}
            </div>
          ) : null}
          {kinds.length ? (
            <ul className="ft-legend">
              {kinds.map((k, i) => (
                <li key={k.kind}>
                  <span className="ft-dot" style={{ background: shade(i) }} aria-hidden />
                  <span className="ft-legend-label">{k.label}</span>
                  <span className="num">{k.amounts}</span>
                </li>
              ))}
            </ul>
          ) : null}
        </div>
        <div className="ft-lines">
          <Line icon={TrendingUp} label="Worth now" note="What the active ones are worth" value={pieces(s.currencies, "worth", shown)} />
          <Line icon={HandCoins} label="Money back so far" note="Payouts and money taken out" value={pieces(s.currencies, "money_back", shown)} />
          <Line icon={Sprout} label="Gain so far" note={gainNote} value={pieces(s.currencies, "gained", shown, true)} />
          <Line icon={Percent} label="Return a year" note="Worked out over the time held" value={yearly} />
          <Line icon={CalendarClock} label="Next date" note={[next?.note, late].filter(Boolean).join(" · ") || "No dates coming up"} alert={Boolean(late)} value={next ? next.title : NONE} />
        </div>
      </div>
    </section>
  );
}
