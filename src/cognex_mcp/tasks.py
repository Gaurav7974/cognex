import asyncio
import json
import logging
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from mcp import types
from mcp.shared.exceptions import MCPError

from cognex.maintenance import consolidate, reindex
from cognex_mcp.context import CognexContext
from cognex_mcp.sanitizer import sanitize_project

EXTENSION = "io.modelcontextprotocol/tasks"
TTL = 3600000
logger = logging.getLogger(__name__)


class TaskRequest(types.RequestParams):
    task_id: str


def require_tasks(request):
    capabilities = request.session.client_capabilities
    if not capabilities or EXTENSION not in (capabilities.extensions or {}):
        raise MCPError(-32021, "Missing required client capability",
                       {"requiredCapabilities": {"extensions": {EXTENSION: {}}}})


class Maintenance:
    def __init__(self, server):
        self.workers = {}
        server.extensions[EXTENSION] = {}
        for method in ("tasks/get", "tasks/update", "tasks/cancel"):
            server.add_request_handler(method, TaskRequest, self.poll)

    @property
    def store(self):
        return CognexContext.get_instance().engine.store

    def start(self, request, action, project=""):
        require_tasks(request)
        if action == "consolidate" and not sanitize_project(project):
            raise ValueError("Consolidation requires a project")
        task_id = uuid4().hex
        now = datetime.now(timezone.utc)
        with self.store._connect() as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute("DELETE FROM maintenance_tasks WHERE updated < ?",
                         ((now - timedelta(milliseconds=TTL)).isoformat(),))
            if conn.execute("SELECT 1 FROM maintenance_tasks WHERE state = 'working'").fetchone():
                raise ValueError("Maintenance already running")
            conn.execute("INSERT INTO maintenance_tasks VALUES (?, 'working', ?, ?, NULL)",
                         (task_id, now.isoformat(), now.isoformat()))
        worker = asyncio.create_task(self.run(task_id, action, project))
        self.workers[task_id] = worker
        worker.add_done_callback(lambda _: self.workers.pop(task_id, None))
        return {"resultType": "task", "taskId": task_id, "status": "working",
                "createdAt": now.isoformat(), "lastUpdatedAt": now.isoformat(),
                "ttlMs": TTL, "pollIntervalMs": 250}

    async def _heartbeat(self, task_id):
        # A crashed process loses the lease after TTL. A long live job keeps it.
        while True:
            await asyncio.sleep(TTL / 3000)
            with self.store._connect() as conn, conn:
                conn.execute("UPDATE maintenance_tasks SET updated=? WHERE id=? AND state='working'",
                             (datetime.now(timezone.utc).isoformat(), task_id))

    async def run(self, task_id, action, project):
        heartbeat = asyncio.create_task(self._heartbeat(task_id))
        try:
            if action == "reindex":
                result = await asyncio.to_thread(reindex, self.store)
            else:
                result = await asyncio.to_thread(consolidate, self.store, project, force=True)
            error = False
        except Exception:
            logger.exception("Maintenance task failed")
            result = {"error": "Maintenance failed"}
            error = True
        finally:
            heartbeat.cancel()
            await asyncio.gather(heartbeat, return_exceptions=True)
        response = {"content": [{"type": "text", "text": json.dumps(result)}],
                    "isError": error, "resultType": "complete"}
        with self.store._connect() as conn, conn:
            conn.execute(
                "UPDATE maintenance_tasks SET state='completed', updated=?, result=? "
                "WHERE id=? AND state='working'",
                (datetime.now(timezone.utc).isoformat(), json.dumps(response), task_id),
            )

    async def poll(self, request, params):
        require_tasks(request)
        with self.store._connect() as conn, conn:
            row = conn.execute("SELECT * FROM maintenance_tasks WHERE id=?", (params.task_id,)).fetchone()
            if not row or (row["state"] != "working" and
                           datetime.fromisoformat(row["updated"]) + timedelta(milliseconds=TTL)
                           <= datetime.now(timezone.utc)):
                raise MCPError(-32602, "Unknown or expired task")
            if request.method == "tasks/cancel":
                if row["state"] == "working":
                    # Cancelling an asyncio task would leave the SQLite thread running.
                    raise MCPError(-32602, "Maintenance has started and cannot be cancelled")
                return {"resultType": "complete"}
            if request.method == "tasks/update":
                return {"resultType": "complete"}
        result = {"resultType": "complete", "taskId": row["id"], "status": row["state"],
                  "createdAt": row["created"], "lastUpdatedAt": row["updated"],
                  "ttlMs": TTL, "pollIntervalMs": 250}
        if row["result"]:
            result["result"] = json.loads(row["result"])
        return result
