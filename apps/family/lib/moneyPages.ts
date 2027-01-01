/**
 * The money pages: Finance, and every page its money leads to. The eye is shared by them: open it once and amounts stay shown while
 * you move between them. Any other page is on its own.
 */
const MONEY = new Set(["finance", "book", "deal", "deals", "debt", "debts", "family-debt", "investment", "business", "businesses",
  "property", "properties", "stay", "viewer"]);

/** Which stretch of the app a path is in. Moving to another one hides the amounts. */
export function sectionOf(path: string): string {
  const first = path.split(/[/?#]/).filter((x) => x && !x.startsWith("("))[0] || "home";
  return MONEY.has(first) ? "money" : first;
}
