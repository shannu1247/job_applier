/**
 * Small, dependency-free charts in plain SVG/HTML (data-viz method: thin marks, 4px
 * rounded data-ends, 2px surface gaps, hairline grid, legend for 2+ series, a hover
 * tooltip on every mark, and a table view so nothing depends on hover or colour).
 * Light mode only, like the rest of the app. Palette slots validated with the
 * data-viz validator (blue/orange: CVD ΔE 26.6; orange < 3:1 → table view provided).
 */
import { type ReactNode, useState } from "react";

import { cn } from "@/lib/utils";

export const VIZ = {
  surface: "#ffffff",
  grid: "#e5e7eb",
  text: "#191919",
  textMuted: "#666666",
  series1: "#257de0", // blue
  series2: "#f47230", // orange
  track: "#cce3fd", // blue ramp step 100 (meter track)
};

/** Clean integer ticks from 0 to at least max. */
export function ticks(max: number, count = 4): number[] {
  if (max <= 0) return [0, 1];
  const raw = max / count;
  const mag = 10 ** Math.floor(Math.log10(raw));
  const step = Math.max(1, [1, 2, 5, 10].map((m) => m * mag).find((s) => s >= raw) ?? 10 * mag);
  const top = Math.ceil(max / step) * step;
  const out: number[] = [];
  for (let v = 0; v <= top; v += step) out.push(v);
  return out;
}

export function StatTile({ label, value, sub, tone }: { label: string; value: ReactNode; sub?: ReactNode; tone?: "attention" }) {
  return (
    <div className={cn("flex flex-col gap-1 rounded-lg border bg-card p-4", tone === "attention" && "border-destructive/40")}>
      <span className="text-xs font-medium text-muted-foreground">{label}</span>
      <span className="text-2xl font-semibold tabular-nums">{value}</span>
      {sub && <span className="text-xs text-muted-foreground">{sub}</span>}
    </div>
  );
}

type Series<T> = { key: keyof T & string; label: string; color: string };

/** Positioned in % of the chart box, so it tracks the responsive SVG. */
function Tooltip({ left, top, children }: { left: string; top: string; children: ReactNode }) {
  return (
    <div
      role="tooltip"
      className="pointer-events-none absolute z-10 -translate-x-1/2 -translate-y-full rounded-md border bg-card px-2.5 py-1.5 text-xs shadow-md"
      style={{ left, top, marginTop: -8 }}
    >
      {children}
    </div>
  );
}

function LegendKey({ color, label }: { color: string; label: string }) {
  return (
    <span className="inline-flex items-center gap-1.5 text-xs" style={{ color: VIZ.text }}>
      <span aria-hidden className="inline-block size-2.5 rounded-sm" style={{ background: color }} />
      {label}
    </span>
  );
}

/** Stacked columns, one per period. Tooltip per column lists every series. */
export function StackedColumns<T extends Record<string, unknown>>({
  data,
  series,
  xKey,
  xLabel,
  title,
  height = 240,
}: {
  data: T[];
  series: Series<T>[];
  xKey: keyof T & string;
  xLabel: (row: T) => string;
  title: string;
  height?: number;
}) {
  const [hover, setHover] = useState<number | null>(null);
  const width = 920; // about the rendered width, so 24px stays about 24px on screen
  const pad = { top: 12, right: 8, bottom: 24, left: 32 };
  const innerW = width - pad.left - pad.right;
  const innerH = height - pad.top - pad.bottom;
  const totals = data.map((d) => series.reduce((s, k) => s + Number(d[k.key] ?? 0), 0));
  const yTicks = ticks(Math.max(...totals, 0));
  const yMax = yTicks[yTicks.length - 1] || 1;
  const band = innerW / Math.max(data.length, 1);
  const barW = Math.min(24, band * 0.6);
  const y = (v: number) => pad.top + innerH - (v / yMax) * innerH;
  const every = Math.ceil(data.length / 8); // keep x labels from colliding

  return (
    <figure className="flex flex-col gap-2">
      <div className="flex flex-wrap gap-4" aria-label="Legend">
        {series.map((s) => (
          <LegendKey key={s.key} color={s.color} label={s.label} />
        ))}
      </div>
      <div className="relative">
        <svg viewBox={`0 0 ${width} ${height}`} className="h-auto w-full" role="img" aria-label={title}>
          {yTicks.map((t) => (
            <g key={t}>
              <line x1={pad.left} x2={width - pad.right} y1={y(t)} y2={y(t)} stroke={VIZ.grid} strokeWidth={1} />
              <text x={pad.left - 6} y={y(t)} dy="0.32em" textAnchor="end" fontSize={11} fill={VIZ.textMuted}>
                {t}
              </text>
            </g>
          ))}
          {data.map((d, i) => {
            const cx = pad.left + band * i + band / 2;
            let acc = 0;
            const segs = series
              .map((s) => ({ s, v: Number(d[s.key] ?? 0) }))
              .filter((x) => x.v > 0);
            return (
              <g key={String(d[xKey])}>
                {segs.map(({ s, v }, j) => {
                  const top = y(acc + v);
                  const bottom = y(acc);
                  acc += v;
                  const isTop = j === segs.length - 1;
                  const h = Math.max(bottom - top - (j > 0 ? 2 : 0), 1); // 2px surface gap between segments
                  const r = isTop ? Math.min(4, h) : 0;
                  const x0 = cx - barW / 2;
                  // Rounded data-end on the top segment only; square at the baseline.
                  const path = `M${x0},${top + h} V${top + r} Q${x0},${top} ${x0 + r},${top} H${x0 + barW - r} Q${x0 + barW},${top} ${x0 + barW},${top + r} V${top + h} Z`;
                  return <path key={s.key} d={path} fill={s.color} opacity={hover === null || hover === i ? 1 : 0.55} />;
                })}
                {i % every === 0 && (
                  <text x={cx} y={height - 6} textAnchor="middle" fontSize={11} fill={VIZ.textMuted}>
                    {xLabel(d)}
                  </text>
                )}
                {/* Hit target: the whole band, bigger than the mark. */}
                <rect
                  x={pad.left + band * i}
                  y={pad.top}
                  width={band}
                  height={innerH}
                  fill="transparent"
                  tabIndex={0}
                  aria-label={`${xLabel(d)}: ${series.map((s) => `${s.label} ${d[s.key]}`).join(", ")}`}
                  onPointerEnter={() => setHover(i)}
                  onPointerLeave={() => setHover(null)}
                  onFocus={() => setHover(i)}
                  onBlur={() => setHover(null)}
                />
              </g>
            );
          })}
          <line x1={pad.left} x2={width - pad.right} y1={y(0)} y2={y(0)} stroke="#c7c9cc" strokeWidth={1} />
        </svg>
        {hover !== null && data[hover] && (
          <Tooltip
            left={`${((pad.left + band * hover + band / 2) / width) * 100}%`}
            top={`${(y(totals[hover]) / height) * 100}%`}
          >
            <div className="mb-1 text-muted-foreground">{xLabel(data[hover])}</div>
            {series.map((s) => (
              <div key={s.key} className="flex items-center gap-2">
                <span aria-hidden className="inline-block h-0.5 w-3" style={{ background: s.color }} />
                <strong className="tabular-nums">{String(data[hover][s.key])}</strong>
                <span className="text-muted-foreground">{s.label}</span>
              </div>
            ))}
          </Tooltip>
        )}
      </div>
    </figure>
  );
}

/** Ranked horizontal bars, one hue, value at the tip. Single series: no legend. */
export function RankedBars({ rows, label }: { rows: { name: string; value: number }[]; label: string }) {
  const max = Math.max(...rows.map((r) => r.value), 1);
  return (
    <ul aria-label={label} className="flex flex-col gap-2">
      {rows.map((r) => (
        <li key={r.name} className="grid grid-cols-[8.5rem_1fr] items-center gap-3 text-sm" title={`${r.name}: ${r.value}`}>
          <span className="truncate" style={{ color: VIZ.text }}>{r.name}</span>
          <span className="flex items-center gap-2">
            <span
              className="block h-4 rounded-r"
              style={{ width: `${Math.max((r.value / max) * 85, 1)}%`, background: VIZ.series1, borderRadius: "0 4px 4px 0" }}
            />
            <span className="tabular-nums" style={{ color: VIZ.text }}>{r.value}</span>
          </span>
        </li>
      ))}
    </ul>
  );
}

/** One ratio per row against 100%, same-ramp track. */
export function MeterList({ rows, label }: { rows: { name: string; percent: number | null; detail: string }[]; label: string }) {
  return (
    <ul aria-label={label} className="flex flex-col gap-3">
      {rows.map((r) => (
        <li key={r.name} className="grid grid-cols-[8.5rem_1fr_3.5rem] items-center gap-3 text-sm" title={r.detail}>
          <span>{r.name}</span>
          <span className="block h-2 overflow-hidden rounded-full" style={{ background: VIZ.track }}>
            <span className="block h-full rounded-full" style={{ width: `${r.percent ?? 0}%`, background: VIZ.series1 }} />
          </span>
          <span className="text-right tabular-nums">{r.percent === null ? "–" : `${r.percent}%`}</span>
        </li>
      ))}
    </ul>
  );
}

/** The table view: every value without hover or colour. */
export function DataTable({ caption, head, rows }: { caption: string; head: string[]; rows: (string | number)[][] }) {
  return (
    <details className="text-sm">
      <summary className="cursor-pointer text-xs text-muted-foreground">Show as table</summary>
      <table className="mt-2 w-full text-left">
        <caption className="sr-only">{caption}</caption>
        <thead className="text-xs text-muted-foreground">
          <tr>
            {head.map((h) => (
              <th key={h} className="p-1.5 font-medium">
                {h}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={String(r[0])} className="border-t">
              {r.map((c, i) => (
                <td key={i} className="p-1.5 tabular-nums">
                  {c}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </details>
  );
}
