"""Bounded background inventory runs with SQLite persistence for the local app."""
from __future__ import annotations

import json
import logging
import sqlite3
import threading
import time
import uuid
from contextlib import contextmanager
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

from .comparison import InventoryComparisonRequest, prepare_inventory_comparison
from .experiments import run_comparison, run_policy
from .hql import HQLPolicy, LearningSettings
from .meta_hql import MetaHQLPolicy
from .network import InventoryRunRequest, prepare_inventory_run

logger = logging.getLogger(__name__)


class RunQueueFull(Exception):
    pass


class InventoryRunService:
    def __init__(self, database: str | Path, workers: int = 2, max_pending: int = 8) -> None:
        self.database = Path(database)
        self.database.parent.mkdir(parents=True, exist_ok=True)
        self._slots = threading.BoundedSemaphore(max_pending)
        self._executor = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="inventory")
        with self._connect() as connection:
            connection.execute("PRAGMA journal_mode=WAL")
            connection.execute("""CREATE TABLE IF NOT EXISTS inventory_runs (
                id TEXT PRIMARY KEY, status TEXT NOT NULL, created_at TEXT NOT NULL,
                updated_at REAL NOT NULL, completed INTEGER NOT NULL, total INTEGER NOT NULL,
                request_json TEXT NOT NULL, context_json TEXT NOT NULL,
                result_json TEXT, error TEXT
            )""")
            columns = {row["name"] for row in connection.execute("PRAGMA table_info(inventory_runs)")}
            if "kind" not in columns:
                connection.execute("ALTER TABLE inventory_runs ADD COLUMN kind TEXT NOT NULL DEFAULT 'simulation'")

    @contextmanager
    def _connect(self):
        connection = sqlite3.connect(self.database, timeout=10)
        connection.row_factory = sqlite3.Row
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    def create(self, request: InventoryRunRequest | InventoryComparisonRequest) -> dict:
        if not self._slots.acquire(blocking=False):
            raise RunQueueFull("The inventory queue is full. Try again after a run finishes.")
        try:
            if isinstance(request, InventoryComparisonRequest):
                kind = "comparison"
                scenario, context = prepare_inventory_comparison(request)
                total = scenario.total_steps
            else:
                kind = "simulation"
                scenario, context = prepare_inventory_run(request)
                total = len(scenario.demand)
            run_id = str(uuid.uuid4())
            with self._connect() as connection:
                connection.execute(
                    "INSERT INTO inventory_runs "
                    "(id,status,created_at,updated_at,completed,total,request_json,context_json,result_json,error,kind) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (run_id, "queued", datetime.now(timezone.utc).isoformat(), time.time(), 0,
                     total, request.model_dump_json(), json.dumps(context, allow_nan=False), None, None, kind),
                )
            self._executor.submit(self._execute, run_id, request, scenario)
        except Exception:
            self._slots.release()
            raise
        return self.get(run_id)

    def _execute(self, run_id, request, scenario):
        try:
            self._update(run_id, "running", 0)
            last_reported = 0
            def progress(completed, total):
                nonlocal last_reported
                if completed - last_reported >= 100 or completed == total:
                    self._update(run_id, "running", completed)
                    last_reported = completed
            if isinstance(request, InventoryComparisonRequest):
                result = run_comparison(scenario, on_progress=progress)
            else:
                settings = LearningSettings(action_count=request.action_count,
                                            confidence_mode=request.confidence_mode,
                                            practical_scale=request.practical_scale)
                policy_class = HQLPolicy if request.policy == "hql" else MetaHQLPolicy
                policy = policy_class(scenario.config, len(scenario.demand), settings)
                result = run_policy(
                    scenario, policy, checkpoint_interval=100, include_history=True, on_progress=progress,
                )
            with self._connect() as connection:
                connection.execute(
                    "UPDATE inventory_runs SET status='completed', completed=total, updated_at=?, result_json=? WHERE id=?",
                    (time.time(), json.dumps(result, allow_nan=False), run_id),
                )
        except Exception as exc:
            logger.exception("Inventory run %s failed", run_id)
            with self._connect() as connection:
                connection.execute("UPDATE inventory_runs SET status='failed', updated_at=?, error=? WHERE id=?",
                                   (time.time(), str(exc), run_id))
        finally:
            self._slots.release()

    def _update(self, run_id, status, completed):
        with self._connect() as connection:
            connection.execute("UPDATE inventory_runs SET status=?, completed=?, updated_at=? WHERE id=?",
                               (status, completed, time.time(), run_id))

    def _expire_stale(self, connection):
        # A crash/restart must not leave a run permanently displayed as running.
        # Rollouts report progress every 100/300 periods; fitting reports each grid level.
        connection.execute(
            "UPDATE inventory_runs SET status='failed', error='Run interrupted; start a new simulation.' "
            "WHERE status IN ('queued','running') AND updated_at < ?", (time.time() - 600,),
        )

    @staticmethod
    def _serialize(row, include_result=True):
        return {
            "id": row["id"], "kind": row["kind"], "status": row["status"], "created_at": row["created_at"],
            "progress": {"completed": row["completed"], "total": row["total"]},
            "request": json.loads(row["request_json"]), "context": json.loads(row["context_json"]),
            "result": json.loads(row["result_json"]) if include_result and row["result_json"] else None,
            "error": row["error"],
        }

    def get(self, run_id: str, kind: str | None = None):
        with self._connect() as connection:
            self._expire_stale(connection)
            row = connection.execute("SELECT * FROM inventory_runs WHERE id=?", (run_id,)).fetchone()
        return self._serialize(row) if row and (kind is None or row["kind"] == kind) else None

    def recent(self, limit=10, kind="simulation"):
        with self._connect() as connection:
            self._expire_stale(connection)
            rows = connection.execute(
                "SELECT id,kind,status,created_at,completed,total,request_json,context_json,error,NULL AS result_json "
                "FROM inventory_runs WHERE kind=? ORDER BY created_at DESC LIMIT ?", (kind, limit),
            ).fetchall()
        return [self._serialize(row, include_result=False) for row in rows]

    def close(self):
        self._executor.shutdown(wait=True)
