"""FastAPI transport for the inventory engine; independent of network upload state."""
from contextlib import asynccontextmanager
from pathlib import Path
import os
import threading
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request

from engine_inventory.network import InventoryRunRequest, load_catalog
from engine_inventory.comparison import InventoryComparisonRequest
from engine_inventory.service import InventoryRunService, RunQueueFull

router = APIRouter(prefix="/api/inventory", tags=["Inventory"])
_service_lock = threading.Lock()


def get_inventory_service(request: Request) -> InventoryRunService:
    with _service_lock:
        if not hasattr(request.app.state, "inventory_service"):
            configured = os.getenv("INVENTORY_DB_PATH")
            database = Path(configured) if configured else Path(__file__).resolve().parents[2] / "output" / "inventory_runs" / "runs.sqlite3"
            request.app.state.inventory_service = InventoryRunService(database)
        return request.app.state.inventory_service


@asynccontextmanager
async def inventory_lifespan(app):
    yield
    service = getattr(app.state, "inventory_service", None)
    if service is not None:
        service.close()
        del app.state.inventory_service


@router.get("/catalog")
def inventory_catalog():
    return {"status": "success", "data": load_catalog().model_dump(mode="json")}


@router.get("/health")
def inventory_health():
    return {"status": "ok", "version": "1.1.0", "features": ["hql", "meta_hql", "multi_seed", "ci95"],
            "commit": os.getenv("RENDER_GIT_COMMIT", "local")}


@router.post("/runs", status_code=202)
def create_inventory_run(payload: InventoryRunRequest, service=Depends(get_inventory_service)):
    try:
        return {"status": "success", "data": service.create(payload)}
    except RunQueueFull as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/runs")
def recent_inventory_runs(service=Depends(get_inventory_service)):
    return {"status": "success", "data": service.recent()}


@router.get("/runs/{run_id}")
def get_inventory_run(run_id: UUID, service=Depends(get_inventory_service)):
    run = service.get(str(run_id), kind="simulation")
    if run is None:
        raise HTTPException(status_code=404, detail="Inventory run not found")
    return {"status": "success", "data": run}


@router.post("/comparisons", status_code=202)
def create_inventory_comparison(payload: InventoryComparisonRequest, service=Depends(get_inventory_service)):
    try:
        return {"status": "success", "data": service.create(payload)}
    except RunQueueFull as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/comparisons")
def recent_inventory_comparisons(service=Depends(get_inventory_service)):
    return {"status": "success", "data": service.recent(kind="comparison")}


@router.get("/comparisons/{run_id}")
def get_inventory_comparison(run_id: UUID, service=Depends(get_inventory_service)):
    run = service.get(str(run_id), kind="comparison")
    if run is None:
        raise HTTPException(status_code=404, detail="Inventory comparison not found")
    return {"status": "success", "data": run}
