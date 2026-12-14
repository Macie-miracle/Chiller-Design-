import { useMemo, useRef, useState } from "react";
import { fmt } from "../units";

// Categorical slots in fixed order (validated reference palette, light/dark steps).
export const SERIES = ["var(--s1)", "var(--s2)", "var(--s3)", "var(--s4)", "var(--s5)", "var(--s6)", "var(--s7)", "var(--s8)"];

export type Series = { name: string; values: (number | null)[]; color?: string; dashed?: boolean; step?: boolean };

/** One-axis line chart with crosshair + tooltip, legend, optional event markers and a playback cursor. */
export function LineChart({ x, series, unit, xUnit = "", height = 180, cursor, markers = [], onPick, yMin, title }: {
  x: number[]; series: Series[]; unit: string; xUnit?: string; height?: number; cursor?: number;
  markers?: { x: number; label: string }[]; onPick?: (i: number) => void; yMin?: number; title?: string;
}) {
  const ref = useRef<SVGSVGElement>(null);
  const [hover, setHover] = useState<number | null>(null);
  const W = 640, H = height, L = 48, R = 26, T = 10, B = 24;
  const { x0, x1, y0, y1 } = useMemo(() => {
    const vals = series.flatMap((s) => s.values.filter((v): v is number => v != null && isFinite(v)));
    let lo = Math.min(...vals), hi = Math.max(...vals);
    if (yMin != null) lo = Math.min(lo, yMin);
    if (!isFinite(lo)) { lo = 0; hi = 1; }
    if (hi - lo < 1e-9) { hi += 1; lo -= 1; }
    const pad = (hi - lo) * 0.08;
    return { x0: x[0] ?? 0, x1: x[x.length - 1] ?? 1, y0: lo - (yMin != null && lo === yMin ? 0 : pad), y1: hi + pad };
  }, [x, series, yMin]);
  const sx = (v: number) => L + ((v - x0) / (x1 - x0 || 1)) * (W - L - R);
  const sy = (v: number) => T + (1 - (v - y0) / (y1 - y0)) * (H - T - B);
  const ticks = (a: number, b: number, n = 4) => Array.from({ length: n + 1 }, (_, i) => a + ((b - a) * i) / n);
  const path = (s: Series) => {
    let d = "";
    let pen = false;
    s.values.forEach((v, i) => {
      if (v == null || !isFinite(v)) { pen = false; return; }
      const X = sx(x[i]), Y = sy(v);
      if (!pen) { d += `M${X},${Y}`; pen = true; } else if (s.step) d += `H${X}V${Y}`; else d += `L${X},${Y}`;
    });
    return d;
  };
  const pick = (e: React.MouseEvent) => {
    const r = ref.current!.getBoundingClientRect();
    const px = ((e.clientX - r.left) / r.width) * W;
    const xv = x0 + ((px - L) / (W - L - R)) * (x1 - x0);
    let best = 0;
    for (let i = 0; i < x.length; i++) if (Math.abs(x[i] - xv) < Math.abs(x[best] - xv)) best = i;
    return best;
  };
  const hi = hover ?? null;
  return (
    <figure className="chart">
      {title && <figcaption>{title}</figcaption>}
      {series.length > 1 && (
        <div className="chart-legend small">
          {series.map((s, i) => <span key={s.name}><i style={{ background: s.color || SERIES[i] }} />{s.name}</span>)}
        </div>
      )}
      <svg ref={ref} viewBox={`0 0 ${W} ${H}`} role="img" aria-label={title || series.map((s) => s.name).join(", ")}
        onMouseMove={(e) => setHover(pick(e))} onMouseLeave={() => setHover(null)} onClick={(e) => onPick?.(pick(e))}>
        {ticks(y0, y1).map((t) => (
          <g key={t}><line x1={L} x2={W - R} y1={sy(t)} y2={sy(t)} className="grid" />
            <text x={L - 6} y={sy(t) + 3} textAnchor="end" className="tick">{fmt(t, Math.abs(y1 - y0) < 10 ? 1 : 0)}</text></g>
        ))}
        {ticks(x0, x1, 6).map((t) => (
          <text key={t} x={sx(t)} y={H - 6} textAnchor="middle" className="tick">{fmt(t, x1 - x0 < 10 ? 1 : 0)}{xUnit}</text>
        ))}
        <text x={4} y={T + 2} className="tick" dominantBaseline="hanging">{unit}</text>
        {markers.map((m, i) => (
          <g key={i}><line x1={sx(m.x)} x2={sx(m.x)} y1={T} y2={H - B} className="marker" />
            <title>{m.label}</title></g>
        ))}
        {series.map((s, i) => (
          <path key={s.name} d={path(s)} fill="none" stroke={s.color || SERIES[i]} strokeWidth={2}
            strokeDasharray={s.dashed ? "5 4" : undefined} strokeLinejoin="round" />
        ))}
        {cursor != null && x[cursor] != null && <line x1={sx(x[cursor])} x2={sx(x[cursor])} y1={T} y2={H - B} className="cursor" />}
        {hi != null && (
          <g>
            <line x1={sx(x[hi])} x2={sx(x[hi])} y1={T} y2={H - B} className="crosshair" />
            {series.map((s, i) => s.values[hi] != null && (
              <circle key={s.name} cx={sx(x[hi])} cy={sy(s.values[hi] as number)} r={4} fill={s.color || SERIES[i]}
                stroke="var(--panel)" strokeWidth={2} />
            ))}
          </g>
        )}
      </svg>
      {hi != null && (
        <div className="chart-tip small">
          <b>{fmt(x[hi], 2)}{xUnit}</b>
          {series.map((s) => <span key={s.name}>{s.name}: {s.values[hi] == null ? "–" : fmt(s.values[hi] as number)} {unit}</span>)}
        </div>
      )}
    </figure>
  );
}
