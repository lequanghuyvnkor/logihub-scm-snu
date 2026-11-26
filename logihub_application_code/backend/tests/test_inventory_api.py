import threading
import time
import json
import sqlite3
import statistics
import math
from datetime import date

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from main import app
from inventory_api import get_inventory_service
from engine_inventory import generate_synthetic_scenario, SyntheticDemandSpec
from engine_inventory.network import (
    InventoryRunRequest, NetworkSnapshot, load_catalog, prepare_inventory_run, hub_supports,
)
from engine_inventory.service import InventoryRunService, RunQueueFull
from engine_inventory.comparison import InventoryComparisonRequest, prepare_inventory_comparison


def request_payload(**changes):
    payload = dict(network_id="S1", hub_id="GG_METRO", sku_id="DEMO_ELECTRONICS",
                   policy="meta_hql", cycles=3, seed=42, action_count=11)
    payload.update(changes)
    return payload


def wait_for_run(client, run_id, resource="runs"):
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        response = client.get(f"/api/inventory/{resource}/{run_id}")
        assert response.status_code == 200
        run = response.json()["data"]
        if run["status"] in {"completed", "failed"}:
            return run
        time.sleep(0.01)
    pytest.fail("inventory worker did not finish before the test deadline")


@pytest.fixture
def api(tmp_path):
    service = InventoryRunService(tmp_path / "runs.sqlite3")
    previous = app.dependency_overrides.get(get_inventory_service)
    app.dependency_overrides[get_inventory_service] = lambda: service
    try:
        with TestClient(app) as client:
            yield client, service
    finally:
        if previous is None:
            app.dependency_overrides.pop(get_inventory_service, None)
        else:
            app.dependency_overrides[get_inventory_service] = previous
        service.close()


def test_catalog_has_network_hub_sku_relationships_and_region_coordinates(api):
    client, _ = api
    response = client.get("/api/inventory/catalog")
    assert response.status_code == 200
    data = response.json()["data"]
    assert len(data["networks"]) == 9
    assert len(data["regions"]) == 17
    assert data["regions"][0]["id"] == "Seoul"
    assert len(data["skus"]) == 4
    assert all(item["hubs"] for item in data["networks"])


def test_changing_network_changes_selected_hubs_synthetic_demand():
    first, first_context = prepare_inventory_run(InventoryRunRequest(**request_payload(
        network_id="S2", sku_id="DEMO_FMCG")))
    second, second_context = prepare_inventory_run(InventoryRunRequest(**request_payload(
        network_id="S1", sku_id="DEMO_FMCG")))
    assert first_context["allocation_share"] != second_context["allocation_share"]
    assert first.demand != second.demand
    assert first.config.max_inventory == second.config.max_inventory == 40
    assert first.config.unit == "case"  # Not the network throughput unit, tons.


def test_hub_shares_and_demands_conserve_the_national_synthetic_sku_profile():
    catalog = load_catalog()
    network = next(item for item in catalog.networks if item.id == "S1")
    sku = next(item for item in catalog.skus if item.id == "DEMO_FMCG")
    parts = [prepare_inventory_run(InventoryRunRequest(**request_payload(
        network_id=network.id, hub_id=hub.id, sku_id=sku.id)))
             for hub in network.hubs if hub_supports(hub, sku)]
    assert sum(context["allocation_share"] for _, context in parts) == pytest.approx(1)
    base = parts[0][0]
    national = generate_synthetic_scenario(base.config, SyntheticDemandSpec(
        cycles=3, seed=42, demand_pattern=sku.demand_pattern, noise_half_width=sku.noise_half_width,
    ))
    for index, record in enumerate(national.demand):
        assert sum(data.demand[index].demand_qty for data, _ in parts) == pytest.approx(record.demand_qty)


def test_optimizer_snapshot_uses_actual_split_allocation():
    snapshot = NetworkSnapshot.model_validate({
        "id": "custom:split", "name": "Split network", "source": "optimizer",
        "hubs": [{"id": "A", "lat": 37.0, "lon": 127.0}, {"id": "B", "lat": 35.0, "lon": 129.0}],
        "assignments": [
            {"region_id": "R1", "hub_id": "A", "region_lat": 36.0, "region_lon": 128.0, "quantity": 60},
            {"region_id": "R1", "hub_id": "B", "region_lat": 36.0, "region_lon": 128.0, "quantity": 20},
            {"region_id": "R2", "hub_id": "B", "region_lat": 35.0, "region_lon": 129.0, "quantity": 20},
        ],
    })
    _, context = prepare_inventory_run(InventoryRunRequest(**request_payload(
        network_id=snapshot.id, hub_id="A", sku_id="DEMO_FMCG", network_snapshot=snapshot)))
    assert context["allocation_share"] == pytest.approx(0.6)
    assert context["allocation_sources"] == ["optimizer_allocation"]
    assert context["served_regions"] == ["R1"]
    comparison, comparison_context = prepare_inventory_comparison(InventoryComparisonRequest(**comparison_payload(
        network_id=snapshot.id, hub_id="A", sku_id="DEMO_FMCG", network_snapshot=snapshot,
    )))
    assert comparison_context["allocation_share"] == pytest.approx(0.6)
    assert comparison.demand_pattern == pytest.approx(tuple(value * 0.6 for value in (45, 20, 8, 2, 34)))


@pytest.mark.parametrize("changes", [
    {"network_id": "missing"}, {"hub_id": "missing"}, {"sku_id": "missing"},
    {"hub_id": "BS_PORT", "sku_id": "DEMO_ELECTRONICS"}, {"cycles": 1001},
    {"cycles": True}, {"action_count": 1000}, {"seed": -1}, {"policy": "unknown"},
])
def test_api_rejects_invalid_combinations_and_unbounded_work(api, changes):
    client, _ = api
    response = client.post("/api/inventory/runs", json=request_payload(**changes))
    assert response.status_code == 422
    assert client.get("/api/inventory/runs").json()["data"] == []


@pytest.mark.parametrize("policy,mode", [("hql", "episodic"), ("meta_hql", "continuous")])
def test_api_runs_real_learner_and_returns_balanced_time_series(api, policy, mode):
    client, _ = api
    response = client.post("/api/inventory/runs", json=request_payload(policy=policy))
    assert response.status_code == 202
    run = wait_for_run(client, response.json()["data"]["id"])
    assert run["status"] == "completed", run["error"]
    assert run["progress"] == {"completed": 15, "total": 15}
    assert run["context"]["source"] == "synthetic"
    assert run["context"]["config"]["mode"] == mode
    result = run["result"]
    assert result["policy"].startswith(policy)
    assert len(result["series"]) == 15
    assert sum(point["period_cost"] for point in result["series"]) == pytest.approx(result["total_cost"])
    assert result["series"][-1]["cumulative_cost"] == pytest.approx(result["total_cost"])
    balance = 0
    for index, point in enumerate(result["series"], 1):
        assert point["period"] == index
        date.fromisoformat(point["date"])
        balance += point["ordered_qty"] - point["sales_qty"] - point["discarded_qty"]
        assert point["inventory"] == pytest.approx(balance)
        if mode == "continuous":
            assert point["discarded_qty"] == 0
    history = client.get("/api/inventory/runs").json()["data"]
    assert history[0]["id"] == run["id"]
    assert history[0]["result"] is None  # List responses do not duplicate full trajectories.


def test_unknown_run_and_malformed_id_are_distinguished(api):
    client, _ = api
    assert client.get("/api/inventory/runs/00000000-0000-0000-0000-000000000000").status_code == 404
    assert client.get("/api/inventory/runs/not-an-id").status_code == 422


def test_completed_run_survives_service_recreation(api):
    client, service = api
    created = client.post("/api/inventory/runs", json=request_payload()).json()["data"]
    original = wait_for_run(client, created["id"])
    service.close()
    reopened = InventoryRunService(service.database)
    try:
        restored = reopened.get(original["id"])
        assert restored["request"] == original["request"]
        assert restored["result"] == original["result"]
        assert restored["context"] == original["context"]
    finally:
        reopened.close()


def test_background_queue_has_a_bounded_capacity(tmp_path, monkeypatch):
    from engine_inventory import service as service_module
    real_run = service_module.run_policy
    started, release = threading.Event(), threading.Event()
    def held_run(*args, **kwargs):
        started.set()
        assert release.wait(5)
        return real_run(*args, **kwargs)
    monkeypatch.setattr(service_module, "run_policy", held_run)
    service = InventoryRunService(tmp_path / "queue.sqlite3", workers=1, max_pending=1)
    try:
        service.create(InventoryRunRequest(**request_payload()))
        assert started.wait(5)
        with pytest.raises(RunQueueFull):
            service.create(InventoryRunRequest(**request_payload()))
    finally:
        release.set()
        service.close()


def comparison_payload(**changes):
    payload = request_payload(cycles=3, action_count=5)
    payload.pop("policy")
    payload.update(training_cycles=2, training_seed=1000003)
    payload.update(changes)
    return payload


@pytest.mark.parametrize("changes", [
    {"training_seed": 42}, {"training_cycles": 0}, {"training_cycles": 101},
    {"training_cycles": True}, {"cycles": 1001}, {"action_count": 102},
    {"hub_id": "BS_PORT"}, {"policy": "hql"},
])
def test_comparison_api_rejects_data_leakage_invalid_selections_and_unbounded_work(api, changes):
    client, _ = api
    response = client.post("/api/inventory/comparisons", json=comparison_payload(**changes))
    assert response.status_code == 422
    assert client.get("/api/inventory/comparisons").json()["data"] == []


def test_comparison_api_uses_selected_demand_and_separates_physical_modes(api, monkeypatch):
    client, service = api
    updates = []
    real_update = service._update
    def track_updates(run_id, status, completed):
        updates.append(completed)
        return real_update(run_id, status, completed)
    monkeypatch.setattr(service, "_update", track_updates)
    payload = comparison_payload(seed=17)
    created = client.post("/api/inventory/comparisons", json=payload)
    assert created.status_code == 202
    job = wait_for_run(client, created.json()["data"]["id"], "comparisons")
    assert job["status"] == "completed", job["error"]
    assert job["kind"] == "comparison"
    assert job["progress"] == {"completed": 220, "total": 220}
    assert len(updates) < 20  # Persist progress in batches, not at every plotted day.
    assert set(job["context"]["config_by_mode"]) == {"episodic", "continuous"}
    result = job["result"]
    assert result["settings"]["hub_id"] == payload["hub_id"]
    assert result["settings"]["sku_id"] == payload["sku_id"]
    assert result["settings"]["unit"] == "case"
    assert result["settings"]["seeds"] == [17]
    assert len(result["runs"]) == len(result["summary"]) == 8
    selection = {key: value for key, value in payload.items() if not key.startswith("training_")}
    scenario, _ = prepare_inventory_run(InventoryRunRequest(**selection))
    demand_total = sum(record.demand_qty for record in scenario.demand)
    assert all(row["demand_qty"] == pytest.approx(demand_total) for row in result["runs"])
    assert len({row["demand_fingerprint"] for row in result["runs"]}) == 1
    for mode, learner in [("episodic", "hql_practical"), ("continuous", "meta_hql_practical")]:
        group = [row for row in result["runs"] if row["mode"] == mode]
        assert {row["policy"] for row in group} == {
            learner, "no_replenishment", "fixed_training_fit", "cyclic_training_quantile",
        }
        for row in group:
            assert row["total_cost"] == pytest.approx(row["holding_cost"] + row["lost_sales_cost"])
            summary = next(point for point in result["summary"] if point["mode"] == mode and point["policy"] == row["policy"])
            assert summary["mean_total_cost"] == row["total_cost"]
            points = [point for point in result["curves"] if point["mode"] == mode and point["policy"] == row["policy"]]
            assert points[-1]["mean_cumulative_cost"] == row["total_cost"]
        fit = next(point for point in result["fitted_baselines"] if point["mode"] == mode)
        assert fit["training_end_date"] < result["settings"]["start_date"]
    assert client.get(f"/api/inventory/runs/{job['id']}").status_code == 404
    history = client.get("/api/inventory/comparisons").json()["data"]
    assert history[0]["id"] == job["id"] and history[0]["result"] is None
    assert client.get("/api/inventory/runs").json()["data"] == []
    replay = client.post("/api/inventory/comparisons", json=payload).json()["data"]
    replay = wait_for_run(client, replay["id"], "comparisons")
    assert replay["result"]["curves"] == result["curves"]
    assert replay["result"]["fitted_baselines"] == result["fitted_baselines"]


def test_simulation_is_not_returned_as_a_comparison(api):
    client, _ = api
    created = client.post("/api/inventory/runs", json=request_payload()).json()["data"]
    assert client.get(f"/api/inventory/comparisons/{created['id']}").status_code == 404
    assert client.get("/api/inventory/comparisons/not-an-id").status_code == 422


def test_comparisons_share_the_bounded_simulation_queue(tmp_path, monkeypatch):
    from engine_inventory import service as service_module
    real_compare = service_module.run_comparison
    started, release = threading.Event(), threading.Event()
    def held_comparison(*args, **kwargs):
        started.set()
        assert release.wait(5)
        return real_compare(*args, **kwargs)
    monkeypatch.setattr(service_module, "run_comparison", held_comparison)
    service = InventoryRunService(tmp_path / "shared.sqlite3", workers=1, max_pending=1)
    try:
        service.create(InventoryComparisonRequest(**comparison_payload()))
        assert started.wait(5)
        with pytest.raises(RunQueueFull):
            service.create(InventoryRunRequest(**request_payload()))
    finally:
        release.set()
        service.close()


def test_old_database_migration_preserves_simulations_and_persists_comparisons(tmp_path):
    path = tmp_path / "legacy.sqlite3"
    with sqlite3.connect(path) as connection:
        connection.execute("""CREATE TABLE inventory_runs (
            id TEXT PRIMARY KEY, status TEXT NOT NULL, created_at TEXT NOT NULL,
            updated_at REAL NOT NULL, completed INTEGER NOT NULL, total INTEGER NOT NULL,
            request_json TEXT NOT NULL, context_json TEXT NOT NULL, result_json TEXT, error TEXT
        )""")
        connection.execute("INSERT INTO inventory_runs VALUES (?,?,?,?,?,?,?,?,?,?)", (
            "legacy", "completed", "2023-01-01", 0, 15, 15,
            json.dumps(request_payload()), "{}", '{"total_cost":123}', None,
        ))
    service = InventoryRunService(path)
    legacy = service.get("legacy")
    assert legacy["kind"] == "simulation" and legacy["result"]["total_cost"] == 123
    created = service.create(InventoryComparisonRequest(**comparison_payload(seed=17, seeds=[17, 18])))
    service.close()
    reopened = InventoryRunService(path)
    try:
        restored = reopened.get(created["id"], kind="comparison")
        assert restored["status"] == "completed", restored["error"]
        assert len(restored["result"]["summary"]) == 8
        assert restored["request"]["seeds"] == [17, 18]
        assert all(row["seed_count"] == 2 and row["ci95_total_cost_upper"] is not None for row in restored["result"]["summary"])
        assert reopened.get("legacy") == legacy
        assert len(reopened.recent(kind="comparison")) == len(reopened.recent()) == 1
    finally:
        reopened.close()


@pytest.mark.parametrize("changes", [
    {"seeds": []}, {"seeds": [42, 42]}, {"seeds": [42, -1]},
    {"seeds": [42, True]}, {"seeds": [42, 1.5]}, {"seeds": [42, "17"]},
    {"seeds": [42, 2147483648]}, {"seeds": [42, 1000003]},
    {"seeds": list(range(21)), "seed": 0}, {"seeds": [17, 18]},
    {"seeds": [42, 1, 2, 3, 4, 5], "cycles": 1000},
])
def test_multi_seed_api_rejects_ambiguous_invalid_or_excessive_requests(api, changes):
    client, _ = api
    response = client.post("/api/inventory/comparisons", json=comparison_payload(**changes))
    assert response.status_code == 422
    assert client.get("/api/inventory/comparisons").json()["data"] == []


def test_multi_seed_limits_allow_boundary_work_without_running_it():
    request = InventoryComparisonRequest(**comparison_payload(seed=0, seeds=list(range(20)), cycles=250))
    settings, _ = prepare_inventory_comparison(request)
    assert settings.seeds == tuple(range(20))
    assert settings.total_steps == 2 * (5 * 2 * 5 + 20 * 4 * 250 * 5)


def test_multi_seed_api_pairs_each_seed_and_returns_correct_uncertainty(api):
    client, _ = api
    payload = comparison_payload(seeds=[17, 18, 19])
    payload.pop("seed")  # The first list entry becomes the template seed for new clients.
    response = client.post("/api/inventory/comparisons", json=payload)
    assert response.status_code == 202
    job = wait_for_run(client, response.json()["data"]["id"], "comparisons")
    assert job["status"] == "completed", job["error"]
    assert job["request"]["seed"] == 17
    assert job["progress"] == {"completed": 460, "total": 460}
    result = job["result"]
    assert result["statistics"]["method"] == "student_t"
    assert result["statistics"]["replication_unit"] == "evaluation_seed"
    assert len(result["runs"]) == 24 and len(result["summary"]) == 8
    assert len(result["fitted_baselines"]) == 2  # Fit once per mode, with fixed independent training.
    assert len(result["test_data"]) == 3
    for seed in (17, 18, 19):
        paired = [row for row in result["runs"] if row["seed"] == seed]
        assert len(paired) == 8
        assert len({row["demand_fingerprint"] for row in paired}) == 1
    assert len({row["demand_fingerprint"] for row in result["test_data"]}) == 3
    for row in result["summary"]:
        costs = [run["total_cost"] for run in result["runs"] if run["mode"] == row["mode"] and run["policy"] == row["policy"]]
        mean, sd = statistics.mean(costs), statistics.stdev(costs)
        assert row["seed_count"] == 3
        assert row["mean_total_cost"] == pytest.approx(mean)
        assert row["sd_total_cost"] == pytest.approx(sd)
        assert row["ci95_total_cost_lower"] == pytest.approx(mean - 4.3026527299 * sd / math.sqrt(3))
        assert row["ci95_total_cost_upper"] == pytest.approx(mean + 4.3026527299 * sd / math.sqrt(3))
        points = [point for point in result["curves"] if point["mode"] == row["mode"] and point["policy"] == row["policy"]]
        assert points[-1]["ci95_cumulative_cost_upper"] == row["ci95_total_cost_upper"]
    replay = client.post("/api/inventory/comparisons", json=payload).json()["data"]
    replay = wait_for_run(client, replay["id"], "comparisons")
    assert replay["result"]["curves"] == result["curves"]
    assert replay["result"]["fitted_baselines"] == result["fitted_baselines"]
    history = client.get("/api/inventory/comparisons").json()["data"]
    assert history[0]["request"]["seeds"] == [17, 18, 19] and history[0]["result"] is None
