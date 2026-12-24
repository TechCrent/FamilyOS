"use client";

/**
 * Draws the family tree from `layoutFamilyTree` on a canvas that can be zoomed
 * and moved: drag to move, Ctrl/⌘ + scroll or pinch to zoom, or use the
 * buttons and keyboard (+, −, 0 to fit, arrow keys to move). Pointing at a
 * person lights up their partners, parents, and children. Selecting a person
 * keeps their line lit from them down to the youngest generation; selecting
 * them again opens their profile.
 */
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import type { CSSProperties, KeyboardEvent, PointerEvent } from "react";
import { Maximize2, Minus, Plus, X } from "lucide-react";
import { layoutFamilyTree, lineageFrom, type Connector, type LineStyle } from "./treeLayout";
import { siblingNote } from "@/lib/relationships";

export type CanvasPerson = { id: string; name: string; deceased: boolean; born: number | null; died: number | null; status: string; unconfirmed?: boolean };
export type CanvasEdge = { id: string; from: string; to: string; type: string };
type View = { x: number; y: number; k: number };

const MIN_ZOOM = 0.15;
const MAX_ZOOM = 2.5;
const STEP = 1.25;
const DASH: Record<LineStyle, string | undefined> = { solid: undefined, dashed: "6 4", dotted: "2 4" };
const clamp = (k: number) => Math.min(MAX_ZOOM, Math.max(MIN_ZOOM, k));

function years(p: CanvasPerson) {
  if (p.born && p.died) return `${p.born} – ${p.died}`;
  if (p.born) return p.deceased ? `${p.born} – ?` : `b. ${p.born}`;
  if (p.died) return `d. ${p.died}`;
  return p.deceased ? "Deceased" : "";
}

export function FamilyTreeCanvas({ people, relationships, siblings = [], open }: {
  people: CanvasPerson[]; relationships: CanvasEdge[]; siblings?: { a: string; b: string; type: string }[]; open: (id: string) => void;
}) {
  // Size each box for the name as drawn, including the † shown for someone who has died.
  const layout = useMemo(
    () => layoutFamilyTree(people.map((p) => ({ id: p.id, name: p.deceased ? `${p.name} †` : p.name })), relationships),
    [people, relationships],
  );
  const byId = useMemo(() => new Map(people.map((p) => [p.id, p])), [people]);
  const viewport = useRef<HTMLDivElement>(null);
  const [view, setView] = useState<View>({ x: 0, y: 0, k: 1 });
  const [active, setActive] = useState<string | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const [dragging, setDragging] = useState(false);
  const pointers = useRef(new Map<number, { x: number; y: number }>());
  const gesture = useRef<{ moved: boolean; startX: number; startY: number; pinch: number | null }>({ moved: false, startX: 0, startY: 0, pinch: null });
  const suppressClick = useRef(false);
  const fitted = useRef(true); // true while the view is the fitted one

  const fit = useCallback(() => {
    const el = viewport.current;
    if (!el || !layout.width || !layout.height) return;
    const w = el.clientWidth;
    const h = el.clientHeight;
    const k = clamp(Math.min((w - 24) / layout.width, (h - 24) / layout.height, 1));
    setView({ k, x: (w - layout.width * k) / 2, y: Math.max(12, (h - layout.height * k) / 2) });
    fitted.current = true;
  }, [layout]);

  useLayoutEffect(() => { fit(); }, [fit]);

  // Keep the tree fitted when its box changes size (window resized, panel opened),
  // until the person zooms or moves it themselves.
  useEffect(() => {
    const el = viewport.current;
    if (!el || typeof ResizeObserver === "undefined") return;
    const watch = new ResizeObserver(() => { if (fitted.current) fit(); });
    watch.observe(el);
    return () => watch.disconnect();
  }, [fit]);

  const zoomAt = useCallback((factor: number, px?: number, py?: number) => {
    const el = viewport.current;
    if (!el) return;
    fitted.current = false;
    const cx = px ?? el.clientWidth / 2;
    const cy = py ?? el.clientHeight / 2;
    setView((v) => {
      const k = clamp(v.k * factor);
      return { k, x: cx - (cx - v.x) * (k / v.k), y: cy - (cy - v.y) * (k / v.k) };
    });
  }, []);

  // Ctrl/⌘ + scroll (and trackpad pinch, which browsers report the same way) zooms.
  // Plain scrolling is left alone so the page still scrolls past the tree.
  useEffect(() => {
    const el = viewport.current;
    if (!el) return;
    const onWheel = (e: WheelEvent) => {
      if (!e.ctrlKey && !e.metaKey) return;
      e.preventDefault();
      const r = el.getBoundingClientRect();
      zoomAt(Math.exp(-e.deltaY * 0.0025), e.clientX - r.left, e.clientY - r.top);
    };
    el.addEventListener("wheel", onWheel, { passive: false });
    return () => el.removeEventListener("wheel", onWheel);
  }, [zoomAt]);

  function onPointerDown(e: PointerEvent<HTMLDivElement>) {
    if (e.pointerType === "mouse" && e.button !== 0) return;
    pointers.current.set(e.pointerId, { x: e.clientX, y: e.clientY });
    gesture.current = { moved: false, startX: e.clientX, startY: e.clientY, pinch: null };
  }
  function onPointerMove(e: PointerEvent<HTMLDivElement>) {
    const prev = pointers.current.get(e.pointerId);
    if (!prev) return;
    const g = gesture.current;
    if (!g.moved && Math.hypot(e.clientX - g.startX, e.clientY - g.startY) < 4 && pointers.current.size === 1) return;
    if (!g.moved) {
      g.moved = true;
      setDragging(true);
      e.currentTarget.setPointerCapture(e.pointerId);
    }
    pointers.current.set(e.pointerId, { x: e.clientX, y: e.clientY });
    if (pointers.current.size >= 2) {
      const [a, b] = [...pointers.current.values()];
      const dist = Math.hypot(a.x - b.x, a.y - b.y);
      const r = e.currentTarget.getBoundingClientRect();
      if (g.pinch) zoomAt(dist / g.pinch, (a.x + b.x) / 2 - r.left, (a.y + b.y) / 2 - r.top);
      g.pinch = dist;
      return;
    }
    const dx = e.clientX - prev.x;
    const dy = e.clientY - prev.y;
    fitted.current = false;
    setView((v) => ({ ...v, x: v.x + dx, y: v.y + dy }));
  }
  function onPointerUp(e: PointerEvent<HTMLDivElement>) {
    pointers.current.delete(e.pointerId);
    if (gesture.current.moved) suppressClick.current = true;
    setDragging(false);
    if (pointers.current.size < 2) gesture.current.pinch = null;
  }
  function onKeyDown(e: KeyboardEvent<HTMLDivElement>) {
    const pan: Record<string, [number, number]> = { ArrowLeft: [60, 0], ArrowRight: [-60, 0], ArrowUp: [0, 60], ArrowDown: [0, -60] };
    if (e.target !== e.currentTarget && e.key.startsWith("Arrow")) return;
    if (e.key === "+" || e.key === "=") zoomAt(STEP);
    else if (e.key === "-" || e.key === "_") zoomAt(1 / STEP);
    else if (e.key === "0") fit();
    else if (e.key === "Escape" && chosen) setSelected(null);
    else if (pan[e.key]) {
      fitted.current = false;
      setView((v) => ({ ...v, x: v.x + pan[e.key][0], y: v.y + pan[e.key][1] }));
    } else return;
    e.preventDefault();
  }

  function printTree() {
    fit();
    requestAnimationFrame(() => requestAnimationFrame(() => window.print()));
  }

  // A selection only counts while that person is drawn (a branch filter can hide them).
  const chosen = selected && layout.nodes.some((n) => n.id === selected) ? selected : null;
  const besides = siblings.filter((s) => s.a === chosen || s.b === chosen).map((s) => {
    const note = siblingNote(s.type);
    return `${byId.get(s.a === chosen ? s.b : s.a)?.name || "Someone"}${note ? ` (${note.toLowerCase()})` : ""}`;
  });
  const lineage = useMemo(() => (chosen ? lineageFrom(chosen, relationships) : null), [chosen, relationships]);

  // What is lit: the selected person's line of descent, or else whoever is pointed at
  // and the people one line away from them. Everything else fades.
  const focus = chosen ?? active;
  const highlight = useMemo(() => {
    if (lineage) {
      const lit = (c: Connector) => (c.kind === "partner" ? c.people.some((p) => lineage.has(p)) : c.parents.some((p) => lineage.has(p)));
      const shown = new Set(lineage);
      for (const c of layout.connectors) if (c.kind === "partner" && lit(c)) for (const p of c.people) shown.add(p);
      return { lit, shown, accent: lineage };
    }
    if (!active) return null;
    const shown = new Set<string>([active]);
    for (const c of layout.connectors) if (c.people.includes(active)) for (const p of c.people) shown.add(p);
    return { lit: (c: Connector) => c.people.includes(active), shown, accent: new Set<string>() };
  }, [lineage, active, layout]);
  const chosenPerson = chosen ? byId.get(chosen) : undefined;
  const descendants = lineage ? lineage.size - 1 : 0;

  const control: CSSProperties = { minWidth: 36, minHeight: 36, padding: "0 8px", display: "inline-flex", alignItems: "center", justifyContent: "center" };

  return (
    <div>
      <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 8, flexWrap: "wrap", marginBottom: 8 }}>
        <p className="muted" style={{ margin: 0, fontSize: 13 }}>Drag to move · Ctrl/⌘ + scroll or pinch to zoom · select a name to light up their line · select it again to open their profile</p>
        <div role="group" aria-label="Zoom" style={{ display: "flex", alignItems: "center", gap: 4 }}>
          <button type="button" className="button secondary" style={control} aria-label="Zoom out" title="Zoom out" disabled={view.k <= MIN_ZOOM} onClick={() => zoomAt(1 / STEP)}><Minus size={16} aria-hidden="true" /></button>
          <span aria-live="polite" aria-label="Zoom level" style={{ minWidth: 48, textAlign: "center", fontVariantNumeric: "tabular-nums", fontSize: 13 }}>{Math.round(view.k * 100)}%</span>
          <button type="button" className="button secondary" style={control} aria-label="Zoom in" title="Zoom in" disabled={view.k >= MAX_ZOOM} onClick={() => zoomAt(STEP)}><Plus size={16} aria-hidden="true" /></button>
          <button type="button" className="button secondary" style={{ ...control, gap: 6 }} onClick={fit} title="Fit the whole tree"><Maximize2 size={16} aria-hidden="true" />Fit</button>
          <button type="button" className="button secondary" style={control} onClick={printTree}>Print</button>
        </div>
      </div>
      <div
        aria-live="polite"
        style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap", minHeight: 36, marginBottom: 8, fontSize: 13 }}
      >
        {chosenPerson ? (
          <>
            <span>
              <strong>{chosenPerson.name}</strong>
              <span className="muted"> · line lit down to the youngest generation · {descendants === 0 ? "no descendants recorded" : `${descendants} ${descendants === 1 ? "descendant" : "descendants"}`}</span>
              {besides.length ? <span className="muted"> · Siblings: {besides.join(", ")}</span> : null}
            </span>
            <button type="button" className="button secondary" style={control} onClick={() => open(chosenPerson.id)}>Open profile</button>
            <button type="button" className="button secondary" style={{ ...control, gap: 6 }} onClick={() => setSelected(null)} title="Clear the selection (Esc)">
              <X size={16} aria-hidden="true" />Clear
            </button>
          </>
        ) : (
          <span className="muted">No one selected.</span>
        )}
      </div>
      <div
        ref={viewport}
        role="region"
        aria-label="Family tree drawing"
        tabIndex={0}
        onPointerDown={onPointerDown}
        onPointerMove={onPointerMove}
        onPointerUp={onPointerUp}
        onPointerCancel={onPointerUp}
        onClickCapture={(e) => {
          if (suppressClick.current) { e.stopPropagation(); e.preventDefault(); suppressClick.current = false; }
        }}
        onClick={(e) => {
          // A plain click on empty space clears the selection; a drag never does.
          if (!e.defaultPrevented && !(e.target as Element).closest("button")) setSelected(null);
        }}
        onKeyDown={onKeyDown}
        style={{
          position: "relative", overflow: "hidden", height: "min(70vh, 680px)", minHeight: 320, border: "1px solid var(--border)",
          borderRadius: 12, background: "var(--bg)", touchAction: "none", cursor: dragging ? "grabbing" : "grab", userSelect: "none",
        }}
      >
        <div style={{ position: "absolute", left: 0, top: 0, width: layout.width, height: layout.height, transformOrigin: "0 0", transform: `translate(${view.x}px, ${view.y}px) scale(${view.k})` }}>
          <svg width={layout.width} height={layout.height} aria-hidden="true" style={{ position: "absolute", inset: 0, overflow: "visible" }}>
            {layout.connectors.map((c) => {
              const lit = highlight ? highlight.lit(c) : false;
              return (
                <path
                  key={c.key}
                  d={c.d}
                  fill="none"
                  stroke={lit ? "var(--accent)" : "var(--text-muted)"}
                  strokeWidth={lit ? 2.5 : 1.5}
                  strokeDasharray={DASH[c.line]}
                  strokeLinecap="round"
                  opacity={highlight && !lit ? 0.2 : 1}
                  style={lit && chosen ? { filter: "drop-shadow(0 0 3px var(--accent))" } : undefined}
                />
              );
            })}
          </svg>
          {layout.nodes.map((n) => {
            const p = byId.get(n.id)!;
            const meta = [years(p), p.unconfirmed ? "To confirm" : p.status === "pending" ? "Pending review" : ""].filter(Boolean).join(" · ");
            const shown = highlight ? highlight.shown.has(n.id) : true;
            const isFocus = n.id === focus;
            const onLine = highlight?.accent.has(n.id) ?? false;
            return (
              <button
                key={n.id}
                type="button"
                title={`${p.name}${meta ? ` · ${meta}` : ""}`}
                aria-pressed={n.id === chosen}
                onClick={() => (n.id === chosen ? open(n.id) : setSelected(n.id))}
                onPointerEnter={() => setActive(n.id)}
                onPointerLeave={() => setActive((a) => (a === n.id ? null : a))}
                onFocus={() => setActive(n.id)}
                onBlur={() => setActive((a) => (a === n.id ? null : a))}
                style={{
                  position: "absolute", left: n.x, top: n.y, width: n.width, height: n.height, padding: "6px 10px",
                  display: "flex", flexDirection: "column", justifyContent: "center", alignItems: "center", gap: 2,
                  borderRadius: 10, border: `1px ${p.status === "pending" ? "dashed" : "solid"} ${isFocus || onLine ? "var(--accent)" : "var(--border)"}`,
                  background: "var(--surface)", color: "var(--text)", cursor: "pointer", font: "inherit",
                  boxShadow: isFocus && chosen ? "0 0 0 2px var(--accent), 0 0 14px var(--accent)" : isFocus ? "0 0 0 2px var(--accent)" : onLine ? "0 0 8px var(--accent)" : undefined,
                  opacity: shown ? 1 : 0.45, transition: "opacity 120ms, box-shadow 120ms",
                }}
              >
                <span style={{ fontWeight: 600, fontSize: 14, lineHeight: "18px", maxWidth: "100%", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                  {p.name}{p.deceased ? " †" : ""}
                </span>
                {p.unconfirmed ? <span aria-hidden="true" style={WAITING_DOT} /> : null}
                {meta ? <span className="muted" style={{ fontSize: 12, lineHeight: "16px", whiteSpace: "nowrap" }}>{meta}</span> : null}
              </button>
            );
          })}
        </div>
      </div>
      <p className="muted" style={{ fontSize: 13, display: "flex", gap: 16, flexWrap: "wrap", alignItems: "center", margin: "8px 0 0" }}>
        <Legend dash={undefined} label="Married / birth parent" />
        <Legend dash={DASH.dashed} label="Former partner / adoptive parent" />
        <Legend dash={DASH.dotted} label="Step-parent, or brother and sister side by side" />
        {people.some((p) => p.unconfirmed) ? (
          <span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}><span aria-hidden="true" style={{ ...WAITING_DOT, position: "static" }} />Waiting for someone else to confirm</span>
        ) : null}
      </p>
      {layout.unlinked.length && people.length > 1 ? (
        <p className="muted" style={{ margin: "8px 0 0", fontSize: 13 }}>
          {layout.unlinked.length === 1 ? "1 person isn't" : `${layout.unlinked.length} people aren't`} linked to anyone yet. Open their profile and record a relationship to connect them.
        </p>
      ) : null}
    </div>
  );
}

/** Added by one person, and not yet confirmed by another. */
const WAITING_DOT = { position: "absolute", top: -5, right: -5, width: 12, height: 12, borderRadius: "50%", background: "var(--accent)", border: "2px solid var(--bg)" } as const;

function Legend({ dash, label }: { dash: string | undefined; label: string }) {
  return (
    <span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
      <svg width="28" height="8" aria-hidden="true"><line x1="1" y1="4" x2="27" y2="4" stroke="var(--text-muted)" strokeWidth="1.5" strokeDasharray={dash} /></svg>
      {label}
    </span>
  );
}
