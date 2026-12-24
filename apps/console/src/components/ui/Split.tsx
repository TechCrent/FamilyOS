"use client";

import { Children, isValidElement, useEffect, useId, useState, type ReactElement, type ReactNode } from "react";
import { TabStrip } from "./TabStrip";

const key = (l: string) => l.toLowerCase().replace(/[^a-z0-9]+/g, "-");

type PartProps = {
  label: string;
  count?: number;
  /** Loaded from the start though another tab is open, e.g. because it counts what is waiting in it. */
  keep?: boolean;
  children?: ReactNode;
};

/** One tab of a `Split`. Leave it out (null) when there is nothing for this person to see. */
export function Part({ children }: PartProps) {
  return <>{children}</>;
}

/**
 * A long page or record, one section at a time. Wrap each section in a `Part`; the rest is done
 * here. A tab once opened stays loaded behind the others, so a half-written form is still there on the way back.
 * Children that aren't a `Part` show above every tab.
 */
export function Split({ label, kind = "line", start, param, goTo, children, className }: {
  label: string;
  kind?: "pill" | "line";
  /** The label of the tab to open first; otherwise the first one. */
  start?: string;
  /** Keeps the open tab in the address under this name, so Refresh, Back and signing in again return to it. */
  param?: string;
  /** Opens a tab from outside: pass a new object each time. */
  goTo?: { tab: string } | null;
  children: ReactNode;
  className?: string;
}) {
  const base = useId();
  const all = Children.toArray(children);
  const parts = all.filter((c): c is ReactElement<PartProps> => isValidElement(c) && c.type === Part);
  const rest = all.filter((c) => !(isValidElement(c) && c.type === Part));
  const [chosen, setChosen] = useState<string | null>(start ?? null);
  const [seen, setSeen] = useState<string[]>([]);
  const labels = parts.map((p) => p.props.label);
  const now = chosen && labels.includes(chosen) ? chosen : labels[0];

  const names = labels.join("|");
  useEffect(() => {
    if (!param) return;
    const asked = new URLSearchParams(window.location.search).get(param);
    const found = asked && names.split("|").find((l) => key(l) === asked);
    if (found) void Promise.resolve().then(() => setChosen(found));
  }, [param, names]);

  const [gone, setGone] = useState(goTo);
  if (goTo !== gone) {
    setGone(goTo);
    if (goTo) {
      setSeen((s) => [...new Set([...s, now])]);
      setChosen(goTo.tab);
    }
  }

  if (!parts.length) return <>{rest}</>;
  return (
    <div className={["split-parts", className].filter(Boolean).join(" ")}>
      {rest}
      {parts.length > 1 ? (
        <TabStrip
          label={label}
          kind={kind}
          idBase={base}
          value={key(now)}
          tabs={parts.map((p) => ({ id: key(p.props.label), label: p.props.label, count: p.props.count }))}
          onChange={(id) => {
            setSeen((s) => [...new Set([...s, now])]);
            setChosen(labels.find((l) => key(l) === id) ?? null);
            if (param) {
              const url = new URL(window.location.href);
              url.searchParams.set(param, id);
              window.history.replaceState(null, "", url);
            }
          }}
        />
      ) : null}
      {parts.filter((p) => p.props.label === now || p.props.keep || seen.includes(p.props.label)).map((p) => (
        <div
          key={p.props.label}
          className="split-panel"
          role={parts.length > 1 ? "tabpanel" : undefined}
          id={`${base}-panel-${key(p.props.label)}`}
          aria-labelledby={parts.length > 1 ? `${base}-tab-${key(p.props.label)}` : undefined}
          hidden={p.props.label !== now}
        >
          {p}
        </div>
      ))}
    </div>
  );
}
