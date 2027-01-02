/** An amount in words, or "Hidden" when the server left it out. */
export function amountText(value: string | null | undefined, currency: string): string {
  if (value === null || value === undefined) return "Hidden";
  const n = Number(value);
  if (!Number.isFinite(n)) return String(value);
  return `${currency} ${n.toLocaleString("en-GB", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}
