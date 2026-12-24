/**
 * A long list, 10 at a time, with page numbers underneath.
 * `PagedList` pages from the server; `LocalPages` pages a list that's already on the phone.
 */
import type { ReactNode } from "react";
import { Empty, ErrorNote, Skeleton, type Icon } from "./ui";
import { Pager } from "./Pager";
import type { Paged } from "@/lib/usePaged";
import { useLocalPages } from "@/lib/usePaged";

export function PagedList<T>({ load, empty, emptyIcon, children }: {
  load: Paged<T>;
  empty: ReactNode;
  emptyIcon?: Icon;
  children: (rows: T[]) => ReactNode;
}) {
  if (!load.data) return load.error ? <ErrorNote message={load.error} onRetry={load.refresh} /> : <Skeleton rows={4} />;
  if (!load.data.count) return <Empty icon={emptyIcon}>{empty}</Empty>;
  return (
    <>
      {load.error ? <ErrorNote message={load.error} onRetry={load.refresh} /> : null}
      {children(load.data.results)}
      <Pager page={load.data} onChange={load.setPage} />
    </>
  );
}

/**
 * `resetKey`: the search or filter, so a new one starts at page 1. `keepScroll`: for a list that
 * shares its screen with others, where jumping to the top would lose your place.
 */
export function LocalPages<T>({ rows, children, resetKey, keepScroll }: { rows: T[]; children: (rows: T[]) => ReactNode; resetKey?: string; keepScroll?: boolean }) {
  const view = useLocalPages(rows, undefined, resetKey);
  return (
    <>
      {children(view.results)}
      <Pager page={view} onChange={view.setPage} keepScroll={keepScroll} />
    </>
  );
}
