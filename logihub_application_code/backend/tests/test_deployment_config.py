from types import SimpleNamespace
import pytest

from fastapi import FastAPI
from fastapi.testclient import TestClient

from inventory_api import get_inventory_service, router
from deployed_ui_api import load_deployed_defaults
from main import filter_hubs
from engine_inventory.region_names import region_id_for_code


def test_inventory_health_exposes_deployed_features_without_starting_workers(monkeypatch):
    monkeypatch.setenv("RENDER_GIT_COMMIT", "deployment-test")
    app = FastAPI()
    app.include_router(router)
    with TestClient(app) as client:
        health = client.get("/api/inventory/health")
    assert health.status_code == 200
    assert health.json()["commit"] == "deployment-test"
    assert health.json()["features"] == ["hql", "meta_hql", "multi_seed", "ci95"]
    assert not hasattr(app.state, "inventory_service")


def test_inventory_database_can_use_a_persistent_volume(tmp_path, monkeypatch):
    database = tmp_path / "persistent-volume" / "runs.sqlite3"
    monkeypatch.setenv("INVENTORY_DB_PATH", str(database))
    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace()))
    service = get_inventory_service(request)
    try:
        assert service.database == database
        assert database.exists()
        assert get_inventory_service(request) is service
    finally:
        service.close()


def test_filters_accept_product_families_and_existing_hub_types():
    _, hubs, _ = load_deployed_defaults()
    family = filter_hubs(hubs, "FMCG_Packaged")
    assert "GG_METRO" in set(family.hub_id)
    assert all("FMCG_Packaged" in item.split("|") for item in family.storage_item)
    assert set(filter_hubs(hubs, "metro").hub_type) == {"metro"}


@pytest.mark.parametrize("code,expected", [(1, "Seoul"), ("KR01", "Seoul"), (17, "Jeju"), ("KR17", "Jeju")])
def test_region_ids_support_legacy_and_deployed_codes(code, expected):
    assert region_id_for_code(code) == expected


@pytest.mark.parametrize("code", [0, "KR18"])
def test_unknown_region_codes_are_rejected(code):
    with pytest.raises(ValueError):
        region_id_for_code(code)
