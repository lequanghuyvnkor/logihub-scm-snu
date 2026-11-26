"""Exercise the deployed UI against the real loaders, solvers and inventory input."""
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from deployed_ui_api import create_deployed_ui_router, load_deployed_defaults
from engine_inventory.network import InventoryRunRequest, prepare_inventory_run


@pytest.fixture
def deployed_api():
    store = dict(demand=None, hubs=None, distances=None)
    app = FastAPI()
    app.include_router(create_deployed_ui_router(store))
    with TestClient(app) as client:
        yield client, store


def test_status_and_optimization_require_loaded_data(deployed_api):
    client, _ = deployed_api
    assert client.get("/api/status").json() == {
        "status": "ok", "data_loaded": False, "demand_regions": 0, "candidate_hubs": 0,
    }
    assert client.post("/api/optimize/all").status_code == 400
    assert client.post("/api/optimize/all-scenarios").status_code == 400


def test_defaults_join_regions_and_preserve_product_eligibility(deployed_api):
    client, store = deployed_api
    result = client.post("/api/load-defaults")
    assert result.status_code == 200
    data = result.json()["data"]
    assert (data["demand_regions"], data["candidate_hubs"], data["distance_pairs"]) == (17, 8, 136)
    assert data["source_type"] == "normalized_public_proxy"
    assert all(hub["eligible_product_families"] for hub in data["hubs"])
    assert store["demand"]["demand_tons"].sum() == pytest.approx(store["hubs"]["capacity_tons"].sum() * 0.8)
    seoul = store["demand"].set_index("region_id").loc["Seoul"]
    assert seoul["lat"] == pytest.approx(37.5665)
    status = client.get("/api/status").json()
    assert status["data_loaded"] is True
    assert status["hubs"] == data["hubs"]  # Reloads retain the current dataset, including uploads.
    assert status["data_revision"] == data["data_revision"]
    store["demand"].loc[0, "demand_tons"] += 1
    assert client.get("/api/status").json()["data_revision"] != status["data_revision"]


def test_three_plan_batch_retains_solver_results_and_parameters(deployed_api):
    client, _ = deployed_api
    client.post("/api/load-defaults")
    response = client.post("/api/optimize/all", data={"p1_hubs": 3, "p3_hubs": 4, "p3_radius": 100})
    assert response.status_code == 200
    data = response.json()["data"]
    assert all(data[key]["status"] == "Optimal" for key in ("P1", "P2", "P3"))
    assert len(data["P1"]["opened_hubs"]) == 3
    assert len(data["P3"]["opened_hubs"]) == 4
    assert data["params"] == {"p1_hubs": 3, "p3_hubs": 4, "p3_radius_km": 100}
    assert data["recommended"] in {"P1", "P2", "P3"}


def test_batch_rejects_invalid_hub_counts(deployed_api):
    client, _ = deployed_api
    client.post("/api/load-defaults")
    for count in (0, 9):
        assert client.post("/api/optimize/all", data={"p1_hubs": count}).status_code == 422


def test_nine_scenarios_pass_actual_allocation_to_inventory(deployed_api):
    client, store = deployed_api
    client.post("/api/load-defaults")
    response = client.post("/api/optimize/all-scenarios")
    assert response.status_code == 200
    data = response.json()["data"]
    assert list(data["scenarios"]) == [f"S{index}" for index in range(9)]
    assert data["completed"] == data["total_scenarios"] == 9
    assert data["errors"] == {}
    assert all(data["scenarios"][f"S{index}"]["status"] == "Optimal" for index in range(8))
    # The eligible subset has insufficient capacity; do not turn this into a fake solution.
    assert data["scenarios"]["S8"]["status"] == "Infeasible"
    assert not data["scenarios"]["S8"].get("opened_hubs")
    assert data["recommended"] != "S8"
    assert data["data_revision"] == client.get("/api/status").json()["data_revision"]
    assert data["scenarios"][data["recommended"]]["status"] == "Optimal"
    result = data["scenarios"]["S3"]
    assert len(result["opened_hubs"]) == 7
    assert set(hub["id"] for hub in result["opened_hubs"]) <= set(store["hubs"]["hub_id"])
    snapshot = {
        "id": "custom:S3 · Live optimized network", "name": "S3 · Live optimized network", "source": "optimizer",
        "hubs": [{key: hub[key] for key in ("id", "lat", "lon")} for hub in result["opened_hubs"]],
        "assignments": [{key: row[key] for key in ("region_id", "hub_id", "region_lat", "region_lon")}
                        | {"quantity": row["demand_tons"]} for row in result["assignments"]],
    }
    hub_id = result["assignments"][0]["hub_id"]
    _, context = prepare_inventory_run(InventoryRunRequest(
        network_id=snapshot["id"], network_snapshot=snapshot, hub_id=hub_id,
        sku_id="DEMO_FMCG", policy="hql", cycles=3, seed=17, action_count=5,
    ))
    assert context["network"]["source"] == "optimizer"
    assert context["network"]["assignments"] == snapshot["assignments"]
    assert 0 < context["allocation_share"] <= 1
    assert context["allocation_sources"] == ["optimizer_allocation"]


def test_default_loader_returns_independent_dataframes():
    first, _, _ = load_deployed_defaults()
    first.loc[:, "demand_tons"] = 0
    second, _, _ = load_deployed_defaults()
    assert second["demand_tons"].sum() > 0
