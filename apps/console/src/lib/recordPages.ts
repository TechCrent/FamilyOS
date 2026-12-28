/** The console page that opens each kind of record: apart from the rest, so it can be tested. */
const RECORD_PAGES: Record<string, string> = {
  Business: "/command-centre/business", Event: "/command-centre/calendar", ContactRecord: "/command-centre/contacts",
  Document: "/command-centre/documents", FinancialEntity: "/command-centre/finance", Household: "/command-centre/households",
  Person: "/command-centre/members", Property: "/command-centre/property",
};

export const recordPage = (type: string, id: string): string | null => (RECORD_PAGES[type] ? `${RECORD_PAGES[type]}?id=${encodeURIComponent(id)}` : null);

/** The kind of record a page opens with `?id=`, if it opens one. */
export const recordTypeOf = (pathname: string): string | null =>
  Object.keys(RECORD_PAGES).find((type) => RECORD_PAGES[type] === pathname) || null;
