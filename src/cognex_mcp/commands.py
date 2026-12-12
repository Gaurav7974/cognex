import json
import sqlite3
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from cognex.maintenance import consolidate
from cognex_mcp.context import CognexContext, check_fts5_available
from cognex_mcp.hooks import capture
from cognex_mcp.policy import approve
from cognex_mcp.sanitizer import sanitize_project


@asynccontextmanager
async def probe(path):
    params = StdioServerParameters(
        command=sys.executable,
        args=["-c", "from cognex_mcp.server import main; main()", "--db-path", str(path),
              "--project", "doctor"],
    )
    async with stdio_client(params) as streams, ClientSession(*streams) as client:
        if hasattr(client, "discover"):
            await client.discover()
        else:
            await client.initialize()
        yield client


async def checked(client, name, arguments):
    result = await client.call_tool(name, arguments)
    if result.model_dump(by_alias=True).get("isError"):
        raise RuntimeError(result.content[0].text)
    return json.loads(result.content[0].text)


async def doctor():
    with TemporaryDirectory() as directory:
        path = Path(directory) / "probe.db"
        async with probe(path) as client:
            tools = await client.list_tools()
            before = await checked(client, "recall", {"kind": "memory", "query": "probe"})
            if before["count"]:
                raise RuntimeError("Unexpected result in empty database")
            source = await checked(client, "memory_add", {"content": "doctor probe"})
        async with probe(path) as client:
            result = await checked(client, "recall", {"kind": "memory", "query": "probe"})
            if not result["count"] or result["memories"][0]["id"] != source["id"]:
                raise RuntimeError("Restart recall failed")
            return {"sqlite": sqlite3.sqlite_version, "fts5": check_fts5_available(),
                    "tools": len(tools.tools), "restart": "ok", "fresh_search": "empty",
                    "protocol": "2026-07-28" if hasattr(client, "discover") else "legacy"}


async def command(args):
    if args.command == "doctor":
        return await doctor()
    ctx = CognexContext.get_instance(db_path=args.db_path, project=args.project)
    if args.command == "review":
        if args.approve:
            return await approve(args.approve)
        with ctx.engine.store._connect() as conn:
            return [dict(row) for row in conn.execute("SELECT * FROM pending_writes")]
    if args.command == "restore":
        if not args.id:
            raise ValueError("Supply --id")
        return {"restored": ctx.engine.store.restore(args.id)}
    if args.project == "default":
        raise ValueError("Supply an explicit --project slug")
    project = sanitize_project(args.project)
    if args.command == "hook":
        return await capture(ctx, args.host, project, json.load(sys.stdin))
    return consolidate(ctx.engine.store, project, force=args.force)
