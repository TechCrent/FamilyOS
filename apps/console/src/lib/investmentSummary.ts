/**
 * The summary at the top of the Investments page: what is invested, what it is worth, what came
 * back and what was gained, each currency on its own and never added together. Pure helpers, so they can be tested.
 * The figures come from GET /finance/investments/summary/.
 */
import { amountText, hideAmount, signTone, toneClass, toned, type Tone } from "./moneyPages.ts";

export type SummaryCurrency = { currency: string; invested: string; worth: string; money_in: string; money_back: string; gained: string; unrealised: string };
export type SummaryNext = { investment_id: string; name: string; date: string; what: string; amount: string | null; currency: string };
export type SummaryKind = { kind: string; label: string; count: number; currencies: { currency: string; held: string }[] };
export type InvestmentSummary = {
  count: number; closed_count: number; hidden_count: number; late: number; next: SummaryNext | null; currencies: SummaryCurrency[]; kinds: SummaryKind[];
};
export type SummaryKey = "invested" | "worth" | "money_in" | "money_back" | "gained" | "unrealised";

export const NONE = "None";

/** One piece of a figure: the words for it, and its colour class (only once amounts are shown). */
export type Piece = { text: string; tone: string };

/**
 * A figure for each currency that has something in it. While amounts are hidden the amount is stars and there is no
 * sign and no colour, so a gain cannot be told from a loss. `signed` puts + and − on it, as everywhere in Finance.
 */
export function pieces(rows: SummaryCurrency[], key: SummaryKey, shown: boolean, signed = false): Piece[] {
  return rows
    .filter((r) => r[key] !== null && r[key] !== undefined && Number(r[key]) !== 0)
    .map((r) => {
      if (!shown) return { text: hideAmount(amountText(r[key], r.currency)), tone: "" };
      const tone: Tone = signed ? signTone(r[key]) : "move";
      return { text: signed ? toned(r[key], r.currency, tone) : amountText(r[key], r.currency), tone: toneClass(tone) };
    });
}

/** The split by kind, biggest first, as the server sends it. A share for the bar only when everything is in one currency. */
export function kindRows(kinds: SummaryKind[], shown: boolean): { kind: string; label: string; amounts: string; share: number | null }[] {
  const codes = new Set(kinds.flatMap((k) => k.currencies.map((c) => c.currency)));
  return kinds.map((k) => ({
    kind: k.kind,
    label: k.count > 1 ? `${k.label} (${k.count})` : k.label,
    amounts: k.currencies.map((c) => (shown ? amountText(c.held, c.currency) : hideAmount(amountText(c.held, c.currency)))).join(" · "),
    share: codes.size === 1 && shown ? Number(k.currencies[0].held) : null,
  }));
}

/** Percent a year for each currency that has one ("GHS 7.2%"). Hidden with the amounts: a return gives away a gain or a loss. */
export function returnPieces(perCurrency: { currency: string; value: string | null }[], shown: boolean): Piece[] {
  return perCurrency
    .filter((r) => r.value !== null && r.value !== "" && Number(r.value) !== 0)
    .map((r) => ({ text: shown ? `${r.currency} ${r.value}%` : `${r.currency} *****`, tone: "" }));
}

/** "In 3 active investments", "Nothing invested right now", with how many are closed or hidden from this person. */
export function activeNote(s: Pick<InvestmentSummary, "count" | "closed_count" | "hidden_count">): string {
  const some = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`;
  const parts = [s.count ? `In ${some(s.count, "active investment", "active investments")}` : "Nothing invested right now"];
  if (s.closed_count) parts.push(`${s.closed_count} closed`);
  if (s.hidden_count) parts.push(`${s.hidden_count} you cannot see`);
  return parts.join(" · ");
}

/** The next date money can be taken, in words: "Matures 12 Mar 2027 · Treasury bill". The amount stays out while hidden. */
export function nextLine(next: SummaryNext | null, words: Record<string, string>, date: (iso: string) => string, shown: boolean): { title: string; note: string } | null {
  if (!next) return null;
  const when = `${words[next.what] || "Due"} ${date(next.date)}`;
  const about = next.amount ? ` · about ${shown ? amountText(next.amount, next.currency) : hideAmount(amountText(next.amount, next.currency))}` : "";
  return { title: when, note: `${next.name}${about}` };
}

export const lateNote = (late: number): string | null => (late > 0 ? `${late} ${late === 1 ? "is" : "are"} late` : null);

/** The yearly return of each currency from the analysis answer: its own block when there is one, else the single set of figures. */
export function returnsFrom(analysis: { currencies: string[]; performance: { return_per_year: string | null }; by_currency?: Record<string, { performance: { return_per_year: string | null } }> } | null): { currency: string; value: string | null }[] {
  if (!analysis) return [];
  const codes = analysis.currencies.length ? analysis.currencies : [];
  if (analysis.by_currency) return codes.map((c) => ({ currency: c, value: analysis.by_currency?.[c]?.performance.return_per_year ?? null }));
  return codes.length === 1 ? [{ currency: codes[0], value: analysis.performance.return_per_year }] : [];
}
