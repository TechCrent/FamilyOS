"use client";

import { useId, useState, type ReactNode } from "react";
import { ChevronDown } from "lucide-react";

/**
 * A list that starts collapsed to its first item (callers put the most recent first),
 * with a button to show the rest. Used wherever one person has several phones,
 * sessions and the like, so long lists don't bury the page.
 */
export function ExpandableList<T>({
  items,
  keyOf,
  render,
  noun,
  className = "plain-list",
}: {
  items: T[];
  keyOf: (item: T) => string;
  render: (item: T) => ReactNode;
  /** Singular and plural, e.g. ["phone", "phones"]. */
  noun: [string, string];
  className?: string;
}) {
  const [open, setOpen] = useState(false);
  const id = useId();
  const shown = open ? items : items.slice(0, 1);
  const more = items.length - 1;
  return (
    <div className="expandable">
      <ul className={className} id={id}>
        {shown.map((item) => (
          <li key={keyOf(item)}>{render(item)}</li>
        ))}
      </ul>
      {more > 0 ? (
        <button type="button" className="expand-toggle" aria-expanded={open} aria-controls={id} onClick={() => setOpen((v) => !v)}>
          <ChevronDown size={16} aria-hidden="true" className="expand-chevron" />
          {open ? `Show only the latest ${noun[0]}` : `Show ${more} more ${more === 1 ? noun[0] : noun[1]}`}
        </button>
      ) : null}
    </div>
  );
}
