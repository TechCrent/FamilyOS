"use client";

/**
 * The "you are here" trail at the very top of a page, shown whenever something nested is open.
 * The shell mounts one provider and one trail. A view that is open calls `useCrumb(level, label, close)`; `close`
 * leaves that level and goes up to the one above it. Pressing an earlier item goes back to exactly that level.
 */
import { createContext, Fragment, useContext, useEffect, useId, useMemo, useRef, useState, type ReactNode } from "react";
import { usePathname } from "next/navigation";
import { ChevronRight } from "lucide-react";
import { buildTrail, pageLabelFor, type Crumb } from "@/lib/crumbs";
import { CIRCLE_ITEMS, NAV_ITEMS, SHELL_LINKS } from "@/components/shell/navigation";

type Actions = { put: (crumb: Crumb) => void; drop: (key: string) => void };
const CrumbList = createContext<Crumb[]>([]);
const CrumbActions = createContext<Actions | null>(null);

export function CrumbProvider({ children }: { children: ReactNode }) {
  const [crumbs, setCrumbs] = useState<Crumb[]>([]);
  // Stable, so a view's effect does not run again every time any crumb changes.
  const actions = useMemo<Actions>(() => ({
    put: (c) => setCrumbs((all) => [...all.filter((x) => x.key !== c.key), c]),
    drop: (key) => setCrumbs((all) => (all.some((x) => x.key === key) ? all.filter((x) => x.key !== key) : all)),
  }), []);
  return (
    <CrumbActions.Provider value={actions}>
      <CrumbList.Provider value={crumbs}>{children}</CrumbList.Provider>
    </CrumbActions.Provider>
  );
}

/**
 * Tell the trail a level is open. `level` counts from the outside in (1 = the record, 2 = its tab, 3 and up = what
 * opens inside). Nothing happens without a label or when `active` is false.
 */
export function useCrumb(level: number, label: string | null | undefined, close: () => void, active = true) {
  const actions = useContext(CrumbActions);
  const key = useId();
  const closeRef = useRef(close);
  useEffect(() => { closeRef.current = close; });
  const put = actions?.put;
  const drop = actions?.drop;
  const text = active && label ? label : "";
  useEffect(() => {
    if (!put || !drop) return;
    if (!text) { drop(key); return; }
    put({ key, level, label: text, close: () => closeRef.current() });
    return () => drop(key);
  }, [put, drop, key, level, text]);
}

const PAGES = [...NAV_ITEMS, ...CIRCLE_ITEMS, ...SHELL_LINKS];

export function CrumbTrail() {
  const crumbs = useContext(CrumbList);
  const pathname = usePathname();
  const items = buildTrail(pageLabelFor(pathname, PAGES), crumbs);
  if (items.length === 0) return null;
  return (
    <nav className="crumbs" aria-label="You are here">
      <ol>
        {items.map((item, i) => (
          <Fragment key={`${i}-${item.label}`}>
            <li>
              {item.go ? (
                <button type="button" className="crumb-link" title={item.label} onClick={item.go}>{item.label}</button>
              ) : (
                <span className="crumb-here" aria-current="page" title={item.label}>{item.label}</span>
              )}
              {i < items.length - 1 ? <ChevronRight size={14} aria-hidden="true" className="crumb-sep" /> : null}
            </li>
          </Fragment>
        ))}
      </ol>
    </nav>
  );
}

/** Several levels at once (a part inside a floor inside a building). Each item's `close` goes up one step from it. */
export function useCrumbList(level: number, items: { id: string; label: string; close: () => void }[], active = true) {
  const actions = useContext(CrumbActions);
  const closers = useRef<(() => void)[]>([]);
  useEffect(() => { closers.current = items.map((x) => x.close); });
  const put = actions?.put;
  const drop = actions?.drop;
  const base = useId();
  const shape = active ? items.map((x) => `${x.id}\u0000${x.label}`).join("\u0001") : "";
  useEffect(() => {
    if (!put || !drop || !shape) return;
    const entries = shape.split("\u0001").map((s) => s.split("\u0000"));
    const keys = entries.map((_, i) => `${base}:${i}`);
    entries.forEach(([, label], i) => put({ key: keys[i], level: level + i / 100, label, close: () => closers.current[i]?.() }));
    return () => keys.forEach(drop);
  }, [put, drop, base, level, shape]);
}
