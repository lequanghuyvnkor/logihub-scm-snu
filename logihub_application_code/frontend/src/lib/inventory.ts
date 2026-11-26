export interface InventoryHub {
  id: string; name: string; lat: number; lon: number; eligible_product_families: string[];
}
export interface InventoryAllocation {
  region_id: string; hub_id: string; region_lat: number; region_lon: number; quantity: number;
}
export interface InventoryNetwork {
  id: string; name: string; source: "precomputed" | "optimizer";
  hubs: InventoryHub[]; assignments: InventoryAllocation[];
}
export interface InventorySKU {
  id: string; name: string; product_family: string; unit: string; max_inventory: number;
  demand_pattern: number[]; noise_half_width: number; holding_cost: number; lost_sales_penalty: number;
}
export interface InventoryCatalog {
  default_network_id: string; networks: InventoryNetwork[]; skus: InventorySKU[];
  regions: { id: string; lat: number; lon: number; weight: number }[];
}
export interface InventorySelection {
  network_id: string; hub_id: string; sku_id: string;
  cycles: number; seed: number; action_count: number; confidence_mode: "paper" | "practical";
  practical_scale: number; max_inventory?: number; network_snapshot?: InventoryNetwork;
}
export interface InventoryRequest extends InventorySelection { policy: "hql" | "meta_hql" }
export interface InventoryComparisonRequest extends InventorySelection { seeds?: number[] | null; training_cycles: number; training_seed: number }
export type InventoryMode = "episodic" | "continuous";
export type InventoryJobKind = "simulation" | "comparison";
export interface InventoryPoint {
  period: number; date: string; inventory: number; ordered_qty: number; base_stock_level: number;
  demand_qty: number; sales_qty: number; lost_sales_qty: number; discarded_qty: number;
  period_cost: number; holding_cost: number; lost_sales_cost: number; cumulative_cost: number;
  cumulative_holding_cost: number; cumulative_lost_sales_cost: number;
}
interface InventoryJobBase {
  id: string; status: "queued" | "running" | "completed" | "failed"; created_at: string;
  progress: { completed: number; total: number };
  context: {
    source: "synthetic"; network: InventoryNetwork; hub: InventoryHub; sku: InventorySKU;
    allocation_share: number; served_regions: string[]; map_assignments: Record<string, any>[];
    config: { mode: "continuous" | "episodic"; max_inventory: number; cycle_length: number; currency: string };
  };
  error: string | null;
}
export interface InventoryRun extends InventoryJobBase {
  kind: "simulation";
  request: InventoryRequest;
  result: {
    total_cost: number; holding_cost: number; lost_sales_cost: number; average_cost: number;
    fill_rate: number | null; average_inventory: number; ending_inventory: number;
    series: InventoryPoint[]; diagnostics: Record<string, any>;
  } | null;
}
export interface ComparisonSummary {
  mode: InventoryMode; policy: string; information: string; seed_count: number; periods: number;
  mean_total_cost: number; sd_total_cost: number | null; mean_average_cost: number;
  ci95_total_cost_lower?: number | null; ci95_total_cost_upper?: number | null;
  sd_average_cost?: number | null; ci95_average_cost_lower?: number | null; ci95_average_cost_upper?: number | null;
  mean_holding_cost: number; mean_lost_sales_cost: number; mean_fill_rate: number | null;
  mean_average_inventory: number; mean_rollout_seconds: number;
}
export interface InventoryComparisonResult {
  settings: {
    seeds: number[]; training_seed: number; training_cycles: number; cycles: number;
    modes: InventoryMode[]; confidence_modes: string[]; start_date: string; unit: string; currency: string;
  };
  fitted_baselines: { mode: InventoryMode; fixed_level: number; cyclic_levels: number[];
    training_seed: number; training_start_date: string; training_end_date: string }[];
  test_data: { seed: number; periods: number; demand_fingerprint: string; start_date: string; end_date: string; demand_qty: number }[];
  summary: ComparisonSummary[];
  curves: { mode: InventoryMode; policy: string; period: number; mean_cumulative_cost: number; mean_average_cost: number;
    ci95_cumulative_cost_lower?: number | null; ci95_cumulative_cost_upper?: number | null;
    ci95_average_cost_lower?: number | null; ci95_average_cost_upper?: number | null }[];
  statistics?: { method: string; confidence_level: number; std_ddof: number; replication_unit: string; curve_intervals: string };
  notes: string[];
}
export interface InventoryComparisonRun extends InventoryJobBase {
  kind: "comparison";
  request: InventoryComparisonRequest;
  result: InventoryComparisonResult | null;
}
export type InventoryJob = InventoryRun | InventoryComparisonRun;

export function parseEvaluationSeeds(input: string): { seeds: number[]; error: string | null } {
  const tokens = input.trim().split(/[,\s]+/).filter(Boolean);
  if (!tokens.length || tokens.length > 20) return { seeds: [], error: "Enter 1 to 20 evaluation seeds." };
  if (tokens.some(token => !/^[0-9]+$/.test(token) || Number(token) > 2147483647)) {
    return { seeds: [], error: "Seeds must be integers from 0 to 2147483647." };
  }
  const seeds = tokens.map(Number);
  if (new Set(seeds).size !== seeds.length) return { seeds: [], error: "Evaluation seeds must be unique." };
  return { seeds, error: null };
}

export function supportsSKU(hub: InventoryHub, sku: InventorySKU) {
  return hub.eligible_product_families.length === 0 || hub.eligible_product_families.includes(sku.product_family);
}

export async function inventoryAPI<T>(path: string, init?: RequestInit): Promise<T> {
  const base = (process.env.NEXT_PUBLIC_API_ORIGIN || "").replace(/\/+$/, "");
  const response = await fetch(`${base}/api/inventory${path}`, { cache: "no-store", ...init });
  const payload = await response.json();
  if (!response.ok) {
    const detail = payload.detail;
    const message = Array.isArray(detail) ? detail.map((item: any) => item.msg).join("; ") : detail;
    throw new Error(message || "Inventory request failed. Please try again.");
  }
  return payload.data as T;
}

export function optimizerSnapshot(scenario: any, candidateHubs: any[]): InventoryNetwork | null {
  if (scenario.scenario_id || !scenario.opened_hubs?.length) return null;
  return {
    id: `custom:${scenario.name || "Optimized network"}`, name: scenario.name || "Optimized network", source: "optimizer",
    hubs: scenario.opened_hubs.map((hub: any) => {
      const original = candidateHubs.find((item: any) => (item.hub_id || item.id) === hub.id);
      const families = original?.eligible_product_families, storage = original?.storage_item;
      return {
        id: hub.id, name: original?.company_name || hub.id, lat: Number(hub.lat), lon: Number(hub.lon),
        eligible_product_families: Array.isArray(families) ? families :
          typeof storage === "string" && storage.includes("_") ? storage.split("|") : [],
      };
    }),
    assignments: (scenario.assignments || []).map((row: any) => ({
      region_id: row.region_id, hub_id: row.hub_id, region_lat: Number(row.region_lat),
      region_lon: Number(row.region_lon), quantity: Number(row.flow_tons ?? row.demand_tons ?? 0),
    })),
  };
}
