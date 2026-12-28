/** The Finance overview groups its books: Funds, Businesses, Properties, Personal. */

export type BookGroup = "funds" | "businesses" | "properties" | "personal";

export const BOOK_GROUPS: { id: BookGroup; label: string }[] = [
  { id: "funds", label: "Funds" },
  { id: "businesses", label: "Businesses" },
  { id: "properties", label: "Properties" },
  { id: "personal", label: "Personal" },
];

type Groupable = { entity_type: string; personal?: boolean; group?: BookGroup | null };

/** The server's own answer when it gives one (a fund a business uses sits with the businesses); else from the kind of book. */
export function groupOf(book: Groupable): BookGroup {
  if (book.group) return book.group;
  if (book.personal || book.entity_type === "person") return "personal";
  if (book.entity_type === "business") return "businesses";
  if (book.entity_type === "property") return "properties";
  return "funds";
}

/** The books in their groups, in the usual order; a group with no books is left out. */
export function groupBooks<T extends Groupable>(books: T[]): { group: BookGroup; label: string; books: T[] }[] {
  return BOOK_GROUPS.map((g) => ({ group: g.id, label: g.label, books: books.filter((b) => groupOf(b) === g.id) })).filter((g) => g.books.length > 0);
}
