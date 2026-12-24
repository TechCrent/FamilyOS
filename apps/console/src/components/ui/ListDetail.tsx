"use client";

import { useCallback, type ReactNode } from "react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { ArrowLeft } from "lucide-react";

/**
 * The open record lives in `?id=` (decision N4) so Refresh and Back keep it.
 * Other query parameters are preserved.
 */
export function useOpenRecord(param = "id"): [string | null, (id: string | null) => void] {
  const params = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();
  const open = params.get(param);
  const setOpen = useCallback(
    (id: string | null) => {
      const next = new URLSearchParams(params.toString());
      if (id) next.set(param, id);
      else next.delete(param);
      const query = next.toString();
      // Opening a record is a navigation people expect Back to undo; closing is not.
      const url = query ? `${pathname}?${query}` : pathname;
      if (id) router.push(url, { scroll: false });
      else router.replace(url, { scroll: false });
    },
    [params, router, pathname, param],
  );
  return [open, setOpen];
}

/**
 * A list beside the open record on wide screens; one at a time with Back on narrow ones.
 * With nothing open, the detail pane shows `placeholder` (wide screens only).
 */
export function ListDetail({
  list,
  detail,
  open,
  onBack,
  placeholder = "Choose an item to see it here.",
  backLabel = "Back to the list",
}: {
  list: ReactNode;
  detail: ReactNode;
  open: boolean;
  onBack: () => void;
  placeholder?: ReactNode;
  backLabel?: string;
}) {
  return (
    <div className={open ? "list-detail is-open" : "list-detail"}>
      <section className="list-detail-list" aria-label="List">
        {list}
      </section>
      <section className="list-detail-detail" aria-live="polite">
        {open ? (
          <>
            <button type="button" className="list-detail-back ui-btn quiet small" onClick={onBack}>
              <ArrowLeft size={16} aria-hidden="true" />
              {backLabel}
            </button>
            {detail}
          </>
        ) : (
          <div className="list-detail-placeholder muted">{placeholder}</div>
        )}
      </section>
    </div>
  );
}
