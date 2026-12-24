"use client";

/**
 * Previous, page numbers and Next under a long list:
 * `‹ Previous 1 … 4 5 6 7 8 … 20 Next ›` and "41–50 of 196". Hidden when everything fits.
 */
import { useEffect, useMemo, useState } from "react";
import { ChevronLeft, ChevronRight } from "lucide-react";
import { pageNumbers, pageOf, rangeText, PAGE_SIZE, type Page } from "@/lib/paging";

export function Pager({ page, onChange, label = "Pages" }: {
  page: Pick<Page<unknown>, "count" | "page" | "pages" | "page_size"> | undefined;
  onChange: (page: number) => void;
  label?: string;
}) {
  if (!page || page.pages <= 1) return null;
  const go = (n: number) => {
    if (n >= 1 && n <= page.pages && n !== page.page) onChange(n);
  };
  return (
    <nav className="pager" aria-label={label}>
      <button type="button" className="pager-step" onClick={() => go(page.page - 1)} disabled={page.page <= 1}>
        <ChevronLeft size={16} aria-hidden /> Previous
      </button>
      <span className="pager-numbers">
        {pageNumbers(page.page, page.pages).map((n, i) =>
          n === "gap" ? (
            <span key={`gap${i}`} className="pager-gap" aria-hidden>…</span>
          ) : (
            <button key={n} type="button" className="pager-number" aria-current={n === page.page ? "page" : undefined} aria-label={`Page ${n}`} onClick={() => go(n)}>
              {n}
            </button>
          ),
        )}
      </span>
      <button type="button" className="pager-step" onClick={() => go(page.page + 1)} disabled={page.page >= page.pages}>
        Next <ChevronRight size={16} aria-hidden />
      </button>
      <span className="pager-range">{rangeText(page)}</span>
    </nav>
  );
}

/** A short signature of a list's first rows: it changes when a new search or filter gives other rows. */
function leading<T>(rows: T[]) {
  return rows
    .slice(0, 3)
    .map((r) => (r && typeof r === "object" && "id" in r ? String((r as { id: unknown }).id) : String(r)))
    .join("|");
}

/**
 * Pages of a list already loaded. Goes back to page 1 when `resetKey` changes (pass the search or
 * filter) or the list's first rows change; stays on a page that exists when rows are removed.
 */
export function useLocalPages<T>(rows: T[], size = PAGE_SIZE, resetKey?: string) {
  const [page, setPage] = useState(1);
  const key = resetKey ?? leading(rows);
  const [seen, setSeen] = useState(key);
  if (seen !== key) {
    setSeen(key);
    setPage(1);
  }
  const view = useMemo(() => pageOf(rows, page, size), [rows, page, size]);
  useEffect(() => {
    if (view.page !== page) setPage(view.page);
  }, [view.page, page]);
  return { ...view, setPage };
}

/** A list already loaded, shown 10 at a time with page numbers underneath. */
export function LocalPages<T>({ rows, children, label }: { rows: T[]; children: (page: T[]) => React.ReactNode; label?: string }) {
  const view = useLocalPages(rows);
  return (
    <>
      {children(view.results)}
      <Pager page={view} onChange={view.setPage} label={label} />
    </>
  );
}