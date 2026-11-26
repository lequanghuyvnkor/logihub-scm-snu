"use client";

import { useEffect, useId, useMemo, useRef, useState } from "react";
import { chartColor, useTheme } from "@/lib/theme";

interface ChartSeries<T> {
  key: keyof T & string; label: string; color: string; dashed?: boolean;
  lowerKey?: keyof T & string; upperKey?: keyof T & string;
}
interface Props<T> { title: string; subtitle: string; unit: string; data: T[]; series: ChartSeries<T>[]; controls?: React.ReactNode }
const H = 240, LEFT = 60, RIGHT = 20, TOP = 18, BOTTOM = 36;
const format = (value: number) => new Intl.NumberFormat("en-US", { maximumFractionDigits: 2, notation: Math.abs(value) >= 10000 ? "compact" : "standard" }).format(value);

export default function InventoryChart<T extends { period: number; date: string }>({ title, subtitle, unit, data, series: inputSeries, controls }: Props<T>) {
  const { theme } = useTheme();
  const series = useMemo(() => inputSeries.map(line => ({ ...line, color: chartColor(line.color, theme) })), [inputSeries, theme]);
  const [hover, setHover] = useState<number | null>(null);
  const [width, setWidth] = useState(900);
  const container = useRef<HTMLDivElement>(null);
  const W = width;
  useEffect(() => {
    if (!container.current) return;
    const observer = new ResizeObserver(entries => setWidth(Math.max(300, Math.round(entries[0].contentRect.width))));
    observer.observe(container.current);
    return () => observer.disconnect();
  }, []);
  const gradientId = useId().replace(/:/g, "");
  const chart = useMemo(() => {
    const values = data.flatMap(point => series.flatMap(line => [
      point[line.key], line.lowerKey ? point[line.lowerKey] : null, line.upperKey ? point[line.upperKey] : null,
    ])).filter((value): value is T[keyof T & string] & number => typeof value === "number" && Number.isFinite(value));
    const min = Math.min(0, ...values) * 1.08, max = Math.max(1, ...values) * 1.08;
    const x = (index: number) => LEFT + (data.length < 2 ? 0 : index / (data.length - 1)) * (W - LEFT - RIGHT);
    const y = (value: number) => H - BOTTOM - (value - min) / (max - min) * (H - TOP - BOTTOM);
    const paths = series.map(line => data.map((point, index) =>
      `${index ? "L" : "M"}${x(index).toFixed(2)},${y(Number(point[line.key])).toFixed(2)}`).join(" "));
    const bands = series.map(line => {
      const lower = line.lowerKey, upper = line.upperKey;
      if (!lower || !upper || !data.length || data.some(point =>
        typeof point[lower] !== "number" || typeof point[upper] !== "number")) return null;
      const top = data.map((point, i) => `${i ? "L" : "M"}${x(i)},${y(Number(point[upper]))}`);
      const bottom = data.map((point, i) => `L${x(i)},${y(Number(point[lower]))}`).reverse();
      return [...top, ...bottom, "Z"].join(" ");
    });
    return { min, max, x, y, paths, bands };
  }, [data, series, W]);
  const index = hover === null ? null : Math.max(0, Math.min(data.length - 1, hover));
  const point = index === null ? null : data[index];
  return <section className="min-w-0 rounded-2xl border border-logihub-border bg-[#101923] p-4 sm:p-5">
    <div className="flex flex-wrap items-start justify-between gap-3">
      <div><h3 className="text-sm font-semibold text-slate-100">{title}</h3><p className="mt-1 text-xs text-slate-400">{subtitle}</p></div>
      {controls}
    </div>
    <div className="mt-3 flex flex-wrap gap-x-5 gap-y-1 text-[11px] text-slate-400">
      {series.map(line => <span key={line.key} className="flex items-center gap-1.5"><span className="h-1.5 w-3 rounded-full" style={{ background: line.color }} />{line.label}
        {point && <strong className="ml-1 font-mono font-medium text-slate-200">{format(Number(point[line.key]))}</strong>}</span>)}
    </div>
    <div ref={container} className="relative mt-1">
      {point && <div className="pointer-events-none absolute right-3 top-2 z-10 rounded-lg border border-slate-600 bg-[#102230]/95 px-3 py-2 text-xs text-slate-200 shadow-lg">
        Day {point.period} · {point.date}
      </div>}
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`${title} over time`} tabIndex={0}
        className="w-full rounded-lg outline-none focus-visible:ring-2 focus-visible:ring-cyan-500"
        onPointerMove={event => {
          const bounds = event.currentTarget.getBoundingClientRect();
          const x = (event.clientX - bounds.left) / bounds.width * W;
          setHover(Math.round((x - LEFT) / (W - LEFT - RIGHT) * (data.length - 1)));
        }} onPointerLeave={() => setHover(null)}
        onKeyDown={event => {
          if (event.key === "ArrowRight" || event.key === "ArrowLeft") {
            event.preventDefault();
            setHover(previous => Math.max(0, Math.min(data.length - 1, (previous ?? 0) + (event.key === "ArrowRight" ? 1 : -1))));
          }
          if (event.key === "Escape") setHover(null);
        }}>
        <title>{title} over {data.length} simulated days</title>
        <desc>{series.map(line => line.label).join(", ")}, measured in {unit}. Hover or use arrow keys to inspect each day. {chart.bands.some(Boolean) ? "Shaded bands show pointwise 95% confidence intervals of the mean." : ""}</desc>
        <defs><linearGradient id={gradientId} x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stopColor={series[0].color} stopOpacity="0.16" /><stop offset="100%" stopColor={series[0].color} stopOpacity="0" /></linearGradient></defs>
        {[0, 1, 2, 3, 4].map(tick => {
          const value = chart.min + (chart.max - chart.min) * tick / 4, y = chart.y(value);
          return <g key={tick}><line x1={LEFT} x2={W-RIGHT} y1={y} y2={y} stroke="var(--chart-grid)" strokeDasharray="3 5" />
            <text x={LEFT-10} y={y+4} textAnchor="end" fill="var(--chart-label)" fontSize="11">{format(value)}</text></g>;
        })}
        {[0, 1, 2, 3, 4].map(tick => {
          const i = Math.round((data.length - 1) * tick / 4);
          return <text key={tick} x={chart.x(i)} y={H-12} textAnchor="middle" fill="var(--chart-label)" fontSize="11">Day {data[i]?.period}</text>;
        })}
        {chart.paths[0] && !chart.bands.some(Boolean) && <path d={`${chart.paths[0]} L${chart.x(data.length-1)},${chart.y(0)} L${LEFT},${chart.y(0)} Z`} fill={`url(#${gradientId})`} />}
        {series.map((line, i) => chart.bands[i] && <path key={`ci-${line.key}`} data-ci-band={line.key}
          aria-label={`${line.label} 95% confidence interval`} d={chart.bands[i]!} fill={line.color} fillOpacity={0.12} />)}
        {series.map((line, i) => <path key={line.key} d={chart.paths[i]} fill="none" stroke={line.color} strokeWidth={i ? 1.5 : 2.2} strokeDasharray={line.dashed ? "5 5" : undefined} vectorEffect="non-scaling-stroke" />)}
        {index !== null && <line x1={chart.x(index)} x2={chart.x(index)} y1={TOP} y2={H-BOTTOM} stroke="#b9d4e4" strokeDasharray="3 4" />}
      </svg>
      <span className="absolute left-0 top-1 text-[10px] text-slate-500">{unit}</span>
    </div>
  </section>;
}
