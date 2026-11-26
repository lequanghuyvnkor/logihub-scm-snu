"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { Activity, AlertCircle, ArrowDownToLine, Boxes, Clock3, Loader2, Play, RefreshCw, TrendingUp, Warehouse } from "lucide-react";
import MapViewer from "./MapViewer";
import InventoryChart from "./InventoryChart";
import InventoryComparisonResults from "./InventoryComparisonResults";
import { inventoryAPI, optimizerSnapshot, supportsSKU, parseEvaluationSeeds, type InventoryCatalog, type InventoryNetwork, type InventoryRequest, type InventoryRun, type InventoryComparisonRun, type InventoryJob, type InventoryJobKind, type InventorySelection } from "@/lib/inventory";

interface Props { scenarios: any[]; candidateHubs: any[]; preferredNetworkId?: string; embedded?: boolean; sourceLabel?: string }
const selectClass = "mt-2 w-full rounded-lg border border-slate-600/60 bg-[#0c1722] px-3 py-2.5 text-sm text-slate-100 outline-none focus:border-cyan-400 disabled:opacity-50";
const fmt = (value: number, digits = 1) => new Intl.NumberFormat("en-US", { maximumFractionDigits: digits }).format(value);
const money = (value: number) => new Intl.NumberFormat("en-US", { style: "currency", currency: "USD", maximumFractionDigits: 2 }).format(value);
const inventoryLines = [{ key: "inventory" as const, label: "Closing stock", color: "#22d3ee" }, { key: "base_stock_level" as const, label: "Order-up-to level", color: "#fbbf24", dashed: true }, { key: "demand_qty" as const, label: "Simulated demand", color: "#a78bfa", dashed: true }];
const orderLines = [{ key: "ordered_qty" as const, label: "Replenishment received", color: "#34d399" }, { key: "sales_qty" as const, label: "Fulfilled demand", color: "#7dd3fc", dashed: true }];
const totalLines = [{ key: "cumulative_cost" as const, label: "Total cost", color: "#fbbf24" }, { key: "cumulative_holding_cost" as const, label: "Holding", color: "#38bdf8" }, { key: "cumulative_lost_sales_cost" as const, label: "Lost sales", color: "#fb7185" }];
const periodLines = [{ key: "period_cost" as const, label: "Total cost", color: "#fbbf24" }, { key: "holding_cost" as const, label: "Holding", color: "#38bdf8" }, { key: "lost_sales_cost" as const, label: "Lost sales", color: "#fb7185" }];

export default function InventoryView({ scenarios, candidateHubs, preferredNetworkId, embedded = false, sourceLabel }: Props) {
  const [catalog, setCatalog] = useState<InventoryCatalog | null>(null);
  const [recent, setRecent] = useState<InventoryJob[]>([]);
  const [kind, setKind] = useState<InventoryJobKind>("simulation");
  const [networkId, setNetworkId] = useState(preferredNetworkId || "S3");
  const [hubId, setHubId] = useState("");
  const [skuId, setSkuId] = useState("");
  const [policy, setPolicy] = useState<InventoryRequest["policy"]>("meta_hql");
  const [cycles, setCycles] = useState(60);
  const [seed, setSeed] = useState(42);
  const [seedText, setSeedText] = useState("0, 1, 2, 3, 4");
  const [confidence, setConfidence] = useState<"practical" | "paper">("practical");
  const [trainingCycles, setTrainingCycles] = useState(50);
  const [trainingSeed, setTrainingSeed] = useState(1000003);
  const [run, setRun] = useState<InventoryJob | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [retry, setRetry] = useState(0);
  const [cumulative, setCumulative] = useState(true);
  const busy = submitting || run?.status === "queued" || run?.status === "running";
  const activeId = run && (run.status === "queued" || run.status === "running") ? run.id : null;
  const resource = run?.kind === "comparison" ? "comparisons" : "runs";
  const isComparison = kind === "comparison";
  const parsedSeeds = useMemo(() => parseEvaluationSeeds(seedText), [seedText]);
  const seedError = parsedSeeds.error || (parsedSeeds.seeds.length * cycles > 5000 ? "Use at most 5000 combined evaluation seed-cycles." : null);
  const invalidSeeds = isComparison && !!seedError;
  const invalidTraining = isComparison && parsedSeeds.seeds.includes(trainingSeed);
  const visibleHistory = recent.filter(item => item.kind === kind);
  const restoreJob = useCallback((loaded: InventoryJob) => {
    setRun(loaded); setKind(loaded.kind); setNetworkId(loaded.request.network_id); setHubId(loaded.request.hub_id); setSkuId(loaded.request.sku_id);
    setCycles(loaded.request.cycles); setSeed(loaded.request.seed); setConfidence(loaded.request.confidence_mode);
    if (loaded.kind === "comparison") {
      setSeedText((loaded.request.seeds || loaded.result?.settings.seeds || [loaded.request.seed]).join(", "));
      setTrainingCycles(loaded.request.training_cycles); setTrainingSeed(loaded.request.training_seed);
    }
    else setPolicy(loaded.request.policy);
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    setError(null);
    Promise.all([
      inventoryAPI<InventoryCatalog>("/catalog", { signal: controller.signal }),
      inventoryAPI<InventoryRun[]>("/runs", { signal: controller.signal }),
      inventoryAPI<InventoryComparisonRun[]>("/comparisons", { signal: controller.signal }),
    ]).then(([data, simulations, comparisons]) => {
      const history: InventoryJob[] = [...simulations, ...comparisons].sort((a, b) => b.created_at.localeCompare(a.created_at));
      setCatalog(data); setRecent(history);
      const running = history.find(item => item.status === "queued" || item.status === "running");
      if (running) restoreJob(running);
    }).catch(cause => { if (!controller.signal.aborted) setError(`Cannot load inventory workspace. ${cause.message}`); });
    return () => controller.abort();
  }, [retry, restoreJob]);

  const networks = useMemo(() => {
    const all = new Map<string, InventoryNetwork>();
    catalog?.networks.forEach(item => all.set(item.id, item));
    [...recent].reverse().forEach(item => { if (item.context.network.source === "optimizer") all.set(item.context.network.id, item.context.network); });
    scenarios.forEach(item => { const snapshot = optimizerSnapshot(item, candidateHubs); if (snapshot) all.set(snapshot.id, snapshot); });
    if (run?.context.network.source === "optimizer") all.set(run.context.network.id, run.context.network);
    return Array.from(all.values());
  }, [catalog, recent, scenarios, candidateHubs, run]);
  const network = networks.find(item => item.id === networkId);
  const hub = network?.hubs.find(item => item.id === hubId);
  const allowedSKUs = useMemo(() => hub ? catalog?.skus.filter(item => supportsSKU(hub, item)) || [] : [], [hub, catalog]);
  const sku = allowedSKUs.find(item => item.id === skuId);
  useEffect(() => {
    if (!networks.length || !catalog) return;
    const chosen = network || networks.find(item => item.id === catalog.default_network_id) || networks[0];
    if (!network) setNetworkId(chosen.id);
    const chosenHub = chosen.hubs.find(item => item.id === hubId) || chosen.hubs[0];
    if (chosenHub.id !== hubId) setHubId(chosenHub.id);
    const choices = catalog.skus.filter(item => supportsSKU(chosenHub, item));
    if (!choices.some(item => item.id === skuId)) setSkuId(choices[0]?.id || "");
  }, [networks, network, catalog, hubId, skuId]);

  useEffect(() => {
    if (!activeId) return;
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    const poll = async () => {
      try {
        const latest = await inventoryAPI<InventoryJob>(`/${resource}/${activeId}`, { signal: controller.signal });
        if (controller.signal.aborted) return;
        setError(null);
        setRun(latest);
        if (latest.status === "completed" || latest.status === "failed") {
          setRecent(previous => [latest, ...previous.filter(item => item.id !== latest.id)].slice(0, 20));
        } else timer = setTimeout(poll, 600);
      } catch (cause: any) {
        if (!controller.signal.aborted) { setError(`Connection interrupted. ${cause.message}`); timer = setTimeout(poll, 2000); }
      }
    };
    timer = setTimeout(poll, 300);
    return () => { controller.abort(); clearTimeout(timer); };
  }, [activeId, resource]);

  const start = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!network || !hub || !sku || busy || invalidTraining || invalidSeeds) return;
    setSubmitting(true); setError(null); setRun(null);
    try {
      const selection: InventorySelection = {
        network_id: network.id, hub_id: hub.id, sku_id: sku.id,
        cycles, seed: isComparison ? parsedSeeds.seeds[0] : seed, action_count: 41, confidence_mode: confidence, practical_scale: 0.25,
        ...(network.source === "optimizer" ? { network_snapshot: network } : {}),
      };
      const request = isComparison ? { ...selection, seeds: parsedSeeds.seeds, training_cycles: trainingCycles, training_seed: trainingSeed } : { ...selection, policy };
      const created = await inventoryAPI<InventoryJob>(isComparison ? "/comparisons" : "/runs", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(request) });
      setRun(created); setRecent(previous => [created, ...previous.filter(item => item.id !== created.id)].slice(0, 20));
    } catch (cause: any) { setError(cause.message); }
    finally { setSubmitting(false); }
  };
  const openRun = async (item: InventoryJob) => {
    if (busy) return;
    setError(null); setSubmitting(true);
    try {
      const loaded = await inventoryAPI<InventoryJob>(`/${item.kind === "comparison" ? "comparisons" : "runs"}/${item.id}`);
      restoreJob(loaded);
    } catch (cause: any) { setError(cause.message); }
    finally { setSubmitting(false); }
  };
  const download = () => {
    if (run?.kind !== "simulation" || !run.result) return;
    const data = run.result.series;
    const keys = Object.keys(data[0]) as (keyof typeof data[0])[];
    const content = [keys.join(","), ...data.map(point => keys.map(key => point[key]).join(","))].join("\n");
    const url = URL.createObjectURL(new Blob([content], { type: "text/csv;charset=utf-8" }));
    const link = document.createElement("a"); link.href = url; link.download = `inventory-${run.id}.csv`; link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  };
  const selectedMap = useMemo(() => ({
    opened_hubs: network?.hubs || [],
    assignments: run?.context.network.id === networkId && run.request.hub_id === hubId && run.request.sku_id === skuId ? run.context.map_assignments : [],
  }), [network, run, networkId, hubId, skuId]);
  const result = run?.kind === "simulation" && run.status === "completed" ? run.result : null;
  const percentage = run ? Math.round(run.progress.completed / run.progress.total * 100) : 0;
  const clearResult = () => { setRun(null); setError(null); };

  return <div className="min-w-0 flex-1 space-y-6">
    {!embedded && <div className="flex flex-wrap items-start justify-between gap-4">
      <div><div className="mb-2 flex items-center gap-2 text-xs font-medium uppercase tracking-[0.18em] text-cyan-300"><Activity className="h-4 w-4" />Inventory learning</div>
        <h1 className="text-2xl font-semibold tracking-tight text-white sm:text-3xl">From network to stock decisions</h1>
        <p className="mt-2 max-w-2xl text-sm leading-6 text-slate-400">Choose where to serve demand, learn when to replenish, and inspect every simulated day.</p>
      </div>
      <span className="rounded-full border border-cyan-700/50 bg-cyan-950/30 px-3 py-1.5 text-xs font-medium text-cyan-200">Synthetic SKU demand · zero lead time</span>
    </div>}
    {embedded && <p className="text-xs text-slate-400">Synthetic SKU demand · zero lead time{network
      ? ` · ${network.name} · ${network.source === "optimizer" ? "optimizer allocation" : "catalog network"}`
      : sourceLabel ? ` · ${sourceLabel}` : ""}</p>}
    <div role="tablist" aria-label="Inventory experiment" className="flex w-fit max-w-full rounded-xl border border-slate-700 bg-[#101923] p-1">
      {(["simulation", "comparison"] as const).map(value => <button key={value} type="button" role="tab" aria-selected={kind === value} disabled={!!busy}
        onClick={() => { setKind(value); clearResult(); }} className={`rounded-lg px-4 py-2.5 text-xs font-medium disabled:opacity-50 ${kind === value ? "bg-cyan-300 text-slate-950" : "text-slate-400 hover:text-white"}`}>
        {value === "simulation" ? "Single policy" : "Compare policies"}
      </button>)}
    </div>
    {error && <div role="alert" className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-rose-800/70 bg-rose-950/30 p-4 text-sm text-rose-200"><span className="flex items-center gap-2"><AlertCircle className="h-4 w-4 shrink-0" />{error}</span><button onClick={() => setRetry(value => value + 1)} className="flex items-center gap-1 text-xs underline"><RefreshCw className="h-3 w-3" />Retry</button></div>}
    <div className="grid min-w-0 items-start gap-6 xl:grid-cols-[300px_minmax(0,1fr)]">
      <aside className="space-y-4">
        <form onSubmit={start} className="rounded-2xl border border-logihub-border bg-[#101923] p-5">
          <h2 className="flex items-center gap-2 text-sm font-semibold text-white"><Warehouse className="h-4 w-4 text-cyan-300" />{isComparison ? "Comparison setup" : "Simulation setup"}</h2>
          {!catalog && !error && <p className="mt-4 flex items-center gap-2 text-xs text-slate-400"><Loader2 className="h-4 w-4 animate-spin" />Loading networks and SKUs…</p>}
          <fieldset disabled={!!busy || !catalog} className="mt-5 space-y-4 disabled:opacity-60">
            <label className="block text-xs font-medium text-slate-300">Network scenario<select aria-label="Network scenario" value={networkId} onChange={event => { setNetworkId(event.target.value); clearResult(); }} className={selectClass}>{networks.map(item => <option key={item.id} value={item.id}>{item.name}{item.source === "optimizer" ? " · optimized" : ""}</option>)}</select></label>
            <label className="block text-xs font-medium text-slate-300">Warehouse<select aria-label="Warehouse" value={hubId} onChange={event => { setHubId(event.target.value); clearResult(); }} className={selectClass}>{network?.hubs.map(item => <option key={item.id} value={item.id}>{item.name || item.id}</option>)}</select></label>
            <label className="block text-xs font-medium text-slate-300">SKU<select aria-label="SKU" value={skuId} onChange={event => { setSkuId(event.target.value); clearResult(); }} className={selectClass}>{allowedSKUs.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}</select></label>
            {!isComparison && <label className="block text-xs font-medium text-slate-300">Learning policy<select aria-label="Learning policy" value={policy} onChange={event => { setPolicy(event.target.value as InventoryRequest["policy"]); clearResult(); }} className={selectClass}><option value="meta_hql">Meta-HQL · carry stock forward</option><option value="hql">HQL · reset stock each cycle</option></select></label>}
            <p className="rounded-lg bg-slate-800/60 px-3 py-2 text-[11px] leading-5 text-slate-400">{isComparison ? "HQL + 3 baselines in episodic mode. Meta-HQL + the same 3 baselines in continuous mode. All policies share the demand path for each evaluation seed." : policy === "hql" ? "Unsold inventory is discarded after every 5-day cycle, with zero salvage value." : "Unsold inventory stays in the warehouse. No stock is discarded when switching learners."}</p>
            <div className="grid grid-cols-2 gap-3">
              <label className="block text-xs font-medium text-slate-300">Cycles<input aria-label="Cycles" type="number" min={2} max={1000} step={1} required value={cycles} onChange={event => { setCycles(Number(event.target.value)); clearResult(); }} className={selectClass} /></label>
              {!isComparison && <label className="block text-xs font-medium text-slate-300">Random seed<input aria-label="Random seed" type="number" min={0} max={2147483647} step={1} required value={seed} onChange={event => { setSeed(Number(event.target.value)); clearResult(); }} className={selectClass} /></label>}
            </div>
            {isComparison && <div>
              <label className="block text-xs font-medium text-slate-300">Evaluation seeds<input aria-label="Evaluation seeds" aria-invalid={!!seedError} aria-describedby="evaluation-seeds-help" type="text" maxLength={240} required value={seedText} onChange={event => { setSeedText(event.target.value); clearResult(); }} className={selectClass} /></label>
              <p id="evaluation-seeds-help" className={`mt-2 text-[11px] leading-5 ${seedError ? "text-rose-300" : "text-slate-400"}`}>{seedError || `${parsedSeeds.seeds.length} seeds · ${parsedSeeds.seeds.length * 8} evaluations. Separate seeds with commas or spaces. Use 2+ seeds for SD and 95% CI.`}</p>
            </div>}
            <label className="block text-xs font-medium text-slate-300">Learning bounds<select aria-label="Learning bounds" value={confidence} onChange={event => { setConfidence(event.target.value as "practical" | "paper"); clearResult(); }} className={selectClass}><option value="practical">Practical · faster exploration</option><option value="paper">Paper formulas · conservative</option></select></label>
            {isComparison && <div className="space-y-3 border-t border-slate-700/60 pt-3">
              <p className="text-[11px] leading-5 text-slate-400">Baselines: no replenishment, fixed base stock, and cyclic quantile. Fixed/cyclic levels are fitted on separate past full-demand data.</p>
              <label className="block text-xs font-medium text-slate-300">Training cycles<input aria-label="Training cycles" type="number" min={2} max={100} step={1} required value={trainingCycles} onChange={event => { setTrainingCycles(Number(event.target.value)); clearResult(); }} className={selectClass} /></label>
              <label className="block text-xs font-medium text-slate-300">Training seed<input aria-label="Training seed" aria-invalid={invalidTraining} aria-describedby={invalidTraining ? "training-seed-error" : undefined} type="number" min={0} max={2147483647} step={1} required value={trainingSeed} onChange={event => { setTrainingSeed(Number(event.target.value)); clearResult(); }} className={selectClass} /></label>
              {invalidTraining && <p id="training-seed-error" className="text-xs text-rose-300">Training seed must differ from every evaluation seed.</p>}
            </div>}
            {sku && <div className="space-y-1.5 border-t border-slate-700/60 pt-3 text-[11px] text-slate-400"><div className="flex justify-between"><span>Horizon</span><span className="text-slate-200">{cycles * sku.demand_pattern.length} days</span></div><div className="flex justify-between"><span>Stock limit</span><span className="text-slate-200">{sku.max_inventory} {sku.unit}s</span></div><div className="flex justify-between"><span>Holding / unit / day</span><span className="text-slate-200">{money(sku.holding_cost)}</span></div><div className="flex justify-between"><span>Lost-sale penalty / unit</span><span className="text-slate-200">{money(sku.lost_sales_penalty)}</span></div></div>}
          </fieldset>
          <button disabled={!!busy || !sku || !network || invalidTraining || invalidSeeds} className="mt-5 flex w-full items-center justify-center gap-2 rounded-lg bg-cyan-300 px-4 py-3 text-sm font-semibold text-slate-950 transition hover:bg-cyan-200 disabled:cursor-not-allowed disabled:opacity-40" type="submit">{busy ? <Loader2 className="h-4 w-4 animate-spin" /> : <Play className="h-4 w-4" />}{busy ? isComparison ? "Running comparison…" : "Running simulation…" : isComparison ? "Run comparison" : "Run simulation"}</button>
        </form>
        <div className="overflow-hidden rounded-2xl border border-logihub-border"><MapViewer result={selectedMap} selectedHubId={hubId} compact onHubSelect={id => { if (!busy) { setHubId(id); clearResult(); } }} /></div>
        <p className="px-1 text-[11px] leading-5 text-slate-500">SKU demand is simulated and allocated to service regions in the selected network. Quantities are cases, separate from freight throughput in tons.</p>
      </aside>
      <div className="min-w-0 space-y-4">
        {busy && <div role="status" className="rounded-2xl border border-cyan-800/60 bg-cyan-950/20 p-5"><div className="flex flex-wrap items-center justify-between gap-3 text-sm text-cyan-100"><span className="flex items-center gap-2"><Loader2 className="h-4 w-4 animate-spin" />{run?.status === "queued" ? "Queued" : isComparison ? "Fitting baselines and comparing policies" : "Learning and simulating"}</span><span className="font-mono text-xs">{run ? `${run.progress.completed} / ${run.progress.total} ${isComparison ? "policy steps" : "days"}` : "Starting…"}</span></div><div className="mt-3 h-1.5 overflow-hidden rounded-full bg-slate-800"><div className="h-full bg-cyan-400 transition-all" style={{ width: `${percentage}%` }} /></div></div>}
        {run?.status === "failed" && <div role="alert" className="rounded-xl border border-rose-800 bg-rose-950/30 p-4 text-sm text-rose-200">{run.error || "The simulation could not be completed."}</div>}
        {run?.kind === "comparison" && run.status === "completed" && run.result ? <InventoryComparisonResults key={run.id} run={run} result={run.result} /> : result && run?.kind === "simulation" ? <>
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-logihub-border bg-[#101923] px-5 py-4"><div><p className="text-sm font-semibold text-slate-100">{run.context.network.name} / {run.context.hub.id} / {run.context.sku.name}</p><p className="mt-1 text-xs text-slate-400">{run.request.policy === "hql" ? "HQL · episodic" : "Meta-HQL · continuous"} · {run.request.confidence_mode} bounds · {result.series.length} days · seed {run.request.seed}</p></div><button type="button" onClick={download} className="flex items-center gap-2 rounded-lg border border-slate-600 px-3 py-2 text-xs text-slate-200 hover:border-cyan-400"><ArrowDownToLine className="h-3.5 w-3.5" />Export CSV</button></div>
          <div className="grid grid-cols-2 gap-3 2xl:grid-cols-4">{[
            ["Total inventory cost", money(result.total_cost)], ["Demand fulfilled", result.fill_rate === null ? "No demand" : `${fmt(result.fill_rate * 100)}%`],
            ["Average stock held", `${fmt(result.average_inventory)} cases`], ["Network demand share", `${fmt(run.context.allocation_share * 100)}%`],
          ].map(([label, value]) => <div key={label} className="rounded-xl border border-logihub-border bg-[#101923] p-4"><p className="text-[11px] text-slate-400">{label}</p><p className="mt-2 text-xl font-semibold tracking-tight text-white">{value}</p></div>)}</div>
          <InventoryChart title="Inventory" subtitle="Closing stock, target level, and simulated demand" unit="cases" data={result.series} series={inventoryLines} />
          <InventoryChart title="Replenishment orders" subtitle="Orders arrive immediately, before the day's demand" unit="cases" data={result.series} series={orderLines} />
          <InventoryChart title="Inventory cost" subtitle="Holding and lost-sales costs; network opening and transport costs are separate" unit="USD" data={result.series} series={cumulative ? totalLines : periodLines} controls={<div className="flex rounded-lg border border-slate-600 p-0.5 text-[11px]">{[true, false].map(value => <button type="button" key={String(value)} onClick={() => setCumulative(value)} className={`rounded-md px-3 py-1.5 ${cumulative === value ? "bg-slate-700 text-white" : "text-slate-400"}`}>{value ? "Cumulative" : "Per day"}</button>)}</div>} />
          <div className="rounded-xl border border-logihub-border bg-[#101923] p-4 text-xs leading-6 text-slate-400"><span className="font-medium text-slate-200">Service regions: </span>{run.context.served_regions.join(", ") || "No regions allocated to this hub"}. {run.request.confidence_mode === "practical" ? "Practical bounds are experimental and do not establish the paper's regret guarantee." : "Paper confidence formulas can remain conservative at short horizons."}</div>
        </> : !busy && <div className="flex min-h-[500px] flex-col items-center justify-center rounded-2xl border border-dashed border-slate-700 bg-[#101923]/70 px-8 text-center"><div className="mb-5 rounded-2xl border border-cyan-800/60 bg-cyan-950/50 p-4"><TrendingUp className="h-8 w-8 text-cyan-300" /></div><h2 className="text-xl font-semibold text-white">{isComparison ? "Compare policies across shared evaluation seeds" : "See the decisions behind your inventory"}</h2><p className="mt-3 max-w-md text-sm leading-7 text-slate-400">{isComparison ? "Evaluate the same policies on each seed's demand path. Inspect mean costs, sample SD and 95% confidence intervals separately for episodic and continuous inventory." : "Select a network, warehouse, SKU and learning policy. Run a simulation to explore stock, replenishment orders and costs over time."}</p><div className="mt-6 flex flex-wrap justify-center gap-3 text-xs text-slate-500"><span className="flex items-center gap-1.5"><Boxes className="h-4 w-4" />One warehouse · one SKU</span><span className="flex items-center gap-1.5"><Clock3 className="h-4 w-4" />5-day demand cycle</span></div></div>}
        {visibleHistory.length > 0 && <section className="rounded-2xl border border-logihub-border bg-[#101923] p-5">
          <h2 className="mb-3 flex items-center gap-2 text-sm font-semibold text-slate-200"><Clock3 className="h-4 w-4 text-slate-400" />{isComparison ? "Recent comparisons" : "Recent simulations"}</h2>
          <div className="divide-y divide-slate-700/50">{visibleHistory.slice(0, 5).map(item => <button key={item.id} type="button" disabled={!!busy} onClick={() => openRun(item)} className="flex w-full flex-wrap items-center justify-between gap-2 py-3 text-left text-xs disabled:opacity-50">
            <span><span className="font-medium text-slate-200">{item.context.network.name} · {item.context.hub.id}</span>
              <span className="mt-1 block text-slate-500">{item.context.sku.name} · {item.kind === "comparison" ? `seeds: ${item.request.seeds?.length || 1} · both modes` : item.request.policy === "hql" ? "HQL" : "Meta-HQL"} · {new Date(item.created_at).toLocaleString()}</span>
            </span>
            <span className={`rounded-full px-2.5 py-1 ${item.status === "completed" ? "bg-emerald-950 text-emerald-300" : item.status === "failed" ? "bg-rose-950 text-rose-300" : "bg-cyan-950 text-cyan-300"}`}>{item.status}</span>
          </button>)}</div>
        </section>}
      </div>
    </div>
  </div>;
}
