import { useEffect, useMemo, useState } from "react";
import { asPage, pageOf, withPage, PAGE_SIZE, type Page } from "./paging";
import { useApi, type Load } from "./useApi";

export type Paged<T> = Omit<Load<Page<T> | T[]>, "data"> & {
  /** The page on screen, or undefined while it loads (never the previous page's rows). */
  data: Page<T> | undefined;
  page: number;
  setPage: (page: number) => void;
};

/**
 * One page of a long list from the server, 10 at a time.
 * When `path` changes (a new search or filter) it goes back to page 1. Pass null to wait.
 */
export function usePaged<T>(path: string | null, size = PAGE_SIZE, options: { offline?: boolean } = {}): Paged<T> {
  const [page, setPage] = useState(1);
  const [base, setBase] = useState(path);
  // A new search or filter starts again at page 1.
  if (base !== path) {
    setBase(path);
    setPage(1);
  }
  const wanted = path ? withPage(path, page, size) : null;
  const load = useApi<Page<T> | T[]>(wanted, options);
  // Rows from another page or filter are not shown while the asked one loads.
  const current = load.data !== undefined && load.dataPath === wanted;
  const data = useMemo(() => (current ? asPage(load.data as Page<T> | T[], page, size) : undefined), [current, load.data, page, size]);
  return { ...load, data, page: data?.page ?? page, setPage };
}

/** A short signature of a list's first rows: it changes when a new search or filter gives other rows. */
function leading<T>(rows: T[]) {
  return rows
    .slice(0, 3)
    .map((r) => (r && typeof r === "object" && "id" in r ? String((r as { id: unknown }).id) : String(r)))
    .join("|");
}

/**
 * Pages of a list that's already on the phone (part of a bigger answer). Goes back to page 1 when
 * `resetKey` changes (pass the search or filter) or the list's first rows change; stays on a page
 * that exists when rows are removed.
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
