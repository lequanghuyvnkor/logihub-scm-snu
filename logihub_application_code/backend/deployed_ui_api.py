"""Additive compatibility routes for the deployed UI; existing routes stay intact.

Scenario definitions and response shape follow upstream main.py at 76d4209a.
Uses this workspace's existing solvers and joins regions by code, not row order.
"""
from concurrent.futures import ThreadPoolExecutor, as_completed
from hashlib import sha256
from pathlib import Path

import pandas as pd
from fastapi import APIRouter, Form, HTTPException

from engine_inventory.region_names import region_id_for_code
from models import run_p_median, run_cflp, run_uflp, run_mclp
from utils import compute_distance_matrix


SCENARIO_CONFIGS = (
    ("S0", "Baseline", "UFLP", {}), ("S1", "Cost Minimized", "UFLP", {}),
    ("S2", "Balanced P5", "P-median", {"p": 5}), ("S3", "Service P7", "P-median", {"p": 7}),
    ("S4", "Capacity Constrained", "CFLP", {}), ("S5", "Peak Season Flex", "CFLP", {}),
    ("S6", "Max Coverage 50km", "MCLP", {"p": 5, "radius": 50}),
    ("S7", "Max Coverage 100km", "MCLP", {"p": 5, "radius": 100}),
    ("S8", "Hybrid Eligibility", "Hybrid", {}),
)


def _build_hubs_df(group_b_dir):
    raw = pd.read_csv(Path(group_b_dir) / "candidate_hubs.csv")
    hubs = raw.rename(columns={"hub_name": "company_name", "effective_capacity": "capacity_tons",
                               "fixed_cost_usd_per_year": "fixed_cost"}).copy()
    hubs["storage_item"] = hubs["eligible_product_families"]
    return hubs


def _build_demand_df(group_a_dir, demand_scale=1.0):
    if demand_scale <= 0:
        raise ValueError("demand_scale must be positive")
    weights = pd.read_csv(Path(group_a_dir) / "regional_demand.csv")
    weights["region_id"] = weights["region_code"].map(region_id_for_code)
    master = pd.read_csv(Path(group_a_dir) / "region_master.csv")
    demand = weights.merge(master[["region_id", "lat", "lon"]], on="region_id", validate="one_to_one")
    demand["demand_tons"] = demand["demand_weight_ton"] / demand_scale
    return demand[["region_id", "lat", "lon", "demand_tons"]].copy()


def load_deployed_defaults():
    base = Path(__file__).parent / "mocks"
    hubs = _build_hubs_df(base / "group_B_data")
    demand = _build_demand_df(base / "group_A_data")
    total_weight, total_capacity = float(demand["demand_tons"].sum()), float(hubs["capacity_tons"].sum())
    if total_weight <= 0 or total_capacity <= 0:
        raise ValueError("default demand and hub capacity must be positive")
    scale = total_weight / (total_capacity * 0.8)
    demand["demand_tons"] /= scale
    demand = demand[["region_id", "lat", "lon", "demand_tons"]].copy()
    return demand, hubs, compute_distance_matrix(demand, hubs)


def create_deployed_ui_router(store):
    router = APIRouter(prefix="/api", tags=["Deployed UI"])

    def snapshot():
        if any(store[key] is None for key in ("demand", "hubs", "distances")):
            raise HTTPException(400, "No data loaded. Load defaults or upload data first.")
        return tuple(store[key].copy(deep=True) for key in ("demand", "hubs", "distances"))

    def data_revision():
        digest = sha256()
        for key in ("demand", "hubs", "distances"):
            frame = store[key]
            if frame is None:
                return None
            digest.update(frame.to_json(orient="split", double_precision=15).encode())
        return digest.hexdigest()

    @router.get("/status")
    def status():
        loaded = all(store[key] is not None for key in ("demand", "hubs", "distances"))
        return {"status": "ok", "data_loaded": loaded,
                "demand_regions": len(store["demand"]) if store["demand"] is not None else 0,
                "candidate_hubs": len(store["hubs"]) if store["hubs"] is not None else 0,
                **({"hubs": store["hubs"].to_dict(orient="records"), "data_revision": data_revision()} if loaded else {})}

    @router.post("/load-defaults")
    def load_defaults():
        demand, hubs, distances = load_deployed_defaults()
        store.update(demand=demand, hubs=hubs, distances=distances)
        return {"status": "success", "data": {
            "demand_regions": len(demand), "candidate_hubs": len(hubs), "distance_pairs": len(distances),
            "hubs": hubs.to_dict(orient="records"), "hub_ids": hubs["hub_id"].tolist(),
            "region_ids": demand["region_id"].tolist(), "source_type": "normalized_public_proxy",
            "data_revision": data_revision(),
        }}

    def score(result):
        if not result or result.get("status") != "Optimal" or not result.get("metrics"):
            return float("-inf")
        metrics = result["metrics"]
        return metrics.get("coverage_within_150km_pct", 0) / 100 - metrics.get("total_cost_usd", 1e9) / 1e6

    @router.post("/optimize/all")
    def optimize_all(p1_hubs: int = Form(5, ge=1, le=100), p3_hubs: int = Form(5, ge=1, le=100),
                     p3_radius: int = Form(150, ge=1, le=2000)):
        demand, hubs, distances = snapshot()
        if max(p1_hubs, p3_hubs) > len(hubs):
            raise HTTPException(422, "Requested hub count exceeds the available hubs")
        with ThreadPoolExecutor(max_workers=3) as pool:
            tasks = {"P1": pool.submit(run_p_median, demand, hubs, distances, p1_hubs),
                     "P2": pool.submit(run_cflp, demand, hubs, distances),
                     "P3": pool.submit(run_mclp, demand, hubs, distances, p3_hubs, p3_radius)}
            results = {key: task.result() for key, task in tasks.items()}
        valid = {key: result for key, result in results.items() if score(result) != float("-inf")}
        return {"status": "success", "data": {**results,
            "recommended": max(valid, key=lambda key: score(valid[key])) if valid else None,
            "params": {"p1_hubs": p1_hubs, "p3_hubs": p3_hubs, "p3_radius_km": p3_radius}}}

    @router.post("/optimize/all-scenarios")
    def optimize_all_scenarios():
        demand, hubs, distances = snapshot()
        def run(config):
            sid, name, method, params = config
            if method == "UFLP":
                result = run_uflp(demand, hubs, distances)
            elif method == "P-median":
                result = run_p_median(demand, hubs, distances, params["p"])
            elif method == "MCLP":
                result = run_mclp(demand, hubs, distances, params["p"], params["radius"])
            elif method == "Hybrid":
                eligible = hubs[hubs["hub_type"].isin({"metro", "secure"})] if "hub_type" in hubs else hubs
                if eligible.empty:
                    eligible = hubs
                result = run_cflp(demand, eligible, distances[distances["hub_id"].isin(eligible["hub_id"])])
            else:
                result = run_cflp(demand, hubs, distances)
            return sid, {**result, "scenario_id": sid, "name": name, "solver_type": method}
        results, errors = {}, {}
        with ThreadPoolExecutor(max_workers=4) as pool:
            tasks = {pool.submit(run, config): config[0] for config in SCENARIO_CONFIGS}
            for task in as_completed(tasks):
                try:
                    sid, result = task.result()
                    results[sid] = result
                except Exception as exc:
                    errors[tasks[task]] = str(exc)
        valid = {key: result for key, result in results.items() if score(result) != float("-inf")}
        return {"status": "success", "data": {
            "scenarios": {config[0]: results.get(config[0]) for config in SCENARIO_CONFIGS},
            "recommended": max(valid, key=lambda key: score(valid[key])) if valid else None,
            "errors": errors, "total_scenarios": 9, "completed": len(results),
            "data_revision": sha256(b"".join(frame.to_json(orient="split", double_precision=15).encode()
                                              for frame in (demand, hubs, distances))).hexdigest(),
        }}

    return router
