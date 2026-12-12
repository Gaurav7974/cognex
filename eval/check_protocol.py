import json
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

VERSION = "2026-07-28"
EXTENSION = "io.modelcontextprotocol/tasks"


@contextmanager
def server(db):
    command = [sys.executable, "-c", "from cognex_mcp.server import main;main()",
               "--operations", "--db-path", str(db)]
    with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          text=True, encoding="utf-8") as process:
        counter = 0

        def request(method, params, tasks=False):
            nonlocal counter
            counter += 1
            meta = {"io.modelcontextprotocol/protocolVersion": VERSION,
                    "io.modelcontextprotocol/clientCapabilities":
                        {"extensions": {EXTENSION: {}}} if tasks else {}}
            message = {"jsonrpc": "2.0", "id": counter, "method": method,
                       "params": {**params, "_meta": meta}}
            process.stdin.write(json.dumps(message) + "\n")
            process.stdin.flush()
            response = json.loads(process.stdout.readline())
            if response.get("id") != counter:
                raise RuntimeError(response)
            return response

        def tool(name, arguments):
            response = request("tools/call", {"name": name, "arguments": arguments})
            if "error" in response or response["result"].get("isError"):
                raise RuntimeError(response)
            return json.loads(response["result"]["content"][0]["text"])

        try:
            yield request, tool
        finally:
            process.stdin.close()
            process.wait(timeout=12)


def check(db):
    with server(db) as (request, tool):
        discovery = request("server/discover", {})["result"]
        assert VERSION in discovery["supportedVersions"]
        assert "untrusted" in discovery["instructions"]
        assert EXTENSION in discovery["capabilities"]["extensions"]
        names = [t["name"] for t in request("tools/list", {})["result"]["tools"]]
        print(VERSION, names, flush=True)
        response = request("tools/call", {"name": "recall", "arguments": {"limit": "bad"}})
        assert response["result"]["isError"]
        session = tool("cognex_start_session", {"session_id": "alpha", "project": "app"})
        tool("cognex_start_session", {"session_id": "beta", "project": "web"})
        source = tool("memory_add", {"content": "runtime 18", "session_handle": session["session_handle"]})
        tool("memory_add", {"content": "runtime 20", "project": "app", "supersedes": source["id"]})
    with server(db) as (request, tool):
        scoped = tool("recall", {"session_handle": session["session_handle"], "kind": "memory"})
        assert scoped["memories"][0]["project"] == "app"
        close = tool("cognex_end_session", {"session_handle": session["session_handle"]})
        assert close["session_id"] == "alpha"
        resolved = tool("recall", {"kind": "memory", "source_id": source["id"],
                                   "filters": {"project": "app"}, "resolve_current": True})
        assert resolved["memories"][0]["gist"] == "runtime 20"
        print("Restart and explicit session handle OK", tool("memory_stats", {"project": "app"}))
        for action in ["reindex", "consolidate"]:
            params = {"name": "memory_maintenance", "arguments": {"action": action, "project": "app"}}
            rejected = request("tools/call", params)
            assert rejected.get("error", {}).get("code") == -32021, rejected
            response = request("tools/call", params, tasks=True)
            assert response.get("result", {}).get("resultType") == "task", response
            info = response["result"]
            for _ in range(40):
                time.sleep(info["pollIntervalMs"] / 1000)
                reply = request("tasks/get", {"taskId": info["taskId"]}, tasks=True)
                assert "result" in reply, reply
                if reply["result"]["status"] != "working":
                    break
            task = reply["result"]
            assert task["status"] == "completed" and not task["result"]["isError"], task
            print(action, task["status"], task["result"]["content"])


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(tmp) / "test.db")
