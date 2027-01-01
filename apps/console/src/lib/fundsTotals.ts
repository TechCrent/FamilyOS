/** Figures for the totals card on the Finance page (the same rules as the phone's Funds card). Several currencies are listed, never added. */

export type CurrencyRow = { currency: string; amount: string };

/** "GHS 4,300.00 · USD 20.00", or "None" when nothing is left. */
export function perCurrency(rows: CurrencyRow[], format: (amount: string, currency: string) => string): string {
  const shown = rows.filter((r) => Number(r.amount) !== 0);
  return shown.length ? shown.map((r) => format(r.amount, r.currency)).join(" · ") : "None";
}

/** A hidden figure: the currency stays, the amount becomes asterisks. "None" stays as it is. */
export function hideFigures(text: string): string {
  if (text === "None") return text;
  return text.split(" · ").map((part) => { const code = /[A-Z]{3}/.exec(part)?.[0]; return code ? `${code} *****` : "*****"; }).join(" · ");
}

/** How the funds split between kinds of book, for the bar. Empty when it can't be drawn truly: more than one currency, or a balance below zero. */
export function fundShares<G extends string>(groups: { group: G; currencies: { currency: string; held: string }[] }[]): { group: G; share: number }[] {
  const rows = groups.flatMap((g) => g.currencies.filter((c) => Number(c.held) !== 0).map((c) => ({ group: g.group, currency: c.currency, held: Number(c.held) })));
  if (new Set(rows.map((r) => r.currency)).size !== 1 || rows.some((r) => !(r.held > 0))) return [];
  const all = rows.reduce((sum, r) => sum + r.held, 0);
  return rows.map((r) => ({ group: r.group, share: r.held / all }));
}
