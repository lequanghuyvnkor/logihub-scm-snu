"use client";

import { useMemo, useState } from "react";
import { ArrowDownToLine, CheckCheck, GitCompare } from "lucide-react";
import InventoryChart from "./InventoryChart";
import type { InventoryComparisonResult, InventoryComparisonRun, InventoryMode } from "@/lib/inventory";

const fmt = (value: number) => new Intl.NumberFormat("en-US", { maximumFractionDigits: 2 }).format(value);
const policyInfo = (id: string) => {
  if (id.startsWith("meta_hql")) return { label: "Meta-HQL", color: "#22d3ee", order: 0 };
  if (id.startsWith("hql")) return { label: "HQL", color: "#22d3ee", order: 0 };
  if (id === "fixed_training_fit") return { label: "Fixed base stock", color: "#fbbf24", order: 1 };
  if (id === "cyclic_training_quantile") return { label: "Cyclic quantile", color: "#34d399", order: 2 };
  return { label: "No replenishment", color: "#fb7185", order: 3 };
};
interface CostPoint { period: number; date: string; [key: string]: number | string | null }

function ModePanel({ result, mode, average, showCI }: { result: InventoryComparisonResult; mode: InventoryMode; average: boolean; showCI: boolean }) {
  const label = mode === "episodic" ? "Episodic" : "Continuous";
  const money = (value: number) => new Intl.NumberFormat("en-US", {
    style: "currency", currency: result.settings.currency, maximumFractionDigits: 2,
  }).format(value);
  const rows = result.summary.filter(row => row.mode === mode).sort((a, b) => policyInfo(a.policy).order - policyInfo(b.policy).order);
  const best = Math.min(...rows.map(row => row.mean_total_cost));
  const seedCount = result.settings.seeds.length;
  const fit = result.fitted_baselines.find(row => row.mode === mode);
  const chart = useMemo(() => {
    const points = new Map<number, CostPoint>();
    const start = Date.parse(`${result.settings.start_date}T00:00:00Z`);
    result.curves.filter(row => row.mode === mode).forEach(row => {
      const point: CostPoint = points.get(row.period) || {
        period: row.period, date: new Date(start + (row.period - 1) * 86400000).toISOString().slice(0, 10),
      };
      point[row.policy] = average ? row.mean_average_cost : row.mean_cumulative_cost;
      point[`${row.policy}__lower`] = (average ? row.ci95_average_cost_lower : row.ci95_cumulative_cost_lower) ?? null;
      point[`${row.policy}__upper`] = (average ? row.ci95_average_cost_upper : row.ci95_cumulative_cost_upper) ?? null;
      points.set(row.period, point);
    });
    return Array.from(points.values()).sort((a, b) => a.period - b.period);
  }, [result, mode, average]);

  return <section aria-label={`${label} comparison`} className="min-w-0 space-y-4 rounded-2xl border border-logihub-border bg-[#101923] p-4 sm:p-5">
    <div className="flex flex-wrap items-start justify-between gap-3">
      <div><h2 className="text-lg font-semibold text-white">{label}</h2><p className="mt-1 text-xs leading-6 text-slate-400">
        {mode === "episodic" ? "HQL and baselines discard leftover stock after each 5-day cycle." : "Meta-HQL and baselines carry stock across all cycle boundaries."}
      </p></div>
      <span className="rounded-full border border-slate-600 px-3 py-1 text-[11px] text-slate-300">{rows.length} policies · {seedCount} {seedCount === 1 ? "seed" : "seeds"}</span>
    </div>
    <div className="min-w-0 overflow-x-auto rounded-xl border border-slate-700/70">
      <table aria-label={`${label} policy metrics`} className="w-full min-w-[940px] text-left text-xs">
        <thead className="bg-slate-800/60 text-[10px] uppercase tracking-wide text-slate-400"><tr>
          <th scope="col" className="px-4 py-3">Policy / information</th><th scope="col" className="px-3 py-3 text-right">Mean total cost<span className="mt-1 block font-normal">95% CI of the mean</span></th>
          <th scope="col" className="px-3 py-3 text-right">SD of total cost</th>
          <th scope="col" className="px-3 py-3 text-right">Mean / day</th><th scope="col" className="px-3 py-3 text-right">Holding</th>
          <th scope="col" className="px-3 py-3 text-right">Lost sales</th><th scope="col" className="px-3 py-3 text-right">Fill rate</th>
          <th scope="col" className="px-4 py-3 text-right">Avg. stock</th>
        </tr></thead>
        <tbody className="divide-y divide-slate-700/50">{rows.map(row => {
          const info = policyInfo(row.policy), lowest = Math.abs(row.mean_total_cost - best) < 1e-9;
          const lower = row.ci95_total_cost_lower, upper = row.ci95_total_cost_upper;
          return <tr key={row.policy} className={lowest ? "bg-emerald-950/20" : ""}>
            <th scope="row" className="px-4 py-3.5 font-medium"><span className="flex items-center gap-2 text-slate-100"><span className="h-2 w-2 shrink-0 rounded-full" style={{ background: info.color }} />{info.label}</span>
              <span className="mt-1 block text-[10px] font-normal text-slate-500">{row.information === "independent_full_demand_training" ? "Trained on past full demand" : row.information === "none" ? "No training" : "Cold start · censored sales"}</span>
              {lowest && <span className="mt-1 block text-[10px] text-emerald-300">Lowest mean in this mode</span>}
            </th>
            <td className="whitespace-nowrap px-3 py-3 text-right font-mono text-slate-100">{money(row.mean_total_cost)}
              <span className="mt-1.5 block text-[10px] text-slate-400">{row.seed_count > 1 && typeof lower === "number" && typeof upper === "number" ? `[${money(lower)}, ${money(upper)}]` : row.seed_count < 2 ? "Need 2+ seeds" : "CI not recorded"}</span>
            </td>
            <td className="whitespace-nowrap px-3 py-3 text-right font-mono text-slate-300">{row.seed_count > 1 && row.sd_total_cost !== null ? money(row.sd_total_cost) : "—"}</td>
            <td className="whitespace-nowrap px-3 py-3 text-right font-mono text-slate-300">{money(row.mean_average_cost)}</td>
            <td className="whitespace-nowrap px-3 py-3 text-right font-mono text-slate-300">{money(row.mean_holding_cost)}</td>
            <td className="whitespace-nowrap px-3 py-3 text-right font-mono text-slate-300">{money(row.mean_lost_sales_cost)}</td>
            <td className="whitespace-nowrap px-3 py-3 text-right font-mono text-slate-300">{row.mean_fill_rate === null ? "No demand" : `${fmt(row.mean_fill_rate * 100)}%`}</td>
            <td className="whitespace-nowrap px-4 py-3 text-right font-mono text-slate-300">{fmt(row.mean_average_inventory)}</td>
          </tr>;
        })}</tbody>
      </table>
    </div>
    <p className="text-[10px] text-slate-500 xl:hidden">Scroll the table horizontally to see all metrics.</p>
    <InventoryChart title={`${label} cost comparison`} subtitle={average ? "Mean cumulative cost divided by elapsed days" : `Mean cumulative cost across ${seedCount} evaluation seeds`}
      unit={average ? `${result.settings.currency} / day` : result.settings.currency} data={chart}
      series={rows.map(row => ({ key: row.policy, label: policyInfo(row.policy).label, color: policyInfo(row.policy).color, dashed: row.policy === "no_replenishment",
        lowerKey: showCI ? `${row.policy}__lower` : undefined, upperKey: showCI ? `${row.policy}__upper` : undefined }))} />
    <p className="text-[11px] leading-6 text-slate-500">{seedCount < 2 ? "Sample SD and 95% CI require at least 2 evaluation seeds." : "SD uses n−1 degrees of freedom across evaluation seeds. Shaded bands, when enabled, are pointwise 95% Student-t CIs of mean cost."}</p>
    {fit && <p className="text-[11px] leading-6 text-slate-500">Training fit: fixed target {fmt(fit.fixed_level)}; cyclic targets [{fit.cyclic_levels.map(fmt).join(", ")}] {result.settings.unit}s. Average stock is measured before any cycle-end disposal.</p>}
  </section>;
}

export default function InventoryComparisonResults({ run, result }: { run: InventoryComparisonRun; result: InventoryComparisonResult }) {
  const [average, setAverage] = useState(false);
  const [showCI, setShowCI] = useState(true);
  const test = result.test_data[0], training = result.fitted_baselines[0];
  const seedCount = result.settings.seeds.length;
  const hasCI = seedCount > 1 && result.statistics?.method === "student_t";
  const download = () => {
    const rows = result.summary.map(row => ({ ...row,
      sd_total_cost: row.seed_count > 1 ? row.sd_total_cost : null,
      ci95_total_cost_lower: row.ci95_total_cost_lower ?? null, ci95_total_cost_upper: row.ci95_total_cost_upper ?? null,
      sd_average_cost: row.seed_count > 1 ? row.sd_average_cost ?? null : null,
      ci95_average_cost_lower: row.ci95_average_cost_lower ?? null, ci95_average_cost_upper: row.ci95_average_cost_upper ?? null,
      evaluation_seeds: result.settings.seeds.join("|"), training_seed: run.request.training_seed,
      ci_method: result.statistics?.method ?? "not_recorded", ci_confidence_level: result.statistics?.confidence_level ?? "",
    }));
    const keys = Object.keys(rows[0]) as (keyof typeof rows[0])[];
    const content = [keys.join(","), ...rows.map(row => keys.map(key => row[key] ?? "").join(","))].join("\n");
    const url = URL.createObjectURL(new Blob([content], { type: "text/csv;charset=utf-8" }));
    const link = document.createElement("a"); link.href = url; link.download = `inventory-comparison-${run.id}.csv`; link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  };
  return <div className="min-w-0 space-y-4">
    <div className="rounded-2xl border border-logihub-border bg-[#101923] p-5">
      <div className="flex flex-wrap items-start justify-between gap-3"><div>
        <p className="flex items-center gap-2 text-sm font-semibold text-white"><GitCompare className="h-4 w-4 text-cyan-300" />Paired policy comparison</p>
        <p className="mt-2 text-xs leading-6 text-slate-400">{run.context.network.name} / {run.context.hub.id} / {run.context.sku.name}</p>
      </div><button type="button" onClick={download} className="flex items-center gap-2 rounded-lg border border-slate-600 px-3 py-2 text-xs text-slate-200 hover:border-cyan-400"><ArrowDownToLine className="h-3.5 w-3.5" />Export comparison CSV</button></div>
      <div className="mt-4 flex flex-wrap gap-2 text-[11px] text-cyan-100">{[`${seedCount} evaluation ${seedCount === 1 ? "seed" : "seeds"}`, `${test.periods} days per policy / seed`, `${run.request.confidence_mode} bounds`, `${result.summary.length * seedCount} evaluations`].map(text => <span key={text} className="rounded-full border border-cyan-900 bg-cyan-950/30 px-3 py-1.5">{text}</span>)}</div>
      <p className="mt-4 flex items-center gap-2 text-xs text-emerald-300"><CheckCheck className="h-4 w-4 shrink-0" />For each seed, all 8 evaluations share its demand path and zero initial stock.</p>
      <details className="mt-3 text-[11px] text-slate-400"><summary className="cursor-pointer">Evaluation seeds: {result.settings.seeds.join(", ")}</summary>
        <ul className="mt-2 space-y-1 font-mono text-[10px]">{result.test_data.map(row => <li key={row.seed}>Seed {row.seed} · Demand ID: {row.demand_fingerprint.slice(0, 16)}</li>)}</ul>
      </details>
    </div>
    <div className="rounded-xl border border-slate-700 bg-[#101923] p-4 text-xs leading-6 text-slate-400">
      <p><span className="font-medium text-slate-200">Independent baseline training: </span>{run.request.training_cycles} cycles · seed {run.request.training_seed} · {training.training_start_date} to {training.training_end_date}. Fixed and cyclic baselines see past full demand; HQL/Meta-HQL learn online from censored sales.</p>
      <p className="mt-2">Compare costs within each physical mode. Episodic disposal and continuous carryover have different inventory dynamics. Network opening and transport costs are separate.</p>
      <p className="mt-2">95% intervals estimate mean cost across evaluation seeds, conditional on the fixed training data. They are approximate for non-normal costs; curve bands are pointwise. Individual policy intervals are not a test of paired cost differences.</p>
      <p className="mt-2">{run.request.confidence_mode === "practical" ? "Practical bounds are experimental and do not establish the paper's regret guarantee." : "Paper confidence formulas can remain conservative at short horizons."}</p>
    </div>
    <div className="flex flex-wrap items-center justify-between gap-3"><div className="space-y-2"><p className="text-xs text-slate-400">Mean cost curves · {test.start_date} to {test.end_date}</p>
      <label className={`flex items-center gap-2 text-xs ${hasCI ? "text-slate-300" : "text-slate-500"}`}><input type="checkbox" aria-label="Show 95% CI" checked={hasCI && showCI} disabled={!hasCI} onChange={event => setShowCI(event.target.checked)} className="accent-cyan-400" />Show 95% CI{seedCount < 2 ? " · requires 2+ seeds" : !hasCI ? " · rerun to calculate" : ""}</label></div>
      <div role="group" aria-label="Comparison cost measure" className="flex rounded-lg border border-slate-600 p-0.5 text-[11px]">{[false, true].map(value => <button type="button" key={String(value)} aria-pressed={average === value} onClick={() => setAverage(value)} className={`rounded-md px-3 py-2 ${average === value ? "bg-slate-700 text-white" : "text-slate-400"}`}>{value ? "Average / day" : "Cumulative"}</button>)}</div>
    </div>
    {result.settings.modes.map(mode => <ModePanel key={mode} mode={mode} result={result} average={average} showCI={hasCI && showCI} />)}
  </div>;
}
