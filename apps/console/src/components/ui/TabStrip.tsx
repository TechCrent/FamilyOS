"use client";

import { useEffect, useLayoutEffect, useRef, type KeyboardEvent, type ReactNode } from "react";

export type TabItem = { id: string; label: ReactNode; count?: number };

/**
 * The one row of tabs the console uses. `pill`: the page's own tabs, with a light pill that slides to the chosen one.
 * `line`: tabs inside a record, with a green line that slides. Arrow keys, Home and End move between them.
 */
export function TabStrip({ tabs, value, onChange, label, kind = "pill", idBase }: {
  tabs: TabItem[];
  value: string;
  onChange: (id: string) => void;
  label: string;
  kind?: "pill" | "line";
  /** Links each tab to its panel: `${idBase}-tab-x` controls `${idBase}-panel-x`; "" for plain `tab-x` and `panel-x`. */
  idBase?: string;
}) {
  const row = useRef<HTMLDivElement>(null);
  const mark = useRef<HTMLSpanElement>(null);

  useLayoutEffect(() => {
    const place = () => {
      const chosen = row.current?.querySelector<HTMLElement>('[aria-selected="true"]');
      const el = mark.current;
      if (!el) return;
      if (!chosen || !chosen.offsetWidth) {
        el.style.opacity = "0";
        return;
      }
      const first = el.style.opacity !== "1";
      if (first) el.style.transition = "none"; // appear in place; only slide between tabs
      el.style.width = `${chosen.offsetWidth}px`;
      el.style.height = `${chosen.offsetHeight}px`;
      el.style.transform = `translate(${chosen.offsetLeft}px, ${chosen.offsetTop}px)`;
      el.style.opacity = "1";
      if (first) {
        void el.offsetWidth;
        el.style.transition = "";
      }
    };
    place();
    const watch = new ResizeObserver(place);
    if (row.current) {
      watch.observe(row.current);
      row.current.querySelectorAll('[role="tab"]').forEach((t) => watch.observe(t)); // web fonts change the widths
    }
    return () => watch.disconnect();
  }, [value, tabs]);

  // On a narrow screen the row scrolls sideways: keep the chosen tab in sight, without moving the page.
  useEffect(() => {
    const box = row.current;
    if (!box) return;
    const show = (behavior: ScrollBehavior) => {
      const chosen = box.querySelector<HTMLElement>('[aria-selected="true"]');
      if (!chosen || box.scrollWidth <= box.clientWidth) return;
      box.scrollTo({ left: chosen.offsetLeft - (box.clientWidth - chosen.offsetWidth) / 2, behavior });
    };
    show("smooth");
    let width = box.clientWidth;
    const watch = new ResizeObserver(() => {
      if (box.clientWidth === width) return;
      width = box.clientWidth;
      show("instant"); // the window was resized or the phone turned
    });
    watch.observe(box);
    return () => watch.disconnect();
  }, [value]);

  function onKey(event: KeyboardEvent) {
    const at = tabs.findIndex((t) => t.id === value);
    const to = event.key === "ArrowRight" ? (at + 1) % tabs.length
      : event.key === "ArrowLeft" ? (at - 1 + tabs.length) % tabs.length
        : event.key === "Home" ? 0 : event.key === "End" ? tabs.length - 1 : -1;
    if (to < 0) return;
    event.preventDefault();
    onChange(tabs[to].id);
    row.current?.querySelectorAll<HTMLElement>('[role="tab"]')[to]?.focus();
  }

  const prefix = idBase ? `${idBase}-` : "";
  const chosenShown = tabs.some((t) => t.id === value);
  return (
    <div ref={row} className={`tabstrip ${kind}`} role="tablist" aria-label={label} onKeyDown={onKey}>
      <span ref={mark} className="tabstrip-mark" aria-hidden="true" />
      {tabs.map((tab, i) => (
        <button
          key={tab.id}
          type="button"
          role="tab"
          id={idBase === undefined ? undefined : `${prefix}tab-${tab.id}`}
          aria-controls={idBase !== undefined && value === tab.id ? `${prefix}panel-${tab.id}` : undefined}
          aria-selected={value === tab.id}
          tabIndex={value === tab.id || (!chosenShown && i === 0) ? 0 : -1}
          onClick={() => onChange(tab.id)}
        >
          {tab.label}
          {tab.count ? <span className="tabstrip-count num">{tab.count}</span> : null}
        </button>
      ))}
    </div>
  );
}
