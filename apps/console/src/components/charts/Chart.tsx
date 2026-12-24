"use client";

/**
 * D19 charts for the console. The server names each source's form; this draws it:
 *   kpi      one hero number              tiles    a few numbers side by side
 *   donut    one whole in up to 6 parts   meter    part of a whole (paid of due, seats filled)
 *   ranked   bars, largest first          bars     bars in the source's own order
 *   columns  counts over time             area     an amount over time
 *   grouped  months or things, each with two or three series (in / out, planned / spent)
 * Colours are the validated --series-N tokens (globals.css); text always uses text tokens. Every chart has a hover
 * readout, a legend when there are two or more series, and a table view.
 */
import { useEffect, useMemo, useRef, useState } from "react";
import {
  allZero, arc, moneyTone, axisLabels, chartKind, formatTick, isMoney, labelEvery, formatValue, grouped, meter, niceScale, parts, segments, shortGroups,
  unitWord, visibleRows, type ChartRow, type Grouped,
} from "@/lib/chartModel";

const SERIES = [1, 2, 3, 4, 5, 6].map((n) => `var(--series-${n})`);
const GRID = "var(--grid-line)";
const MONEY = { in: "var(--money-in)", out: "var(--money-out)" } as const;

/** One-colour charts: green for money in, red for money out, else the first series colour. */
function toneColor(tone?: string) {
  return tone === "in" ? MONEY.in : tone === "out" ? MONEY.out : SERIES[0];
}

/** Each series' colour: money in green, money out red, the rest from the palette in order. */
function seriesColors(names: string[]) {
  return names.map((n, j) => {
    const t = moneyTone(n);
    return t ? MONEY[t] : SERIES[j];
  });
}
const INK = "var(--ink)";
const SOFT = "var(--text-secondary)";

export type ChartProps = {
  chart: string;
  rows: ChartRow[];
  unit: string;
  summable?: boolean;
  estimate?: boolean;
  /** Smaller, no axes or table switch: for board cards and Home. */
  compact?: boolean;
  title?: string;
  /** Some small groups were hidden: totals and shares are only of what is shown. */
  partial?: boolean;
  /** "in" or "out" for a one-colour money chart. */
  tone?: string;
};

export function Chart(props: ChartProps) {
  const [table, setTable] = useState(false);
  const kind = chartKind(props.chart);
  const drawable = visibleRows(props.rows);
  if (!drawable.length) return null;
  const tableable = !props.compact && kind !== "kpi";
  return (
    <figure className="d19-chart" style={{ margin: 0 }} aria-label={props.title}>
      {table && tableable ? <ChartTable {...props} /> : <Body {...props} kind={kind} />}
      {tableable ? (
        <div style={{ display: "flex", justifyContent: "flex-end", marginTop: 6 }}>
          <button type="button" className="btn ghost" style={{ fontSize: 12, padding: "2px 8px" }} onClick={() => setTable(!table)}
            aria-pressed={table}>
            {table ? "Show chart" : "Show table"}
          </button>
        </div>
      ) : null}
    </figure>
  );
}

function Body(props: ChartProps & { kind: ReturnType<typeof chartKind> }) {
  const { kind, rows, unit, compact, estimate, summable, partial } = props;
  const color = toneColor(props.tone);
  if (allZero(rows) && !["kpi", "tiles", "meter"].includes(kind)) {
    return <p className="muted" style={{ margin: "4px 0", fontSize: 13 }}>Every figure here is 0 for now.</p>;
  }
  switch (kind) {
    case "kpi":
      return <Hero value={visibleRows(rows)[0]?.value ?? 0} unit={unit} compact={compact} />;
    case "tiles":
      return <Tiles rows={rows} unit={unit} compact={compact} />;
    case "donut":
      return <Donut rows={rows} unit={unit} compact={compact} partial={partial} />;
    case "meter": {
      const m = partial ? null : meter(rows, summable);
      return m ? <Meter color={color} m={m} unit={unit} compact={compact} /> : <HBars color={color} rows={rows} unit={unit} compact={compact} estimate={estimate} />;
    }
    case "columns":
      return <Columns color={color} rows={rows} unit={unit} compact={compact} estimate={estimate} />;
    case "area":
      return <Area color={color} rows={rows} unit={unit} compact={compact} estimate={estimate} />;
    case "grouped": {
      const g = grouped(rows);
      if (!g) return <HBars color={color} rows={rows} unit={unit} compact={compact} estimate={estimate} />;
      return shortGroups(g.groups)
        ? <GroupedColumns g={g} unit={unit} compact={compact} estimate={estimate} />
        : <GroupedBars g={g} unit={unit} compact={compact} estimate={estimate} />;
    }
    case "ranked":
      return <HBars color={color} rows={rows} unit={unit} compact={compact} estimate={estimate} ranked />;
    default:
      return <HBars color={color} rows={rows} unit={unit} compact={compact} estimate={estimate} />;
  }
}

/* ---------- size ---------- */

function useWidth<T extends HTMLElement>(fallback = 320) {
  const ref = useRef<T>(null);
  const [width, setWidth] = useState(fallback);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    setWidth(el.clientWidth || fallback);
    const obs = new ResizeObserver(([entry]) => setWidth(Math.round(entry.contentRect.width) || fallback));
    obs.observe(el);
    return () => obs.disconnect();
  }, [fallback]);
  return [ref, width] as const;
}

/* ---------- numbers ---------- */

function Hero({ value, unit, compact }: { value: number; unit: string; compact?: boolean }) {
  return (
    <div style={{ padding: compact ? 0 : "6px 0" }}>
      <span style={{ fontSize: compact ? 32 : 52, fontWeight: 650, lineHeight: 1, color: INK }}>{formatValue(value, unit)}</span>
      {unitWord(unit) ? <span style={{ marginLeft: 8, color: SOFT, fontSize: compact ? 13 : 15 }}>{unitWord(unit, value)}</span> : null}
    </div>
  );
}

function Tiles({ rows, unit, compact }: { rows: ChartRow[]; unit: string; compact?: boolean }) {
  const shown = visibleRows(rows);
  return (
    <div style={{ display: "grid", gridTemplateColumns: `repeat(${Math.min(shown.length, 3)}, minmax(0, 1fr))`, gap: 10 }}>
      {shown.map((r, i) => (
        <div key={`${r.label}-${i}`} style={{ border: "1px solid var(--border)", borderRadius: 8, padding: compact ? "8px 10px" : "12px 14px" }}>
          <div style={{ fontSize: 12, color: SOFT }}>{r.label}</div>
          <div style={{ fontSize: compact ? 22 : 30, fontWeight: 650, color: INK, lineHeight: 1.15 }}>{formatValue(r.value, unit)}</div>
        </div>
      ))}
    </div>
  );
}

/* ---------- part of a whole ---------- */

function Donut({ rows, unit, compact, partial }: { rows: ChartRow[]; unit: string; compact?: boolean; partial?: boolean }) {
  const { parts: list, total } = parts(rows, 6);
  const [hover, setHover] = useState<number | null>(null);
  const size = compact ? 96 : 148;
  const r = size / 2;
  const inner = r - (compact ? 14 : 20);
  const segs = segments(list.map((p) => p.share), 2, r);
  const focus = hover !== null ? list[hover] ?? null : null;
  return (
    <div style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: compact ? 12 : 20 }}>
      <div style={{ position: "relative", width: size, height: size, flex: "none" }}>
        <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`} role="img"
          aria-label={list.map((p) => `${p.label}: ${formatValue(p.value, unit)} (${Math.round(p.share * 100)}%)`).join(", ")}>
          {list.map((p, i) => {
            const { a0, a1 } = segs[i];
            const d = a1 - a0 >= Math.PI * 2 - 0.001
              ? `${arc(r, r, r, inner, 0, Math.PI)} ${arc(r, r, r, inner, Math.PI, Math.PI * 2)}`
              : arc(r, r, r, inner, a0, a1);
            return (
              <path key={`${p.label}-${i}`} d={d} fill={p.other ? "var(--text-muted, #8a8a8a)" : SERIES[i]}
                opacity={hover === null || hover === i ? 1 : 0.35}
                onMouseEnter={() => setHover(i)} onMouseLeave={() => setHover(null)} style={{ transition: "opacity 120ms" }} />
            );
          })}
        </svg>
        <div style={{ position: "absolute", inset: 0, display: "grid", placeItems: "center", textAlign: "center", pointerEvents: "none" }}>
          <div>
            <div style={{ fontSize: compact ? 16 : 24, fontWeight: 650, color: INK, lineHeight: 1.1 }}>
              {focus ? `${Math.round(focus.share * 100)}%` : formatValue(total, unit)}
            </div>
            {!compact ? (
              <div style={{ fontSize: 11, color: SOFT, maxWidth: inner * 1.6, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                {focus ? focus.label : partial ? "of those shown" : unitWord(unit, total) || "total"}
              </div>
            ) : null}
          </div>
        </div>
      </div>
      <ul style={{ listStyle: "none", margin: 0, padding: 0, display: "grid", gap: compact ? 2 : 6, flex: "1 1 150px", minWidth: 0 }}>
        {list.map((p, i) => (
          <li key={`${p.label}-${i}`} onMouseEnter={() => setHover(i)} onMouseLeave={() => setHover(null)}
            style={{ display: "grid", gridTemplateColumns: "10px minmax(0, 1fr) auto auto", alignItems: "center", gap: 8, fontSize: compact ? 12 : 13,
              opacity: hover === null || hover === i ? 1 : 0.55 }}>
            <span style={{ width: 10, height: 10, borderRadius: 3, background: p.other ? "var(--text-muted, #8a8a8a)" : SERIES[i] }} />
            <span style={{ color: INK, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }} title={p.label}>{p.label}</span>
            <span className="num" style={{ color: INK, fontVariantNumeric: "tabular-nums" }}>{formatValue(p.value, unit)}</span>
            {!compact ? <span className="num" style={{ color: SOFT, fontVariantNumeric: "tabular-nums", minWidth: 34, textAlign: "right" }}>{Math.round(p.share * 100)}%</span> : <span />}
          </li>
        ))}
      </ul>
    </div>
  );
}

function Meter({ m, unit, compact, color = SERIES[0] }: { color?: string; m: NonNullable<ReturnType<typeof meter>>; unit: string; compact?: boolean }) {
  const pct = Math.round(m.share * 100);
  const over = m.whole.label === "Total" ? "" : ` ${m.whole.label.toLowerCase()}`;
  if (m.whole.value === 0) return <p className="muted" style={{ margin: "4px 0", fontSize: 13 }}>Nothing{over || " to count"} yet.</p>;
  return (
    <div>
      <div style={{ display: "flex", alignItems: "baseline", gap: 10, flexWrap: "wrap" }}>
        <span style={{ fontSize: compact ? 28 : 40, fontWeight: 650, color: INK, lineHeight: 1 }}>{pct}%</span>
        <span style={{ color: SOFT, fontSize: 13 }}>
          {m.part.label.toLowerCase()}: {formatValue(m.part.value, unit)} of {formatValue(m.whole.value, unit)}{over}
        </span>
      </div>
      <div role="meter" aria-valuemin={0} aria-valuemax={100} aria-valuenow={pct} aria-label={`${m.part.label}: ${pct}%`}
        style={{ position: "relative", height: 12, borderRadius: 6, background: `color-mix(in srgb, ${color} 22%, transparent)`, margin: "10px 0 8px" }}>
        <div style={{ position: "absolute", inset: 0, width: `${pct}%`, minWidth: m.part.value > 0 ? 6 : 0, borderRadius: 6, background: color }} />
      </div>
      {m.rest.length && !compact ? (
        <div style={{ display: "flex", gap: 16, flexWrap: "wrap", fontSize: 13 }}>
          {m.rest.map((r, i) => (
            <span key={`${r.label}-${i}`} style={{ color: SOFT }}>{r.label}: <span style={{ color: INK }}>{formatValue(r.value, unit)}</span></span>
          ))}
        </div>
      ) : null}
    </div>
  );
}

/* ---------- comparison ---------- */

function HBars({ rows, unit, compact, estimate, ranked, color = SERIES[0] }: { color?: string; rows: ChartRow[]; unit: string; compact?: boolean; estimate?: boolean; ranked?: boolean }) {
  const [all, setAll] = useState(false);
  let shown = visibleRows(rows);
  if (ranked) shown = [...shown].sort((a, b) => b.value - a.value);
  const limit = compact ? 4 : 10;
  const list = all ? shown : shown.slice(0, limit);
  const max = Math.max(1, ...shown.map((r) => Math.abs(r.value)));
  return (
    <div style={{ display: "grid", gap: compact ? 6 : 10 }}>
      {list.map((r, i) => (
        <div key={`${r.label}-${i}`} title={`${r.label}: ${formatValue(r.value, unit)} ${unitWord(unit, r.value)}`.trim()}
          aria-label={`${r.label}: ${formatValue(r.value, unit)} ${unitWord(unit, r.value)}`.trim()} role="img">
          <div style={{ fontSize: compact ? 12 : 13, color: INK, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap", marginBottom: 3 }}>
            {r.label}
          </div>
          <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
            <div style={{ flex: 1, minWidth: 0 }}>
              <div style={{
                width: `${(Math.abs(r.value) / max) * 100}%`, minWidth: r.value ? 4 : 0, height: compact ? 8 : 12,
                background: color, opacity: r.value < 0 ? 0.4 : estimate ? 0.6 : 1, borderRadius: "0 4px 4px 0",
              }} />
            </div>
            <span className="num" style={{ fontSize: compact ? 12 : 13, color: INK, fontVariantNumeric: "tabular-nums", flex: "none" }}>
              {formatValue(r.value, unit)}
            </span>
          </div>
        </div>
      ))}
      {shown.length > limit ? (
        <button type="button" className="btn ghost" style={{ justifySelf: "start", fontSize: 12, padding: "2px 8px" }} onClick={() => setAll(!all)}>
          {all ? "Show fewer" : `Show all ${shown.length}`}
        </button>
      ) : null}
    </div>
  );
}

/* ---------- over time ---------- */

type Tip = { x: number; y: number; lines: string[] } | null;

function Tooltip({ tip }: { tip: Tip }) {
  if (!tip) return null;
  return (
    <div role="tooltip" style={{
      position: "absolute", left: tip.x, top: tip.y, transform: "translate(-50%, calc(-100% - 8px))", pointerEvents: "none",
      background: "var(--bg-elevated)", color: INK, border: "1px solid var(--border)", borderRadius: 6, padding: "4px 8px",
      fontSize: 12, whiteSpace: "nowrap", zIndex: 3, boxShadow: "0 2px 8px rgba(0,0,0,0.12)",
    }}>
      {tip.lines.map((l, i) => <div key={i} style={i === 0 ? { color: SOFT } : undefined}>{l}</div>)}
    </div>
  );
}

const PAD = { left: 40, right: 12, top: 12, bottom: 22 };

function Axis({ width, scale, y }: { width: number; height?: number; scale: ReturnType<typeof niceScale>; y: (v: number) => number }) {
  return (
    <g>
      {scale.ticks.map((t) => (
        <g key={t}>
          <line x1={PAD.left} x2={width - PAD.right} y1={y(t)} y2={y(t)} stroke={t === 0 ? "var(--border)" : GRID} strokeWidth={1} />
          <text x={PAD.left - 6} y={y(t)} dy="0.32em" textAnchor="end" fontSize={11} fill={SOFT} style={{ fontVariantNumeric: "tabular-nums" }}>
            {formatTick(t)}
          </text>
        </g>
      ))}
    </g>
  );
}

function XLabels({ labels, x, height }: { labels: string[]; x: (i: number) => number; height: number }) {
  const n = labels.length;
  const text = axisLabels(labels);
  const every = labelEvery(text, n > 1 ? Math.abs(x(1) - x(0)) : 200);
  // Every label that fits, plus the last; one too close to the last is skipped.
  const show = (i: number) => i === n - 1 || (i % every === 0 && n - 1 - i >= every);
  return (
    <g>
      {text.map((l, i) => show(i) ? (
        <text key={i} x={x(i)} y={height - 6} textAnchor="middle" fontSize={11} fill={SOFT}>{l}</text>
      ) : null)}
    </g>
  );
}

function Columns({ rows, unit, compact, estimate, color = SERIES[0] }: { color?: string; rows: ChartRow[]; unit: string; compact?: boolean; estimate?: boolean }) {
  const [ref, width] = useWidth<HTMLDivElement>();
  const [tip, setTip] = useState<Tip>(null);
  const [hover, setHover] = useState<number | null>(null);
  const shown = visibleRows(rows);
  const height = compact ? 90 : 180;
  const pad = compact ? { left: 4, right: 4, top: 6, bottom: 4 } : PAD;
  const scale = niceScale(shown.map((r) => r.value), 4, !isMoney(unit));
  const band = (width - pad.left - pad.right) / Math.max(1, shown.length);
  const bw = Math.min(24, Math.max(4, band - 2));
  const y = (v: number) => pad.top + (1 - (v - scale.min) / (scale.max - scale.min || 1)) * (height - pad.top - pad.bottom);
  const x = (i: number) => pad.left + band * i + band / 2;
  return (
    <div ref={ref} style={{ position: "relative" }} onMouseLeave={() => { setTip(null); setHover(null); }}>
      <svg width={width} height={height} role="img" aria-label={shown.map((r) => `${r.label}: ${formatValue(r.value, unit)}`).join(", ")}>
        {!compact ? <Axis width={width} height={height} scale={scale} y={y} /> : null}
        {shown.map((r, i) => {
          const top = y(Math.max(0, r.value));
          const h = Math.abs(y(r.value) - y(0));
          return (
            <g key={i} onMouseEnter={() => { setHover(i); setTip({ x: x(i), y: top, lines: [r.label, `${formatValue(r.value, unit)} ${unitWord(unit, r.value)}`.trim()] }); }}>
              <rect x={x(i) - band / 2} y={pad.top} width={band} height={height - pad.top - pad.bottom} fill="transparent" />
              <path d={roundTop(x(i) - bw / 2, top, bw, Math.max(h, r.value ? 2 : 0))} fill={color}
                opacity={(estimate ? 0.6 : 1) * (hover === null || hover === i ? 1 : 0.45)} />
            </g>
          );
        })}
        {!compact ? <XLabels labels={shown.map((r) => r.label)} x={x} height={height + 0} /> : null}
      </svg>
      <Tooltip tip={tip} />
    </div>
  );
}

/** A column with a 4px rounded top and a square base. */
function roundTop(x: number, y: number, w: number, h: number) {
  if (h <= 0) return "";
  const r = Math.min(4, w / 2, h);
  return `M ${x} ${y + h} V ${y + r} Q ${x} ${y} ${x + r} ${y} H ${x + w - r} Q ${x + w} ${y} ${x + w} ${y + r} V ${y + h} Z`;
}

function Area({ rows, unit, compact, estimate, color = SERIES[0] }: { color?: string; rows: ChartRow[]; unit: string; compact?: boolean; estimate?: boolean }) {
  const [ref, width] = useWidth<HTMLDivElement>();
  const [hover, setHover] = useState<number | null>(null);
  const shown = visibleRows(rows);
  const height = compact ? 90 : 190;
  const pad = compact ? { left: 6, right: 6, top: 8, bottom: 6 } : { ...PAD, right: 18 };
  const scale = niceScale(shown.map((r) => r.value), 4, !isMoney(unit));
  const n = shown.length;
  const x = (i: number) => pad.left + (n <= 1 ? (width - pad.left - pad.right) / 2 : (i / (n - 1)) * (width - pad.left - pad.right));
  const y = (v: number) => pad.top + (1 - (v - scale.min) / (scale.max - scale.min || 1)) * (height - pad.top - pad.bottom);
  const line = shown.map((r, i) => `${i ? "L" : "M"} ${x(i).toFixed(1)} ${y(r.value).toFixed(1)}`).join(" ");
  const fill = `${line} L ${x(n - 1).toFixed(1)} ${y(0).toFixed(1)} L ${x(0).toFixed(1)} ${y(0).toFixed(1)} Z`;
  const last = shown[n - 1];
  const onMove = (e: React.MouseEvent<SVGSVGElement>) => {
    const box = (e.currentTarget as SVGSVGElement).getBoundingClientRect();
    const px = e.clientX - box.left;
    let best = 0;
    shown.forEach((_, i) => { if (Math.abs(x(i) - px) < Math.abs(x(best) - px)) best = i; });
    setHover(best);
  };
  const focus = hover !== null ? shown[hover] ?? null : null;
  return (
    <div ref={ref} style={{ position: "relative" }}>
      <svg width={width} height={height} onMouseMove={onMove} onMouseLeave={() => setHover(null)} role="img"
        aria-label={shown.map((r) => `${r.label}: ${formatValue(r.value, unit)}`).join(", ")}>
        {!compact ? <Axis width={width} height={height} scale={scale} y={y} /> : null}
        <path d={fill} fill={color} fillOpacity={0.12} />
        <path d={line} fill="none" stroke={color} strokeWidth={2} strokeLinejoin="round" strokeLinecap="round"
          strokeDasharray={estimate ? "6 4" : undefined} />
        {focus ? (
          <g>
            <line x1={x(hover!)} x2={x(hover!)} y1={pad.top} y2={height - pad.bottom} stroke={SOFT} strokeWidth={1} strokeDasharray="3 3" />
            <circle cx={x(hover!)} cy={y(focus.value)} r={4.5} fill={color} stroke="var(--bg)" strokeWidth={2} />
          </g>
        ) : last ? (
          <circle cx={x(n - 1)} cy={y(last.value)} r={4.5} fill={color} stroke="var(--bg)" strokeWidth={2} />
        ) : null}
        {!compact ? <XLabels labels={shown.map((r) => r.label)} x={x} height={height} /> : null}
      </svg>
      <Tooltip tip={focus ? { x: x(hover!), y: y(focus.value), lines: [focus.label, formatValue(focus.value, unit)] } : null} />
      {!focus && last && !compact ? (
        <div style={{ position: "absolute", right: pad.right, top: 0, fontSize: 12, color: SOFT }}>
          Latest <span style={{ color: INK, fontWeight: 600 }}>{formatValue(last.value, unit)}</span>
        </div>
      ) : null}
    </div>
  );
}

/* ---------- two or three series ---------- */

function Legend({ names, colors }: { names: string[]; colors: string[] }) {
  if (names.length < 2) return null;
  return (
    <div style={{ display: "flex", gap: 14, flexWrap: "wrap", fontSize: 12, color: SOFT, marginBottom: 8 }}>
      {names.map((n, i) => (
        <span key={n} style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
          <span style={{ width: 10, height: 10, borderRadius: 3, background: colors[i] }} />{n}
        </span>
      ))}
    </div>
  );
}

function GroupedColumns({ g, unit, compact, estimate }: { g: Grouped; unit: string; compact?: boolean; estimate?: boolean }) {
  const cols = seriesColors(g.series);
  const [ref, width] = useWidth<HTMLDivElement>();
  const [hover, setHover] = useState<number | null>(null);
  const height = compact ? 100 : 190;
  const pad = compact ? { left: 4, right: 4, top: 6, bottom: 4 } : PAD;
  const all = g.values.flat().filter((v): v is number => v !== null);
  const scale = niceScale(all, 4, !isMoney(unit));
  const band = (width - pad.left - pad.right) / Math.max(1, g.groups.length);
  const k = g.series.length;
  const bw = Math.max(3, Math.min(compact ? 10 : 16, (band * 0.72 - (k - 1) * 2) / k));
  const y = (v: number) => pad.top + (1 - (v - scale.min) / (scale.max - scale.min || 1)) * (height - pad.top - pad.bottom);
  const cx = (i: number) => pad.left + band * i + band / 2;
  const focus = hover !== null && hover < g.groups.length
    ? { x: cx(hover), y: y(Math.max(0, ...g.values[hover].map((v) => v ?? 0))),
        lines: [g.groups[hover], ...g.series.map((s, j) => `${s}: ${g.values[hover][j] === null ? "—" : formatValue(g.values[hover][j]!, unit)}`)] }
    : null;
  return (
    <div>
      <Legend names={g.series} colors={cols} />
      <div ref={ref} style={{ position: "relative" }} onMouseLeave={() => setHover(null)}>
        <svg width={width} height={height} role="img"
          aria-label={g.groups.map((grp, i) => `${grp}: ${g.series.map((s, j) => `${s} ${g.values[i][j] ?? "none"}`).join(", ")}`).join("; ")}>
          {!compact ? <Axis width={width} height={height} scale={scale} y={y} /> : null}
          {g.groups.map((grp, i) => {
            const start = cx(i) - (k * bw + (k - 1) * 2) / 2;
            return (
              <g key={grp} onMouseEnter={() => setHover(i)}>
                <rect x={cx(i) - band / 2} y={pad.top} width={band} height={height - pad.top - pad.bottom}
                  fill={hover === i ? "var(--series-wash)" : "transparent"} />
                {g.values[i].map((v, j) => v === null ? null : (
                  <path key={j} d={roundTop(start + j * (bw + 2), y(Math.max(0, v)), bw, Math.max(Math.abs(y(v) - y(0)), v ? 2 : 0))}
                    fill={cols[j]} opacity={estimate ? 0.6 : 1} />
                ))}
              </g>
            );
          })}
          {!compact ? <XLabels labels={g.groups} x={cx} height={height} /> : null}
        </svg>
        <Tooltip tip={focus} />
      </div>
    </div>
  );
}

function GroupedBars({ g, unit, compact, estimate }: { g: Grouped; unit: string; compact?: boolean; estimate?: boolean }) {
  const cols = seriesColors(g.series);
  const max = Math.max(1, ...g.values.flat().map((v) => Math.abs(v ?? 0)));
  const list = compact ? g.groups.slice(0, 3) : g.groups;
  return (
    <div>
      <Legend names={g.series} colors={cols} />
      <div style={{ display: "grid", gap: compact ? 8 : 14 }}>
        {list.map((grp, i) => (
          <div key={grp}>
            <div style={{ fontSize: 13, color: INK, marginBottom: 4, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{grp}</div>
            <div style={{ display: "grid", gap: 2 }}>
              {g.series.map((s, j) => {
                const v = g.values[i][j];
                if (v === null) return null;
                return (
                  <div key={s} style={{ display: "flex", alignItems: "center", gap: 8 }} title={`${grp} · ${s}: ${formatValue(v, unit)}`}
                    role="img" aria-label={`${grp}, ${s}: ${formatValue(v, unit)}`}>
                    <div style={{ flex: 1, minWidth: 0 }}>
                      <div style={{ width: `${(Math.abs(v) / max) * 100}%`, minWidth: v ? 4 : 0, height: compact ? 7 : 10, borderRadius: "0 4px 4px 0",
                        background: cols[j], opacity: v < 0 ? 0.4 : estimate ? 0.6 : 1 }} />
                    </div>
                    <span className="num" style={{ fontSize: 12, color: INK, fontVariantNumeric: "tabular-nums", minWidth: 48, textAlign: "right" }}>
                      {formatValue(v, unit)}
                    </span>
                  </div>
                );
              })}
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}

/* ---------- table view ---------- */

function ChartTable({ chart, rows, unit }: ChartProps) {
  const g = useMemo(() => (chartKind(chart) === "grouped" ? grouped(rows) : null), [chart, rows]);
  const cell = { padding: "4px 8px", borderBottom: "1px solid var(--border)" } as const;
  if (g) {
    return (
      <table style={{ width: "100%", fontSize: 13, borderCollapse: "collapse" }}>
        <thead><tr><th style={{ ...cell, textAlign: "left" }} /> {g.series.map((s) => <th key={s} style={{ ...cell, textAlign: "right" }}>{s}</th>)}</tr></thead>
        <tbody>
          {g.groups.map((grp, i) => (
            <tr key={grp}>
              <td style={cell}>{grp}</td>
              {g.values[i].map((v, j) => <td key={j} className="num" style={{ ...cell, textAlign: "right" }}>{v === null ? "—" : formatValue(v, unit)}</td>)}
            </tr>
          ))}
        </tbody>
      </table>
    );
  }
  return (
    <table style={{ width: "100%", fontSize: 13, borderCollapse: "collapse" }}>
      <thead><tr><th style={{ ...cell, textAlign: "left" }}>Group</th><th style={{ ...cell, textAlign: "right" }}>{unitWord(unit) || "Amount"}</th></tr></thead>
      <tbody>
        {rows.map((r, i) => (
          <tr key={`${r.label}-${i}`}>
            <td style={cell}>{r.label}</td>
            <td className="num" style={{ ...cell, textAlign: "right" }}>{r.suppressed || r.value === null ? "Hidden" : formatValue(Number(r.value), unit)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
