/**
 * D19 charts on the phone, the same forms as the console (components/charts/Chart.tsx):
 * kpi, tiles, donut, meter, ranked, bars, columns, area and grouped. Touch a chart to read a value: the readout
 * above it names the part or month under your finger. Every chart can switch to a table.
 */
import { useState } from "react";
import { Pressable, Text, View, type GestureResponderEvent, type LayoutChangeEvent } from "react-native";
import Svg, { Circle, G, Line, Path, Rect, Text as SvgText } from "react-native-svg";
import {
  allZero, arc, moneyTone, axisLabels, chartKind, formatTick, formatValue, grouped, isMoney, labelEvery, meter, niceScale, parts, segments, shortGroups, shortLabel,
  unitWord, visibleRows, type ChartRow, type Grouped,
} from "../lib/chartModel";
import { chartColors } from "./chartColors";
import { FONT } from "./fonts";
import { useTheme } from "./theme";

export type ChartProps = {
  chart: string;
  rows: ChartRow[];
  unit?: string;
  summable?: boolean;
  estimate?: boolean;
  /** Smaller and without the table switch: for Home and shared boards. */
  compact?: boolean;
  title?: string;
  /** Some small groups were hidden: totals and shares are only of what is shown. */
  partial?: boolean;
  /** "in" or "out" for a one-colour money chart. */
  tone?: string;
};

export function Chart(props: ChartProps) {
  const { colors } = useTheme();
  const [table, setTable] = useState(false);
  const kind = chartKind(props.chart);
  if (!visibleRows(props.rows).length) return null;
  const tableable = !props.compact && kind !== "kpi";
  return (
    <View accessibilityLabel={props.title}>
      {table && tableable ? <ChartTable {...props} /> : <Body {...props} />}
      {tableable ? (
        <Pressable onPress={() => setTable(!table)} accessibilityRole="button" accessibilityState={{ selected: table }} hitSlop={8}
          style={{ alignSelf: "flex-end", marginTop: 8, paddingHorizontal: 10, paddingVertical: 4, borderRadius: 999, borderWidth: 1, borderColor: colors.border }}>
          <Text style={{ color: colors["text-secondary"], fontFamily: FONT.strong, fontSize: 12 }}>{table ? "Show chart" : "Show table"}</Text>
        </Pressable>
      ) : null}
    </View>
  );
}

function Body(props: ChartProps) {
  const { rows, unit = "", compact, estimate, summable, partial, tone } = props;
  const kind = chartKind(props.chart);
  if (allZero(rows) && !["kpi", "tiles", "meter"].includes(kind)) return <ZeroNote />;
  switch (kind) {
    case "kpi":
      return <Hero value={visibleRows(rows)[0]?.value ?? 0} unit={unit} compact={compact} />;
    case "tiles":
      return <Tiles rows={rows} unit={unit} compact={compact} />;
    case "donut":
      return <Donut rows={rows} unit={unit} compact={compact} partial={partial} />;
    case "meter": {
      const m = partial ? null : meter(rows, summable);
      return m ? <Meter tone={tone} m={m} unit={unit} compact={compact} /> : <HBars tone={tone} rows={rows} unit={unit} compact={compact} estimate={estimate} />;
    }
    case "columns":
      return <Columns tone={tone} rows={rows} unit={unit} compact={compact} estimate={estimate} />;
    case "area":
      return <Area tone={tone} rows={rows} unit={unit} compact={compact} estimate={estimate} />;
    case "grouped": {
      const g = grouped(rows);
      if (!g) return <HBars tone={tone} rows={rows} unit={unit} compact={compact} estimate={estimate} />;
      return shortGroups(g.groups)
        ? <GroupedColumns g={g} unit={unit} compact={compact} estimate={estimate} />
        : <GroupedBars g={g} unit={unit} compact={compact} estimate={estimate} />;
    }
    case "ranked":
      return <HBars tone={tone} rows={rows} unit={unit} compact={compact} estimate={estimate} ranked />;
    default:
      return <HBars tone={tone} rows={rows} unit={unit} compact={compact} estimate={estimate} />;
  }
}

/* ---------- shared bits ---------- */

function ZeroNote() {
  const { soft } = useInk();
  return <Text style={{ fontSize: 13, fontFamily: FONT.body, color: soft }}>Every figure here is 0 for now.</Text>;
}

function useInk() {
  const { colors } = useTheme();
  return { colors, c: chartColors(colors), ink: colors.text, soft: colors["text-secondary"] };
}

/** Green for money in, red for money out, else the first series colour. */
function toneColor(c: ReturnType<typeof chartColors>, tone?: string) {
  return tone === "in" ? c.moneyIn : tone === "out" ? c.moneyOut : c.series[0];
}

/** Each series' colour: money in green, money out red, the rest from the palette in order. */
function seriesColors(c: ReturnType<typeof chartColors>, names: string[]) {
  return names.map((n, j) => {
    const t = moneyTone(n);
    return t === "in" ? c.moneyIn : t === "out" ? c.moneyOut : c.series[j];
  });
}

function useWidth(initial = 300) {
  const [width, setWidth] = useState(initial);
  const onLayout = (e: LayoutChangeEvent) => {
    const w = Math.round(e.nativeEvent.layout.width);
    if (w > 0 && w !== width) setWidth(w);
  };
  return [width, onLayout] as const;
}

/** The value under your finger, shown above a chart (there is no hover on a phone). */
function Readout({ lines, fallback }: { lines: string[] | null; fallback?: string }) {
  const { ink, soft } = useInk();
  const text = lines ?? (fallback ? [fallback] : null);
  return (
    <View style={{ minHeight: 20, marginBottom: 6 }} accessibilityLiveRegion="polite">
      {text ? (
        <Text numberOfLines={2} style={{ fontSize: 12, fontFamily: FONT.body, color: soft }}>
          {lines ? <Text style={{ color: ink, fontFamily: FONT.strong }}>{text[0]}</Text> : text[0]}
          {text.slice(1).length ? `  ${text.slice(1).join(" · ")}` : ""}
        </Text>
      ) : null}
    </View>
  );
}

/** Touch handlers that pick the nearest band from the finger's x; letting go keeps the reading. */
function touch(onX: (x: number) => void) {
  const at = (e: GestureResponderEvent) => onX(e.nativeEvent.locationX);
  return {
    onStartShouldSetResponder: () => true,
    onMoveShouldSetResponder: () => false,
    onResponderGrant: at,
    onResponderMove: at,
    onResponderTerminationRequest: () => true,
  };
}

/* ---------- numbers ---------- */

function Hero({ value, unit, compact }: { value: number; unit: string; compact?: boolean }) {
  const { ink, soft } = useInk();
  return (
    <View style={{ flexDirection: "row", alignItems: "baseline", gap: 8 }}>
      <Text style={{ fontSize: compact ? 30 : 48, lineHeight: compact ? 34 : 54, fontFamily: FONT.strong, color: ink }}>{formatValue(value, unit)}</Text>
      {unitWord(unit) ? <Text style={{ fontSize: 14, fontFamily: FONT.body, color: soft }}>{unitWord(unit, value)}</Text> : null}
    </View>
  );
}

function Tiles({ rows, unit, compact }: { rows: ChartRow[]; unit: string; compact?: boolean }) {
  const { colors, ink, soft } = useInk();
  return (
    <View style={{ flexDirection: "row", gap: 10 }}>
      {visibleRows(rows).slice(0, 3).map((r, i) => (
        <View key={`${r.label}-${i}`} accessible accessibilityLabel={`${r.label}: ${formatValue(r.value, unit)}`}
          style={{ flex: 1, borderWidth: 1, borderColor: colors.border, borderRadius: 10, padding: compact ? 10 : 14 }}>
          <Text numberOfLines={2} style={{ fontSize: 12, fontFamily: FONT.body, color: soft }}>{r.label}</Text>
          <Text style={{ fontSize: compact ? 22 : 30, fontFamily: FONT.strong, color: ink, marginTop: 2 }}>{formatValue(r.value, unit)}</Text>
        </View>
      ))}
    </View>
  );
}

/* ---------- part of a whole ---------- */

function Donut({ rows, unit, compact, partial }: { rows: ChartRow[]; unit: string; compact?: boolean; partial?: boolean }) {
  const { c, ink, soft } = useInk();
  const { parts: list, total } = parts(rows, 6);
  const [sel, setSel] = useState<number | null>(null);
  const size = compact ? 96 : 150;
  const r = size / 2;
  const inner = r - (compact ? 14 : 20);
  const segs = segments(list.map((p) => p.share), 2, r);
  const focus = sel !== null ? list[sel] ?? null : null;
  const fill = (i: number) => (list[i].other ? c.other : c.series[i]);
  return (
    <View style={{ flexDirection: compact ? "row" : "column", alignItems: "center", gap: compact ? 12 : 16 }}>
      <View style={{ width: size, height: size }}
        accessible accessibilityLabel={list.map((p) => `${p.label}: ${formatValue(p.value, unit)}, ${Math.round(p.share * 100)}%`).join(". ")}>
        <Svg width={size} height={size}>
          {list.map((p, i) => {
            const { a0, a1 } = segs[i];
            const d = a1 - a0 >= Math.PI * 2 - 0.001
              ? `${arc(r, r, r, inner, 0, Math.PI)} ${arc(r, r, r, inner, Math.PI, Math.PI * 2)}`
              : arc(r, r, r, inner, a0, a1);
            return <Path key={`${p.label}-${i}`} d={d} fill={fill(i)} opacity={sel === null || sel === i ? 1 : 0.35} onPress={() => setSel(sel === i ? null : i)} />;
          })}
        </Svg>
        <View pointerEvents="none" style={{ position: "absolute", top: 0, left: 0, width: size, height: size, alignItems: "center", justifyContent: "center" }}>
          <Text style={{ fontSize: compact ? 16 : 24, fontFamily: FONT.strong, color: ink }}>
            {focus ? `${Math.round(focus.share * 100)}%` : formatValue(total, unit)}
          </Text>
          {!compact ? (
            <Text numberOfLines={1} style={{ fontSize: 12, fontFamily: FONT.body, color: soft, maxWidth: inner * 1.6 }}>
              {focus ? focus.label : partial ? "of those shown" : unitWord(unit, total) || "total"}
            </Text>
          ) : null}
        </View>
      </View>
      <View style={{ alignSelf: "stretch", flex: compact ? 1 : undefined, gap: compact ? 4 : 8 }}>
        {list.map((p, i) => (
          <Pressable key={`${p.label}-${i}`} onPress={() => setSel(sel === i ? null : i)} accessibilityRole="button"
            accessibilityLabel={`${p.label}: ${formatValue(p.value, unit)}, ${Math.round(p.share * 100)}%`}
            style={{ flexDirection: "row", alignItems: "center", gap: 10, opacity: sel === null || sel === i ? 1 : 0.5 }}>
            <View style={{ width: 10, height: 10, borderRadius: 3, backgroundColor: fill(i) }} />
            <Text numberOfLines={1} style={{ flex: 1, fontSize: compact ? 13 : 15, fontFamily: FONT.body, color: ink }}>{p.label}</Text>
            <Text style={{ fontSize: compact ? 13 : 15, fontFamily: FONT.strong, color: ink }}>{formatValue(p.value, unit)}</Text>
            {!compact ? <Text style={{ width: 42, textAlign: "right", fontSize: 13, fontFamily: FONT.body, color: soft }}>{Math.round(p.share * 100)}%</Text> : null}
          </Pressable>
        ))}
      </View>
    </View>
  );
}

function Meter({ m, unit, compact, tone }: { tone?: string; m: NonNullable<ReturnType<typeof meter>>; unit: string; compact?: boolean }) {
  const { c, ink, soft } = useInk();
  const main = toneColor(c, tone);
  const pct = Math.round(m.share * 100);
  const over = m.whole.label === "Total" ? "" : ` ${m.whole.label.toLowerCase()}`;
  if (m.whole.value === 0) return <Text style={{ fontSize: 13, fontFamily: FONT.body, color: soft }}>Nothing{over || " to count"} yet.</Text>;
  return (
    <View accessible accessibilityRole="progressbar" accessibilityValue={{ min: 0, max: 100, now: pct }}
      accessibilityLabel={`${m.part.label}: ${pct}%`}>
      <Text style={{ fontSize: compact ? 28 : 40, lineHeight: compact ? 32 : 46, fontFamily: FONT.strong, color: ink }}>{pct}%</Text>
      <Text style={{ fontSize: 13, fontFamily: FONT.body, color: soft }}>
        {m.part.label}: {formatValue(m.part.value, unit)} of {formatValue(m.whole.value, unit)}{over}
      </Text>
      <View style={{ height: 12, borderRadius: 6, backgroundColor: `${main}38`, marginTop: 10, overflow: "hidden" }}>
        <View style={{ height: 12, borderRadius: 6, width: `${pct}%`, minWidth: m.part.value > 0 ? 6 : 0, backgroundColor: main }} />
      </View>
      {m.rest.length && !compact ? (
        <View style={{ flexDirection: "row", flexWrap: "wrap", gap: 16, marginTop: 8 }}>
          {m.rest.map((r, i) => (
            <Text key={`${r.label}-${i}`} style={{ fontSize: 13, fontFamily: FONT.body, color: soft }}>
              {r.label}: <Text style={{ color: ink, fontFamily: FONT.strong }}>{formatValue(r.value, unit)}</Text>
            </Text>
          ))}
        </View>
      ) : null}
    </View>
  );
}

/* ---------- comparison ---------- */

function HBars({ rows, unit, compact, estimate, ranked, tone }: { tone?: string; rows: ChartRow[]; unit: string; compact?: boolean; estimate?: boolean; ranked?: boolean }) {
  const { c, ink, soft } = useInk();
  const main = toneColor(c, tone);
  const [all, setAll] = useState(false);
  let shown = visibleRows(rows);
  if (ranked) shown = [...shown].sort((a, b) => b.value - a.value);
  const limit = compact ? 4 : 8;
  const list = all ? shown : shown.slice(0, limit);
  const max = Math.max(1, ...shown.map((r) => Math.abs(r.value)));
  return (
    <View style={{ gap: compact ? 8 : 12 }}>
      {list.map((r, i) => (
        <View key={`${r.label}-${i}`} accessible accessibilityLabel={`${r.label}: ${formatValue(r.value, unit)} ${unitWord(unit, r.value)}`.trim()}>
          <Text numberOfLines={1} style={{ fontSize: compact ? 13 : 15, fontFamily: FONT.body, color: ink, marginBottom: 4 }}>{r.label}</Text>
          <View style={{ flexDirection: "row", alignItems: "center", gap: 8 }}>
            <View style={{ flex: 1 }}>
              <View style={{ width: `${(Math.abs(r.value) / max) * 100}%`, minWidth: r.value ? 4 : 0, height: compact ? 8 : 12,
                borderTopRightRadius: 4, borderBottomRightRadius: 4, backgroundColor: main, opacity: r.value < 0 ? 0.4 : estimate ? 0.6 : 1 }} />
            </View>
            <Text style={{ fontSize: compact ? 13 : 14, fontFamily: FONT.strong, color: ink }}>{formatValue(r.value, unit)}</Text>
          </View>
        </View>
      ))}
      {shown.length > limit ? (
        <Pressable onPress={() => setAll(!all)} accessibilityRole="button" hitSlop={8}>
          <Text style={{ fontSize: 13, fontFamily: FONT.strong, color: soft }}>{all ? "Show fewer" : `Show all ${shown.length}`}</Text>
        </Pressable>
      ) : null}
    </View>
  );
}

/* ---------- over time ---------- */

const PAD = { left: 38, right: 10, top: 10, bottom: 22 };
const TIGHT = { left: 4, right: 4, top: 6, bottom: 4 };

function Grid({ width, scale, y }: { width: number; scale: ReturnType<typeof niceScale>; y: (v: number) => number }) {
  const { colors, c, soft } = useInk();
  return (
    <G>
      {scale.ticks.map((t) => (
        <G key={t}>
          <Line x1={PAD.left} x2={width - PAD.right} y1={y(t)} y2={y(t)} stroke={t === 0 ? colors.border : c.grid} strokeWidth={1} />
          <SvgText x={PAD.left - 6} y={y(t) + 4} textAnchor="end" fontSize={11} fill={soft}>{formatTick(t)}</SvgText>
        </G>
      ))}
    </G>
  );
}

function XLabels({ labels, x, height }: { labels: string[]; x: (i: number) => number; height: number }) {
  const { soft } = useInk();
  const n = labels.length;
  const text = axisLabels(labels);
  const every = labelEvery(text, n > 1 ? Math.abs(x(1) - x(0)) : 200);
  const show = (i: number) => i === n - 1 || (i % every === 0 && n - 1 - i >= every);
  return (
    <G>
      {text.map((l, i) => show(i) ? (
        <SvgText key={i} x={x(i)} y={height - 6} textAnchor="middle" fontSize={11} fill={soft}>{l}</SvgText>
      ) : null)}
    </G>
  );
}

function roundTop(x: number, y: number, w: number, h: number) {
  if (h <= 0) return "";
  const r = Math.min(4, w / 2, h);
  return `M ${x} ${y + h} V ${y + r} Q ${x} ${y} ${x + r} ${y} H ${x + w - r} Q ${x + w} ${y} ${x + w} ${y + r} V ${y + h} Z`;
}

function Columns({ rows, unit, compact, estimate, tone }: { tone?: string; rows: ChartRow[]; unit: string; compact?: boolean; estimate?: boolean }) {
  const { c } = useInk();
  const main = toneColor(c, tone);
  const [width, onLayout] = useWidth();
  const [sel, setSel] = useState<number | null>(null);
  const shown = visibleRows(rows);
  const height = compact ? 90 : 180;
  const pad = compact ? TIGHT : PAD;
  const scale = niceScale(shown.map((r) => r.value), 4, !isMoney(unit));
  const band = (width - pad.left - pad.right) / Math.max(1, shown.length);
  const bw = Math.min(24, Math.max(4, band - 3));
  const y = (v: number) => pad.top + (1 - (v - scale.min) / (scale.max - scale.min || 1)) * (height - pad.top - pad.bottom);
  const x = (i: number) => pad.left + band * i + band / 2;
  const pick = (px: number) => setSel(Math.max(0, Math.min(shown.length - 1, Math.floor((px - pad.left) / band))));
  const f = sel !== null ? shown[sel] : null;
  const top = shown.reduce((a, r) => (r.value > a.value ? r : a), shown[0]);
  return (
    <View>
      {!compact ? (
        <Readout lines={f ? [f.label, `${formatValue(f.value, unit)} ${unitWord(unit, f.value)}`.trim()] : null}
          fallback={top ? `Busiest: ${shortLabel(top.label)} (${formatValue(top.value, unit)})` : undefined} />
      ) : null}
      <View onLayout={onLayout} {...touch(pick)}
        accessible accessibilityLabel={shown.map((r) => `${r.label}: ${formatValue(r.value, unit)}`).join(", ")}>
        <Svg width={width} height={height}>
          {!compact ? <Grid width={width} scale={scale} y={y} /> : null}
          {shown.map((r, i) => (
            <Path key={i} d={roundTop(x(i) - bw / 2, y(Math.max(0, r.value)), bw, Math.max(Math.abs(y(r.value) - y(0)), r.value ? 2 : 0))}
              fill={main} opacity={(estimate ? 0.6 : 1) * (sel === null || sel === i ? 1 : 0.45)} />
          ))}
          {!compact ? <XLabels labels={shown.map((r) => r.label)} x={x} height={height} /> : null}
        </Svg>
      </View>
    </View>
  );
}

function Area({ rows, unit, compact, estimate, tone }: { tone?: string; rows: ChartRow[]; unit: string; compact?: boolean; estimate?: boolean }) {
  const { colors, c, soft } = useInk();
  const main = toneColor(c, tone);
  const [width, onLayout] = useWidth();
  const [sel, setSel] = useState<number | null>(null);
  const shown = visibleRows(rows);
  const height = compact ? 90 : 190;
  const pad = compact ? TIGHT : { ...PAD, right: 14 };
  const scale = niceScale(shown.map((r) => r.value), 4, !isMoney(unit));
  const n = shown.length;
  const x = (i: number) => pad.left + (n <= 1 ? (width - pad.left - pad.right) / 2 : (i / (n - 1)) * (width - pad.left - pad.right));
  const y = (v: number) => pad.top + (1 - (v - scale.min) / (scale.max - scale.min || 1)) * (height - pad.top - pad.bottom);
  const line = shown.map((r, i) => `${i ? "L" : "M"} ${x(i).toFixed(1)} ${y(r.value).toFixed(1)}`).join(" ");
  const fill = `${line} L ${x(n - 1).toFixed(1)} ${y(0).toFixed(1)} L ${x(0).toFixed(1)} ${y(0).toFixed(1)} Z`;
  const pick = (px: number) => {
    let best = 0;
    shown.forEach((_, i) => { if (Math.abs(x(i) - px) < Math.abs(x(best) - px)) best = i; });
    setSel(best);
  };
  const at = sel !== null && sel < n ? sel : n - 1;
  const f = shown[at];
  return (
    <View>
      {!compact ? <Readout lines={sel !== null && f ? [f.label, formatValue(f.value, unit)] : null}
        fallback={f ? `Latest: ${formatValue(f.value, unit)} (${f.label})` : undefined} /> : null}
      <View onLayout={onLayout} {...touch(pick)}
        accessible accessibilityLabel={shown.map((r) => `${r.label}: ${formatValue(r.value, unit)}`).join(", ")}>
        <Svg width={width} height={height}>
          {!compact ? <Grid width={width} scale={scale} y={y} /> : null}
          <Path d={fill} fill={main} fillOpacity={0.12} />
          <Path d={line} fill="none" stroke={main} strokeWidth={2} strokeLinejoin="round" strokeLinecap="round"
            strokeDasharray={estimate ? "6 4" : undefined} />
          {sel !== null ? <Line x1={x(at)} x2={x(at)} y1={pad.top} y2={height - pad.bottom} stroke={soft} strokeWidth={1} strokeDasharray="3 3" /> : null}
          {f ? <Circle cx={x(at)} cy={y(f.value)} r={4.5} fill={main} stroke={colors.surface} strokeWidth={2} /> : null}
          {!compact ? <XLabels labels={shown.map((r) => r.label)} x={x} height={height} /> : null}
        </Svg>
      </View>
    </View>
  );
}

/* ---------- two or three series ---------- */

function Legend({ names, colors }: { names: string[]; colors: string[] }) {
  const { c, soft } = useInk();
  if (names.length < 2) return null;
  return (
    <View style={{ flexDirection: "row", flexWrap: "wrap", gap: 14, marginBottom: 6 }}>
      {names.map((n, i) => (
        <View key={n} style={{ flexDirection: "row", alignItems: "center", gap: 6 }}>
          <View style={{ width: 10, height: 10, borderRadius: 3, backgroundColor: colors[i] }} />
          <Text style={{ fontSize: 12, fontFamily: FONT.body, color: soft }}>{n}</Text>
        </View>
      ))}
    </View>
  );
}

function GroupedColumns({ g, unit, compact, estimate }: { g: Grouped; unit: string; compact?: boolean; estimate?: boolean }) {
  const { c } = useInk();
  const cols = seriesColors(c, g.series);
  const [width, onLayout] = useWidth();
  const [sel, setSel] = useState<number | null>(null);
  const height = compact ? 100 : 190;
  const pad = compact ? TIGHT : PAD;
  const scale = niceScale(g.values.flat().filter((v): v is number => v !== null), 4, !isMoney(unit));
  const band = (width - pad.left - pad.right) / Math.max(1, g.groups.length);
  const k = g.series.length;
  const bw = Math.max(3, Math.min(compact ? 10 : 14, (band * 0.72 - (k - 1) * 2) / k));
  const y = (v: number) => pad.top + (1 - (v - scale.min) / (scale.max - scale.min || 1)) * (height - pad.top - pad.bottom);
  const cx = (i: number) => pad.left + band * i + band / 2;
  const pick = (px: number) => setSel(Math.max(0, Math.min(g.groups.length - 1, Math.floor((px - pad.left) / band))));
  const at = sel !== null && sel < g.groups.length ? sel : g.groups.length - 1;
  const lines = [g.groups[at], ...g.series.map((s, j) => `${s} ${g.values[at][j] === null ? "—" : formatValue(g.values[at][j]!, unit)}`)];
  return (
    <View>
      <Legend names={g.series} colors={cols} />
      {!compact ? <Readout lines={sel !== null ? lines : null} fallback={lines.join("  ")} /> : null}
      <View onLayout={onLayout} {...touch(pick)}
        accessible accessibilityLabel={g.groups.map((grp, i) => `${grp}: ${g.series.map((s, j) => `${s} ${g.values[i][j] ?? "none"}`).join(", ")}`).join("; ")}>
        <Svg width={width} height={height}>
          {!compact ? <Grid width={width} scale={scale} y={y} /> : null}
          {sel !== null && sel < g.groups.length ? <Rect x={cx(sel) - band / 2} y={pad.top} width={band} height={height - pad.top - pad.bottom} fill={c.wash} /> : null}
          {g.groups.map((grp, i) => {
            const start = cx(i) - (k * bw + (k - 1) * 2) / 2;
            return (
              <G key={grp}>
                {g.values[i].map((v, j) => v === null ? null : (
                  <Path key={j} d={roundTop(start + j * (bw + 2), y(Math.max(0, v)), bw, Math.max(Math.abs(y(v) - y(0)), v ? 2 : 0))}
                    fill={cols[j]} opacity={estimate ? 0.6 : 1} />
                ))}
              </G>
            );
          })}
          {!compact ? <XLabels labels={g.groups} x={cx} height={height} /> : null}
        </Svg>
      </View>
    </View>
  );
}

function GroupedBars({ g, unit, compact, estimate }: { g: Grouped; unit: string; compact?: boolean; estimate?: boolean }) {
  const { c, ink } = useInk();
  const cols = seriesColors(c, g.series);
  const max = Math.max(1, ...g.values.flat().map((v) => Math.abs(v ?? 0)));
  const list = compact ? g.groups.slice(0, 3) : g.groups;
  return (
    <View>
      <Legend names={g.series} colors={cols} />
      <View style={{ gap: compact ? 10 : 16 }}>
        {list.map((grp, i) => (
          <View key={grp}>
            <Text numberOfLines={1} style={{ fontSize: compact ? 13 : 15, fontFamily: FONT.body, color: ink, marginBottom: 4 }}>{grp}</Text>
            <View style={{ gap: 3 }}>
              {g.series.map((s, j) => {
                const v = g.values[i][j];
                if (v === null) return null;
                return (
                  <View key={s} accessible accessibilityLabel={`${grp}, ${s}: ${formatValue(v, unit)}`} style={{ flexDirection: "row", alignItems: "center", gap: 8 }}>
                    <View style={{ flex: 1 }}>
                      <View style={{ width: `${(Math.abs(v) / max) * 100}%`, minWidth: v ? 4 : 0, height: compact ? 7 : 10,
                        borderTopRightRadius: 4, borderBottomRightRadius: 4, backgroundColor: cols[j], opacity: v < 0 ? 0.4 : estimate ? 0.6 : 1 }} />
                    </View>
                    <Text style={{ minWidth: 56, textAlign: "right", fontSize: 12, fontFamily: FONT.strong, color: ink }}>{formatValue(v, unit)}</Text>
                  </View>
                );
              })}
            </View>
          </View>
        ))}
      </View>
    </View>
  );
}

/* ---------- table view ---------- */

function ChartTable({ chart, rows, unit = "" }: ChartProps) {
  const { colors, ink, soft } = useInk();
  const g = chartKind(chart) === "grouped" ? grouped(rows) : null;
  const cell = { fontSize: 13, fontFamily: FONT.body, color: ink } as const;
  const line = { flexDirection: "row" as const, paddingVertical: 6, borderBottomWidth: 1, borderBottomColor: colors.border, gap: 8 };
  if (g) {
    return (
      <View>
        <View style={line}>
          <Text style={[cell, { flex: 1.4, color: soft }]} />
          {g.series.map((s) => <Text key={s} style={[cell, { flex: 1, textAlign: "right", color: soft, fontFamily: FONT.strong }]}>{s}</Text>)}
        </View>
        {g.groups.map((grp, i) => (
          <View key={grp} style={line}>
            <Text numberOfLines={2} style={[cell, { flex: 1.4 }]}>{grp}</Text>
            {g.values[i].map((v, j) => <Text key={j} style={[cell, { flex: 1, textAlign: "right" }]}>{v === null ? "—" : formatValue(v, unit)}</Text>)}
          </View>
        ))}
      </View>
    );
  }
  return (
    <View>
      {rows.map((r, i) => (
        <View key={`${r.label}-${i}`} style={line}>
          <Text style={[cell, { flex: 1 }]}>{r.label}</Text>
          <Text style={[cell, { fontFamily: FONT.strong }]}>{r.suppressed || r.value === null ? "Hidden" : formatValue(Number(r.value), unit)}</Text>
        </View>
      ))}
    </View>
  );
}
