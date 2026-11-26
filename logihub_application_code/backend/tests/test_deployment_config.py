from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient

from inventory_api import get_inventory_service, router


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
