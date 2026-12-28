"use client";

import { useEffect, useRef, type ReactNode } from "react";
import { ChevronRight } from "lucide-react";
import { Status } from "./Status";
import { Pager, useLocalPages } from "./Pager";
import { labelFor, statusTone } from "@/lib/format";

export type RecordItem = {
  id: string;
  title: ReactNode;
  /** One or two short facts, joined with a middle dot. */
  facts?: (ReactNode | null | undefined | false)[];
  /** The raw status key; shown as words with a tone. One status per row (F.11). */
  status?: string | null;
  /** Use when the payload already carries a label for the status. */
  statusLabel?: string | null;
  /** When the colour depends on more than the status, such as a late task. */
  statusTone?: "danger" | "neutral" | "warning" | "success";
  /** A flag that changes what the person should do: past due, emergency, legal hold. */
  flag?: { label: string; tone?: "warning" | "danger" | "info" } | null;
  /** Small trailing text, e.g. a relative time. */
  aside?: ReactNode;
};

/**
 * A row is one control that opens the record (F.5). Secondary actions live on the detail.
 * Long lists show 10 at a time with page numbers.
 */
export function RecordList({
  items,
  selectedId,
  onOpen,
  empty,
  label,
}: {
  items: RecordItem[];
  selectedId?: string | null;
  onOpen: (id: string) => void;
  empty: ReactNode;
  label?: string;
}) {
  const view = useLocalPages(items);
  const { setPage, page_size: size } = view;
  // A record opened on another page (from a link): show its page, once per newly opened record,
  // so paging on while it stays open isn't undone.
  const shownFor = useRef<string | null>(null);
  useEffect(() => {
    if (!selectedId || shownFor.current === selectedId) return;
    const at = items.findIndex((x) => x.id === selectedId);
    if (at < 0) return;
    shownFor.current = selectedId;
    setPage(Math.floor(at / size) + 1);
  }, [selectedId, items, setPage, size]);
  if (items.length === 0) return <p className="empty-line">{empty}</p>;
  return (
    <>
    <ul className="record-list" aria-label={label}>
      {view.results.map((item) => {
        const facts = (item.facts || []).filter(Boolean);
        return (
          <li key={item.id}>
            <button type="button" className="record-row" aria-current={selectedId === item.id ? "true" : undefined} onClick={() => onOpen(item.id)}>
              <span className="record-main">
                <span className="record-title">{item.title}</span>
                {facts.length ? (
                  <span className="record-facts">
                    {facts.map((fact, index) => (
                      <span key={index}>{fact}</span>
                    ))}
                  </span>
                ) : null}
              </span>
              <span className="record-side">
                {item.flag ? <Status tone={item.flag.tone || "warning"}>{item.flag.label}</Status> : null}
                {item.status ? <Status tone={item.statusTone ?? statusTone(item.status)} asOnHome={Boolean(item.statusTone)}>{item.statusLabel || labelFor(item.status)}</Status> : null}
                {item.aside ? <span className="record-aside">{item.aside}</span> : null}
                <ChevronRight size={16} aria-hidden="true" className="record-chevron" />
              </span>
            </button>
          </li>
        );
      })}
    </ul>
    <Pager page={view} onChange={view.setPage} label={label ? `${label}, pages` : "Pages"} />
    </>
  );
}
