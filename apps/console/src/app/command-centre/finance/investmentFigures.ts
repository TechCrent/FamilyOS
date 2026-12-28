/**
 * Treasury bill, bond and deposit figures for the live result in the forms. The same rules as the server
 * (backend finance/investment_math.py) and the phone (apps/family/lib/investments.ts): keep them in step.
 */

// --- bills, bonds and deposits: the same rules as the server (backend finance/investment_math.py) -------------

/** Interest is worked on the actual days over this many. */
export const DAY_COUNT = 365;
/** Common lengths of a treasury bill; "Other" takes any number of days. */
export const BILL_TERMS = [91, 182, 364] as const;
export const MONTHS_BETWEEN: Record<string, number> = { monthly: 1, quarterly: 3, half_yearly: 6, yearly: 12 };

const iso = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;

export function addDays(date: string, days: number): string {
  const [y, m, d] = date.split("-").map(Number);
  return iso(new Date(y, m - 1, d + days));
}

export function daysBetween(from: string, to: string): number {
  const [y1, m1, d1] = from.split("-").map(Number);
  const [y2, m2, d2] = to.split("-").map(Number);
  return Math.round((Date.UTC(y2, m2 - 1, d2) - Date.UTC(y1, m1 - 1, d1)) / 864e5);
}

export function addMonths(date: string, months: number): string {
  const [y, m, d] = date.split("-").map(Number);
  const total = m - 1 + months;
  const year = y + Math.floor(total / 12);
  const month = ((total % 12) + 12) % 12;
  const last = new Date(year, month + 1, 0).getDate();
  return iso(new Date(year, month, Math.min(d, last)));
}

/** Money is worked in whole cents (integers), rounding half up, so these figures agree with the server to the cent. */
const toCents = (n: number) => Math.round(n * 100);
const fromCents = (c: number) => c / 100;
const mulmod = (a: number, b: number, m: number) => ((((a * Math.floor(b / 32768)) % m) * 32768) + a * (b % 32768)) % m;
/** p x a / d for whole numbers, rounded half up and exact even when p x a is too big for a float. */
const scaledHalfUp = (p: number, a: number, d: number) => {
  const r = mulmod(p % d, a % d, d);
  return Math.round((p * a) / d - r / d) + (2 * r >= d ? 1 : 0);
};
const rateUnits = (pct: number) => Math.round(pct * 10000); // a rate in ten-thousandths of a percent
/** Interest for some days: amount x rate x days / 365, in cents. */
const dayInterest = (principalCents: number, pct: number, days: number) => scaledHalfUp(principalCents, rateUnits(pct) * days, 1000000 * DAY_COUNT);

/** A bill or deposit: what it pays at maturity and the interest part, e.g. 300000 at 7.5% for 182 days = 311219.18. */
export function billFigures(principal: number, ratePct: number, start: string, maturity: string): { maturityAmount: number; interest: number; days: number } | null {
  const days = daysBetween(start, maturity);
  if (!(principal > 0) || !(ratePct >= 0) || days <= 0) return null;
  const interest = dayInterest(toCents(principal), ratePct, days);
  return { maturityAmount: fromCents(toCents(principal) + interest), interest: fromCents(interest), days };
}

export type Payment = { date: string; start: string; days: number; amount: number; full: boolean };
/** Money added (or taken out) after the start: a top-up is a positive change, a withdrawal a negative one. */
export type Move = { date: string; change: number };

/** Principal (in cents) x days held between two dates. A change part-way splits the period by days. */
function principalDays(p0: number, moves: { date: string; c: number }[], a: string, b: string): number {
  let cur = p0, t = a, total = 0;
  for (const m of moves) {
    if (m.date <= a) { cur += m.c; continue; }
    if (m.date >= b) break;
    total += Math.max(cur, 0) * daysBetween(t, m.date);
    t = m.date;
    cur += m.c;
  }
  return total + Math.max(cur, 0) * daysBetween(t, b);
}

/** Every interest payment of a bond or a deposit that pays regularly: the same schedule as the server's. Dates are counted from one
 *  anchor (the first interest date when given and not simply one period after the start, else the start): date k = anchor + k x months,
 *  so 31 Jan goes 28 Feb, 31 Mar, 30 Apr. The last is at maturity. A whole period pays principal x rate x months/12; a shorter first or
 *  last period pays principal x rate x its days/365. The principal is what was held during the period. */
export function paymentSchedule(face: number, ratePct: number, frequency: string, start: string, first: string | null, maturity: string, moves: Move[] = []): Payment[] {
  const months = MONTHS_BETWEEN[frequency];
  if (!months || daysBetween(start, maturity) <= 0) return [];
  const ru = rateUnits(ratePct), p0 = toCents(face);
  const evs = moves.map((m) => ({ date: m.date, c: toCents(m.change) })).sort((x, y) => (x.date < y.date ? -1 : x.date > y.date ? 1 : 0));
  const anchorFirst = Boolean(first) && (first as string) > start && first !== addMonths(start, months);
  const anchor = anchorFirst ? (first as string) : start;
  const pay = (a: string, b: string, whole: boolean): Payment => {
    const days = daysBetween(a, b), pd = principalDays(p0, evs, a, b);
    const c = whole ? scaledHalfUp(pd, ru * months, 12000000 * days) : scaledHalfUp(pd, ru, 365000000);
    return { date: b, start: a, days, amount: fromCents(c), full: whole };
  };
  const out: Payment[] = [];
  let prev = start;
  for (let k = anchorFirst ? 0 : 1; k <= 1200; k++) {
    const day = addMonths(anchor, k * months);
    if (day > maturity) break;
    out.push(pay(prev, day, k >= 1));
    prev = day;
  }
  if (prev < maturity) out.push(pay(prev, maturity, false));
  return out;
}

/** A bond: each interest payment, the total interest, what comes back (the principal only when it pays as it goes) and the gain or loss
 *  (price below face value adds to it). */
export function bondFigures(face: number, price: number | null, ratePct: number, frequency: string, start: string, first: string | null, maturity: string, moves: Move[] = []):
  { coupon: number | null; payments: number; schedule: Payment[]; lastPayment: number | null; totalInterest: number; maturityAmount: number; totalBack: number; gain: number } | null {
  const days = daysBetween(start, maturity);
  if (!(face > 0) || !(ratePct >= 0) || days <= 0) return null;
  const moved = moves.filter((m) => m.date < maturity).reduce((sum, m) => sum + toCents(m.change), 0);
  const paid = toCents(price ?? face) + moves.reduce((sum, m) => sum + toCents(m.change), 0);
  const f = toCents(face) + moved;
  if (!MONTHS_BETWEEN[frequency]) {
    const evs = moves.map((m) => ({ date: m.date, c: toCents(m.change) })).sort((x, y) => (x.date < y.date ? -1 : x.date > y.date ? 1 : 0));
    const interest = scaledHalfUp(principalDays(toCents(face), evs, start, maturity), rateUnits(ratePct), 365000000);
    const back = f + interest;
    return { coupon: null, payments: 0, schedule: [], lastPayment: null, totalInterest: fromCents(interest), maturityAmount: fromCents(back), totalBack: fromCents(back), gain: fromCents(back - paid) };
  }
  const schedule = paymentSchedule(face, ratePct, frequency, start, first, maturity, moves);
  const interest = schedule.reduce((sum, p) => sum + toCents(p.amount), 0);
  const whole = schedule.find((p) => p.full) ?? schedule[0];
  return { coupon: whole ? whole.amount : null, payments: schedule.length, schedule, lastPayment: schedule.length ? schedule[schedule.length - 1].amount : null,
    totalInterest: fromCents(interest), maturityAmount: fromCents(f), totalBack: fromCents(f + interest), gain: fromCents(f + interest - paid) };
}

export function firstCouponDate(start: string, frequency: string, maturity: string | null): string | null {
  const months = MONTHS_BETWEEN[frequency];
  if (!months) return null;
  const d = addMonths(start, months);
  return maturity && d > maturity ? maturity : d;
}

/** The one short line under a live result: "7.5% a year for 182 days = 11,219.18". `show` formats an amount. */
export function workingLine(ratePct: number, days: number, interest: number, show: (n: number) => string): string {
  return `${ratePct}% a year for ${days} days = ${show(interest)}`;
}
