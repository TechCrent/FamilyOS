/**
 * Page numbers for long lists: 10 rows at a time,
 * with Previous, the page numbers and Next. The server answers `?page=N` with one page.
 */

export const PAGE_SIZE = 10;

export type Page<T> = { results: T[]; count: number; page: number; pages: number; page_size: number };

/** Adds the page to a path that may already have a query: "/x/?q=a" → "/x/?q=a&page=2&page_size=10". */
export function withPage(path: string, page: number, size = PAGE_SIZE) {
  return `${path}${path.includes("?") ? "&" : "?"}page=${page}&page_size=${size}`;
}

/** A server page, or a whole list (an endpoint not yet paged) cut into the asked page. */
export function asPage<T>(data: Page<T> | T[], page: number, size = PAGE_SIZE): Page<T> {
  if (Array.isArray(data)) return pageOf(data, page, size);
  return data;
}

/** One page of a list already on the phone. A page past the end becomes the last page. */
export function pageOf<T>(rows: T[], page: number, size = PAGE_SIZE): Page<T> {
  const pages = Math.max(1, Math.ceil(rows.length / size));
  const p = Math.min(Math.max(1, page), pages);
  return { results: rows.slice((p - 1) * size, p * size), count: rows.length, page: p, pages, page_size: size };
}

/**
 * Which numbers to show: the first, the last, and the pages around the current one, with gaps
 * ("gap") where pages are skipped. Never more than `max` numbers: `‹ 1 … 4 5 6 … 9 ›`.
 */
export function pageNumbers(page: number, pages: number, max = 5): (number | "gap")[] {
  if (pages <= max) return Array.from({ length: pages }, (_, i) => i + 1);
  const middle = Math.max(1, max - 2); // numbers between the first and the last
  let start = Math.max(2, page - Math.floor((middle - 1) / 2));
  let end = start + middle - 1;
  if (end > pages - 1) {
    end = pages - 1;
    start = Math.max(2, end - middle + 1);
  }
  const out: (number | "gap")[] = [1];
  if (start > 2) out.push("gap");
  for (let n = start; n <= end; n++) out.push(n);
  if (end < pages - 1) out.push("gap");
  out.push(pages);
  return out;
}

/** "21–30 of 84". */
export function rangeText(p: Pick<Page<unknown>, "count" | "page" | "page_size">) {
  if (!p.count) return "None";
  const from = (p.page - 1) * p.page_size + 1;
  const to = Math.min(p.count, p.page * p.page_size);
  return `${from}–${to} of ${p.count}`;
}
