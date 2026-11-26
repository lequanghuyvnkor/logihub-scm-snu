"""Network-aware synthetic SKU demand. Throughput is never treated as stock capacity."""
from __future__ import annotations

import csv
import math
from collections import defaultdict
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, model_validator

from .data import generate_synthetic_scenario
from .region_names import region_code_number
from .schemas import Identifier, InventoryConfig, InventoryModel, PositiveQuantity, Quantity, SyntheticDemandSpec

Latitude = Annotated[float, Field(strict=True, ge=-85, le=85)]
Longitude = Annotated[float, Field(strict=True, ge=-180, le=180)]


class NetworkHub(InventoryModel):
    id: Annotated[Identifier, Field(max_length=160)]
    name: Annotated[str, Field(max_length=240)] = ""
    lat: Latitude
    lon: Longitude
    eligible_product_families: tuple[Identifier, ...] = ()


class NetworkAllocation(InventoryModel):
    region_id: Identifier
    hub_id: Identifier
    region_lat: Latitude
    region_lon: Longitude
    quantity: Quantity


class NetworkSnapshot(InventoryModel):
    id: Annotated[Identifier, Field(max_length=160)]
    name: Annotated[Identifier, Field(max_length=240)]
    source: Literal["precomputed", "optimizer"] = "optimizer"
    hubs: Annotated[tuple[NetworkHub, ...], Field(min_length=1, max_length=200)]
    assignments: Annotated[tuple[NetworkAllocation, ...], Field(max_length=5000)] = ()

    @model_validator(mode="after")
    def check_membership(self) -> NetworkSnapshot:
        ids = [hub.id for hub in self.hubs]
        if len(set(ids)) != len(ids):
            raise ValueError("network hub ids must be unique")
        if any(row.hub_id not in ids for row in self.assignments):
            raise ValueError("allocation refers to a hub outside the network")
        return self


class SKUProfile(InventoryModel):
    id: Identifier
    name: Identifier
    product_family: Identifier
    unit: str = "case"
    max_inventory: PositiveQuantity
    demand_pattern: tuple[Quantity, ...]
    noise_half_width: Quantity
    holding_cost: Quantity
    lost_sales_penalty: Quantity


SKU_PROFILES = (
    SKUProfile(id="DEMO_FMCG", name="Packaged goods · sample SKU", product_family="FMCG_Packaged",
               max_inventory=40, demand_pattern=(45, 20, 8, 2, 34), noise_half_width=3,
               holding_cost=0.4, lost_sales_penalty=2),
    SKUProfile(id="DEMO_ELECTRONICS", name="Electronics · sample SKU", product_family="Durables_Electronics",
               max_inventory=30, demand_pattern=(32, 12, 4, 1, 24), noise_half_width=2,
               holding_cost=1, lost_sales_penalty=5),
    SKUProfile(id="DEMO_INDUSTRIAL", name="Industrial materials · sample SKU", product_family="Industrial_Materials",
               max_inventory=35, demand_pattern=(38, 30, 14, 8, 32), noise_half_width=3,
               holding_cost=0.7, lost_sales_penalty=3),
    SKUProfile(id="DEMO_ECOMMERCE", name="E-commerce · sample SKU", product_family="Ecommerce_Misc",
               max_inventory=50, demand_pattern=(55, 28, 9, 3, 42), noise_half_width=4,
               holding_cost=0.25, lost_sales_penalty=2),
)


class RegionDemand(InventoryModel):
    id: Identifier
    lat: Latitude
    lon: Longitude
    weight: Quantity


class InventoryCatalog(InventoryModel):
    source: str = "synthetic_sku_with_network_catchments"
    default_network_id: str = "S3"
    networks: tuple[NetworkSnapshot, ...]
    skus: tuple[SKUProfile, ...] = SKU_PROFILES
    regions: tuple[RegionDemand, ...]


class InventorySelectionRequest(InventoryModel):
    network_id: Annotated[Identifier, Field(max_length=160)]
    hub_id: Annotated[Identifier, Field(max_length=160)]
    sku_id: Identifier
    cycles: Annotated[int, Field(strict=True, ge=2, le=1000)] = 60
    seed: Annotated[int, Field(strict=True, ge=0, le=2147483647)] = 42
    action_count: Annotated[int, Field(strict=True, ge=5, le=101)] = 41
    confidence_mode: Literal["paper", "practical"] = "practical"
    practical_scale: Annotated[float, Field(strict=True, ge=0.01, le=2)] = 0.25
    max_inventory: Annotated[float, Field(strict=True, gt=0, le=10000)] | None = None
    network_snapshot: NetworkSnapshot | None = None

    @model_validator(mode="after")
    def check_snapshot(self) -> InventorySelectionRequest:
        if self.network_snapshot is not None:
            if self.network_snapshot.id != self.network_id or not self.network_id.startswith("custom:"):
                raise ValueError("custom network snapshot id must match network_id and start with custom:")
            if self.network_snapshot.source != "optimizer":
                raise ValueError("custom networks must identify their optimizer source")
        return self


class InventoryRunRequest(InventorySelectionRequest):
    policy: Literal["hql", "meta_hql"] = "meta_hql"


def _read_csv(path: Path) -> list[dict]:
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def load_catalog() -> InventoryCatalog:
    mocks = Path(__file__).resolve().parents[1] / "mocks"
    hubs = {
        row["hub_id"]: NetworkHub(
            id=row["hub_id"], name=row["hub_name"], lat=float(row["lat"]), lon=float(row["lon"]),
            eligible_product_families=tuple(row["eligible_product_families"].split("|")),
        ) for row in _read_csv(mocks / "group_B_data" / "candidate_hubs.csv")
    }
    selected: dict[str, list[NetworkHub]] = defaultdict(list)
    for row in _read_csv(mocks / "group_B_data" / "selected_hubs_by_scenario.csv"):
        selected[row["scenario_id"]].append(hubs[row["hub_id"]])
    networks = tuple(NetworkSnapshot(id=sid, name=f"{sid} · {len(items)} hubs",
                                     source="precomputed", hubs=tuple(items))
                     for sid, items in sorted(selected.items()))
    # Regional codes follow the same 1..17 order as the public O/D demand table.
    weights = {region_code_number(row["region_code"]): float(row["demand_weight_ton"])
               for row in _read_csv(mocks / "group_A_data" / "regional_demand.csv")}
    master = _read_csv(mocks / "group_A_data" / "region_master.csv")
    # region_master uses English IDs; the CSV's row order is not used as a join key.
    from .region_names import ENGLISH_BY_CODE
    by_id = {row["region_id"]: row for row in master}
    regions = tuple(RegionDemand(id=ENGLISH_BY_CODE[code], lat=float(by_id[ENGLISH_BY_CODE[code]]["lat"]),
                                 lon=float(by_id[ENGLISH_BY_CODE[code]]["lon"]), weight=weights[code])
                    for code in sorted(weights))
    return InventoryCatalog(networks=networks, regions=regions)


def hub_supports(hub: NetworkHub, sku: SKUProfile) -> bool:
    return not hub.eligible_product_families or sku.product_family in hub.eligible_product_families


def _distance(region: RegionDemand, hub: NetworkHub) -> float:
    lat1, lat2 = math.radians(region.lat), math.radians(hub.lat)
    dlat, dlon = lat2 - lat1, math.radians(hub.lon - region.lon)
    a = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    return 6371 * 2 * math.asin(min(1, math.sqrt(a)))


def prepare_inventory_run(request: InventoryRunRequest, catalog: InventoryCatalog | None = None):
    catalog = catalog or load_catalog()
    network = request.network_snapshot or next(
        (item for item in catalog.networks if item.id == request.network_id), None
    )
    if network is None:
        raise ValueError("unknown network scenario")
    sku = next((item for item in catalog.skus if item.id == request.sku_id), None)
    if sku is None:
        raise ValueError("unknown SKU")
    selected_hub = next((hub for hub in network.hubs if hub.id == request.hub_id), None)
    if selected_hub is None:
        raise ValueError("selected hub does not belong to the network")
    if not hub_supports(selected_hub, sku):
        raise ValueError("selected hub is not eligible for this SKU product family")
    eligible = [hub for hub in network.hubs if hub_supports(hub, sku)]
    allocations: dict[str, list[NetworkAllocation]] = defaultdict(list)
    for allocation in network.assignments:
        allocations[allocation.region_id].append(allocation)
    if allocations:
        regions = []
        for region_id, rows in allocations.items():
            if any((row.region_lat, row.region_lon) != (rows[0].region_lat, rows[0].region_lon) for row in rows):
                raise ValueError("a region must have consistent coordinates")
            regions.append(RegionDemand(id=region_id, lat=rows[0].region_lat, lon=rows[0].region_lon,
                                        weight=sum(row.quantity for row in rows)))
    else:
        regions = list(catalog.regions)
    total_weight = sum(region.weight for region in regions)
    if total_weight <= 0:
        raise ValueError("network demand weights must be positive")
    selected_weight = 0.0
    map_assignments = []
    sources = set()
    eligible_ids = {hub.id for hub in eligible}
    for region in regions:
        rows = [row for row in allocations.get(region.id, ()) if row.hub_id in eligible_ids and row.quantity > 0]
        if rows:
            total = sum(row.quantity for row in rows)
            weights = [(row.hub_id, row.quantity / total) for row in rows]
            sources.add("optimizer_allocation")
        else:
            nearest = min(eligible, key=lambda hub: (_distance(region, hub), hub.id))
            weights = [(nearest.id, 1.0)]
            sources.add("nearest_eligible_hub")
        share = sum(weight for hub_id, weight in weights if hub_id == selected_hub.id)
        if share:
            selected_weight += region.weight * share
            map_assignments.append({"region_id": region.id, "region_lat": region.lat,
                                    "region_lon": region.lon, "hub_id": selected_hub.id,
                                    "hub_lat": selected_hub.lat, "hub_lon": selected_hub.lon,
                                    "demand_share": region.weight * share / total_weight,
                                    "distance_km": _distance(region, selected_hub)})
    allocation_share = selected_weight / total_weight
    config = InventoryConfig(
        hub_id=selected_hub.id, sku_id=sku.id, unit=sku.unit, cycle_length=len(sku.demand_pattern),
        mode="episodic" if request.policy == "hql" else "continuous", initial_inventory=0,
        max_inventory=request.max_inventory if request.max_inventory is not None else sku.max_inventory,
        holding_cost_per_unit_period=sku.holding_cost, lost_sales_penalty_per_unit=sku.lost_sales_penalty,
    )
    spec = SyntheticDemandSpec(seed=request.seed, cycles=request.cycles,
                               demand_pattern=tuple(value * allocation_share for value in sku.demand_pattern),
                               noise_half_width=sku.noise_half_width * allocation_share)
    context = {
        "source": "synthetic", "network": network.model_dump(mode="json"),
        "hub": selected_hub.model_dump(mode="json"), "sku": sku.model_dump(mode="json"),
        "allocation_share": allocation_share, "allocation_sources": sorted(sources),
        "served_regions": [row["region_id"] for row in map_assignments],
        "map_assignments": map_assignments, "config": config.model_dump(mode="json"),
        "generation": spec.model_dump(mode="json"),
    }
    return generate_synthetic_scenario(config, spec), context
